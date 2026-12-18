"""自訓時序模型層：以 GRU 分類動作階段，規則狀態機保留為 baseline／fallback。

架構位置（不推翻既有 GUI、資料契約與紀錄）：
    MediaPipe Pose Landmarker → 關節角度序列 → 本模組 GRU 階段分類
    （rest／rising／peak／returning）→ 復健紀錄。

誠實聲明：
- 目前訓練資料為「理論模擬合成角度序列」（synthetic），不是真人資料，
  訓練指標只證明模型能學會合成資料的階段結構，不代表真人準確率或臨床效度。
- 模型權重不提交 Git（依 codex.md 模型檔案規範），以
  ``python -m rehab_records.temporal_train`` 在本機重現訓練並產生權重。
- 推論只用 Python 標準函式庫，離線 demo 不需額外套件。
- 個人化幅度門檻為工程占位值，待復健治療師確認；建議為輔助性、非診斷。
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

MODEL_VERSION = "temporal-gru-0.1"
PHASES = ("rest", "rising", "peak", "returning")
WINDOW = 20  # 每個分類視窗的幀數（約 0.67 秒 @30fps）

# 三動作的理論角度範圍（工程占位，待治療師確認）：
# rest_angle = 起始姿勢角度，full_angle = 完整完成角度。
MOVEMENTS = {
    "knee_extension": {"rest_angle": 95.0, "full_angle": 155.0, "label": "坐姿膝關節伸直"},
    "elbow_flexion": {"rest_angle": 160.0, "full_angle": 45.0, "label": "坐姿單側屈伸肘"},
    "trunk_lateral": {"rest_angle": 2.0, "full_angle": 25.0, "label": "坐姿軀幹側彎"},
}


def angle_to_progress(angle, movement):
    """把關節角度換算為完成進度 0–1（可略超出，保留部分完成資訊）。"""
    spec = MOVEMENTS[movement]
    span = spec["full_angle"] - spec["rest_angle"]
    return (angle - spec["rest_angle"]) / span


def progress_to_angle(progress, movement):
    spec = MOVEMENTS[movement]
    return spec["rest_angle"] + progress * (spec["full_angle"] - spec["rest_angle"])


# ---------------------------------------------------------------------------
# 理論模擬合成資料（synthetic，非真人資料）
# ---------------------------------------------------------------------------

def _smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def synthetic_rep(rng, movement, amplitude=None):
    """產生一次理論模擬動作的角度序列與逐幀階段標籤。

    amplitude 為完成幅度比例（1.0 = 完整，<0.8 視為部分完成），
    模擬每位長者完成幅度因人而異。回傳 (angles, phases)。
    """
    spec = MOVEMENTS[movement]
    if amplitude is None:
        amplitude = rng.uniform(0.45, 1.05)
    rest_len = rng.randint(6, 14)
    rise_len = rng.randint(12, 26)
    peak_len = rng.randint(4, 12)
    return_len = rng.randint(12, 26)
    tail_len = rng.randint(6, 14)
    noise_deg = rng.uniform(0.5, 2.5)
    drift_deg = rng.uniform(-2.0, 2.0)

    progress = []
    phases = []
    for i in range(rest_len):
        progress.append(0.0)
        phases.append("rest")
    for i in range(rise_len):
        progress.append(amplitude * _smoothstep((i + 1) / rise_len))
        phases.append("rising")
    for _ in range(peak_len):
        progress.append(amplitude)
        phases.append("peak")
    for i in range(return_len):
        progress.append(amplitude * (1.0 - _smoothstep((i + 1) / return_len)))
        phases.append("returning")
    for _ in range(tail_len):
        progress.append(0.0)
        phases.append("rest")

    angles = []
    for i, p in enumerate(progress):
        angle = progress_to_angle(p, movement)
        angle += drift_deg * math.sin(i / 17.0) + rng.gauss(0.0, noise_deg)
        angles.append(angle)
    return angles, phases


def windows_from_rep(angles, phases, movement, window=WINDOW):
    """滑動視窗切分；標籤為視窗最後一幀的階段（串流分類設定）。"""
    feats = angle_sequence_features(angles, movement)
    samples = []
    for end in range(window, len(angles) + 1):
        samples.append((feats[end - window:end], PHASES.index(phases[end - 1])))
    return samples


def angle_sequence_features(angles, movement):
    """角度序列 → 每幀特徵 [進度, 進度變化量, 有效旗標]。None 視為掉點。"""
    features = []
    prev = None
    last_progress = 0.0
    for angle in angles:
        if angle is None or not math.isfinite(angle):
            features.append([last_progress, 0.0, 0.0])
            prev = None
            continue
        p = angle_to_progress(angle, movement)
        delta = 0.0 if prev is None else p - prev
        features.append([p, delta * 10.0, 1.0])
        prev = p
        last_progress = p
    return features


def generate_dataset(seed=20261218, reps_per_movement=200):
    """產生理論模擬合成資料集，回傳 (samples, meta)。明確標示 synthetic。"""
    rng = random.Random(seed)
    samples = []
    for movement in MOVEMENTS:
        for _ in range(reps_per_movement):
            angles, phases = synthetic_rep(rng, movement)
            # 隨機掉點，模擬關鍵點短暫遺失
            angles = [None if rng.random() < 0.02 else a for a in angles]
            samples.extend(windows_from_rep(angles, phases, movement))
    rng.shuffle(samples)
    meta = {
        "kind": "synthetic_theoretical_simulation",
        "is_real_human_data": False,
        "seed": seed,
        "reps_per_movement": reps_per_movement,
        "movements": list(MOVEMENTS),
        "window": WINDOW,
        "phases": list(PHASES),
        "samples": len(samples),
    }
    return samples, meta


# ---------------------------------------------------------------------------
# 規則 baseline（現行狀態機的簡化對照組）
# ---------------------------------------------------------------------------

def rule_baseline_phase(features):
    """以進度與變化量門檻判斷階段，作為與 GRU 對照的規則 baseline。"""
    progress, delta10, valid = features[-1]
    delta = delta10 / 10.0
    if valid == 0.0:
        return "rest"
    if delta > 0.012:
        return "rising"
    if delta < -0.012:
        return "returning"
    if progress > 0.55:
        return "peak"
    return "rest"


# ---------------------------------------------------------------------------
# GRU 推論（純標準函式庫）
# ---------------------------------------------------------------------------

def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


@dataclass
class TemporalGRU:
    """載入 temporal_train 產生的 JSON 權重，做階段分類推論。"""

    weights: dict

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("model_version") != MODEL_VERSION:
            raise ValueError("模型版本不符，請重新執行 temporal_train 訓練")
        return cls(data["weights"])

    def predict_proba(self, features):
        w = self.weights
        hidden = [0.0] * len(w["bz"])
        for x in features:
            z, r, n = [], [], []
            for j in range(len(hidden)):
                zj = w["bz"][j] + sum(w["Wz"][i][j] * x[i] for i in range(len(x))) \
                    + sum(w["Uz"][i][j] * hidden[i] for i in range(len(hidden)))
                rj = w["br"][j] + sum(w["Wr"][i][j] * x[i] for i in range(len(x))) \
                    + sum(w["Ur"][i][j] * hidden[i] for i in range(len(hidden)))
                z.append(_sigmoid(zj))
                r.append(_sigmoid(rj))
            for j in range(len(hidden)):
                nj = w["bn"][j] + sum(w["Wn"][i][j] * x[i] for i in range(len(x))) \
                    + r[j] * sum(w["Un"][i][j] * hidden[i] for i in range(len(hidden)))
                n.append(math.tanh(nj))
            hidden = [(1.0 - z[j]) * n[j] + z[j] * hidden[j] for j in range(len(hidden))]
        logits = [
            w["by"][k] + sum(w["Wy"][i][k] * hidden[i] for i in range(len(hidden)))
            for k in range(len(PHASES))
        ]
        top = max(logits)
        exps = [math.exp(v - top) for v in logits]
        total = sum(exps)
        return [v / total for v in exps]

    def predict_phase(self, features):
        proba = self.predict_proba(features)
        best = max(range(len(PHASES)), key=lambda i: proba[i])
        return PHASES[best], proba[best]


def classify_angle_window(model, angles, movement):
    """整合入口：角度視窗（長度 WINDOW）→ (階段, 信心)。model 為 None 時用規則 fallback。"""
    features = angle_sequence_features(angles, movement)
    if model is None:
        return rule_baseline_phase(features), None
    return model.predict_phase(features)


def count_reps_from_phases(phases):
    """由階段序列計次：peak → returning → rest 視為完成一次。"""
    count = 0
    state = "rest"
    for phase in phases:
        if state == "rest" and phase in ("rising", "peak"):
            state = "active"
        elif state == "active" and phase == "peak":
            state = "peaked"
        elif state == "peaked" and phase == "returning":
            state = "returning"
        elif state == "returning" and phase == "rest":
            count += 1
            state = "rest"
    return count


# ---------------------------------------------------------------------------
# 適應性個人化幅度（輔助建議，非診斷；門檻為工程占位，待治療師確認）
# ---------------------------------------------------------------------------

def _percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        raise ValueError("需要至少一筆歷史完成幅度")
    pos = (len(ordered) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return ordered[int(pos)]
    return ordered[lo] * (hi - pos) + ordered[hi] * (pos - lo)


def adaptive_target(history_peak_progress, movement, *, min_factor=0.5, max_factor=1.0):
    """依個人歷史完成幅度自動調整目標。

    取最近歷史峰值進度的第 70 百分位作為個人目標（多數時候做得到、
    又略帶挑戰），並限制在 [min_factor, max_factor]，避免目標過低或過高。
    回傳 dict：目標進度、目標角度與簡單建議文字。
    """
    history = [float(v) for v in history_peak_progress if v is not None and math.isfinite(v)]
    if not history:
        factor = 0.8
        basis = "尚無個人歷史，先以完整幅度的 80% 為起始目標"
    else:
        recent = history[-20:]
        factor = _percentile(recent, 0.70)
        factor = min(max_factor, max(min_factor, factor))
        basis = f"依最近 {len(recent)} 次完成幅度的第 70 百分位調整"
    target_angle = progress_to_angle(factor, movement)
    label = MOVEMENTS[movement]["label"]
    suggestion = (
        f"{label}：個人目標角度約 {target_angle:.0f} 度（完整幅度 {factor * 100:.0f}%），"
        f"{basis}。若連續多次輕鬆達成可逐步提高；若明顯吃力或疼痛請降低並告知治療師。"
        "此為輔助建議、非診斷，門檻為工程占位值，待治療師確認。"
    )
    return {
        "movement": movement,
        "target_factor": round(factor, 4),
        "target_angle": round(target_angle, 2),
        "basis": basis,
        "suggestion": suggestion,
        "disclaimer": "輔助性建議，非診斷；工程占位門檻，待復健治療師確認。",
    }
