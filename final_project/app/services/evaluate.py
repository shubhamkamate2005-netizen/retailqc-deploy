"""
Measure the trained CNN on the held-out test images.

    python -m app.services.evaluate --data dataset

Writes to reports/:  metrics.json, confusion_matrix.png, roc_curve.png, evaluation_report.md
Positive class = Defective. Needs dataset/test/{good,defective}/ (or dataset/{good,defective}/).
"""
import argparse
import json
import os
import time

import numpy as np
from PIL import Image

from app.services.dataset_tools import CLASS_NAMES, list_images
from config import Config


def collect(data_dir):
    """Return (paths, labels) from data_dir/test (preferred) or data_dir itself."""
    root = os.path.join(data_dir, "test") if os.path.isdir(os.path.join(data_dir, "test")) else data_dir
    paths, labels = [], []
    for label, name in enumerate(CLASS_NAMES):
        files = list_images(os.path.join(root, name))
        paths += files
        labels += [label] * len(files)
    if not paths:
        raise FileNotFoundError(f"No test images found under {root}/good and {root}/defective")
    return paths, np.array(labels)


def roc_auc(y_true, scores):
    """Area under the ROC curve (rank / Mann-Whitney method, ties averaged)."""
    y_true, scores = np.asarray(y_true), np.asarray(scores, dtype="float64")
    n_pos, n_neg = int((y_true == 1).sum()), int((y_true == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return None
    order = np.argsort(scores, kind="mergesort")
    ranks = np.empty(len(scores))
    sorted_scores = scores[order]
    i = 0
    while i < len(scores):
        j = i
        while j + 1 < len(scores) and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    u = ranks[y_true == 1].sum() - n_pos * (n_pos + 1) / 2.0
    return float(u / (n_pos * n_neg))


def roc_points(y_true, scores):
    y_true, scores = np.asarray(y_true), np.asarray(scores, dtype="float64")
    order = np.argsort(-scores, kind="mergesort")
    y = y_true[order]
    tps, fps = np.cumsum(y == 1), np.cumsum(y == 0)
    tpr = np.r_[0.0, tps / max(tps[-1], 1)]
    fpr = np.r_[0.0, fps / max(fps[-1], 1)]
    return fpr, tpr


def compute_metrics(y_true, y_pred, y_score=None):
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    tn = int(((y_true == 0) & (y_pred == 0)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    n = tp + tn + fp + fn
    div = lambda a, b: float(a / b) if b else 0.0
    precision, recall = div(tp, tp + fp), div(tp, tp + fn)
    return {
        "samples": n,
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "accuracy": div(tp + tn, n),
        "precision": precision,
        "recall": recall,
        "specificity": div(tn, tn + fp),
        "f1": div(2 * precision * recall, precision + recall),
        "roc_auc": roc_auc(y_true, y_score) if y_score is not None else None,
    }


def plot_confusion(cm, path, title="Confusion matrix"):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cm = np.asarray(cm)
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    ax.imshow(cm, cmap="Blues")
    labels = ["Good", "Defective"]
    ax.set_xticks([0, 1], labels); ax.set_yticks([0, 1], labels)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual"); ax.set_title(title)
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, str(v), ha="center", va="center", fontsize=16,
                color="white" if v > cm.max() / 2 else "black")
    fig.tight_layout(); fig.savefig(path, dpi=160); plt.close(fig)


def plot_roc(y_true, scores, auc, path, title="ROC curve"):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fpr, tpr = roc_points(y_true, scores)
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    ax.plot(fpr, tpr, linewidth=2, label=f"AUC = {auc:.3f}" if auc is not None else "ROC")
    ax.plot([0, 1], [0, 1], "--", color="grey")
    ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate"); ax.set_title(title)
    ax.grid(alpha=0.3); ax.legend(loc="lower right")
    fig.tight_layout(); fig.savefig(path, dpi=160); plt.close(fig)


def predict_folder(paths, batch_size=32):
    """Run the saved CNN on all images. Returns (defective_scores, avg_ms_per_image)."""
    from app.services.predictor import QualityPredictor

    model = QualityPredictor.load_model()
    scores, elapsed = [], 0.0
    for start in range(0, len(paths), batch_size):
        batch = np.concatenate([QualityPredictor.preprocess(p) for p in paths[start:start + batch_size]])
        t = time.perf_counter()
        out = np.asarray(model.predict(batch, verbose=0))
        elapsed += time.perf_counter() - t
        scores += [float(row[-1]) if row.size > 1 else float(row[0]) for row in out.reshape(len(batch), -1)]
    return np.array(scores), elapsed / len(paths) * 1000.0


def evaluate(data_dir, out_dir=None):
    out_dir = out_dir or Config.REPORTS_DIR
    os.makedirs(out_dir, exist_ok=True)
    paths, y_true = collect(data_dir)
    scores, ms = predict_folder(paths)
    y_pred = (scores >= 0.5).astype(int)
    m = compute_metrics(y_true, y_pred, scores)
    m.update({"avg_ms_per_image": round(ms, 2), "model": os.path.basename(Config.MODEL_PATH)})

    wrong = [os.path.relpath(p, data_dir) for p, t, q in zip(paths, y_true, y_pred) if t != q]
    m["misclassified"] = wrong
    with open(os.path.join(out_dir, "metrics.json"), "w") as f:
        json.dump(m, f, indent=2)
    plot_confusion(m["confusion_matrix"], os.path.join(out_dir, "confusion_matrix.png"))
    if m["roc_auc"] is not None:
        plot_roc(y_true, scores, m["roc_auc"], os.path.join(out_dir, "roc_curve.png"))

    (tn, fp), (fn, tp) = m["confusion_matrix"]
    md = [
        "# CNN evaluation report", "",
        f"Test images: {m['samples']} (good {int((y_true == 0).sum())}, defective {int((y_true == 1).sum())}). "
        "Positive class = Defective.", "",
        "| Metric | Value |", "|---|---|",
        f"| Accuracy | {m['accuracy']:.4f} |", f"| Precision | {m['precision']:.4f} |",
        f"| Recall (sensitivity) | {m['recall']:.4f} |", f"| Specificity | {m['specificity']:.4f} |",
        f"| F1 score | {m['f1']:.4f} |",
        f"| ROC AUC | {m['roc_auc']:.4f} |" if m["roc_auc"] is not None else "| ROC AUC | n/a |",
        f"| Average time per image | {m['avg_ms_per_image']} ms |", "",
        "| | Predicted Good | Predicted Defective |", "|---|---|---|",
        f"| **Actual Good** | {tn} | {fp} |", f"| **Actual Defective** | {fn} | {tp} |", "",
        "![Confusion matrix](confusion_matrix.png)", "",
        f"Misclassified images ({len(wrong)}):", "",
    ] + [f"- {w}" for w in wrong[:50]]
    with open(os.path.join(out_dir, "evaluation_report.md"), "w") as f:
        f.write("\n".join(md) + "\n")

    print(f"\nAccuracy {m['accuracy']:.3f}  Precision {m['precision']:.3f}  Recall {m['recall']:.3f}  "
          f"F1 {m['f1']:.3f}  AUC {m['roc_auc'] if m['roc_auc'] is None else round(m['roc_auc'], 3)}")
    print(f"Confusion matrix [[TN, FP], [FN, TP]] = {m['confusion_matrix']}")
    print(f"Reports written to {out_dir}")
    return m


def main():
    parser = argparse.ArgumentParser(description="Evaluate the trained CNN on the test set.")
    parser.add_argument("--data", default="dataset")
    args = parser.parse_args()
    evaluate(args.data)


if __name__ == "__main__":
    main()
