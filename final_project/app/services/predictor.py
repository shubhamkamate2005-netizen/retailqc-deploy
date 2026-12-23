"""
Deep learning inference service.

SCOPE: the model inspects ONLY visible, external physical or electrical damage
(dents, scratches, cracks, broken parts, burn marks). It does NOT inspect internal
circuitry, solder joints, wiring or any connection that is not visible in the photo.
"""
import os
import threading
import time

import numpy as np
from flask import current_app, has_app_context
from PIL import Image

from config import Config

IMG_SIZE = (224, 224)
CLASS_NAMES = ("Good", "Defective")  # softmax order: index 0 = Good, index 1 = Defective


class QualityPredictor:
    _lock = threading.Lock()
    _model = None
    _loaded_path = None
    _loaded_mtime = None

    @classmethod
    def _model_path(cls):
        if has_app_context():
            return current_app.config.get("MODEL_PATH", Config.MODEL_PATH)
        return Config.MODEL_PATH

    @classmethod
    def load_model(cls):
        """Load the Keras model once and cache it. Reloads if the file was retrained."""
        path = cls._model_path()
        if not os.path.exists(path):
            raise FileNotFoundError(
                f"Model file not found at {path}. "
                "Run `python -m app.services.train_model` to create the demo model."
            )
        mtime = os.path.getmtime(path)
        with cls._lock:
            if cls._model is None or cls._loaded_path != path or cls._loaded_mtime != mtime:
                import tensorflow as tf  # imported lazily so the web app starts fast

                cls._model = tf.keras.models.load_model(path, compile=False)
                cls._loaded_path = path
                cls._loaded_mtime = mtime
        return cls._model

    @staticmethod
    def preprocess(image_path):
        """Open, convert to RGB, resize to 224x224, scale to 0..1, add batch dimension."""
        with Image.open(image_path) as img:
            img = img.convert("RGB").resize(IMG_SIZE, Image.Resampling.BILINEAR)
            arr = np.asarray(img, dtype="float32") / 255.0
        return np.expand_dims(arr, axis=0)  # (1, 224, 224, 3)

    @staticmethod
    def _scores(raw_output):
        """Return (good_score, defective_score) from a sigmoid or 2-class softmax output."""
        out = np.asarray(raw_output, dtype="float64").reshape(-1)
        if out.size == 1:  # single sigmoid unit = P(defective)
            defective = float(out[0])
            good = 1.0 - defective
        elif out.size == 2:  # softmax [Good, Defective]
            good, defective = float(out[0]), float(out[1])
            total = good + defective
            if total > 0 and abs(total - 1.0) > 1e-3:
                good, defective = good / total, defective / total
        else:
            raise ValueError(f"Unsupported model output with {out.size} values.")
        defective = min(max(defective, 0.0), 1.0)
        good = min(max(good, 0.0), 1.0)
        return good, defective

    @staticmethod
    def _defect_type(prediction, confidence):
        if prediction == "Good":
            return "None"
        if confidence > 0.90:
            return "Severe Physical/Electric Damage"
        if confidence > 0.75:
            return "Moderate Physical Damage"
        return "Minor Visible Defect"

    @classmethod
    def predict(cls, image_path):
        """Pick the engine from PREDICTOR_BACKEND in .env: 'gemini' (default) or 'cnn'."""
        backend = (current_app.config.get("PREDICTOR_BACKEND", "gemini") if has_app_context() else "gemini")
        if backend == "cnn":
            return cls.predict_cnn(image_path)
        from app.services import gemini_service  # imported here to keep the CNN path light

        return gemini_service.predict(image_path)

    @classmethod
    def predict_cnn(cls, image_path):
        model = cls.load_model()
        batch = cls.preprocess(image_path)
        raw = model.predict(batch, verbose=0)
        good, defective = cls._scores(raw)

        prediction = "Defective" if defective >= 0.5 else "Good"
        confidence = defective if prediction == "Defective" else good

        return {
            "prediction": prediction,
            "confidence": float(confidence),  # 0..1
            "defect_type": cls._defect_type(prediction, confidence),
            "good_score": round(good * 100, 2),
            "defective_score": round(defective * 100, 2),
            "explanation": "",
            "source": "Local CNN",
        }

    @classmethod
    def heatmap(cls, image_path, out_path, class_index=1):
        """
        Grad-CAM: paint the regions that push the CNN toward 'Defective' (class_index 1) onto the photo.
        Works on the last 4-D feature map of the network. Returns True when the file was written.
        """
        import cv2
        import tensorflow as tf

        model = cls.load_model()
        batch = cls.preprocess(image_path)
        with tf.GradientTape() as tape:
            x = tf.convert_to_tensor(batch)
            feature_map = None
            for layer in model.layers:
                if layer.__class__.__name__ == "InputLayer":
                    continue
                x = layer(x, training=False)
                if len(x.shape) == 4:
                    feature_map = x
            if feature_map is None:
                return False
            score = x[:, class_index] if x.shape[-1] > 1 else x[:, 0]
        grads = tape.gradient(score, feature_map)
        if grads is None:
            return False
        weights = tf.reduce_mean(grads, axis=(1, 2))
        cam = tf.reduce_sum(feature_map * weights[:, None, None, :], axis=-1)[0]
        cam = tf.nn.relu(cam).numpy()
        peak = float(cam.max())
        cam = cam / peak if peak > 1e-8 else cam

        with Image.open(image_path) as img:
            photo = np.asarray(img.convert("RGB"), dtype="uint8")
        h, w = photo.shape[:2]
        cam = cv2.resize(cam, (w, h), interpolation=cv2.INTER_CUBIC)
        cam = np.clip(cam, 0.0, 1.0)
        colored = cv2.applyColorMap((cam * 255).astype("uint8"), cv2.COLORMAP_JET)
        colored = cv2.cvtColor(colored, cv2.COLOR_BGR2RGB)
        weight = (cam[..., None] * 0.55).astype("float32")  # only tint where the network looked
        blended = photo.astype("float32") * (1.0 - weight) + colored.astype("float32") * weight
        Image.fromarray(np.clip(blended, 0, 255).astype("uint8")).save(out_path, "JPEG", quality=88)
        return True

    @classmethod
    def cnn_check(cls, image_path, heatmap_path=None, precomputed=None):
        """Local CNN verdict (+ optional Grad-CAM heatmap file) as a small dict for the report."""
        started = time.perf_counter()
        result = precomputed or cls.predict_cnn(image_path)
        ms = None if precomputed else int(round((time.perf_counter() - started) * 1000))
        check = {
            "prediction": result["prediction"],
            "confidence": round(result["confidence"] * 100, 2),
            "good_score": result["good_score"],
            "defective_score": result["defective_score"],
            "ms": ms,
            "heatmap_file": None,
        }
        if heatmap_path:
            try:
                if cls.heatmap(image_path, heatmap_path):
                    check["heatmap_file"] = os.path.basename(heatmap_path)
            except Exception:  # a failed heatmap must never break the inspection
                if has_app_context():
                    current_app.logger.exception("Grad-CAM failed")
        return check
