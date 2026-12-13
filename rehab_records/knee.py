"""Knee extension and the angle-cycle logic shared by side-view exercises."""

from dataclasses import asdict, dataclass
import math

COUNTER_VERSION = "knee-rule-0.4"
DEFAULT_DROPOUT_GRACE_MS = 180
_KNEE_POINTS = {"left": (23, 25, 27), "right": (24, 26, 28)}


@dataclass(frozen=True)
class KneeSettings:
    start_angle: float = 100.0
    target_angle: float = 155.0
    excursion: float = 15.0
    visibility: float = 0.65
    settle_ms: int = 120
    dropout_grace_ms: int | None = None

    def effective_dropout_grace_ms(self):
        if self.dropout_grace_ms is not None:
            return self.dropout_grace_ms
        return 0 if self.settle_ms == 0 else DEFAULT_DROPOUT_GRACE_MS

    def validate(self):
        values = (self.start_angle, self.target_angle, self.excursion, self.visibility)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
            raise ValueError("角度與可見度必須是有限數值")
        if not (0 < self.start_angle < self.start_angle + self.excursion < self.target_angle <= 180):
            raise ValueError("須符合 0 < 起始角 < 起始角＋啟動幅度 < 目標角 <= 180")
        if not 0 <= self.visibility <= 1 or type(self.settle_ms) is not int or self.settle_ms < 0:
            raise ValueError("可見度須在 0–1；穩定時間須為非負整數毫秒")
        if self.dropout_grace_ms is not None and (type(self.dropout_grace_ms) is not int or self.dropout_grace_ms < 0):
            raise ValueError("短暫掉點寬限須為非負整數毫秒")

    def to_dict(self):
        data = asdict(self)
        data["dropout_grace_ms"] = self.effective_dropout_grace_ms()
        return data


def _point_visible(point, visibility):
    values = tuple(getattr(point, name, None) for name in ("x", "y", "visibility", "presence"))
    return (all(v is not None and math.isfinite(v) for v in values)
            and min(point.visibility, point.presence) >= visibility
            and 0 <= point.x <= 1 and 0 <= point.y <= 1)


def pose_upright(landmarks, side, visibility):
    """Reject upside-down BlazePose hallucinations where legs sit above shoulders."""
    if side not in ("left", "right"):
        raise ValueError("側別必須為 left 或 right")
    if landmarks is None or len(landmarks) < 33:
        return False
    shoulder_id, hip_id, knee_id, ankle_id = (11, 23, 25, 27) if side == "left" else (12, 24, 26, 28)
    shoulder, hip, knee, ankle = (landmarks[i] for i in (shoulder_id, hip_id, knee_id, ankle_id))
    if not all(_point_visible(point, visibility) for point in (shoulder, hip, knee, ankle)):
        return True
    # Only reject clearly inverted skeletons (shoulder below hip and leg joints above).
    return not (shoulder.y > hip.y and knee.y < hip.y and ankle.y < shoulder.y)


class AngleSmoother:
    """Short median filter for angle jitter; clears on gaps without interpolating."""
    def __init__(self, window=3):
        if type(window) is not int or window < 1:
            raise ValueError("平滑視窗須為正整數")
        self.window = window
        self.values = []

    def reset(self):
        self.values.clear()

    def push(self, angle):
        if angle is None:
            self.values.clear()
            return None
        self.values.append(angle)
        if len(self.values) > self.window:
            self.values.pop(0)
        ordered = sorted(self.values)
        return ordered[len(ordered) // 2]


def joint_inner_angle(landmarks, width, height, indices, visibility):
    """Measure the 2D angle at the middle landmark in pixel coordinates."""
    if landmarks is None or len(landmarks) <= max(indices):
        return None
    points = [landmarks[index] for index in indices]
    if not all(_point_visible(point, visibility) for point in points):
        return None
    first, middle, last = [(point.x * width, point.y * height) for point in points]
    a = (first[0] - middle[0], first[1] - middle[1])
    b = (last[0] - middle[0], last[1] - middle[1])
    length = math.hypot(*a) * math.hypot(*b)
    if length < 1e-6:
        return None
    return math.degrees(math.acos(max(-1, min(1, (a[0]*b[0] + a[1]*b[1]) / length))))


def knee_angle(landmarks, width, height, side, visibility):
    """2D hip-knee-ankle inner angle."""
    if side not in ("left", "right"):
        raise ValueError("側別必須為 left 或 right")
    return joint_inner_angle(landmarks, width, height, _KNEE_POINTS[side], visibility)


def leg_is_near_vertical(landmarks, width, height, side):
    """Check a readable leg for the standing geometry of a side-view recording."""
    hip, knee, ankle = (landmarks[index] for index in _KNEE_POINTS[side])
    return all(
        (end.y - start.y) * height > abs(end.x - start.x) * width
        for start, end in ((hip, knee), (knee, ankle))
    )


class AngleCycleCounter:
    """Require a stable start, sustained target and stable return before counting."""

    def __init__(self, side, settings, *, direction, hold_ms, movement_phase):
        if side not in ("left", "right"):
            raise ValueError("無效本人側別")
        self.side = side
        self.settings = settings
        self.settings.validate()
        # Orient both increasing and decreasing inner angles toward the target.
        self.direction = direction
        self.start_angle = direction * settings.start_angle
        self.target_angle = direction * settings.target_angle
        self.hold_ms = hold_ms
        self.movement_phase = movement_phase
        self.events = []
        self.ready = False
        self.attempt = None
        self.activation_since = None
        self.reached = False
        self.gap = None
        self.gap_reason = "incomplete_cycle"
        self.band = None
        self.band_since = 0
        self.miss_since = None
        self.miss_reason = "keypoints_missing"
        self.last_ms = -1
        self.finished = False
        self._min_angle = None
        self._max_angle = None

    def _event(self, kind, start, end, reason=None):
        if end > start:
            self.events.append(dict(kind=kind, side=self.side, start_ms=start, end_ms=end, reason=reason))

    def _enter_gap(self, start_ms, reason):
        if self.gap is None:
            self.gap = self.attempt if self.attempt is not None else start_ms
            self.gap_reason = reason
        self.attempt = None
        self.activation_since = None
        self.ready = self.reached = False
        self.band = None
        self.miss_since = None

    def step(self, time_ms, angle, reason="keypoints_missing"):
        if self.finished or type(time_ms) is not int or time_ms <= self.last_ms:
            raise ValueError("影格時間須為遞增整數，且不可在結束後繼續")
        self.last_ms = time_ms
        if angle is not None and (not math.isfinite(angle) or not 0 <= angle <= 180):
            raise ValueError("影像角度須在 0–180 度，缺失使用 None")
        if angle is None:
            if reason not in ("keypoints_missing", "no_detection", "unreadable_view"):
                raise ValueError("無效缺漏原因")
            grace_ms = self.settings.effective_dropout_grace_ms()
            if grace_ms > 0 and self.ready and self.gap is None:
                if self.miss_since is None:
                    self.miss_since = time_ms
                    self.miss_reason = reason
                if time_ms - self.miss_since < grace_ms:
                    return "短暫掉點，等待恢復"
                self._enter_gap(self.miss_since, self.miss_reason)
                return "無法判定，等待可見起始位"
            self._enter_gap(time_ms, reason)
            return "無法判定，等待可見起始位"
        if self.miss_since is not None:
            if time_ms - self.miss_since >= self.settings.effective_dropout_grace_ms():
                self._enter_gap(self.miss_since, self.miss_reason)
            else:
                # Do not count unobserved dropout duration toward band/activation settle_ms.
                self.miss_since = None
                self.band = None
                if self.attempt is None:
                    self.activation_since = None
        if self._min_angle is None or angle < self._min_angle:
            self._min_angle = float(angle)
        if self._max_angle is None or angle > self._max_angle:
            self._max_angle = float(angle)
        motion_angle = self.direction * angle
        band = "start" if motion_angle <= self.start_angle else "target" if motion_angle >= self.target_angle else "moving"
        if band != self.band:
            self.band, self.band_since = band, time_ms
        stable = time_ms - self.band_since >= self.settings.settle_ms
        if not self.ready and self.gap is None and band != "start":
            self.gap, self.gap_reason = time_ms, "incomplete_cycle"
        if self.gap is not None:
            if band == "start" and stable:
                self._event("gap", self.gap, time_ms, self.gap_reason)
                self.gap = None
                self.ready = True
            return "恢復起始位" if self.ready else "等待可見起始位"
        if band == "start" and stable:
            if self.attempt is not None:
                self._event("complete" if self.reached else "partial", self.attempt, time_ms,
                            None if self.reached else "target_not_reached")
                self.attempt, self.reached = None, False
            self.ready = True
            self.activation_since = None
            return "起始位"
        if self.ready and self.attempt is None:
            # Time above the activation threshold must be continuous; time spent
            # below it in the wider moving band cannot qualify a one-frame spike.
            if motion_angle >= self.start_angle + self.settings.excursion:
                if self.activation_since is None:
                    self.activation_since = time_ms
                if time_ms - self.activation_since >= self.settings.settle_ms:
                    self.attempt = self.activation_since
            else:
                self.activation_since = None
        if self.attempt is not None and band == "target" and time_ms - self.band_since >= self.hold_ms:
            self.reached = True
        return "已達目標，等待返回" if self.reached else self.movement_phase if self.attempt is not None else "等待起始位／啟動"

    def finish(self, duration_ms):
        if self.finished or type(duration_ms) is not int or duration_ms <= self.last_ms:
            raise ValueError("片長須大於最後影格時間，且只能結算一次")
        self.finished = True
        if self.gap is not None:
            self._event("gap", self.gap, duration_ms, self.gap_reason)
        elif self.miss_since is not None:
            self._event("gap", self.attempt if self.attempt is not None else self.miss_since, duration_ms, self.miss_reason)
        elif self.attempt is not None:
            self._event("gap", self.attempt, duration_ms, "incomplete_cycle")
        complete = sum(e["kind"] == "complete" for e in self.events)
        partial = sum(e["kind"] == "partial" for e in self.events)
        gaps = sum(e["kind"] == "gap" for e in self.events)
        min_angle = round(self._min_angle, 1) if self._min_angle is not None else None
        max_angle = round(self._max_angle, 1) if self._max_angle is not None else None
        rom = round(max_angle - min_angle, 1) if min_angle is not None else None
        return dict(side=self.side, confirmed_complete=complete, partial=partial,
                    gap_segments=gaps, actual_complete_total=None if gaps else complete,
                    min_angle_deg=min_angle, max_angle_deg=max_angle, rom_deg=rom)


class KneeCounter(AngleCycleCounter):
    def __init__(self, side, settings=None):
        settings = settings or KneeSettings()
        super().__init__(side, settings, direction=1, hold_ms=settings.settle_ms, movement_phase="伸膝中")
