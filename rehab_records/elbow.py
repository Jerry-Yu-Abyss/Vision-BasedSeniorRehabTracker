"""Single-side seated elbow flexion for side-view recordings."""

from dataclasses import asdict, dataclass
import math

from .knee import AngleCycleCounter, joint_inner_angle

ELBOW_COUNTER_VERSION = "elbow-rule-0.1"
ELBOW_POINTS = {"left": (11, 13, 15), "right": (12, 14, 16)}


@dataclass(frozen=True)
class ElbowSettings:
    start_angle: float = 145.0
    target_angle: float = 75.0
    excursion: float = 15.0
    visibility: float = 0.65
    settle_ms: int = 120
    hold_ms: int = 200

    @staticmethod
    def effective_dropout_grace_ms():
        return 0

    def validate(self):
        angles = (self.start_angle, self.target_angle, self.excursion, self.visibility)
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                   for value in angles):
            raise ValueError("角度與可見度必須是有限數值")
        if not (0 <= self.target_angle < self.start_angle - self.excursion < self.start_angle <= 180):
            raise ValueError("須符合 0 <= 目標角 < 起始角－啟動幅度 < 起始角 <= 180")
        if not 0 <= self.visibility <= 1 or type(self.settle_ms) is not int or self.settle_ms < 0:
            raise ValueError("可見度須在 0–1，穩定時間須為非負整數毫秒")
        if type(self.hold_ms) is not int or self.hold_ms <= 0:
            raise ValueError("達標維持時間須為正整數毫秒")

    def to_dict(self):
        return {**asdict(self), "dropout_grace_ms": self.effective_dropout_grace_ms()}


def elbow_angle(landmarks, width, height, side, visibility):
    """Measure the selected shoulder–elbow–wrist inner angle in degrees."""
    if side not in ("left", "right"):
        raise ValueError("側別必須為 left 或 right")
    return joint_inner_angle(landmarks, width, height, ELBOW_POINTS[side], visibility)


class ElbowCounter(AngleCycleCounter):
    def __init__(self, side, settings=None):
        settings = settings or ElbowSettings()
        super().__init__(side, settings, direction=-1, hold_ms=settings.hold_ms, movement_phase="彎肘中")
