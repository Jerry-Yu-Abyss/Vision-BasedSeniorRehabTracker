"""Per-frame pose crop geometry; no tracking state, inference or native UI."""

import math
from numbers import Integral, Real
from types import SimpleNamespace


def _finite(value):
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def _size(width, height):
    if any(not isinstance(value, Integral) or isinstance(value, bool) or value <= 0
           for value in (width, height)):
        raise ValueError('影像寬高須為正整數')


def _visible(point, threshold):
    values = [getattr(point, key, None) for key in ('x', 'y', 'visibility', 'presence')]
    return (all(_finite(value) for value in values)
            and 0 <= values[0] <= 1 and 0 <= values[1] <= 1
            and threshold <= values[2] <= 1 and threshold <= values[3] <= 1)


def pose_focus_roi(points, width, height, side, visibility=.65, *, allow_other_side=False):
    """Return an exclusive pixel crop ``(x1,y1,x2,y2)`` or ``None``.

    The caller must first select one unambiguous subject. All visible landmarks
    bound the body; padding to either side reserves 1.6 calf lengths for full
    knee and foot extension plus head clearance. Missing selected
    shoulder/hip/knee/ankle yields no crop, so a caller cannot silently reuse
    the preceding frame's location.
    """
    _size(width, height)
    if side not in ('left', 'right'):
        raise ValueError('側別必須為 left 或 right')
    if not _finite(visibility) or not 0 <= visibility <= 1:
        raise ValueError('可見度須在 0–1')
    if points is None or len(points) < 33:
        return None
    shoulder, hip, knee, ankle = (11, 23, 25, 27) if side == 'left' else (12, 24, 26, 28)
    if not all(_visible(points[index], visibility) for index in (shoulder, hip, knee, ankle)):
        if allow_other_side:
            other = 'right' if side == 'left' else 'left'
            # Localization only: measurements must still use the requested side.
            return pose_focus_roi(points,width,height,other,visibility)
        return None
    calf = math.hypot((points[knee].x-points[ankle].x)*width,
                      (points[knee].y-points[ankle].y)*height)
    thigh = math.hypot((points[hip].x-points[knee].x)*width,
                       (points[hip].y-points[knee].y)*height)
    if min(calf, thigh) < 1:
        return None
    visible = [point for point in points if _visible(point, visibility)]
    xs = [point.x*width for point in visible]
    ys = [point.y*height for point in visible]
    horizontal = 1.6*calf
    vertical = max(.35*calf, .18*(max(ys)-min(ys)))
    x1, y1 = max(0, math.floor(min(xs)-horizontal)), max(0, math.floor(min(ys)-vertical))
    x2, y2 = min(width, math.ceil(max(xs)+horizontal)), min(height, math.ceil(max(ys)+vertical))
    return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None


def remap_crop_landmarks(points, roi, width, height):
    """Copy normalized crop points into original-frame normalized coordinates.

    ``frame[y1:y2, x1:x2]`` must be passed to the detector without stretching.
    MediaPipe z has the scale of normalized x, so it scales by crop/original
    width and has no image-position offset. Confidence is preserved for valid
    in-crop points. Out-of-crop, nonfinite or invalid-confidence points receive
    zero presence/visibility even when extrapolation lands inside the full
    image. No old points are filled in when ``points`` is empty.
    """
    _size(width, height)
    if roi is None or len(roi) != 4 or any(
            not isinstance(value, Integral) or isinstance(value, bool) for value in roi):
        raise ValueError('裁切範圍須為四個整數像素座標')
    x1, y1, x2, y2 = roi
    if not 0 <= x1 < x2 <= width or not 0 <= y1 < y2 <= height:
        raise ValueError('裁切範圍須位於原始影像內且不可為空')
    mapped = []
    for point in points or []:
        x, y, z = (getattr(point, key, None) for key in ('x', 'y', 'z'))
        z = 0.0 if z is None else z
        confidence = [getattr(point, key, None) for key in ('visibility', 'presence')]
        valid = (all(_finite(value) for value in (x, y, z, *confidence))
                 and 0 <= x <= 1 and 0 <= y <= 1
                 and all(0 <= value <= 1 for value in confidence))
        mapped.append(SimpleNamespace(
            x=(x1+x*(x2-x1))/width if _finite(x) else math.nan,
            y=(y1+y*(y2-y1))/height if _finite(y) else math.nan,
            z=z*(x2-x1)/width if _finite(z) else math.nan,
            visibility=confidence[0] if valid else 0.0,
            presence=confidence[1] if valid else 0.0))
    return mapped
