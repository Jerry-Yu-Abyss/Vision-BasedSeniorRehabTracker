"""Conservative, model-independent knee-cycle counter for a side-view prototype."""

from dataclasses import asdict, dataclass
import math

COUNTER_VERSION = "knee-rule-0.2"


@dataclass(frozen=True)
class KneeSettings:
    start_angle: float = 100.0
    target_angle: float = 155.0
    excursion: float = 15.0
    visibility: float = 0.65
    settle_ms: int = 120

    def validate(self):
        values = (self.start_angle, self.target_angle, self.excursion, self.visibility)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
            raise ValueError("角度與可見度必須是有限數值")
        if not (0 < self.start_angle < self.start_angle + self.excursion < self.target_angle <= 180):
            raise ValueError("須符合 0 < 起始角 < 起始角＋啟動幅度 < 目標角 <= 180")
        if not 0 <= self.visibility <= 1 or type(self.settle_ms) is not int or self.settle_ms < 0:
            raise ValueError("可見度須在 0–1；穩定時間須為非負整數毫秒")

    def to_dict(self):
        return asdict(self)


def knee_angle(landmarks, width, height, side, visibility):
    """2D hip-knee-ankle inner angle, using pixels to avoid aspect-ratio distortion."""
    if side not in ("left", "right"):
        raise ValueError("側別必須為 left 或 right")
    indices = (23, 25, 27) if side == "left" else (24, 26, 28)
    points = []
    for index in indices:
        point = landmarks[index]
        values = (point.x, point.y, point.visibility, point.presence)
        if not all(v is not None and math.isfinite(v) for v in values):
            return None
        if min(point.visibility, point.presence) < visibility or not (0 <= point.x <= 1 and 0 <= point.y <= 1):
            return None
        points.append((point.x * width, point.y * height))
    hip, knee, ankle = points
    a = (hip[0] - knee[0], hip[1] - knee[1])
    b = (ankle[0] - knee[0], ankle[1] - knee[1])
    length = math.hypot(*a) * math.hypot(*b)
    if length < 1e-6:
        return None
    return math.degrees(math.acos(max(-1, min(1, (a[0]*b[0] + a[1]*b[1]) / length))))


class KneeCounter:
    def __init__(self, side, settings=None):
        if side not in ("left", "right"):
            raise ValueError("無效本人側別")
        self.side = side
        self.settings = settings or KneeSettings()
        self.settings.validate()
        self.events = []
        self.ready = False
        self.attempt = None
        self.activation_since = None
        self.reached = False
        self.gap = None
        self.gap_reason = "incomplete_cycle"
        self.band = None
        self.band_since = 0
        self.last_ms = -1
        self.finished = False

    def _event(self, kind, start, end, reason=None):
        if end > start:
            self.events.append(dict(kind=kind, side=self.side, start_ms=start, end_ms=end, reason=reason))

    def step(self, time_ms, angle, reason="keypoints_missing"):
        if self.finished or type(time_ms) is not int or time_ms <= self.last_ms:
            raise ValueError("影格時間須為遞增整數，且不可在結束後繼續")
        self.last_ms = time_ms
        if angle is not None and (not math.isfinite(angle) or not 0 <= angle <= 180):
            raise ValueError("影像角度須在 0–180 度，缺失使用 None")
        if angle is None:
            if reason not in ("keypoints_missing", "no_detection", "unreadable_view"):
                raise ValueError("無效缺漏原因")
            if self.gap is None:
                self.gap = self.attempt if self.attempt is not None else time_ms
                self.gap_reason = reason
            self.attempt = None
            self.activation_since = None
            self.ready = self.reached = False
            self.band = None
            return "無法判定，等待可見起始位"
        band = "start" if angle <= self.settings.start_angle else "target" if angle >= self.settings.target_angle else "moving"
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
            if angle >= self.settings.start_angle + self.settings.excursion:
                if self.activation_since is None:
                    self.activation_since = time_ms
                if time_ms - self.activation_since >= self.settings.settle_ms:
                    self.attempt = self.activation_since
            else:
                self.activation_since = None
        if self.attempt is not None and band == "target" and stable:
            self.reached = True
        return "已達目標，等待返回" if self.reached else "伸膝中" if self.attempt is not None else "等待起始位／啟動"

    def finish(self, duration_ms):
        if self.finished or type(duration_ms) is not int or duration_ms <= self.last_ms:
            raise ValueError("片長須大於最後影格時間，且只能結算一次")
        self.finished = True
        if self.gap is not None:
            self._event("gap", self.gap, duration_ms, self.gap_reason)
        elif self.attempt is not None:
            self._event("gap", self.attempt, duration_ms, "incomplete_cycle")
        complete = sum(e["kind"] == "complete" for e in self.events)
        partial = sum(e["kind"] == "partial" for e in self.events)
        gaps = sum(e["kind"] == "gap" for e in self.events)
        return dict(side=self.side, confirmed_complete=complete, partial=partial,
                    gap_segments=gaps, actual_complete_total=None if gaps else complete)
