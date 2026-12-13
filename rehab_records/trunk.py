"""Signed frontal-view torso angle and bilateral side-bend cycle counting."""

from dataclasses import asdict, dataclass
import math

from .contract import GAP_REASONS, SIDES
from .knee import _point_visible


TRUNK_COUNTER_VERSION = "trunk-rule-0.2"
TRUNK_POINTS = (11, 12, 23, 24)
MAX_SHOULDER_DEPTH_RATIO = 1.35


@dataclass(frozen=True)
class TrunkSettings:
    center_angle: float = 6.0
    excursion: float = 4.0
    left_target_angle: float = 15.0
    right_target_angle: float = 15.0
    visibility: float = 0.65
    settle_ms: int = 120
    hold_ms: int = 200
    mirrored: bool = False

    def validate(self):
        values = (self.center_angle, self.excursion, self.left_target_angle,
                  self.right_target_angle, self.visibility)
        if not all(type(value) in (int, float) and math.isfinite(value) for value in values):
            raise ValueError("角度與可見度必須是有限數值")
        activation_angle = self.center_angle + self.excursion
        if not (0 <= self.center_angle < activation_angle
                < min(self.left_target_angle, self.right_target_angle)
                and max(self.left_target_angle, self.right_target_angle) < 90):
            raise ValueError("左右目標角須大於回中容差＋啟動幅度，且小於 90 度")
        if not 0 <= self.visibility <= 1 or type(self.settle_ms) is not int or self.settle_ms < 0:
            raise ValueError("可見度須在 0–1，穩定時間須為非負整數毫秒")
        if type(self.hold_ms) is not int or self.hold_ms <= 0:
            raise ValueError("達標維持時間須為正整數毫秒")
        if type(self.mirrored) is not bool:
            raise ValueError("鏡像設定須為布林值")

    def to_dict(self):
        return asdict(self)


def trunk_measurement(landmarks, width, height, settings):
    """Return image-plane lean from vertical in degrees and any missing reason."""
    if landmarks is None or len(landmarks) <= max(TRUNK_POINTS):
        return None, "keypoints_missing"
    left_shoulder, right_shoulder, left_hip, right_hip = (
        landmarks[index] for index in TRUNK_POINTS)
    if not all(_point_visible(point, settings.visibility)
               for point in (left_shoulder, right_shoulder, left_hip, right_hip)):
        return None, "keypoints_missing"

    shoulder_span = (left_shoulder.x - right_shoulder.x) * width
    hip_span = (left_hip.x - right_hip.x) * width
    horizontal = (left_shoulder.x + right_shoulder.x - left_hip.x - right_hip.x) * width / 2
    upward = (left_hip.y + right_hip.y - left_shoulder.y - right_shoulder.y) * height / 2
    torso_length = math.hypot(horizontal, upward)
    # A narrow projected pair or inconsistent shoulder and hip order makes the frontal view unreliable.
    if (upward < 1 or shoulder_span * hip_span <= 0
            or abs(shoulder_span) < 0.30 * torso_length or abs(hip_span) < 0.20 * torso_length):
        return None, "unreadable_view"

    # MediaPipe's normalized monocular depth shares the scale of x but jitters on
    # slight off-axis live seating; reject clear turns away from the frontal view.
    left_depth = getattr(left_shoulder, "z", None)
    right_depth = getattr(right_shoulder, "z", None)
    if (all(type(value) in (int, float) and math.isfinite(value) for value in (left_depth, right_depth))
            and abs(left_depth - right_depth) > MAX_SHOULDER_DEPTH_RATIO * abs(left_shoulder.x - right_shoulder.x)):
        return None, "unreadable_view"

    angle = math.degrees(math.atan2(horizontal, upward))
    return (-angle if settings.mirrored else angle), None


def trunk_angle(landmarks, width, height, settings):
    """Positive is the person's left in a frontal recording."""
    return trunk_measurement(landmarks, width, height, settings)[0]


class TrunkCounter:
    """Count either side after a stable center, continuous hold and stable return."""

    def __init__(self, settings=None):
        self.settings = settings if settings is not None else TrunkSettings()
        self.settings.validate()
        self.events = []
        self._gap = None
        self._last_ms = -1
        self._finished = False
        self._ready = False
        self._center_since = None
        self._min_angle = {side: None for side in SIDES}
        self._max_angle = {side: None for side in SIDES}
        self._clear_attempt()

    def _clear_attempt(self):
        self._side = None
        self._start_ms = None
        self._active = False
        self._target_since = None
        self._reached = False

    def _mark_gap(self, time_ms, reason):
        if self._gap is None:
            start = self._start_ms if self._start_ms is not None else time_ms
            self._gap = (start, reason)
        self._clear_attempt()
        self._ready = False
        self._center_since = None

    def _emit_gap(self, time_ms):
        start, reason = self._gap
        self.events.append(dict(kind="gap", side="unknown", start_ms=start, end_ms=time_ms,
                                reason=reason))
        self._gap = None

    def _observe_center(self, time_ms):
        if self._center_since is None:
            self._center_since = time_ms
        self._target_since = None
        if not self._active:
            self._clear_attempt()
        if time_ms - self._center_since < self.settings.settle_ms:
            return "等待穩定回中"

        if self._gap is not None:
            self._emit_gap(time_ms)
        if self._active:
            kind = "complete" if self._reached else "partial"
            reason = None if self._reached else "target_not_reached"
            self.events.append(dict(kind=kind, side=self._side, start_ms=self._start_ms,
                                    end_ms=time_ms, reason=reason))
            self._clear_attempt()
        self._ready = True
        return "坐正"

    def step(self, time_ms, angle, reason="keypoints_missing"):
        if self._finished or type(time_ms) is not int or time_ms <= self._last_ms:
            raise ValueError("影格時間須為遞增整數，且不可在結束後繼續")
        if angle is None and reason not in GAP_REASONS:
            raise ValueError("無效缺漏原因")
        if angle is not None and (type(angle) not in (int, float)
                                  or not math.isfinite(angle) or not -90 <= angle <= 90):
            raise ValueError("側彎影像角度須在 −90–90 度，缺失使用 None")
        self._last_ms = time_ms
        if angle is None:
            self._mark_gap(time_ms, reason)
            return "無法判定，等待可見回中"

        magnitude = abs(angle)
        if angle >= 0:
            if self._min_angle["left"] is None or magnitude < self._min_angle["left"]:
                self._min_angle["left"] = float(magnitude)
            if self._max_angle["left"] is None or magnitude > self._max_angle["left"]:
                self._max_angle["left"] = float(magnitude)
        if angle <= 0:
            if self._min_angle["right"] is None or magnitude < self._min_angle["right"]:
                self._min_angle["right"] = float(magnitude)
            if self._max_angle["right"] is None or magnitude > self._max_angle["right"]:
                self._max_angle["right"] = float(magnitude)
        if magnitude <= self.settings.center_angle:
            return self._observe_center(time_ms)
        self._center_since = None
        side = "left" if angle > 0 else "right"
        if not self._ready or self._side not in (None, side):
            self._mark_gap(time_ms, "incomplete_cycle")
            return "等待可見回中"

        if not self._active:
            if magnitude < self.settings.center_angle + self.settings.excursion:
                self._clear_attempt()
                return "等待側彎"
            if self._start_ms is None:
                self._start_ms = time_ms
                self._side = side
            self._active = time_ms - self._start_ms >= self.settings.settle_ms

        target = self.settings.left_target_angle if side == "left" else self.settings.right_target_angle
        if magnitude < target:
            self._target_since = None
        else:
            if self._target_since is None:
                self._target_since = time_ms
            if self._active and time_ms - self._target_since >= self.settings.hold_ms:
                self._reached = True
        if self._reached:
            return "已達標，等待回中"
        return "左側彎中" if side == "left" else "右側彎中"

    def finish(self, duration_ms):
        if self._finished or type(duration_ms) is not int or duration_ms <= self._last_ms:
            raise ValueError("片長須大於最後影格時間，且只能結算一次")
        self._finished = True
        if self._active:
            self._mark_gap(duration_ms, "incomplete_cycle")
        if self._gap is not None:
            self._emit_gap(duration_ms)
        gap_count = sum(event["kind"] == "gap" for event in self.events)
        summaries = []
        for side in SIDES:
            complete = sum(event["kind"] == "complete" and event["side"] == side for event in self.events)
            partial = sum(event["kind"] == "partial" and event["side"] == side for event in self.events)
            min_raw, max_raw = self._min_angle[side], self._max_angle[side]
            min_angle = round(min_raw, 1) if min_raw is not None else None
            max_angle = round(max_raw, 1) if max_raw is not None else None
            rom = round(max_angle - min_angle, 1) if min_angle is not None else None
            summaries.append(dict(side=side, confirmed_complete=complete, partial=partial,
                                  gap_segments=gap_count, actual_complete_total=None if gap_count else complete,
                                  min_angle_deg=min_angle, max_angle_deg=max_angle, rom_deg=rom))
        return summaries
