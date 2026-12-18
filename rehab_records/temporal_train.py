"""訓練 GRU 動作階段分類模型（理論模擬合成資料）並輸出訓練數據。

用法（離線、本機）：
    python -m rehab_records.temporal_train            # 訓練並寫出權重與報告
    python -m rehab_records.temporal_train --demo     # 訓練後示範推論與個人化建議

權重寫入 .models/temporal-gru/weights.json（依 codex.md 不提交 Git）；
訓練報告寫入 Ｂ研究區（合成資料聲明、loss/accuracy、confusion matrix、
與規則 baseline 對照）。訓練需 NumPy（knee-video 環境經 MediaPipe 取得）；
推論（temporal_model）只用標準函式庫。

誠實聲明：訓練資料為理論模擬合成角度序列，非真人資料；指標不代表
真人準確率或臨床效度。
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from rehab_records.temporal_model import (
    MODEL_VERSION,
    PHASES,
    WINDOW,
    adaptive_target,
    classify_angle_window,
    generate_dataset,
    rule_baseline_phase,
    synthetic_rep,
)

HIDDEN = 24
EPOCHS = 40
BATCH = 64
LR = 0.005


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None


def _init_params(rng, input_dim=3, hidden=HIDDEN, classes=len(PHASES)):
    def mat(rows, cols):
        return rng.normal(0, math.sqrt(1.0 / rows), size=(rows, cols))
    return {
        "Wz": mat(input_dim, hidden), "Wr": mat(input_dim, hidden), "Wn": mat(input_dim, hidden),
        "Uz": mat(hidden, hidden), "Ur": mat(hidden, hidden), "Un": mat(hidden, hidden),
        "bz": np.zeros(hidden), "br": np.zeros(hidden), "bn": np.zeros(hidden),
        "Wy": mat(hidden, classes), "by": np.zeros(classes),
    }


def _forward(params, X):
    """X: (batch, time, input)。回傳 (probs, cache)。"""
    batch, steps, _ = X.shape
    hidden_dim = params["bz"].shape[0]
    h = np.zeros((batch, hidden_dim))
    cache = []
    for t in range(steps):
        x = X[:, t, :]
        z = _sigmoid(x @ params["Wz"] + h @ params["Uz"] + params["bz"])
        r = _sigmoid(x @ params["Wr"] + h @ params["Ur"] + params["br"])
        uh = h @ params["Un"]
        n = np.tanh(x @ params["Wn"] + r * uh + params["bn"])
        cache.append((x, h, z, r, uh, n))
        h = (1 - z) * n + z * h
    logits = h @ params["Wy"] + params["by"]
    logits -= logits.max(axis=1, keepdims=True)
    exp = np.exp(logits)
    probs = exp / exp.sum(axis=1, keepdims=True)
    return probs, (cache, h)


def _backward(params, X, y, probs, cache_pack):
    cache, h_final = cache_pack
    batch = X.shape[0]
    grads = {k: np.zeros_like(v) for k, v in params.items()}
    dlogits = probs.copy()
    dlogits[np.arange(batch), y] -= 1.0
    dlogits /= batch
    grads["Wy"] = h_final.T @ dlogits
    grads["by"] = dlogits.sum(axis=0)
    dh = dlogits @ params["Wy"].T
    for x, h_prev, z, r, uh, n in reversed(cache):
        dn = dh * (1 - z)
        dz = dh * (h_prev - n)
        dh_prev = dh * z
        dn_raw = dn * (1 - n ** 2)
        grads["Wn"] += x.T @ dn_raw
        grads["bn"] += dn_raw.sum(axis=0)
        duh = dn_raw * r
        dr = dn_raw * uh
        grads["Un"] += h_prev.T @ duh
        dh_prev += duh @ params["Un"].T
        dr_raw = dr * r * (1 - r)
        grads["Wr"] += x.T @ dr_raw
        grads["br"] += dr_raw.sum(axis=0)
        grads["Ur"] += h_prev.T @ dr_raw
        dh_prev += dr_raw @ params["Ur"].T
        dz_raw = dz * z * (1 - z)
        grads["Wz"] += x.T @ dz_raw
        grads["bz"] += dz_raw.sum(axis=0)
        grads["Uz"] += h_prev.T @ dz_raw
        dh_prev += dz_raw @ params["Uz"].T
        dh = dh_prev
    return grads


def _accuracy(params, X, y):
    probs, _ = _forward(params, X)
    return float((probs.argmax(axis=1) == y).mean())


def train(seed=20261218, epochs=EPOCHS, reps_per_movement=200, log=print):
    if np is None:
        raise RuntimeError("訓練需要 NumPy，請使用 knee-video 環境（MediaPipe 會帶入 NumPy）")
    # 以「次」為單位切分 train/val，避免同一次動作的視窗同時出現在兩邊造成洩漏。
    import random as _random
    from rehab_records.temporal_model import MOVEMENTS, windows_from_rep
    rng_data = _random.Random(seed)
    train_samples, val_samples = [], []
    for movement in MOVEMENTS:
        for rep_index in range(reps_per_movement):
            angles, phases = synthetic_rep(rng_data, movement)
            angles = [None if rng_data.random() < 0.02 else a for a in angles]
            target = val_samples if rep_index % 5 == 4 else train_samples
            target.extend(windows_from_rep(angles, phases, movement))
    rng_data.shuffle(train_samples)
    rng_data.shuffle(val_samples)
    samples = train_samples + val_samples
    meta = {
        "kind": "synthetic_theoretical_simulation",
        "is_real_human_data": False,
        "seed": seed,
        "reps_per_movement": reps_per_movement,
        "movements": list(MOVEMENTS),
        "window": WINDOW,
        "phases": list(PHASES),
        "samples": len(samples),
        "split_method": "by_rep_80_20",
    }
    X_train = np.array([s[0] for s in train_samples], dtype=np.float64)
    y_train = np.array([s[1] for s in train_samples], dtype=np.int64)
    X_val = np.array([s[0] for s in val_samples], dtype=np.float64)
    y_val = np.array([s[1] for s in val_samples], dtype=np.int64)

    rng = np.random.default_rng(seed)
    params = _init_params(rng)
    m_adam = {k: np.zeros_like(v) for k, v in params.items()}
    v_adam = {k: np.zeros_like(v) for k, v in params.items()}
    history = []
    step = 0
    for epoch in range(1, epochs + 1):
        order = rng.permutation(len(X_train))
        epoch_loss, seen = 0.0, 0
        for start in range(0, len(order), BATCH):
            idx = order[start:start + BATCH]
            xb, yb = X_train[idx], y_train[idx]
            probs, cache = _forward(params, xb)
            epoch_loss += float(-np.log(np.maximum(probs[np.arange(len(idx)), yb], 1e-12)).sum())
            seen += len(idx)
            grads = _backward(params, xb, yb, probs, cache)
            step += 1
            for k in params:
                g = np.clip(grads[k], -5.0, 5.0)
                m_adam[k] = 0.9 * m_adam[k] + 0.1 * g
                v_adam[k] = 0.999 * v_adam[k] + 0.001 * g ** 2
                m_hat = m_adam[k] / (1 - 0.9 ** step)
                v_hat = v_adam[k] / (1 - 0.999 ** step)
                params[k] -= LR * m_hat / (np.sqrt(v_hat) + 1e-8)
        record = {
            "epoch": epoch,
            "train_loss": round(epoch_loss / seen, 4),
            "train_accuracy": round(_accuracy(params, X_train, y_train), 4),
            "val_accuracy": round(_accuracy(params, X_val, y_val), 4),
        }
        history.append(record)
        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            log(f"epoch {epoch:2d} loss={record['train_loss']:.4f} "
                f"train_acc={record['train_accuracy']:.4f} val_acc={record['val_accuracy']:.4f}")

    # 驗證集 confusion matrix 與規則 baseline 對照
    probs, _ = _forward(params, X_val)
    pred = probs.argmax(axis=1)
    confusion = [[int(((y_val == i) & (pred == j)).sum()) for j in range(len(PHASES))]
                 for i in range(len(PHASES))]
    rule_correct = 0
    for features, label in val_samples:
        if PHASES.index(rule_baseline_phase(features)) == label:
            rule_correct += 1
    metrics = {
        "model_version": MODEL_VERSION,
        "data": meta,
        "split": {"train": int(len(X_train)), "val": int(len(X_val))},
        "hyperparameters": {"hidden": HIDDEN, "epochs": epochs, "batch": BATCH,
                            "learning_rate": LR, "optimizer": "Adam", "window": WINDOW},
        "history": history,
        "final": history[-1],
        "val_confusion_matrix": {"labels": list(PHASES), "matrix": confusion},
        "rule_baseline_val_accuracy": round(rule_correct / len(val_samples), 4),
        "disclaimer": "訓練資料為理論模擬合成角度序列，非真人資料；指標不代表真人準確率或臨床效度。",
    }
    weights = {k: v.tolist() for k, v in params.items()}
    return weights, metrics


def write_outputs(weights, metrics, root="."):
    root = Path(root)
    weights_path = root / ".models" / "temporal-gru" / "weights.json"
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(json.dumps(
        {"model_version": MODEL_VERSION, "weights": weights}), encoding="utf-8")
    report_dir = root / "Ｂ研究區" / "jerry-yu-abyss"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "2026-12-18_時序模型訓練數據.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    final = metrics["final"]
    lines = [
        "# 時序模型訓練報告（理論模擬合成資料）",
        "",
        "> 誠實聲明：訓練資料為理論模擬合成角度序列（synthetic），非真人資料；",
        "> 以下指標只證明 GRU 能學會合成資料的階段結構，不代表真人準確率或臨床效度。",
        "> 真人驗證、治療師回饋：**未驗證**。",
        "",
        f"- 模型：GRU（hidden={metrics['hyperparameters']['hidden']}），版本 {MODEL_VERSION}",
        f"- 資料：三動作各 {metrics['data']['reps_per_movement']} 次理論模擬動作，"
        f"滑動視窗 {metrics['data']['window']} 幀，共 {metrics['data']['samples']} 筆樣本",
        f"- 切分：train {metrics['split']['train']}／val {metrics['split']['val']}",
        f"- 訓練：{metrics['hyperparameters']['epochs']} epochs，Adam，lr={LR}，batch={BATCH}",
        f"- 最終 train loss {final['train_loss']}，train accuracy {final['train_accuracy']}，"
        f"val accuracy {final['val_accuracy']}",
        f"- 規則 baseline val accuracy {metrics['rule_baseline_val_accuracy']}",
        "",
        "## 驗證集 confusion matrix（列=真實階段，欄=預測階段）",
        "",
        "| | " + " | ".join(PHASES) + " |",
        "|---|---|---|---|---|",
    ]
    for label, row in zip(PHASES, metrics["val_confusion_matrix"]["matrix"]):
        lines.append(f"| {label} | " + " | ".join(str(v) for v in row) + " |")
    lines += ["", "## Loss／Accuracy 曲線數據", "",
              "| epoch | train loss | train acc | val acc |", "|---|---|---|---|"]
    for record in metrics["history"]:
        lines.append(f"| {record['epoch']} | {record['train_loss']} | "
                     f"{record['train_accuracy']} | {record['val_accuracy']} |")
    lines += ["", "權重依 codex.md 不提交 Git；執行 "
              "`python -m rehab_records.temporal_train` 可在本機重現訓練與權重。", ""]
    report_path = report_dir / "2026-12-18_時序模型訓練報告.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return weights_path, report_path


def demo(weights_path):
    import random
    from rehab_records.temporal_model import TemporalGRU
    model = TemporalGRU.load(weights_path)
    rng = random.Random(7)
    print("=== Demo：理論模擬合成動作階段分類（非真人資料）===")
    for movement in ("knee_extension", "elbow_flexion", "trunk_lateral"):
        angles, phases = synthetic_rep(rng, movement, amplitude=0.85)
        shown = []
        for end in range(WINDOW, len(angles) + 1, 8):
            phase, conf = classify_angle_window(model, angles[end - WINDOW:end], movement)
            shown.append(f"{phase}({conf:.2f})")
        print(movement, "→", " → ".join(shown))
    print("\n=== 適應性個人化幅度建議（輔助、非診斷）===")
    history = [0.62, 0.66, 0.64, 0.70, 0.68, 0.72, 0.69, 0.71]
    print(adaptive_target(history, "knee_extension")["suggestion"])


def main():
    parser = argparse.ArgumentParser(description="訓練 GRU 動作階段分類模型（合成資料）")
    parser.add_argument("--demo", action="store_true", help="訓練後示範推論與個人化建議")
    parser.add_argument("--epochs", type=int, default=EPOCHS)
    args = parser.parse_args()
    weights, metrics = train(epochs=args.epochs)
    weights_path, report_path = write_outputs(weights, metrics)
    print(f"權重：{weights_path}（不提交 Git）")
    print(f"報告：{report_path}")
    if args.demo:
        demo(weights_path)


if __name__ == "__main__":
    main()
