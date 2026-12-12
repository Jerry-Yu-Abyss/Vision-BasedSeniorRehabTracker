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
from .knee import COUNTER_VERSION, KneeCounter, KneeSettings, knee_angle

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / ".models/pose-landmarker-full/pose_landmarker_full.task"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task"
MODEL_SHA256 = "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1"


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


def measure_pose(cv2, mp, detector, frame, timestamp, side, settings):
    result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,
        data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), timestamp)
    landmarks = result.pose_landmarks
    reason = "no_detection" if not landmarks else "unreadable_view" if len(landmarks) > 1 else "keypoints_missing"
    height, width = frame.shape[:2]
    angle = knee_angle(landmarks[0], width, height, side, settings.visibility) if len(landmarks) == 1 else None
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


def analyse_video(path, *, side, subject_id, settings=None, started_at=None,
                  model_path=MODEL_PATH, progress=None, cancel=None):
    settings = settings or KneeSettings()
    settings.validate()
    if side not in ("left", "right") or not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("請選本人側別，並填寫去識別個案代碼")
    path = Path(path)
    if not path.is_file():
        raise ValueError("請選擇存在的本機影片檔案（不接受攝影機或網址）")
    started_at = started_at or datetime.now().astimezone().isoformat(timespec="seconds")
    # Validate metadata before expensive inference.
    identity = uuid.uuid4().hex
    record = dict(schema_version=SCHEMA_VERSION, record_id="video-"+identity,
                  session_id="session-"+identity, subject_id=subject_id.strip(),
                  source=dict(kind="model", reference="pending"), started_at=started_at,
                  exercise="knee_extension", sides=[side], status="no_detection",
                  duration_ms=0, events=[], summaries=None, error=None)
    validate_record(record)
    cv2, mp, model_bytes, model_hash = load_pose_runtime(model_path)
    counter = KneeCounter(side, settings)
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
                landmarks, angle, reason = measure_pose(cv2, mp, detector, frame, timestamp, side, settings)
                pose_frames += bool(landmarks)
                height, width = frame.shape[:2]
                usable_frames += angle is not None
                phase = counter.step(timestamp, angle, reason)
                trace.append(dict(time_ms=timestamp, angle_deg=angle, reason=None if angle is not None else reason, phase=phase))
                decoded += 1
                last_ms = timestamp
                if progress is not None and (time.monotonic() - last_preview >= .15):
                    if len(landmarks) == 1:
                        ids = (23,25,27) if side == "left" else (24,26,28)
                        for a,b in zip(ids, ids[1:]):
                            pa,pb = landmarks[0][a],landmarks[0][b]
                            cv2.line(frame,(int(pa.x*width),int(pa.y*height)),(int(pb.x*width),int(pb.y*height)),
                                     (40,180,60) if angle is not None else (0,130,255),3)
                        for i in ids:
                            p=landmarks[0][i]
                            cv2.circle(frame,(int(p.x*width),int(p.y*height)),5,(0,220,255),-1)
                    cv2.putText(frame, f"{timestamp/1000:.2f}s  knee={angle:.1f}" if angle is not None else f"{timestamp/1000:.2f}s  unavailable",
                                (12,28),cv2.FONT_HERSHEY_SIMPLEX,.65,(0,220,255),2)
                    scale=min(600/width,260/height,1)
                    thumb=cv2.resize(frame,(max(1,round(width*scale)),max(1,round(height*scale))))
                    png=cv2.imencode('.png',thumb)[1].tobytes()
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
        if pose_frames:
            record.update(status="limited" if summary['gap_segments'] else "ok",
                          events=counter.events,summaries=[summary])
        record['duration_ms']=duration
        metadata=dict(counter_version=COUNTER_VERSION,model="Pose Landmarker Full float16/1",model_url=MODEL_URL,model_sha256=model_hash,
                      video_sha256=file_sha256(path,cancel),video_filename=path.name,
                      packages={name:importlib.metadata.version(name) for name in ('mediapipe','opencv-contrib-python','numpy')},
                      settings=settings.to_dict(),angle_definition="2D pixel hip-knee-ankle inner angle; degrees",
                      side=side,fps=fps,decoded_frames=decoded,pose_frames=pose_frames,usable_frames=usable_frames,
                      timestamp_basis="decoder_pts" if monotonic_pts else "decoder_pts_with_fps_fallback",
                      prototype=True)
        record['source']['reference']=json.dumps(metadata,ensure_ascii=False,separators=(',',':'))
        validate_record(record)
        return VideoAnalysis(record,metadata,trace,str(path.resolve()))
    finally:
        cap.release()
