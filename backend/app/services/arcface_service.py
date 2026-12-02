"""
ArcFace Service — Pipeline đăng ký và nhận diện khuôn mặt thực tế.

Quy trình đăng ký (register):
  1. Nhận các frame ảnh (JPEG bytes) + keypoints 5 điểm từ MediaPipe (do frontend gửi)
  2. Dùng ArcFaceRecognizer.align() căn chỉnh về 112x112
  3. Dùng ArcFaceRecognizer.embed_aligned() trích xuất vector 512-dim
  4. Validate embedding (không NaN, đúng chiều, L2-normalised)
  5. Tính embedding đại diện = trung bình các embedding đạt chất lượng, chuẩn hoá lại
  6. Lưu từng embedding theo góc (FRONT/LEFT/RIGHT) + embedding đại diện (pose=FINAL)
     vào bảng face_embeddings
  7. Cập nhật workers.face_embedding (json string) + face_registration_status = REGISTERED

Quy trình nhận diện (identify):
  1. Nhận frame + keypoints 5 điểm
  2. Align + embed frame mới
  3. So khớp 1:N với gallery lấy từ face_embedding_repository
  4. Trả về worker tốt nhất + cosine similarity

Nguyên tắc an toàn:
  - Không tạo embedding giả.
  - Nếu ArcFace chưa có weights: trả về ServiceUnavailable có thông báo rõ ràng.
  - Nếu embedding không hợp lệ: raise lỗi, không lưu DB.
  - Deactivate embedding cũ TRƯỚC khi lưu embedding mới (đăng ký lại).
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.ai.arcface import ArcFaceUnavailable, arcface_recognizer
from backend.app.config import settings
from backend.app.models.worker import Worker
from backend.app.repositories.face_embedding_repository import face_embedding_repository
from backend.app.repositories.worker_repository import worker_repository

logger = logging.getLogger(__name__)

# Ngưỡng cosine để xác nhận nhận diện thành công tại kiosk
RECOGNITION_THRESHOLD = settings.FACE_MATCH_THRESHOLD  # mặc định 0.5

# Chất lượng tối thiểu của ảnh đã align (Laplacian variance)
MIN_ALIGNED_SHARPNESS = settings.FACE_SCAN_MIN_SHARPNESS  # mặc định 12.0

# Số embedding tối thiểu cần đạt để xem đăng ký thành công
MIN_EMBEDDINGS_FOR_REGISTRATION = 2  # ít nhất 2/3 góc phải thành công


# ── Dataclasses kết quả ────────────────────────────────────────────────────

class PoseEmbeddingResult:
    """Kết quả embedding cho một góc (pose)."""
    __slots__ = ("pose_type", "success", "embedding", "quality_score",
                 "aligned_path", "message")

    def __init__(
        self,
        pose_type: str,
        success: bool,
        embedding: Optional[np.ndarray] = None,
        quality_score: float = 0.0,
        aligned_path: Optional[str] = None,
        message: str = "",
    ):
        self.pose_type = pose_type
        self.success = success
        self.embedding = embedding
        self.quality_score = quality_score
        self.aligned_path = aligned_path
        self.message = message

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pose_type": self.pose_type,
            "success": self.success,
            "quality_score": round(self.quality_score, 3),
            "aligned_path": self.aligned_path,
            "message": self.message,
        }


class RegistrationResult:
    """Kết quả toàn bộ phiên đăng ký khuôn mặt."""
    __slots__ = (
        "success", "worker_id", "worker_code",
        "face_registration_status", "arcface_integrated",
        "embeddings_saved", "pose_results", "message",
    )

    def __init__(
        self,
        success: bool,
        worker_id: int,
        worker_code: str,
        face_registration_status: str,
        arcface_integrated: bool,
        embeddings_saved: int,
        pose_results: List[PoseEmbeddingResult],
        message: str,
    ):
        self.success = success
        self.worker_id = worker_id
        self.worker_code = worker_code
        self.face_registration_status = face_registration_status
        self.arcface_integrated = arcface_integrated
        self.embeddings_saved = embeddings_saved
        self.pose_results = pose_results
        self.message = message


# ── Helper: lưu ảnh aligned 112x112 ───────────────────────────────────────

def _save_aligned_crop(
    worker_code: str,
    pose_type: str,
    aligned_bgr: np.ndarray,
) -> Optional[str]:
    """Lưu ảnh crop đã align 112x112 để debug / audit. Trả về đường dẫn tương đối."""
    if not settings.FACE_SCAN_KEEP_ALIGNED_CROPS:
        return None
    try:
        base_dir = os.path.join(settings.FACE_SCAN_PATH, "aligned", worker_code)
        os.makedirs(base_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
        fname = f"aligned_{pose_type.lower()}_{ts}.jpg"
        fpath = os.path.join(base_dir, fname)
        cv2.imwrite(fpath, aligned_bgr)
        return fpath.replace("\\", "/")
    except Exception as exc:
        logger.warning("[ArcFaceService] Không lưu được aligned crop: %s", exc)
        return None


# ── Service chính ──────────────────────────────────────────────────────────

class ArcFaceService:
    """
    Pipeline đăng ký và nhận diện khuôn mặt dùng ArcFace thật.
    Singleton — dùng qua arcface_service.
    """

    @property
    def is_available(self) -> bool:
        """Trả về True nếu model ArcFace đã load thành công."""
        return arcface_recognizer.available

    @property
    def model_info(self) -> Dict[str, Any]:
        return arcface_recognizer.info()

    # ── Hàm nội bộ: embed một frame ───────────────────────────────

    def _embed_one(
        self,
        image_bytes: bytes,
        keypoints5: Optional[Any],
        pose_type: str,
        worker_code: str,
    ) -> PoseEmbeddingResult:
        """
        Align + embed một frame JPEG.

        Args:
            image_bytes: Ảnh dạng bytes.
            keypoints5:  5 điểm landmark [[x,y]×5] do MediaPipe gửi từ browser.
                         None → thử dùng toàn ảnh (resize về 112x112).
            pose_type:   "FRONT" | "LEFT" | "RIGHT" | "FINAL"
            worker_code: Dùng để đặt tên file aligned crop.

        Returns:
            PoseEmbeddingResult
        """
        # Decode bytes → BGR
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img_bgr is None:
            return PoseEmbeddingResult(
                pose_type, False,
                message="Không decode được ảnh JPEG.",
            )

        # Align
        if keypoints5 is not None:
            kps = np.asarray(keypoints5, dtype=np.float32)
            if kps.shape == (5, 2):
                aligned = arcface_recognizer.align(img_bgr, kps)
            else:
                aligned = None
        else:
            aligned = None

        # Fallback: resize toàn ảnh về 112x112 nếu không có landmark
        if aligned is None:
            logger.debug(
                "[ArcFaceService] %s: không có keypoints5 hợp lệ, resize toàn ảnh.", pose_type
            )
            aligned = cv2.resize(img_bgr, (112, 112), interpolation=cv2.INTER_AREA)

        # Kiểm tra sharpness ảnh aligned
        sharpness = arcface_recognizer.aligned_sharpness(aligned)
        if sharpness < MIN_ALIGNED_SHARPNESS:
            return PoseEmbeddingResult(
                pose_type, False,
                quality_score=sharpness,
                message=(
                    f"Ảnh sau align quá mờ (sharpness={sharpness:.1f} "
                    f"< {MIN_ALIGNED_SHARPNESS}). Vui lòng đứng gần camera hơn."
                ),
            )

        # Embedding
        try:
            embedding = arcface_recognizer.embed_aligned(aligned)
        except ArcFaceUnavailable as exc:
            return PoseEmbeddingResult(
                pose_type, False,
                quality_score=sharpness,
                message=str(exc),
            )
        except Exception as exc:
            logger.error("[ArcFaceService] embed_aligned lỗi (%s): %s", pose_type, exc)
            return PoseEmbeddingResult(
                pose_type, False,
                quality_score=sharpness,
                message=f"Lỗi xử lý embedding: {exc}",
            )

        # Validate
        valid, reason = arcface_recognizer.is_valid_embedding(embedding)
        if not valid:
            return PoseEmbeddingResult(
                pose_type, False,
                quality_score=sharpness,
                message=f"Embedding không hợp lệ: {reason}",
            )

        # Lưu aligned crop (nếu được bật)
        aligned_path = _save_aligned_crop(worker_code, pose_type, aligned)

        return PoseEmbeddingResult(
            pose_type=pose_type,
            success=True,
            embedding=embedding,
            quality_score=round(sharpness, 3),
            aligned_path=aligned_path,
            message="Embedding thành công.",
        )

    # ── Đăng ký khuôn mặt ─────────────────────────────────────────

    def register(
        self,
        db: Session,
        worker: Worker,
        frames: List[Dict[str, Any]],
        is_re_register: bool = False,
    ) -> RegistrationResult:
        """
        Đăng ký khuôn mặt cho worker.

        Args:
            db:            DB session.
            worker:        Worker ORM object.
            frames:        Danh sách dict:
                           {"pose_type": "FRONT"|"LEFT"|"RIGHT",
                            "image_bytes": bytes,
                            "keypoints5": [[x,y]×5] hoặc None}
            is_re_register: True nếu đây là đăng ký lại (deactivate embedding cũ).

        Returns:
            RegistrationResult
        """
        if not self.is_available:
            return RegistrationResult(
                success=False,
                worker_id=worker.id,
                worker_code=worker.worker_code,
                face_registration_status="WAITING_FOR_MODEL",
                arcface_integrated=False,
                embeddings_saved=0,
                pose_results=[],
                message=(
                    f"Model ArcFace chưa sẵn sàng: {arcface_recognizer.load_error}. "
                    "Vui lòng kiểm tra file weights tại models/arcface/w600k_r50.onnx."
                ),
            )

        # 1. Embed từng góc
        pose_results: List[PoseEmbeddingResult] = []
        successful_embeddings: List[Tuple[str, np.ndarray, float]] = []  # (pose, emb, quality)

        for frame in frames:
            pose_type = frame.get("pose_type", "FRONT").strip().upper()
            image_bytes = frame.get("image_bytes", b"")
            keypoints5 = frame.get("keypoints5")  # có thể None

            result = self._embed_one(image_bytes, keypoints5, pose_type, worker.worker_code)
            pose_results.append(result)

            if result.success and result.embedding is not None:
                successful_embeddings.append((pose_type, result.embedding, result.quality_score))

        # 2. Kiểm tra đủ embedding tối thiểu
        if len(successful_embeddings) < MIN_EMBEDDINGS_FOR_REGISTRATION:
            failed_poses = [r.pose_type for r in pose_results if not r.success]
            notes = (
                f"Chỉ có {len(successful_embeddings)}/{len(frames)} góc embedding thành công "
                f"(cần ít nhất {MIN_EMBEDDINGS_FOR_REGISTRATION}). "
                f"Góc thất bại: {', '.join(failed_poses)}."
            )
            # Giữ dữ liệu cũ nếu đang re-register
            if not is_re_register:
                worker_repository.update(db, worker, {
                    "face_registration_status": "REGISTRATION_FAILED",
                    "face_registration_notes": notes,
                })
            return RegistrationResult(
                success=False,
                worker_id=worker.id,
                worker_code=worker.worker_code,
                face_registration_status=worker.face_registration_status,
                arcface_integrated=True,
                embeddings_saved=0,
                pose_results=pose_results,
                message=notes,
            )

        # 3. Tính embedding đại diện = weighted mean (trọng số = sharpness)
        weights = np.array([q for _, _, q in successful_embeddings], dtype=np.float32)
        weights = weights / (weights.sum() + 1e-9)
        mean_emb = sum(w * e for (_, e, _), w in zip(successful_embeddings, weights))
        norm = float(np.linalg.norm(mean_emb))
        if norm < 1e-9:
            msg = "Embedding trung bình bằng 0 — không hợp lệ."
            worker_repository.update(db, worker, {
                "face_registration_status": "REGISTRATION_FAILED",
                "face_registration_notes": msg,
            })
            return RegistrationResult(
                success=False,
                worker_id=worker.id,
                worker_code=worker.worker_code,
                face_registration_status="REGISTRATION_FAILED",
                arcface_integrated=True,
                embeddings_saved=0,
                pose_results=pose_results,
                message=msg,
            )
        final_embedding = mean_emb / norm  # L2 normalise

        # Validate embedding đại diện
        valid, reason = arcface_recognizer.is_valid_embedding(final_embedding)
        if not valid:
            msg = f"Embedding đại diện không hợp lệ: {reason}"
            worker_repository.update(db, worker, {
                "face_registration_status": "REGISTRATION_FAILED",
                "face_registration_notes": msg,
            })
            return RegistrationResult(
                success=False,
                worker_id=worker.id,
                worker_code=worker.worker_code,
                face_registration_status="REGISTRATION_FAILED",
                arcface_integrated=True,
                embeddings_saved=0,
                pose_results=pose_results,
                message=msg,
            )

        # 4. Deactivate embedding cũ nếu:
        #    - is_re_register = True (đăng ký lại tường minh), HOẶC
        #    - worker đã REGISTERED trước đó (tức là đã có embedding active)
        should_deactivate = is_re_register or (
            worker.face_registration_status == "REGISTERED"
            and face_embedding_repository.count_active_by_worker(db, worker.id) > 0
        )
        if should_deactivate:
            deactivated = face_embedding_repository.deactivate_all_by_worker(db, worker.id)
            logger.info(
                "[ArcFaceService] Re-register worker %s: đã deactivate %d embedding cũ.",
                worker.worker_code, deactivated,
            )

        # 5. Lưu embedding từng góc vào bảng face_embeddings
        embeddings_saved = 0
        scan_id = datetime.now().strftime("SCAN%Y%m%d%H%M%S") + f"_{worker.worker_code}"

        for idx, (pose_type, emb, quality) in enumerate(successful_embeddings):
            aligned_path = next(
                (r.aligned_path for r in pose_results
                 if r.pose_type == pose_type and r.success),
                None,
            )
            face_embedding_repository.create(
                db=db,
                worker_id=worker.id,
                embedding=emb.tolist(),
                model_name="ArcFace",
                model_version=settings.ARCFACE_MODEL_VERSION,
                pose_type=pose_type,
                quality_score=round(quality, 3),
                scan_id=scan_id,
                frame_index=idx,
                aligned_path=aligned_path,
                is_active=True,
            )
            embeddings_saved += 1

        # 6. Lưu embedding FINAL (đại diện) — dùng cho nhận diện kiosk
        face_embedding_repository.create(
            db=db,
            worker_id=worker.id,
            embedding=final_embedding.tolist(),
            model_name="ArcFace",
            model_version=settings.ARCFACE_MODEL_VERSION,
            pose_type="FINAL",
            quality_score=round(float(np.mean([q for _, _, q in successful_embeddings])), 3),
            scan_id=scan_id,
            frame_index=len(successful_embeddings),
            aligned_path=None,
            is_active=True,
        )
        embeddings_saved += 1

        # 7. Cập nhật workers: face_embedding (json), face_registration_status = REGISTERED
        now = datetime.now()
        worker_repository.update(
            db,
            worker,
            {
                "face_embedding": json.dumps(final_embedding.tolist()),
                "face_registration_status": "REGISTERED",
                "face_registered_at": now,
                "face_registration_notes": (
                    f"Đăng ký thành công {len(successful_embeddings)} góc "
                    f"({scan_id}) lúc {now.strftime('%d/%m/%Y %H:%M:%S')}."
                ),
            },
        )

        logger.info(
            "[ArcFaceService] Đăng ký khuôn mặt THÀNH CÔNG worker=%s, "
            "embeddings_saved=%d, scan_id=%s",
            worker.worker_code, embeddings_saved, scan_id,
        )

        return RegistrationResult(
            success=True,
            worker_id=worker.id,
            worker_code=worker.worker_code,
            face_registration_status="REGISTERED",
            arcface_integrated=True,
            embeddings_saved=embeddings_saved,
            pose_results=pose_results,
            message=(
                f"Đăng ký khuôn mặt thành công! "
                f"Đã lưu {embeddings_saved} embedding (scan_id={scan_id})."
            ),
        )

    # ── Nhận diện khuôn mặt (1:N) ─────────────────────────────────

    def identify(
        self,
        db: Session,
        image_bytes: bytes,
        keypoints5: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Nhận diện khuôn mặt 1:N từ gallery.

        Returns dict:
          {"matched": bool, "worker_id": int|None, "worker_code": str|None,
           "full_name": str|None, "similarity": float, "threshold": float,
           "arcface_integrated": bool, "message": str}
        """
        base = {
            "matched": False,
            "worker_id": None,
            "worker_code": None,
            "full_name": None,
            "similarity": 0.0,
            "threshold": RECOGNITION_THRESHOLD,
            "arcface_integrated": False,
            "message": "",
        }

        if not self.is_available:
            base["message"] = "ArcFace chưa sẵn sàng."
            return base

        base["arcface_integrated"] = True

        # Embed frame mới
        result = self._embed_one(image_bytes, keypoints5, "IDENTIFY", worker_code="kiosk")
        if not result.success or result.embedding is None:
            base["message"] = result.message
            return base

        # Lấy gallery
        gallery = face_embedding_repository.get_all_active_gallery(db)
        # Chỉ dùng embedding FINAL để so khớp
        gallery_final = [g for g in gallery if g.get("pose_type") == "FINAL"]
        if not gallery_final:
            gallery_final = gallery  # fallback: dùng tất cả nếu không có FINAL

        if not gallery_final:
            base["message"] = "Chưa có công nhân nào đăng ký khuôn mặt."
            return base

        match = arcface_recognizer.best_match(
            result.embedding, gallery_final, RECOGNITION_THRESHOLD
        )
        base.update(match)
        if match.get("matched"):
            # Thêm full_name từ gallery
            matched_item = next(
                (g for g in gallery_final if g.get("worker_id") == match.get("worker_id")),
                {},
            )
            base["full_name"] = matched_item.get("full_name")
            base["message"] = (
                f"Nhận diện thành công: {base['full_name']} "
                f"(similarity={base['similarity']:.3f})"
            )
        else:
            base["message"] = (
                f"Không nhận ra khuôn mặt (similarity tốt nhất={base['similarity']:.3f} "
                f"< threshold={RECOGNITION_THRESHOLD})."
            )

        return base


# Singleton
arcface_service = ArcFaceService()
