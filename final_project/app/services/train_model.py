"""
Build and train the CNN quality classifier.

    python -m app.services.train_model                                  # quick demo model (synthetic data)
    python -m app.services.train_model --data dataset                   # small CNN on real photos
    python -m app.services.train_model --data dataset --backbone mobilenet --fine-tune   # best accuracy

Dataset layout (see dataset_tools.py):  dataset/{train,val,test}/{good,defective}/*.jpg
A single folder dataset/{good,defective}/ also works (20% is held out for validation).

Labels: 0 = good, 1 = defective. Inputs are 224x224 RGB scaled to 0..1 (the model rescales internally).
The model sees VISIBLE external damage only. It cannot judge internal circuitry or connections.
"""
import argparse
import json
import os

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np
import tensorflow as tf

from app.services.dataset_tools import CLASS_NAMES, IMG_SIZE, list_images, synthetic_image
from config import Config

_synthetic_image = synthetic_image  # kept for older scripts


def build_model(backbone="simple"):
    """'simple' = small 3-block CNN (no downloads). 'mobilenet' = MobileNetV2 transfer learning."""
    if backbone == "mobilenet":
        base = tf.keras.applications.MobileNetV2(input_shape=IMG_SIZE + (3,), include_top=False, weights="imagenet")
        base.trainable = False
        inputs = tf.keras.Input(shape=IMG_SIZE + (3,))
        x = tf.keras.layers.RandomFlip("horizontal")(inputs)
        x = tf.keras.layers.RandomRotation(0.08)(x)
        x = tf.keras.layers.Rescaling(2.0, offset=-1.0)(x)  # 0..1 -> -1..1 as MobileNetV2 expects
        x = base(x, training=False)
        x = tf.keras.layers.GlobalAveragePooling2D()(x)
        x = tf.keras.layers.Dropout(0.3)(x)
        outputs = tf.keras.layers.Dense(2, activation="softmax")(x)
        model = tf.keras.Model(inputs, outputs)
        lr = 1e-3
    else:
        model = tf.keras.Sequential(
            [
                tf.keras.layers.Input(shape=(224, 224, 3)),
                tf.keras.layers.Conv2D(32, 3, activation="relu"),
                tf.keras.layers.MaxPooling2D(),
                tf.keras.layers.Conv2D(64, 3, activation="relu"),
                tf.keras.layers.MaxPooling2D(),
                tf.keras.layers.Conv2D(128, 3, activation="relu"),
                tf.keras.layers.MaxPooling2D(),
                tf.keras.layers.Flatten(),
                tf.keras.layers.Dense(128, activation="relu"),
                tf.keras.layers.Dropout(0.5),
                tf.keras.layers.Dense(2, activation="softmax"),
            ]
        )
        lr = 1e-3
    model.compile(
        optimizer=tf.keras.optimizers.Adam(lr),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )
    return model


def _save_history(history, tag=""):
    """Write training curves (PNG) and raw numbers (JSON) to reports/."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(Config.REPORTS_DIR, exist_ok=True)
    data = {k: [float(v) for v in vals] for k, vals in history.history.items()}
    with open(os.path.join(Config.REPORTS_DIR, f"training_history{tag}.json"), "w") as f:
        json.dump(data, f, indent=2)

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, key, title in ((axes[0], "loss", "Loss"), (axes[1], "accuracy", "Accuracy")):
        ax.plot(data.get(key, []), label="train", linewidth=2)
        if f"val_{key}" in data:
            ax.plot(data[f"val_{key}"], label="validation", linewidth=2)
        ax.set_title(title); ax.set_xlabel("Epoch"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout()
    out = os.path.join(Config.REPORTS_DIR, f"training_curves{tag}.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Training curves saved to {out}")


def _count_split(folder):
    return [len(list_images(os.path.join(folder, name))) for name in CLASS_NAMES]


def _class_weights(counts):
    total = float(sum(counts))
    return {i: total / (len(counts) * max(c, 1)) for i, c in enumerate(counts)}


def train_dummy(samples=500, epochs=10, seed=42):
    """Train on synthetic data so the web app runs out of the box (demonstration only)."""
    rng = np.random.default_rng(seed)
    labels = np.array([0, 1] * (samples // 2), dtype="int32")
    rng.shuffle(labels)
    images = np.stack([synthetic_image(rng, bool(y)) for y in labels]).astype("float32") / 255.0

    model = build_model("simple")
    history = model.fit(images, labels, epochs=epochs, batch_size=16, validation_split=0.2, verbose=2)
    _save_history(history, "_demo")

    os.makedirs(os.path.dirname(Config.MODEL_PATH), exist_ok=True)
    model.save(Config.MODEL_PATH)
    print(f"\nDemo model saved to: {Config.MODEL_PATH}")
    print("NOTE: trained on SYNTHETIC data, so it is for demonstration only.")
    print("For real results train on photos (MVTec AD, NEU-DET or your own):")
    print("  python -m app.services.train_model --data dataset --backbone mobilenet --fine-tune")
    return model


def train_from_directory(data_dir, epochs=15, batch_size=32, backbone="simple", fine_tune=False):
    """Train on real photos and save the model used by the web app."""
    train_dir, val_dir = os.path.join(data_dir, "train"), os.path.join(data_dir, "val")
    common = dict(image_size=IMG_SIZE, batch_size=batch_size, class_names=CLASS_NAMES, label_mode="int")

    if os.path.isdir(train_dir) and os.path.isdir(val_dir):
        counts = _count_split(train_dir)
        train_ds = tf.keras.utils.image_dataset_from_directory(train_dir, shuffle=True, seed=123, **common)
        val_ds = tf.keras.utils.image_dataset_from_directory(val_dir, shuffle=False, **common)
    else:
        for name in CLASS_NAMES:
            if not os.path.isdir(os.path.join(data_dir, name)):
                raise FileNotFoundError(
                    f"Expected {os.path.join(data_dir, name)} (or a dataset with train/ and val/ folders)."
                )
        counts = [int(c * 0.8) for c in _count_split(data_dir)]
        train_ds = tf.keras.utils.image_dataset_from_directory(
            data_dir, validation_split=0.2, subset="training", seed=123, **common)
        val_ds = tf.keras.utils.image_dataset_from_directory(
            data_dir, validation_split=0.2, subset="validation", seed=123, **common)

    if sum(counts) == 0:
        raise FileNotFoundError("No training images were found. Check the dataset folder.")
    weights = _class_weights(counts)
    print(f"Training images  good: {counts[0]}  defective: {counts[1]}   class weights: {weights}")

    def scale(x, y):
        return tf.cast(x, tf.float32) / 255.0, y  # same 0..1 scaling as the predictor

    train_ds = train_ds.map(scale).prefetch(tf.data.AUTOTUNE)
    val_ds = val_ds.map(scale).prefetch(tf.data.AUTOTUNE)

    model = build_model(backbone)
    callbacks = [
        tf.keras.callbacks.EarlyStopping(patience=4, restore_best_weights=True, monitor="val_loss"),
        tf.keras.callbacks.ReduceLROnPlateau(patience=2, factor=0.5, min_lr=1e-6, monitor="val_loss"),
    ]
    history = model.fit(train_ds, validation_data=val_ds, epochs=epochs, class_weight=weights,
                        callbacks=callbacks, verbose=2)

    if backbone == "mobilenet" and fine_tune:
        print("\nFine-tuning the top of MobileNetV2 ...")
        base = next(l for l in model.layers if isinstance(l, tf.keras.Model))
        base.trainable = True
        for layer in base.layers[:-30]:
            layer.trainable = False
        model.compile(optimizer=tf.keras.optimizers.Adam(1e-5),
                      loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        history = model.fit(train_ds, validation_data=val_ds, epochs=max(epochs // 2, 3),
                            class_weight=weights, callbacks=callbacks, verbose=2)

    _save_history(history)
    os.makedirs(os.path.dirname(Config.MODEL_PATH), exist_ok=True)
    model.save(Config.MODEL_PATH)
    print(f"\nModel saved to: {Config.MODEL_PATH}")
    print(f"Next: python -m app.services.evaluate --data {data_dir}")
    return model


def main():
    parser = argparse.ArgumentParser(description="Train the RetailQC CNN.")
    parser.add_argument("--data", help="Dataset folder (see the top of this file for the layout)")
    parser.add_argument("--epochs", type=int, default=None)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--backbone", choices=["simple", "mobilenet"], default="simple")
    parser.add_argument("--fine-tune", action="store_true", help="mobilenet only: unfreeze the top layers")
    args = parser.parse_args()

    if args.data:
        train_from_directory(args.data, epochs=args.epochs or 15, batch_size=args.batch,
                             backbone=args.backbone, fine_tune=args.fine_tune)
    else:
        train_dummy(epochs=args.epochs or 10)


if __name__ == "__main__":
    main()
