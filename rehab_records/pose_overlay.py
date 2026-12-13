"""Shared rehabilitation-region overlay backed by saved full-pose coordinates."""

from math import inf
from .elbow import ELBOW_POINTS
from .trunk import TRUNK_POINTS


POSE_POINT_COUNT = 33
KEY_POINT_COLOR = (255, 80, 220)  # OpenCV BGR: purple-pink.
POSE_LEGEND = "僅顯示本次復健部位（紫紅點）"
KNEE_REHAB_POINTS = {'left': (23, 25, 27), 'right': (24, 26, 28)}
# MediaPipe Pose Landmarker indices, including face, hands and feet.
POSE_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8), (9, 10),
    (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
)


def extract_pose_points(landmarks, visibility):
    """Keep all 33 indices; uncertain points stay null rather than becoming zero."""
    if not landmarks or len(landmarks) != 1 or len(landmarks[0]) != POSE_POINT_COUNT:
        return None
    points = []
    for point in landmarks[0]:
        if point is None:
            points.append(None)
            continue
        x, y, visible, present = point.x, point.y, point.visibility, point.presence
        # Bounded comparisons also reject NaN/infinity without per-point generators.
        if (x is not None and y is not None and visible is not None and present is not None
                and 0 <= x <= 1 and 0 <= y <= 1
                and visibility <= visible < inf and visibility <= present < inf):
            points.append([float(x), float(y)])
        else:
            points.append(None)
    return points


def judgment_points(exercise, side):
    if exercise == 'trunk_side_bend':
        return TRUNK_POINTS
    if exercise == 'elbow_flexion_extension':
        return ELBOW_POINTS.get(side, ())
    if exercise == 'knee_extension':
        return KNEE_REHAB_POINTS.get(side, ())
    return ()


def draw_pose_points(cv2, frame, points, exercise, *, valid=True, side=None):
    """Render already filtered normalized points without changing measurements."""
    if points is None:
        return
    height, width = frame.shape[:2]
    selected = judgment_points(exercise, side)
    pixels = {i: (round(points[i][0] * width), round(points[i][1] * height))
              for i in selected if points[i] is not None}
    color = (40, 200, 70) if valid else (0, 130, 255)
    for a, b in POSE_CONNECTIONS:
        if a in pixels and b in pixels:
            cv2.line(frame, pixels[a], pixels[b], color, 2)
    if exercise == "trunk_side_bend" and all(i in pixels for i in TRUNK_POINTS):
        shoulders = tuple(round((a + b) / 2) for a, b in zip(pixels[11], pixels[12]))
        hips = tuple(round((a + b) / 2) for a, b in zip(pixels[23], pixels[24]))
        cv2.line(frame, hips, shoulders, (0, 220, 255) if valid else color, 3)
    for point in pixels.values():
        cv2.circle(frame, point, 6, KEY_POINT_COLOR, -1)
