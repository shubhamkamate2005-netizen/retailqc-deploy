"""
Compare the local CNN with Gemini on the SAME test photos.

    python -m app.services.benchmark --data dataset --limit 10 --delay 2

--limit = images per class (Gemini is slow and rate limited, so keep it small, e.g. 10 to 25).
Writes to reports/:  benchmark.csv, benchmark.md, benchmark.png
"""
import argparse
import csv
import os
import time

import numpy as np

from app.services import evaluate as ev
from app.services.dataset_tools import CLASS_NAMES, list_images
from app.services.gemini_service import GeminiError
from config import Config


def pick_images(data_dir, limit):
    root = os.path.join(data_dir, "test") if os.path.isdir(os.path.join(data_dir, "test")) else data_dir
    paths, labels = [], []
    for label, name in enumerate(CLASS_NAMES):
        files = list_images(os.path.join(root, name))[:limit]
        paths += files
        labels += [label] * len(files)
    if not paths:
        raise FileNotFoundError(f"No images found under {root}")
    return paths, np.array(labels)


def run(data_dir, limit=10, delay=2.0, out_dir=None):
    from app.services import gemini_service

    out_dir = out_dir or Config.REPORTS_DIR
    os.makedirs(out_dir, exist_ok=True)
    paths, y_true = pick_images(data_dir, limit)
    print(f"Comparing on {len(paths)} images ...")

    cnn_scores, cnn_ms = ev.predict_folder(paths)
    rows, failed = [], 0
    for i, (path, truth) in enumerate(zip(paths, y_true), start=1):
        t = time.perf_counter()
        try:
            g = gemini_service.predict(path)
            g_ms = (time.perf_counter() - t) * 1000.0
            g_label = 1 if g["prediction"] == "Defective" else 0
            g_score = g["defective_score"] / 100.0
        except GeminiError as exc:
            failed += 1
            print(f"  [{i}/{len(paths)}] Gemini failed: {exc}")
            g_label = g_score = g_ms = None
        rows.append({
            "image": os.path.relpath(path, data_dir), "truth": CLASS_NAMES[truth],
            "cnn": CLASS_NAMES[int(cnn_scores[i - 1] >= 0.5)], "cnn_defective_score": round(float(cnn_scores[i - 1]), 4),
            "gemini": None if g_label is None else CLASS_NAMES[g_label],
            "gemini_defective_score": None if g_score is None else round(g_score, 4),
            "gemini_ms": None if g_ms is None else round(g_ms),
        })
        print(f"  [{i}/{len(paths)}] truth={rows[-1]['truth']:9s} cnn={rows[-1]['cnn']:9s} gemini={rows[-1]['gemini']}")
        time.sleep(delay)

    with open(os.path.join(out_dir, "benchmark.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    ok = [i for i, r in enumerate(rows) if r["gemini"] is not None]  # fair comparison: images both models judged
    if not ok:
        raise SystemExit("Gemini returned no results. Check GEMINI_API_KEY and GEMINI_MODEL in .env.")
    yt = y_true[ok]
    cnn_m = ev.compute_metrics(yt, (cnn_scores[ok] >= 0.5).astype(int), cnn_scores[ok])
    gem_m = ev.compute_metrics(
        yt, [1 if rows[i]["gemini"] == "defective" else 0 for i in ok], [rows[i]["gemini_defective_score"] for i in ok])
    agree = float(np.mean([(rows[i]["gemini"] == rows[i]["cnn"]) for i in ok]))
    g_avg_ms = float(np.mean([rows[i]["gemini_ms"] for i in ok]))

    md = ["# CNN vs Gemini benchmark", "",
          f"Images compared: {len(ok)} (Gemini failed on {failed}). Positive class = Defective.", "",
          "| Metric | Local CNN | Gemini |", "|---|---|---|"]
    for key, label in (("accuracy", "Accuracy"), ("precision", "Precision"), ("recall", "Recall"),
                       ("specificity", "Specificity"), ("f1", "F1 score")):
        md.append(f"| {label} | {cnn_m[key]:.3f} | {gem_m[key]:.3f} |")
    md += [f"| Average time per image | {cnn_ms:.0f} ms | {g_avg_ms:.0f} ms |", "",
           f"The two models gave the same verdict on {agree * 100:.1f}% of the images.", ""]
    with open(os.path.join(out_dir, "benchmark.md"), "w") as f:
        f.write("\n".join(md))

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = ["Accuracy", "Precision", "Recall", "F1"]
    keys = ["accuracy", "precision", "recall", "f1"]
    x = np.arange(len(names)); width = 0.36
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(x - width / 2, [cnn_m[k] for k in keys], width, label="Local CNN")
    ax.bar(x + width / 2, [gem_m[k] for k in keys], width, label="Gemini")
    ax.set_xticks(x, names); ax.set_ylim(0, 1.05); ax.set_title("CNN vs Gemini on the same photos")
    ax.grid(axis="y", alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(out_dir, "benchmark.png"), dpi=160); plt.close(fig)

    print("\n" + "\n".join(md))
    print(f"Files written to {out_dir}")


def main():
    parser = argparse.ArgumentParser(description="Compare the local CNN with Gemini.")
    parser.add_argument("--data", default="dataset")
    parser.add_argument("--limit", type=int, default=10, help="images per class")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between Gemini calls")
    args = parser.parse_args()
    run(args.data, args.limit, args.delay)


if __name__ == "__main__":
    main()
