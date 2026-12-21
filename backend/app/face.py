"""Local pilot only. Pose checks cannot establish presentation attack resistance."""

import base64
import hashlib
import io
import os
import threading
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import settings

MODELS = {
    "face_detection_yunet_2023mar.onnx": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface_2021dec.onnx": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}
_lock = threading.Lock()


def cipher():
    key = base64.b64decode(settings.face_template_key, validate=True)
    if len(key) != 32:
        raise ValueError("Expected a dedicated 32-byte FACE_TEMPLATE_KEY")
    return AESGCM(key)


@lru_cache(maxsize=1)
def models(directory):
    import cv2

    paths = []
    for name, digest in MODELS.items():
        path = Path(directory) / name
        if not directory or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Check FACE_MODEL_DIR and model digests")
        paths.append(str(path))
    return cv2.FaceDetectorYN.create(paths[0], "", (320, 320), 0.85, 0.3, 100), cv2.FaceRecognizerSF.create(
        paths[1], ""
    )


def validate_setup():
    if settings.environment == "production":
        raise RuntimeError("Face pilot disabled in production")
    cipher()
    models(settings.face_model_dir)


def extract(encoded, pose):
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["JPEG"]) as image:
        if min(image.size) < 240 or max(image.size) > 1280:
            raise ValueError
        frame = cv2.cvtColor(np.asarray(ImageOps.exif_transpose(image).convert("RGB")), cv2.COLOR_RGB2BGR)
    detector, recognizer = models(settings.face_model_dir)
    detector.setInputSize((frame.shape[1], frame.shape[0]))
    _, faces = detector.detect(frame)
    if faces is None or len(faces) != 1:
        raise ValueError
    face = faces[0]
    x, y, w, h = face[:4]
    if min(w, h) < 105 or min(x, y) < 0 or x + w > frame.shape[1] or y + h > frame.shape[0]:
        raise ValueError
    eyes = face[6] - face[4]
    if eyes < 32 or abs(face[7] - face[5]) > eyes * 0.25:
        raise ValueError
    offset = (face[8] - (face[4] + face[6]) / 2) / eyes
    # Anatomical left in an unmirrored front camera still moves to image right.
    if not {"center": abs(offset) < 0.14, "left": offset > 0.20, "right": offset < -0.20}[pose]:
        raise ValueError
    crop = recognizer.alignCrop(frame, face)
    if cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() < 35:
        raise ValueError
    feature = recognizer.feature(crop).flatten()
    norm = np.linalg.norm(feature)
    if feature.size != 128 or not np.isfinite(norm) or norm <= 0:
        raise ValueError
    return (feature / norm).astype("<f4")


def evaluate(frames, poses, student_id, consent_id, review_id, stored):
    import numpy as np

    aad = f"sface-2021dec:{student_id}:{consent_id}:{review_id}".encode()
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Busy")
    try:
        vectors = [extract(frame, pose) for frame, pose in zip(frames, poses, strict=True)]
    finally:
        _lock.release()
    reference = (
        vectors[0]
        if stored is None
        else np.frombuffer(cipher().decrypt(stored[:12], stored[12:], aad), dtype="<f4")
    )
    if len(set(frames)) != 3 or not all(float(v @ reference) >= 0.50 for v in vectors):
        raise ValueError
    if stored is None:
        nonce = os.urandom(12)
        return nonce + cipher().encrypt(nonce, reference.tobytes(), aad)
    return None
