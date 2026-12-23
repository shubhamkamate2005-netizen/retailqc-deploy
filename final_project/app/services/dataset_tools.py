"""
Dataset helpers.

    python -m app.services.dataset_tools demo                      # synthetic dataset to test the pipeline
    python -m app.services.dataset_tools split --src raw --dst dataset
    python -m app.services.dataset_tools check --data dataset

Layout produced / expected:
    dataset/train/{good,defective}/*.jpg
    dataset/val/{good,defective}/*.jpg
    dataset/test/{good,defective}/*.jpg
"""
import argparse
import os
import random
import shutil

import cv2
import numpy as np

IMG_SIZE = (224, 224)
CLASS_NAMES = ["good", "defective"]
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


def synthetic_image(rng, defective):
    """Draw a simple 'product' on a plain background; defective ones get scratches and a dent."""
    h, w = IMG_SIZE
    base = rng.integers(70, 200, size=3).astype("float32")
    gradient = np.linspace(0.85, 1.1, w, dtype="float32")[None, :, None]
    img = np.clip(np.ones((h, w, 3), dtype="float32") * base * gradient, 0, 255).astype("uint8")

    x1, y1 = int(rng.integers(30, 60)), int(rng.integers(30, 60))
    x2, y2 = int(rng.integers(164, 194)), int(rng.integers(164, 194))
    body = tuple(int(c) for c in rng.integers(20, 235, size=3))
    cv2.rectangle(img, (x1, y1), (x2, y2), body, -1)
    cv2.rectangle(img, (x1, y1), (x2, y2), (240, 240, 240), 2)

    if defective:
        for _ in range(int(rng.integers(2, 6))):
            p1 = (int(rng.integers(x1, x2)), int(rng.integers(y1, y2)))
            p2 = (int(rng.integers(x1, x2)), int(rng.integers(y1, y2)))
            shade = int(rng.choice([15, 245]))
            cv2.line(img, p1, p2, (shade, shade, shade), int(rng.integers(1, 4)))
        overlay = img.copy()
        center = (int(rng.integers(x1 + 10, x2 - 10)), int(rng.integers(y1 + 10, y2 - 10)))
        axes = (int(rng.integers(8, 24)), int(rng.integers(8, 24)))
        cv2.ellipse(overlay, center, axes, int(rng.integers(0, 180)), 0, 360, (10, 10, 10), -1)
        img = cv2.addWeighted(overlay, 0.65, img, 0.35, 0)

    noise = rng.normal(0, 5, img.shape)
    return np.clip(img.astype("float32") + noise, 0, 255).astype("uint8")


def list_images(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(
        os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(IMAGE_EXTS)
    )


def make_demo(dst="dataset", train=150, val=30, test=30, seed=7):
    """Write a synthetic dataset. It only proves the pipeline works; it says nothing about real photos."""
    from PIL import Image

    rng = np.random.default_rng(seed)
    for split, n in (("train", train), ("val", val), ("test", test)):
        for label, name in enumerate(CLASS_NAMES):
            folder = os.path.join(dst, split, name)
            os.makedirs(folder, exist_ok=True)
            for i in range(n):
                Image.fromarray(synthetic_image(rng, bool(label))).save(
                    os.path.join(folder, f"{name}_{i:04d}.png")
                )
    print(f"Synthetic demo dataset written to {os.path.abspath(dst)}")
    print("Reminder: results on this data only test the pipeline. Use real photos for real results.")


def split_dataset(src, dst="dataset", val=0.15, test=0.15, seed=42):
    """Copy src/good and src/defective into dst/{train,val,test}/... with a random split."""
    rnd = random.Random(seed)
    for name in CLASS_NAMES:
        files = list_images(os.path.join(src, name))
        if not files:
            raise FileNotFoundError(f"No images found in {os.path.join(src, name)}")
        rnd.shuffle(files)
        n_test, n_val = int(len(files) * test), int(len(files) * val)
        parts = {"test": files[:n_test], "val": files[n_test:n_test + n_val], "train": files[n_test + n_val:]}
        for split, items in parts.items():
            folder = os.path.join(dst, split, name)
            os.makedirs(folder, exist_ok=True)
            for f in items:
                shutil.copy2(f, os.path.join(folder, os.path.basename(f)))
        print(f"{name:10s} train {len(parts['train']):5d}  val {len(parts['val']):5d}  test {len(parts['test']):5d}")
    print(f"Dataset ready in {os.path.abspath(dst)}")


def check_dataset(data):
    ok = True
    print(f"Dataset: {os.path.abspath(data)}")
    for split in ("train", "val", "test"):
        counts = [len(list_images(os.path.join(data, split, n))) for n in CLASS_NAMES]
        flag = ""
        if sum(counts) == 0:
            flag, ok = "  <- missing", False if split == "train" else ok
        elif min(counts) < 20:
            flag = "  <- very few images, results will be unreliable"
        elif max(counts) > 3 * max(min(counts), 1):
            flag = "  <- imbalanced (training uses class weights)"
        print(f"  {split:6s} good {counts[0]:5d}   defective {counts[1]:5d}{flag}")
    return ok


def main():
    parser = argparse.ArgumentParser(description="RetailQC dataset helpers")
    sub = parser.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("--dst", default="dataset")
    s = sub.add_parser("split"); s.add_argument("--src", required=True); s.add_argument("--dst", default="dataset")
    s.add_argument("--val", type=float, default=0.15); s.add_argument("--test", type=float, default=0.15)
    c = sub.add_parser("check"); c.add_argument("--data", default="dataset")
    args = parser.parse_args()
    if args.cmd == "demo":
        make_demo(args.dst)
    elif args.cmd == "split":
        split_dataset(args.src, args.dst, args.val, args.test)
    else:
        check_dataset(args.data)


if __name__ == "__main__":
    main()
