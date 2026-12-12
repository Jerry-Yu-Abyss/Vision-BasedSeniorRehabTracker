"""YOLOX object evidence plus conservative, non-clinical preparation hints."""

import hashlib
import math
from pathlib import Path

from .knee import knee_angle, pose_upright

MODEL_PATH = Path(__file__).resolve().parents[1] / '.models/yolox-s-coco/object_detection_yolox_2022nov.onnx'
MODEL_SHA256 = 'c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
MODEL_SOURCE = 'https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_yolox'
NAMES = {56: 'chair'}


class ReadinessState:
    """Current image evidence; observing readiness never starts training."""
    def __init__(self):
        self.report = None
        self.received_at = None
        self.observed_at = None
        self.context = None
        self.reason = '等待鏡頭影像'

    def invalidate(self, reason='等待鏡頭影像'):
        self.report = self.received_at = self.observed_at = self.context = None
        self.reason = reason

    def update(self, report, context, now):
        observed_at = report.get('observed_at', now)
        if report.get('side') != context[1][0] or report.get('frame_age_ms', 0) > 2000 or not 0 <= now - observed_at <= 2:
            self.invalidate('側別不符或影格已逾時')
            return False
        self.report, self.context, self.received_at = report, context, now
        self.observed_at = observed_at
        self.reason = ''
        return True

    def current(self, context, now):
        return self.report is not None and self.context == context and 0 <= now - self.received_at <= 2 and 0 <= now - self.observed_at <= 2

    def image_ready(self, context, now):
        return self.current(context, now) and bool(self.report.get('eligible') and self.report.get('stable'))

    def can_train(self, context, now, contact_confirmed):
        return bool(contact_confirmed and self.image_ready(context, now))

    def labels(self, context, now):
        if not self.current(context, now):
            return ['未知／等待影像'] * 3
        names = {'candidate': '影像相符', 'review': '需人工確認', 'unknown': '無法確認', 'adjust': '需核對／調整'}
        return [names[check['status']] for check in self.report['checks']]

    def explanation(self, context, now):
        if not self.current(context, now):
            return self.reason or '影像已逾時，請等待新的準備影像。'
        names = ('椅子與坐姿', '腳部可見性', '起始膝角')
        lines = [f"{name}：{check.get('message', '尚無詳細判讀')}"
                 for name, check in zip(names, self.report['checks'])]
        if 'chair_fit' in self.report:
            lines.append('椅高相對參考：' + self.report['chair_fit']['message'])
        diagnostic = self.report.get('side_diagnostic', {})
        if diagnostic.get('status') == 'review':
            lines.append('側別提示：' + diagnostic['message'])
        framing = self.report.get('framing_diagnostic', {})
        if framing.get('status') == 'review':
            lines.append('取景提示：' + framing['message'])
        return '\n'.join(lines)


class YoloObjects:
    def __init__(self, cv2, model_path=MODEL_PATH):
        import numpy as np
        path = Path(model_path)
        if not path.is_file():
            raise ValueError('缺少 YOLOX 模型；請在工作台下載 yolox-s-coco（YOLO 準備檢查）後重試')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != MODEL_SHA256:
            raise ValueError('YOLOX 模型 SHA-256 不符，停止準備檢查')
        self.cv2, self.np = cv2, np
        self.net = cv2.dnn.readNetFromONNX(np.frombuffer(raw, dtype=np.uint8))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        grids, strides = [], []
        for stride in (8, 16, 32):
            y, x = np.mgrid[:640 // stride, :640 // stride]
            grid = np.stack((x, y), axis=-1).reshape(-1, 2)
            grids.append(grid)
            strides.append(np.full((len(grid), 1), stride))
        self.grid, self.stride = np.concatenate(grids), np.concatenate(strides)

    def detect(self, frame):
        cv2, np = self.cv2, self.np
        h, w = frame.shape[:2]
        scale = min(640 / w, 640 / h)
        rw, rh = max(1, int(w * scale)), max(1, int(h * scale))
        image = np.full((640, 640, 3), 114, dtype=np.float32)
        image[:rh, :rw] = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), (rw, rh))
        self.net.setInput(image.transpose(2, 0, 1)[None])
        output = self.net.forward()
        if output.shape != (1, 8400, 85) or not np.isfinite(output).all():
            raise ValueError('YOLOX 輸出格式無效，未產生準備建議')
        predictions = output[0].copy()
        centers = (predictions[:, :2] + self.grid) * self.stride
        sizes = np.exp(np.clip(predictions[:, 2:4], -20, 20)) * self.stride
        scores = predictions[:, 4:5] * predictions[:, 5:]
        labels = scores.argmax(axis=1)
        confidence = scores.max(axis=1)
        keep = (confidence >= .35) & np.isin(labels, tuple(NAMES))
        boxes = np.concatenate((centers - sizes / 2, sizes), axis=1)[keep] / scale
        confidence, labels = confidence[keep], labels[keep]
        selected = cv2.dnn.NMSBoxesBatched(boxes.tolist(), confidence.tolist(), labels.tolist(), .35, .45)
        result = []
        for i in np.asarray(selected).reshape(-1):
            x, y, bw, bh = boxes[i]
            box = [max(0., x / w), max(0., y / h), min(1., (x + bw) / w), min(1., (y + bh) / h)]
            if box[2] > box[0] and box[3] > box[1]:
                result.append(dict(label=NAMES[int(labels[i])], score=round(float(confidence[i]), 3), box=box))
        return result


def _inside(point, box, margin=0):
    return box[0] - margin <= point.x <= box[2] + margin and box[1] - margin <= point.y <= box[3] + margin


def _visible(point, threshold):
    return all(v is not None and math.isfinite(v) for v in (point.x, point.y, point.visibility, point.presence)) and \
        0 <= point.x <= 1 and 0 <= point.y <= 1 and min(point.visibility, point.presence) >= threshold


def _check(status, message):
    return dict(status=status, message=message)


def relative_chair_fit(points, width, height, side, visibility):
    """Image-only leg geometry; neither seat centimetres nor ground contact."""
    ids = (23, 25, 27, 29, 31) if side == 'left' else (24, 26, 28, 30, 32)
    result = dict(status='unknown', mode='relative', height_cm=None, hip_knee_shin_ratio=None,
                  message='所選側腿／腳部證據不足；不能推算座面公分或判定接地')
    if not all(_visible(points[i], visibility) for i in ids):
        return result
    hip, knee, ankle = (points[i] for i in ids[:3])
    shin = math.hypot((knee.x-ankle.x)*width, (knee.y-ankle.y)*height)
    if shin < .08*height or ankle.y <= knee.y:
        return result
    if any(math.hypot((points[i].x-ankle.x)*width,(points[i].y-ankle.y)*height) > .75*shin
           or points[i].y <= knee.y for i in ids[3:]):
        result['message'] = '腳部位置與所選側小腿未能可靠對應；請核對遮擋或側別'
        return result
    ratio = (knee.y-hip.y)*height/shin
    angle = knee_angle(points,width,height,side,visibility)
    result['hip_knee_shin_ratio'] = round(ratio,3)
    if angle is None:
        return result
    if abs(ratio) <= .25 and 75 <= angle <= 105:
        result.update(status='candidate', message='腿部幾何接近相對參考；實際座面支撐／腳底接地仍需人工核對')
    elif ratio > .25:
        result.update(status='adjust', message='髖部相對膝部偏高，座面可能偏高或機位傾斜；請人工核對')
    elif ratio < -.25:
        result.update(status='adjust', message='髖部相對膝部偏低，座面可能偏低或機位傾斜；請人工核對')
    else:
        result.update(status='adjust', message='腿部姿勢未符合相對參考；不能僅憑膝角判定椅高')
    return result


def assess_preparation(objects, poses, width, height, side, visibility=.65):
    """YOLO supplies chairs only; associate a unique full-sized pose to a chair."""
    checks = [_check('unknown', '尚無足夠影像判讀椅子與坐姿'),
              _check('unknown', '尚無可確認腳部；接觸仍需人工核對'),
              _check('unknown', '尚無有效起始膝角')]
    chairs = [obj for obj in objects if obj['label'] == 'chair']
    report = dict(checks=checks, side=side, angle_deg=None, eligible=False,
                  source='YOLOX_s chair + MediaPipe Full', prototype=True,
                  pose_count=len(poses), chair_count=len(chairs), matched_pose_count=0,
                  knee_reference_deg=[75,105],
                  side_diagnostic=dict(status='unknown', message='尚無唯一姿態可比較側別'),
                  chair_fit=dict(status='unknown',mode='relative',height_cm=None,
                                 message='尚無唯一椅子／姿態對應，不能判定相對適配'))
    if not chairs:
        checks[0] = _check('unknown','未偵測到椅子；請讓椅背、座面及椅腳盡量入鏡')
        return report, []
    shoulder_id, hip_id, knee_id, ankle_id = (11,23,25,27) if side == 'left' else (12,24,26,28)
    other_anchor = (12,24) if side == 'left' else (11,23)
    matches = []
    for pose in poses:
        if len(pose) < 33:
            continue
        if all(_visible(pose[i], visibility) for i in (shoulder_id, hip_id)):
            anchor_sides = [(shoulder_id, hip_id)]
        elif all(_visible(pose[i], visibility) for i in other_anchor):
            anchor_sides = [other_anchor]
        else:
            anchor_sides = []
        # A small screen portrait inside a chair box must not count as the subject.
        associated = [chair for chair in chairs if any(_inside(pose[b],chair['box'],.05)
                      and pose[b].y > chair['box'][1] + .15*(chair['box'][3]-chair['box'][1])
                      and abs(pose[b].y-pose[a].y) >= .22*(chair['box'][3]-chair['box'][1])
                      for a,b in anchor_sides)]
        if len(associated) == 1:
            matches.append(pose)
    report['matched_pose_count'] = len(matches)
    if len(matches) != 1:
        reason = '所選側肩髖與椅子尚未唯一對應；請減少遮擋或核對側別' if not matches else '有多個姿態對應椅子，請只保留一位受測者'
        checks[0] = _check('unknown',reason)
        return report, []
    points = matches[0]
    if not pose_upright(points, side, visibility):
        checks[0] = _check('unknown', '偵測到異常翻轉骨架；請將鏡頭拉遠或抬高，讓頭頂至雙腳完整入鏡')
        report['framing_diagnostic'] = dict(status='review',
            message='頭部可能未完整入鏡導致姿態翻轉；請調整鏡頭距離與高度，保留頭頂至雙腳留白')
        return report, []
    nose = points[0]
    if not _visible(nose, visibility) or nose.y < .04:
        report['framing_diagnostic'] = dict(status='review',
            message='頭部接近或超出畫面上緣；建議將鏡頭拉遠或抬高至髖部高度，讓頭頂至雙腳完整入鏡')
    else:
        report['framing_diagnostic'] = dict(status='ok', message='頭部與上半身位於畫面內')
    angle = knee_angle(points,width,height,side,visibility)
    other = 'right' if side == 'left' else 'left'
    other_angle = knee_angle(points,width,height,other,visibility)
    if angle is None and other_angle is not None:
        chosen_name,other_name = ('左','右') if side == 'left' else ('右','左')
        report['side_diagnostic'] = dict(status='review',
            message=f'目前{other_name}側髖膝踝較完整；設定為本人{chosen_name}側，請核對側別或調整機位，不會自動換側')
    else:
        report['side_diagnostic'] = dict(status='available' if angle is not None else 'unknown',
            message='仍依所選側判讀，不借用另一側關鍵點')
    report['angle_deg'] = round(angle,1) if angle is not None else None
    checks[2] = _check('unknown','所選側髖／膝／踝缺漏；請避開筆電遮擋，核對活動側') if angle is None else _check(
        'candidate' if 75 <= angle <= 105 else 'adjust',f'膝角 {angle:.1f}°；工程參考 75–105°，非臨床門檻')
    near = (27,29,31) if side == 'left' else (28,30,32)
    far = (28,30,32) if side == 'left' else (27,29,31)
    near_visible = all(_visible(points[i],visibility) for i in near)
    far_visible = all(_visible(points[i],visibility) for i in far)
    checks[1] = _check('review' if near_visible else 'unknown',
        ('所選側腳部可見；' if near_visible else '所選側腳部缺漏；') +
        ('另一側可見，' if far_visible else '另一側可能被遮擋，') + '接地仍需人工確認')
    shoulder,hip,knee = points[shoulder_id],points[hip_id],points[knee_id]
    if not all(_visible(points[i],visibility) for i in (shoulder_id,hip_id)):
        checks[0] = _check('unknown','椅子已定位，但所選側肩髖證據不足；請核對側別與遮擋')
    elif not _visible(knee,visibility):
        checks[0] = _check('unknown','所選側膝部不可見，無法確認可見坐姿')
    else:
        torso = math.degrees(math.atan2(abs((shoulder.x-hip.x)*width),max(1e-6,(hip.y-shoulder.y)*height)))
        thigh = math.degrees(math.atan2(abs((knee.y-hip.y)*height),max(1e-6,abs((knee.x-hip.x)*width))))
        sitting = shoulder.y < hip.y and torso <= 30 and thigh <= 30
        checks[0] = _check('candidate' if sitting else 'adjust',
            '椅子與所選側坐姿相符；實際支撐仍需人工確認' if sitting else '可見坐姿未符合原型參考；請核對遮擋、機位及側別')
    report['chair_fit'] = relative_chair_fit(points,width,height,side,visibility)
    report['eligible'] = checks[0]['status'] == checks[2]['status'] == 'candidate' and report['chair_fit']['status'] == 'candidate'
    return report,[points]


class PreparationTracker:
    """Require continuous eligible observations in one inference coordinate context."""
    def __init__(self):
        self.since = None
        self.last_ms = None
        self.samples = 0
        self.latest = None
        self.coordinate_context = None

    def update(self, report, timestamp, coordinate_context=None):
        # The caller supplies the actual current-frame source, preferably an
        # immutable key containing the frame size and crop used for inference.
        # A proposed crop for the next frame cannot establish continuity here.
        if self.last_ms is not None and timestamp <= self.last_ms:
            raise ValueError('準備檢查時間須遞增')
        context_changed = self.last_ms is not None and coordinate_context != self.coordinate_context
        if not report['eligible'] or self.last_ms is None or timestamp - self.last_ms > 1500 or context_changed:
            self.since = timestamp if report['eligible'] else None
            self.samples = 0
        self.last_ms = timestamp
        self.coordinate_context = coordinate_context
        self.samples += 1
        self.latest = {**report, 'time_ms': timestamp, 'coordinate_context': coordinate_context,
            'stable': self.since is not None and timestamp - self.since >= 1500 and self.samples >= 3}
        return self.latest


def draw_objects(cv2, frame, objects):
    h, w = frame.shape[:2]
    for obj in objects:
        x1, y1, x2, y2 = obj['box']
        a, b = (round(x1 * w), round(y1 * h)), (round(x2 * w), round(y2 * h))
        cv2.rectangle(frame, a, b, (200, 180, 40), 2)
        cv2.putText(frame, f"YOLO {obj['label']} {obj['score']:.2f}", a,
                    cv2.FONT_HERSHEY_SIMPLEX, .5, (200, 180, 40), 1)
