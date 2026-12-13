"""Local video-only MediaPipe pipeline; optional dependencies are imported on demand."""

from dataclasses import dataclass
from datetime import datetime
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import tempfile
import time
import uuid

from . import SCHEMA_VERSION, validate_record
from .elbow import ELBOW_COUNTER_VERSION, ELBOW_POINTS, ElbowCounter, ElbowSettings, elbow_angle
from .knee import (
    AngleSmoother, COUNTER_VERSION, KneeCounter, KneeSettings, knee_angle,
    leg_is_near_vertical, pose_upright,
)
from .trunk import TRUNK_COUNTER_VERSION, TRUNK_POINTS, TrunkCounter, TrunkSettings, trunk_measurement

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / ".models/pose-landmarker-full/pose_landmarker_full.task"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task"
MODEL_SHA256 = "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1"
VIDEO_EXERCISES = ("knee_extension", "elbow_flexion_extension", "trunk_side_bend")


class AnalysisCancelled(Exception):
    pass


def load_pose_runtime(model_path=MODEL_PATH):
    """Load the same pinned runtime and verified model for video and live input."""
    try:
        import cv2
        import mediapipe as mp
    except ImportError as error:
        raise RuntimeError("目前 Python 缺少影片套件；請在 .venvs 內安裝 config/environments.json 的 knee-video 清單") from error
    model_path = Path(model_path)
    if not model_path.is_file():
        raise ValueError("找不到 Full 模型，請在工作台下載 pose-landmarker-full 後再試")
    model_bytes = model_path.read_bytes()
    model_hash = hashlib.sha256(model_bytes).hexdigest()
    if model_hash != MODEL_SHA256:
        raise ValueError("Full 模型 SHA-256 不符，停止分析，請重新核對來源")
    return cv2, mp, model_bytes, model_hash


def create_pose_detector(mp, model_bytes):
    # Passing bytes also supports Windows checkout paths containing Chinese.
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=model_bytes),
        running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=2,
        min_pose_detection_confidence=0.5, min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5)
    return mp.tasks.vision.PoseLandmarker.create_from_options(options)


def measure_pose(cv2, mp, detector, frame, timestamp, side, settings, region=None,
                 *, exercise="knee_extension"):
    original = frame
    if region is not None:
        x1,y1,x2,y2 = region
        frame = frame[y1:y2,x1:x2]
    result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,
        data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), timestamp)
    landmarks = result.pose_landmarks
    if region is not None:
        from .pose_focus import remap_crop_landmarks
        height,width = original.shape[:2]
        landmarks = [remap_crop_landmarks(pose,region,width,height) for pose in landmarks]
    reason = "no_detection" if not landmarks else "unreadable_view" if len(landmarks) > 1 else "keypoints_missing"
    height, width = original.shape[:2]
    if exercise == "trunk_side_bend":
        if len(landmarks) != 1:
            return landmarks, None, reason
        angle, reason = trunk_measurement(landmarks[0], width, height, settings)
        return landmarks, angle, reason

    if exercise == "elbow_flexion_extension":
        angle = elbow_angle(landmarks[0], width, height, side, settings.visibility) if len(landmarks) == 1 else None
        return landmarks, angle, reason

    angle = (knee_angle(landmarks[0], width, height, side, settings.visibility)
             if len(landmarks) == 1 and pose_upright(landmarks[0], side, settings.visibility) else None)
    # A sit-to-stand can otherwise look like a full knee extension on return.
    if angle is not None and leg_is_near_vertical(landmarks[0], width, height, side):
        angle, reason = None, "unreadable_view"
    return landmarks, angle, reason


@dataclass
class VideoAnalysis:
    record: dict
    metadata: dict
    trace: list
    video_path: str | None = None

    def evidence(self):
        return dict(record=self.record, metadata=self.metadata, trace=self.trace)


def file_sha256(path, cancel=None):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            if cancel is not None and cancel.is_set():
                raise AnalysisCancelled("已取消分析，原有紀錄保留")
            digest.update(chunk)
    return digest.hexdigest()


def save_evidence(analysis, path):
    path=Path(path)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as stream:
            temporary=Path(stream.name)
            json.dump(analysis.evidence(),stream,ensure_ascii=False,indent=2,allow_nan=False)
        os.replace(temporary,path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def extract_overlay_points(landmarks, exercise, side):
    """Extract compact normalized [x, y] coordinates for the exercise's key joints."""
    if not landmarks or len(landmarks) != 1:
        return None
    pose = landmarks[0]
    if exercise == "trunk_side_bend":
        joint_ids = TRUNK_POINTS
    elif exercise == "elbow_flexion_extension":
        joint_ids = ELBOW_POINTS.get(side, ())
    else:
        joint_ids = (23, 25, 27) if side == "left" else (24, 26, 28) if side == "right" else ()
    if not joint_ids or len(pose) <= max(joint_ids):
        return None
    coords = []
    any_valid = False
    for index in joint_ids:
        point = pose[index]
        if point is not None and all(
            value is not None and math.isfinite(value) and 0 <= value <= 1
            for value in (point.x, point.y)
        ):
            coords.append([round(float(point.x), 4), round(float(point.y), 4)])
            any_valid = True
        else:
            coords.append(None)
    return coords if any_valid else None


def draw_trace_overlay(cv2, frame, item, exercise):
    """Draw saved pose joints, links, and angle HUD on a decoded review frame."""
    height, width = frame.shape[:2]
    angle = item.get("angle_deg")
    points = item.get("points")
    joint_name = {"knee_extension": "knee", "elbow_flexion_extension": "elbow", "trunk_side_bend": "trunk"}.get(exercise, "angle")
    color = (40, 195, 65) if angle is not None else (0, 130, 255)
    if isinstance(points, list):
        pixels = []
        for entry in points:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                px = (int(round(entry[0] * width)), int(round(entry[1] * height)))
                pixels.append(px)
            else:
                pixels.append(None)
        if exercise == "trunk_side_bend" and len(pixels) == 4:
            shoulders, hips = pixels[:2], pixels[2:]
            connections = [(shoulders[0], shoulders[1]), (hips[0], hips[1]),
                           (shoulders[0], hips[0]), (shoulders[1], hips[1])]
            for start, end in connections:
                if start is not None and end is not None:
                    cv2.line(frame, start, end, color, 2)
            if all(p is not None for p in pixels):
                sc = ((shoulders[0][0] + shoulders[1][0]) // 2, (shoulders[0][1] + shoulders[1][1]) // 2)
                hc = ((hips[0][0] + hips[1][0]) // 2, (hips[0][1] + hips[1][1]) // 2)
                cv2.line(frame, hc, sc, (0, 220, 255) if angle is not None else (0, 130, 255), 3)
        else:
            for start, end in zip(pixels, pixels[1:]):
                if start is not None and end is not None:
                    cv2.line(frame, start, end, color, 3)
        for px in pixels:
            if px is not None:
                cv2.circle(frame, px, 4, (0, 220, 255), -1)
    measurement = f"{joint_name}={angle:.1f}" if angle is not None else "unavailable"
    hud = f"{item['time_ms']/1000:.2f}s  {measurement}"
    cv2.putText(frame, hud, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (15, 25, 35), 3)
    cv2.putText(frame, hud, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 220, 255), 1)


def _preview_image(cv2, frame, landmarks, joint_ids, angle, timestamp, joint_name):
    height, width = frame.shape[:2]
    if len(landmarks) == 1 and len(landmarks[0]) > max(joint_ids):
        positions = []
        for index in joint_ids:
            point = landmarks[0][index]
            if point is None or not all(value is not None and math.isfinite(value) and 0 <= value <= 1
                                        for value in (point.x, point.y)):
                positions.append(None)
                continue
            position = (int(point.x * width), int(point.y * height))
            positions.append(position)
            cv2.circle(frame, position, 5, (0, 220, 255), -1)
        color = (40, 180, 60) if angle is not None else (0, 130, 255)
        connections = list(zip(positions, positions[1:]))
        if joint_name == "trunk":
            shoulders = positions[:2]
            hips = positions[2:]
            connections = [tuple(shoulders), tuple(hips)]
            if all(point is not None for point in positions):
                shoulder_center = tuple((a + b) // 2 for a, b in zip(*shoulders))
                hip_center = tuple((a + b) // 2 for a, b in zip(*hips))
                connections.append((shoulder_center, hip_center))
        for start, end in connections:
            if start is not None and end is not None:
                cv2.line(frame, start, end, color, 3)
    measurement = f"{joint_name}={angle:.1f}" if angle is not None else "unavailable"
    cv2.putText(frame, f"{timestamp/1000:.2f}s  {measurement}",
                (12, 28), cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 220, 255), 2)
    scale = min(600 / width, 260 / height, 1)
    thumb = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
    return cv2.imencode(".png", thumb)[1].tobytes()


def analyse_video(path, *, side, subject_id, settings=None, started_at=None,
                  model_path=MODEL_PATH, progress=None, cancel=None, exercise="knee_extension"):
    if exercise not in VIDEO_EXERCISES:
        raise ValueError("本機影片分析目前支援伸膝、屈伸肘與軀幹側彎")
    is_trunk = exercise == "trunk_side_bend"
    allowed_sides = ("both",) if is_trunk else ("left", "right")
    if side not in allowed_sides or not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("請選本人側別，並填寫去識別個案代碼")
    if is_trunk:
        settings = TrunkSettings() if settings is None else settings
        if not isinstance(settings, TrunkSettings):
            raise ValueError("軀幹側彎影片須使用側彎角設定")
        counter = TrunkCounter(settings)
        counter_version, joint_name = TRUNK_COUNTER_VERSION, "trunk"
        joint_ids = TRUNK_POINTS
        angle_definition = "2D pixel hip-midpoint to shoulder-midpoint from vertical, degrees (+left, -right)"
    elif exercise == "elbow_flexion_extension":
        settings = ElbowSettings() if settings is None else settings
        if not isinstance(settings, ElbowSettings):
            raise ValueError("屈伸肘影片須使用肘角設定")
        counter = ElbowCounter(side, settings)
        counter_version, joint_name = ELBOW_COUNTER_VERSION, "elbow"
        joint_ids = ELBOW_POINTS[side]
        angle_definition = "2D pixel shoulder-elbow-wrist inner angle; degrees"
    else:
        settings = settings or KneeSettings()
        if isinstance(settings, (ElbowSettings, TrunkSettings)):
            raise ValueError("伸膝影片須使用膝角設定")
        counter = KneeCounter(side, settings)
        counter_version, joint_name = COUNTER_VERSION, "knee"
        joint_ids = (23, 25, 27) if side == "left" else (24, 26, 28)
        angle_definition = "2D pixel hip-knee-ankle inner angle; degrees"
    path = Path(path)
    if not path.is_file():
        raise ValueError("請選擇存在的本機影片檔案（不接受攝影機或網址）")
    started_at = started_at or datetime.now().astimezone().isoformat(timespec="seconds")
    # Validate metadata before expensive inference.
    identity = uuid.uuid4().hex
    record = dict(schema_version=SCHEMA_VERSION, record_id="video-"+identity,
                  session_id="session-"+identity, subject_id=subject_id.strip(),
                  source=dict(kind="model", reference="pending"), started_at=started_at,
                  exercise=exercise, sides=["left", "right"] if is_trunk else [side], status="no_detection",
                  duration_ms=0, events=[], summaries=None, error=None)
    validate_record(record)
    cv2, mp, model_bytes, model_hash = load_pose_runtime(model_path)
    smoother = AngleSmoother(window=3 if settings.settle_ms > 0 else 1)
    cap = cv2.VideoCapture(str(path))
    trace = []
    pose_frames = usable_frames = decoded = 0
    last_ms, last_preview = -1, -1.0
    monotonic_pts = True
    try:
        if not cap.isOpened():
            raise ValueError("無法解碼此影片，請改用可讀取的 MP4／AVI／MOV")
        fps = cap.get(cv2.CAP_PROP_FPS)
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not math.isfinite(fps) or not 0 < fps <= 1000:
            raise ValueError("影片缺少有效影格率，無法建立可靠時間軸")
        total = int(total) if math.isfinite(total) and total > 0 else 0
        with create_pose_detector(mp, model_bytes) as detector:
            while True:
                if cancel is not None and cancel.is_set():
                    raise AnalysisCancelled("已取消分析，原有紀錄保留")
                success, frame = cap.read()
                if not success:
                    break
                pts = cap.get(cv2.CAP_PROP_POS_MSEC)
                timestamp = round(pts) if math.isfinite(pts) and pts >= 0 else -1
                if timestamp <= last_ms:
                    timestamp = max(last_ms + 1, round(decoded * 1000 / fps))
                    monotonic_pts = False
                landmarks, angle, reason = measure_pose(
                    cv2, mp, detector, frame, timestamp, side, settings, exercise=exercise)
                angle = smoother.push(angle)
                pose_frames += bool(landmarks)
                usable_frames += angle is not None
                phase = counter.step(timestamp, angle, reason)
                trace.append(dict(
                    time_ms=timestamp, angle_deg=angle,
                    reason=None if angle is not None else reason, phase=phase,
                    points=extract_overlay_points(landmarks, exercise, side),
                ))
                decoded += 1
                last_ms = timestamp
                if progress is not None and (time.monotonic() - last_preview >= .15):
                    png = _preview_image(cv2, frame, landmarks, joint_ids, angle, timestamp, joint_name)
                    progress(dict(frame=decoded,total=total,time_ms=timestamp,phase=phase,angle=angle,png=png))
                    last_preview=time.monotonic()
        if not decoded:
            raise ValueError("影片沒有可解碼影格")
        if total and decoded + 2 < total:
            raise ValueError(f"影片提前解碼中斷：只讀到 {decoded}/{total} 格，未產生正常小結")
        if cancel is not None and cancel.is_set():
            raise AnalysisCancelled("已取消分析，原有紀錄保留")
        duration=max(last_ms+1,round(last_ms+1000/fps))
        summary=counter.finish(duration)
        summaries = summary if is_trunk else [summary]
        if pose_frames:
            record.update(status="limited" if any(item['gap_segments'] for item in summaries) else "ok",
                          events=counter.events,summaries=summaries)
        record['duration_ms']=duration
        metadata=dict(counter_version=counter_version,model="Pose Landmarker Full float16/1",model_url=MODEL_URL,model_sha256=model_hash,
                      video_sha256=file_sha256(path,cancel),video_filename=path.name,
                      packages={name:importlib.metadata.version(name) for name in ('mediapipe','opencv-contrib-python','numpy')},
                      settings=settings.to_dict(),angle_definition=angle_definition,
                      side=side,fps=fps,decoded_frames=decoded,pose_frames=pose_frames,usable_frames=usable_frames,
                      timestamp_basis="decoder_pts" if monotonic_pts else "decoder_pts_with_fps_fallback",
                      prototype=True)
        record['source']['reference']=json.dumps(metadata,ensure_ascii=False,separators=(',',':'))
        validate_record(record)
        return VideoAnalysis(record,metadata,trace,str(path.resolve()))
    finally:
        cap.release()
