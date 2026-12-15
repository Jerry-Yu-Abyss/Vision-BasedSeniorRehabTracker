"""Bounded live camera pipeline. No images are written to disk.

The GUI runs this in a spawned process: native camera open/read calls can hang,
so stopping a session must not depend on an uninterruptible driver call.
"""

from datetime import datetime
from contextlib import ExitStack
import hashlib
import importlib.metadata
import json
import math
import multiprocessing
import os
from pathlib import Path
import pickle
import queue
import shutil
import sys
import threading
import time
import uuid

from . import SCHEMA_VERSION, validate_record
from .elbow import ELBOW_COUNTER_VERSION, ELBOW_POINTS, ElbowCounter, ElbowSettings
from .knee import AngleSmoother, COUNTER_VERSION, KneeCounter, KneeSettings
from .trunk import TRUNK_COUNTER_VERSION, TRUNK_POINTS, TrunkCounter, TrunkSettings
from .pose_overlay import draw_pose_points, extract_pose_points
from .video import (MODEL_PATH, MODEL_URL, VideoAnalysis, create_pose_detector,
                    extract_overlay_points, file_sha256, load_pose_runtime, measure_pose)

BACKENDS = ("MSMF", "DSHOW") if sys.platform == "win32" else ("AUTO",)
LIVE_EXERCISES = ("knee_extension", "elbow_flexion_extension", "trunk_side_bend")
SKELETON = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
            (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
            (24, 26), (26, 28), (27, 29), (29, 31), (28, 30), (30, 32))


def validate_camera_input(index, backend, side, subject_id, settings, *, exercise="knee_extension"):
    if exercise not in LIVE_EXERCISES:
        raise ValueError("即時鏡頭目前支援伸膝、屈伸肘與軀幹側彎")
    if type(index) is not int or not 0 <= index <= 99:
        raise ValueError("鏡頭索引須為 0–99 的整數")
    if backend not in BACKENDS:
        raise ValueError("不支援的鏡頭後端")
    allowed_sides = ("both",) if exercise == "trunk_side_bend" else ("left", "right")
    if side not in allowed_sides or not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("請選本人側別，並填寫去識別個案代碼")
    expected_types = {
        "knee_extension": (KneeSettings, "伸膝即時鏡頭須使用膝角設定"),
        "elbow_flexion_extension": (ElbowSettings, "屈伸肘即時鏡頭須使用肘角設定"),
        "trunk_side_bend": (TrunkSettings, "軀幹側彎即時鏡頭須使用側彎角設定"),
    }
    expected_type, type_error = expected_types[exercise]
    if not isinstance(settings, expected_type):
        raise ValueError(type_error)
    settings.validate()


def put_latest(channel, item):
    """Drop previews rather than building an ever older video backlog."""
    try:
        channel.put_nowait(item)
    except queue.Full:
        try:
            channel.get_nowait()
        except queue.Empty:
            pass
        try:
            channel.put_nowait(item)
        except queue.Full:
            pass


def _capture(cv2, index, backend, packets, stop):
    cap = None
    try:
        api = {"MSMF": cv2.CAP_MSMF, "DSHOW": cv2.CAP_DSHOW, "AUTO": cv2.CAP_ANY}[backend]
        cap = cv2.VideoCapture(index, api)
        if not cap.isOpened():
            raise RuntimeError("無法開啟鏡頭；請確認 Camo Studio 已連線，再核對索引與後端")
        while not stop.is_set():
            success, frame = cap.read()
            if not success or frame is None or not frame.size:
                raise RuntimeError("鏡頭影像中斷；請重新連接 Camo，再開始新場次")
            put_latest(packets, (frame, time.monotonic(), None))
    except Exception as error:
        put_latest(packets, (None, time.monotonic(), str(error)))
    finally:
        if cap is not None:
            cap.release()


class FrameHealth:
    """Conservatively reject black or frozen virtual-camera output."""
    def __init__(self):
        self.signature = None
        self.changed_at = None
        self.black_since = None

    def check(self, pixels, timestamp, is_black):
        signature = hashlib.sha256(pixels).digest()
        if signature != self.signature:
            self.signature, self.changed_at = signature, timestamp
        elif timestamp - self.changed_at >= 5:
            raise RuntimeError("鏡頭畫面已連續 5 秒完全相同，無法確認連線；請檢查 Camo 後重試")
        if is_black:
            if self.black_since is None:
                self.black_since = timestamp
            if timestamp - self.black_since >= 2:
                raise RuntimeError("鏡頭持續輸出黑畫面；請檢查 Camo，Windows 建議使用 MSMF 後端")
        else:
            self.black_since = None


def draw_pose(cv2, frame, landmarks, visibility, side=None, *, exercise="knee_extension", valid=True, full_body=False):
    # Keep the focused overlay API available; training previews use the full pose.
    if full_body:
        draw_pose_points(cv2, frame, extract_pose_points(landmarks, visibility), exercise, valid=valid, side=side)
        return
    if len(landmarks) != 1:
        return
    height, width = frame.shape[:2]
    points = {}
    if exercise == "trunk_side_bend":
        selected = set(TRUNK_POINTS)
    elif exercise == "elbow_flexion_extension":
        selected = set(ELBOW_POINTS[side]) if side in ELBOW_POINTS else {11, 13, 15, 12, 14, 16}
    else:
        selected = {11,23,25,27,29,31} if side == 'left' else {12,24,26,28,30,32} if side == 'right' else set(range(33))
    for i, point in enumerate(landmarks[0]):
        if i not in selected:
            continue
        values = (point.x, point.y, point.visibility, point.presence)
        if all(v is not None and math.isfinite(v) for v in values) and min(values[2:]) >= visibility and 0 <= point.x <= 1 and 0 <= point.y <= 1:
            points[i] = (round(point.x * width), round(point.y * height))
    line_color = (40, 200, 70) if valid else (0, 130, 255)
    for a, b in SKELETON:
        if a in points and b in points:
            cv2.line(frame, points[a], points[b], line_color, 2)
    if exercise == "trunk_side_bend" and all(index in points for index in TRUNK_POINTS):
        shoulders = (round((points[11][0] + points[12][0]) / 2), round((points[11][1] + points[12][1]) / 2))
        hips = (round((points[23][0] + points[24][0]) / 2), round((points[23][1] + points[24][1]) / 2))
        cv2.line(frame, hips, shoulders, (0, 220, 255) if valid else (0, 130, 255), 3)
    for point in points.values():
        cv2.circle(frame, point, 4, (0, 220, 255), -1)


def _open_video_writer(cv2, target_dir, width, height, fps=20.0):
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    for filename, fourcc in (("session.mp4", "mp4v"), ("session.avi", "MJPG")):
        path = target_dir / filename
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), float(fps), (int(width), int(height)))
        if writer.isOpened():
            return writer, path
        writer.release()
        path.unlink(missing_ok=True)
    raise RuntimeError("無法建立即時錄影檔案；請確認磁碟空間與寫入權限")


def analyse_camera(index=1, *, backend=None, side, subject_id, settings=None,
                   stop=None, progress=None, model_path=MODEL_PATH, max_frames=None,
                   focus_region=None, exercise="knee_extension",
                   save_video_dir=None, record_id=None, started_at=None):
    """Synchronous core for the child process and opt-in hardware smoke tests.

    Only a normal stop returns a record. Capture/inference errors raise and
    discard this session (cleaning up any temporary recording); previously
    saved records are unaffected.
    """
    if exercise not in LIVE_EXERCISES:
        raise ValueError("即時鏡頭目前支援伸膝、屈伸肘與軀幹側彎")
    is_trunk = exercise == "trunk_side_bend"
    backend = backend or BACKENDS[0]
    if settings is None:
        settings = (TrunkSettings() if is_trunk else
                    ElbowSettings() if exercise == "elbow_flexion_extension" else KneeSettings())
    validate_camera_input(index, backend, side, subject_id, settings, exercise=exercise)
    if focus_region is not None and (exercise != "knee_extension" or
            not isinstance(focus_region,(list,tuple)) or len(focus_region) != 4 or
            not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in focus_region) or
            not 0 <= focus_region[0] < focus_region[2] <= 1 or not 0 <= focus_region[1] < focus_region[3] <= 1):
        raise ValueError('姿態裁切範圍須為有效的原圖比例座標（僅支援伸膝）')
    stop = stop if stop is not None else threading.Event()
    if stop.is_set():
        return None
    cv2, mp, model_bytes, model_hash = load_pose_runtime(model_path)
    packets = queue.Queue(maxsize=1)
    capture_stop = threading.Event()
    reader = threading.Thread(target=_capture, args=(cv2, index, backend, packets, capture_stop), daemon=True)
    if is_trunk:
        counter = TrunkCounter(settings)
        counter_version = TRUNK_COUNTER_VERSION
        angle_definition = "2D pixel hip-midpoint to shoulder-midpoint from vertical, degrees (+left, -right)"
    elif exercise == "elbow_flexion_extension":
        counter = ElbowCounter(side, settings)
        counter_version = ELBOW_COUNTER_VERSION
        angle_definition = "2D pixel shoulder-elbow-wrist inner angle; degrees"
    else:
        counter = KneeCounter(side, settings)
        counter_version = COUNTER_VERSION
        angle_definition = "2D pixel hip-knee-ankle inner angle; degrees"
    smoother = AngleSmoother(window=3 if settings.settle_ms > 0 else 1)
    health = FrameHealth()
    frames = pose_frames = usable_frames = 0
    first_at = None
    last_ms = -1
    preview_at = -1.0
    started_at = started_at or datetime.now().astimezone().isoformat(timespec="seconds")
    identity = uuid.uuid4().hex
    resolved_record_id = record_id or ("live-" + identity)
    record_video = save_video_dir is not None
    temp_dir = (Path(save_video_dir) / f".tmp-{resolved_record_id}") if record_video else None
    final_dir = (Path(save_video_dir) / resolved_record_id) if record_video else None
    writer = None
    temp_video_path = None
    writer_size = None
    trace = []
    committed = False
    reader.start()
    deadline = time.monotonic() + 30
    region = crop_detector = region_size = None
    try:
        with create_pose_detector(mp, model_bytes) as detector, ExitStack() as crop_stack:
            while not stop.is_set() and (max_frames is None or frames < max_frames):
                try:
                    frame, captured_at, error = packets.get(timeout=.1)
                except queue.Empty:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("等候鏡頭影像逾時；請確認 Camo 連線後重試")
                    continue
                if error:
                    raise RuntimeError(error)
                deadline = time.monotonic() + 5
                health.check(frame.tobytes(), captured_at, not bool(frame.any()))
                if first_at is None:
                    first_at = captured_at
                timestamp = max(last_ms + 1, round((captured_at - first_at) * 1000))
                # A processing/capture gap must break an unfinished cycle.
                if last_ms >= 0 and timestamp - last_ms > 1000:
                    smoother.reset()
                    counter.step(last_ms + 1, None, "keypoints_missing")
                height,width = frame.shape[:2]
                if record_video:
                    if writer is None:
                        writer, temp_video_path = _open_video_writer(cv2, temp_dir, width, height)
                        writer_size = (width, height)
                    write_frame = frame if (width, height) == writer_size else cv2.resize(frame, writer_size)
                    writer.write(write_frame)
                if region_size is not None and region_size != (width,height):
                    region = crop_detector = None
                    crop_stack.close()
                if focus_region is not None:
                    region = (int(focus_region[0]*width), int(focus_region[1]*height),
                              math.ceil(focus_region[2]*width), math.ceil(focus_region[3]*height))
                    focus_region = None
                    if region[2] <= region[0] or region[3] <= region[1]:
                        region = None
                region_size = (width,height)
                if region is not None:
                    if crop_detector is None:
                        crop_detector = crop_stack.enter_context(create_pose_detector(mp,model_bytes))
                    landmarks,angle,reason = measure_pose(cv2,mp,crop_detector,frame,timestamp,side,settings,region=region,exercise=exercise)
                else:
                    landmarks,angle,reason = measure_pose(cv2,mp,detector,frame,timestamp,side,settings,exercise=exercise)
                if angle is None:
                    region = crop_detector = None
                    crop_stack.close()
                angle = smoother.push(angle)
                phase = counter.step(timestamp, angle, reason)
                if record_video:
                    trace.append(dict(
                        time_ms=timestamp, angle_deg=angle,
                        reason=None if angle is not None else reason, phase=phase,
                        points=extract_overlay_points(landmarks, exercise, side),
                        pose_points=extract_pose_points(landmarks, settings.visibility),
                    ))
                frames += 1
                pose_frames += bool(landmarks)
                usable_frames += angle is not None
                last_ms = timestamp
                if progress is not None and time.monotonic() - preview_at >= .15:
                    h, w = frame.shape[:2]
                    scale = min(720 / w, 360 / h, 1)
                    thumb = cv2.resize(frame, (max(1, round(w * scale)), max(1, round(h * scale))))
                    draw_pose(cv2, thumb, landmarks, settings.visibility, side, exercise=exercise,
                              valid=angle is not None, full_body=True)
                    ok, png = cv2.imencode(".png", thumb)
                    if not ok:
                        raise RuntimeError("無法產生鏡頭預覽")
                    progress(dict(png=png.tobytes(), frame=frames, time_ms=timestamp,
                                  angle=angle, phase=phase, reason=None if angle is not None else reason,
                                  people=len(landmarks), complete=sum(e['kind'] == 'complete' for e in counter.events),
                                  complete_by_side=dict(
                                      left=sum(e['kind'] == 'complete' and e['side'] == 'left' for e in counter.events),
                                      right=sum(e['kind'] == 'complete' and e['side'] == 'right' for e in counter.events),
                                  ),
                                  fps=round(frames / max(.001, time.monotonic() - first_at), 1)))
                    preview_at = time.monotonic()
        if writer is not None:
            writer.release()
            writer = None
        if not frames:
            return None
        duration = max(last_ms + 1, round((time.monotonic() - first_at) * 1000))
        summary = counter.finish(duration)
        summaries = summary if is_trunk else [summary]
        saved_video_path = None
        video_hash = None
        if record_video and temp_video_path is not None:
            if final_dir.exists():
                shutil.rmtree(final_dir)
            os.replace(temp_dir, final_dir)
            saved_video_path = final_dir / temp_video_path.name
            video_hash = file_sha256(saved_video_path)
            committed = True
        metadata = dict(input_kind="live_camera", source_label=f"即時鏡頭 {index}／{backend}",
                        camera_index=index, backend=backend, counter_version=counter_version,
                        model="Pose Landmarker Full float16/1", model_url=MODEL_URL, model_sha256=model_hash,
                        settings=settings.to_dict(), side=side, decoded_frames=frames,
                        resolution=dict(width=int(frame.shape[1]), height=int(frame.shape[0])),
                        pose_frames=pose_frames, usable_frames=usable_frames,
                        timestamp_basis="capture_monotonic_ms", prototype=True,
                        video_saved=bool(saved_video_path),
                        processing_fps=round(frames * 1000 / duration, 2),
                        angle_definition=angle_definition,
                        packages={name: importlib.metadata.version(name) for name in ('mediapipe', 'opencv-contrib-python', 'numpy')})
        if saved_video_path is not None:
            metadata["video_filename"] = saved_video_path.name
            metadata["video_sha256"] = video_hash
        record = dict(schema_version=SCHEMA_VERSION, record_id=resolved_record_id, session_id="session-" + identity,
                      subject_id=subject_id.strip(), started_at=started_at, exercise=exercise,
                      sides=["left", "right"] if is_trunk else [side],
                      source=dict(kind="model", reference=json.dumps(metadata, ensure_ascii=False, separators=(',', ':'))),
                      status=("limited" if any(item['gap_segments'] for item in summaries) else "ok") if pose_frames else "no_detection",
                      duration_ms=duration, events=counter.events if pose_frames else [],
                      summaries=summaries if pose_frames else None, error=None)
        validate_record(record)
        return VideoAnalysis(record, metadata, trace if saved_video_path is not None else [],
                             str(saved_video_path.resolve()) if saved_video_path is not None else None)
    finally:
        if writer is not None:
            writer.release()
        capture_stop.set()
        reader.join(timeout=1)
        if not committed and temp_dir is not None and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


def _camera_worker(options, stop, previews, completed):
    try:
        result = analyse_camera(**options, stop=stop, progress=lambda item: put_latest(previews, item))
        completed.put((result, None))
    except Exception as error:
        completed.put((None, str(error)))


class PreviewSlot:
    """One bounded shared-memory image, without a pipe feeder on process exit.

    Nonblocking locks also keep Tk responsive if a driver forces us to terminate
    a child while it owns the slot. A new session always allocates a new slot.
    """
    def __init__(self, context):
        self.buffer = context.RawArray('B', 2_000_000)
        self.length = context.RawValue('i', 0)
        self.lock = context.Lock()

    def put_nowait(self, item):
        data = pickle.dumps(item)
        if len(data) > len(self.buffer) or not self.lock.acquire(False):
            raise queue.Full
        try:
            self.buffer[:len(data)] = data
            self.length.value = len(data)
        finally:
            self.lock.release()

    def get_nowait(self):
        if not self.lock.acquire(False):
            raise queue.Empty
        try:
            if not self.length.value:
                raise queue.Empty
            data = bytes(self.buffer[:self.length.value])
            self.length.value = 0
        finally:
            self.lock.release()
        return pickle.loads(data)

    def close(self):
        pass


class CameraSession:
    """Nonblocking owner of one disposable worker, suitable for Tk.after polling."""
    def __init__(self, **options):
        context = multiprocessing.get_context("spawn")
        self.save_video_dir = Path(options["save_video_dir"]) if options.get("save_video_dir") else None
        self.record_id = options.get("record_id") or ("live-" + uuid.uuid4().hex)
        if self.save_video_dir is not None:
            options = {**options, "record_id": self.record_id, "save_video_dir": str(self.save_video_dir)}
        self.previews = PreviewSlot(context)
        self.completed = context.Queue(maxsize=1)
        self.stop_event = context.Event()
        self.process = context.Process(target=_camera_worker,
            args=(options, self.stop_event, self.previews, self.completed), daemon=True)
        self.deadline = time.monotonic() + 45
        self.stop_at = None
        self.discard = False
        self.forced_error = None
        self.done = False
        self.pending = None
        self.process.start()

    def _cleanup_discarded_video(self):
        save_dir = getattr(self, "save_video_dir", None)
        record_id = getattr(self, "record_id", None)
        if save_dir is None or not record_id:
            return
        for candidate in (save_dir / f".tmp-{record_id}", save_dir / record_id):
            if candidate.exists():
                shutil.rmtree(candidate, ignore_errors=True)

    def stop(self, discard=False):
        self.discard = self.discard or discard
        if self.stop_at is None:
            self.stop_at = time.monotonic()
        self.stop_event.set()

    def poll(self):
        preview = outcome = None
        if self.done:
            return preview, outcome
        try:
            preview = self.previews.get_nowait()
            self.deadline = time.monotonic() + 10
        except queue.Empty:
            pass
        outcome = self.pending
        if outcome is None:
            try:
                outcome = self.completed.get_nowait()
            except queue.Empty:
                pass
        if outcome is None and time.monotonic() >= self.deadline:
            self.forced_error = "鏡頭或模型回應逾時；本場次未加入紀錄，請檢查 Camo 後重試"
            self.stop(discard=True)
        if self.stop_at is not None and time.monotonic() - self.stop_at >= 3:
            if self.process.is_alive():
                self.process.terminate()
            self.discard = True
            self.forced_error = self.forced_error or "鏡頭未回應停止，已結束擷取；本場次未加入紀錄"
        if outcome is None and not self.process.is_alive():
            # Queue feeder delivery can lag process exit; get once with a short bound.
            try:
                outcome = self.completed.get(timeout=.02)
            except queue.Empty:
                outcome = (None, self.forced_error or "鏡頭處理程序已結束，未取得有效結果")
        if outcome is not None:
            if self.process.is_alive():
                # Wait for OS camera ownership to end before allowing a retry.
                self.pending = outcome
                return preview, None
            self.done = True
            self.process.join(timeout=0)
            self.process.close()
            if self.discard:
                if hasattr(self, "_cleanup_discarded_video"):
                    self._cleanup_discarded_video()
                outcome = (None, self.forced_error)
            self.previews.close()
            self.completed.close()
        return preview, outcome
