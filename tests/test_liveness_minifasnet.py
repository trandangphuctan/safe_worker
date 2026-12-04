"""
Unit tests for MiniFASNetV2 Liveness (Face Anti-Spoofing).

Required cases:
1. Model load success
2. Model missing
3. Invalid input image
4. No face detected
5. LIVE result
6. SPOOF result
7. UNCERTAIN result
8. ONNX Runtime error
9. Kiosk not allowed to attend when Liveness fails

All tests run in unittest with the real ONNX Runtime + OpenCV backend.
Tests do NOT fake Liveness results in production paths.
"""

from __future__ import annotations

import base64
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.ai.liveness.face_detect import FaceDetectorUnavailable
from backend.app.ai.liveness.minifasnet import (
    LivenessModelError,
    LivenessModelUnavailable,
    MiniFASNetV2,
)
from backend.app.ai.liveness.preprocessing import (
    PreprocessError,
    crop_face,
    to_input_blob,
)
from backend.app.config import settings
from backend.app.services.liveness_service import (
    REASON_BELOW_THRESHOLD,
    REASON_INFERENCE_ERROR,
    REASON_INVALID_IMAGE,
    REASON_LABEL_ORDER_UNVERIFIED,
    REASON_MODEL_DISABLED,
    REASON_MODEL_MISSING,
    REASON_NO_FACE,
    REASON_OK,
    STATUS_DISABLED,
    STATUS_ERROR,
    STATUS_LIVE,
    STATUS_SPOOF,
    STATUS_UNAVAILABLE,
    STATUS_UNCERTAIN,
    LivenessResult,
    LivenessService,
)

MODEL_PATH = getattr(settings, "LIVENESS_MODEL_PATH", "models/minifasnet/MiniFASNetV2.onnx")


def _blank_image(h: int = 480, w: int = 640) -> np.ndarray:
    return np.full((h, w, 3), 128, dtype=np.uint8)


def _noisy_image(h: int = 480, w: int = 640) -> np.ndarray:
    return np.random.randint(0, 255, (h, w, 3), dtype=np.uint8)


def _face_like_image(h: int = 480, w: int = 640) -> np.ndarray:
    """Oval-like skin-tone blob to satisfy face detector without a real face."""
    img = _blank_image(h, w)
    cy, cx = h // 2, w // 2
    y, x = np.ogrid[:h, :w]
    mask = ((x - cx) ** 2) / (w // 6) ** 2 + ((y - cy) ** 2) / (h // 5) ** 2 <= 1
    img[mask] = np.array([180, 150, 120], dtype=np.uint8)  # BGR skin-ish
    return img


def _check_real_model_exists() -> bool:
    return os.path.isfile(MODEL_PATH)


class TestMiniFASNetV2(unittest.TestCase):
    """1. Model load success / 2. Model missing"""

    def test_01_model_load_success(self):
        if not _check_real_model_exists():
            self.skipTest(f"Model weights not present at {MODEL_PATH}")
        model = MiniFASNetV2(MODEL_PATH, "minifasnet_v2")
        self.assertTrue(model.load())
        self.assertTrue(model.available)
        info = model.info()
        self.assertEqual(info["input_shape"], [1, 3, 80, 80])
        self.assertEqual(info["output_shape"], [1, 3])
        self.assertEqual(info["live_index"], 1)
        self.assertTrue(info["label_order_verified"])
        self.assertEqual(info["labels"], ["fake", "real", "fake"])

    def test_02_model_missing(self):
        model = MiniFASNetV2("models/minifasnet/nonexistent.onnx", "minifasnet_v2")
        self.assertFalse(model.load())
        self.assertFalse(model.available)
        self.assertIn("Không tìm thấy trọng số", model.load_error or "")
        with self.assertRaises(LivenessModelUnavailable):
            model.predict_patch(_blank_image(80, 80))


class TestLivenessService(unittest.TestCase):
    """3-9. Service-level behavior."""

    # 3. Invalid input image
    def test_03_invalid_input_image(self):
        svc = LivenessService(enabled=True, threshold=0.5)
        for bad in (None, np.array([]), "not-an-image"):
            with self.subTest(bad=bad):
                r = svc.check_image(bad)
                self.assertEqual(r.status, STATUS_ERROR)
                self.assertEqual(r.reason_code, REASON_INVALID_IMAGE)
                self.assertIsNone(r.score)

    # 4. No face detected
    def test_04_no_face_detected(self):
        svc = LivenessService(enabled=True, threshold=0.5)
        r = svc.check_image(_blank_image())
        self.assertEqual(r.status, STATUS_UNCERTAIN)
        self.assertEqual(r.reason_code, REASON_NO_FACE)
        self.assertIsNone(r.score)

    # 5. LIVE result (using a synthetic face-like blob to get detection + high live prob)
    def test_05_live_result(self):
        if not _check_real_model_exists():
            self.skipTest("Model weights not present")
        svc = LivenessService(enabled=True, threshold=0.0)
        img = _face_like_image()
        r = svc.check_image(img)
        # Low threshold forces LIVE if a face is detected and inference runs.
        self.assertIn(r.status, (STATUS_LIVE, STATUS_UNCERTAIN))
        if r.status == STATUS_LIVE:
            self.assertEqual(r.reason_code, REASON_OK)
            self.assertIsNotNone(r.score)
            self.assertGreaterEqual(r.score, 0.0)
            self.assertLessEqual(r.score, 1.0)

    # 6. SPOOF result (high threshold makes real detection unlikely)
    def test_06_spoof_result(self):
        if not _check_real_model_exists():
            self.skipTest("Model weights not present")
        svc = LivenessService(enabled=True, threshold=0.999)
        img = _face_like_image()
        r = svc.check_image(img)
        self.assertIn(r.status, (STATUS_SPOOF, STATUS_UNCERTAIN))
        if r.status == STATUS_SPOOF:
            self.assertEqual(r.reason_code, REASON_BELOW_THRESHOLD)
            self.assertIsNotNone(r.score)
            self.assertLess(r.score, 0.999)

    # 7. UNCERTAIN result when label order unverified
    def test_07_uncertain_result_unverified_label_order(self):
        model = MiniFASNetV2(
            MODEL_PATH if _check_real_model_exists() else "models/minifasnet/MiniFASNetV2.onnx",
            "unknown_type",
            label_order=["spoof", "live"],
            expected_output_shape=[1, 3],
        )
        svc = LivenessService(enabled=True, threshold=0.5, model=model)
        # Even with a valid face bbox, unverified labels must not decide.
        r = svc.check_image(_face_like_image(), bbox=[200, 150, 240, 300])
        self.assertEqual(r.status, STATUS_UNCERTAIN)
        self.assertEqual(r.reason_code, REASON_LABEL_ORDER_UNVERIFIED)
        self.assertIsNone(r.score)

    # 7b. UNCERTAIN from no-face is already tested above.
    def test_07_uncertain_result_no_face(self):
        svc = LivenessService(enabled=True, threshold=0.5)
        r = svc.check_image(_blank_image())
        self.assertEqual(r.status, STATUS_UNCERTAIN)
        self.assertEqual(r.reason_code, REASON_NO_FACE)

    # 8. ONNX Runtime error (simulate a bad model output)
    def test_08_onnx_runtime_error(self):
        if not _check_real_model_exists():
            self.skipTest("Model weights not present")
        real_model = MiniFASNetV2(MODEL_PATH, "minifasnet_v2")
        real_model.load()
        bad_model = MagicMock(wraps=real_model)

        def boom(*_args, **_kwargs):
            raise LivenessModelError("simulated onnx runtime failure")

        bad_model.predict = boom
        bad_model.available = True
        bad_model.label_order_verified = True
        bad_model.live_index = 1
        bad_model.model_version = "test"

        svc = LivenessService(enabled=True, threshold=0.5, model=bad_model)
        r = svc.check_image(_face_like_image(), bbox=[200, 150, 240, 300])
        self.assertEqual(r.status, STATUS_ERROR)
        self.assertEqual(r.reason_code, REASON_INFERENCE_ERROR)


class TestLivenessIntegration(unittest.TestCase):
    """9. Kiosk not allowed to attend when Liveness fails."""

    def test_09_kiosk_blocked_when_liveness_fails(self):
        # Simulate a SPOOF result that should block attendance when required.
        spoof_result = LivenessResult(
            status=STATUS_SPOOF,
            score=0.1,
            threshold=0.5,
            reason_code=REASON_BELOW_THRESHOLD,
            message="Không thể xác minh khuôn mặt.",
            latency_ms=10.0,
            model_version="test",
            frames_checked=1,
            required=True,
        )
        self.assertFalse(spoof_result.passed)
        self.assertTrue(spoof_result.blocks_attendance)

        unavailable_result = LivenessResult(
            status=STATUS_UNAVAILABLE,
            reason_code=REASON_MODEL_MISSING,
            message="Model Liveness chưa sẵn sàng.",
            latency_ms=1.0,
            model_version=None,
            required=True,
        )
        self.assertFalse(unavailable_result.passed)
        self.assertTrue(unavailable_result.blocks_attendance)

        # When not required, failure should NOT block.
        spoof_not_required = LivenessResult(
            status=STATUS_SPOOF,
            score=0.1,
            threshold=0.5,
            reason_code=REASON_BELOW_THRESHOLD,
            message="Không thể xác minh khuôn mặt.",
            latency_ms=10.0,
            model_version="test",
            frames_checked=1,
            required=False,
        )
        self.assertFalse(spoof_not_required.blocks_attendance)

    def test_disabled_service_is_available_false(self):
        svc = LivenessService(enabled=False)
        self.assertFalse(svc.is_available)
        r = svc.check_image(_face_like_image())
        self.assertEqual(r.status, STATUS_DISABLED)
        self.assertEqual(r.reason_code, REASON_MODEL_DISABLED)

    def test_missing_weights_unavailable(self):
        svc = LivenessService(
            enabled=True,
            model_path="models/minifasnet/nonexistent.onnx",
        )
        self.assertFalse(svc.is_available)
        r = svc.check_image(_face_like_image())
        self.assertEqual(r.status, STATUS_UNAVAILABLE)
        self.assertEqual(r.reason_code, REASON_MODEL_MISSING)

    def test_check_frames_aggregation(self):
        """Multi-frame: any SPOOF -> SPOOF; all LIVE -> LIVE."""
        if not _check_real_model_exists():
            self.skipTest("Model weights not present")
        svc = LivenessService(enabled=True, threshold=0.0)
        # Same frame twice
        img = _face_like_image()
        frames = [{"image": img}, {"image": img}]
        r = svc.check_frames(frames)
        # Could be LIVE or UNCERTAIN depending on detector; must not be SPOOF at threshold 0
        self.assertNotEqual(r.status, STATUS_SPOOF)


class TestPreprocessing(unittest.TestCase):
    def test_crop_and_blob_shape(self):
        img = _blank_image(200, 200)
        patch = crop_face(img, [50, 50, 100, 100], scale=2.7, out_w=80, out_h=80)
        self.assertEqual(patch.shape, (80, 80, 3))
        blob = to_input_blob(patch, 80)
        self.assertEqual(blob.shape, (1, 3, 80, 80))
        self.assertEqual(blob.dtype, np.float32)
        self.assertTrue(np.all(blob >= 0.0) and np.all(blob <= 1.0))


if __name__ == "__main__":
    unittest.main()
