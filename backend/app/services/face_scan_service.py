"""
Face Scan Service — quản lý phiên quét khuôn mặt 3D và tạo ArcFace embedding.

Nguyên tắc bất biến:
    1. Không tạo embedding giả. Không có trọng số ArcFace -> WAITING_FOR_MODEL.
    2. Không tuyên bố "quét 3D thực" khi chỉ có webcam RGB. `scan_type` luôn là
       RGB_ESTIMATED_MESH trừ khi caller chứng minh được depth camera thật.
    3. Không lưu frame webcam gốc theo mặc định (chỉ lưu crop 112x112 đã align
       phục vụ ArcFace, có thể tắt bằng cấu hình).
    4. Đăng ký lại thất bại KHÔNG được xóa embedding cũ đang hoạt động.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import uuid
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from fastapi import HTTPException, status
from PIL import Image as _PILImage
from sqlalchemy.orm import Session

from backend.app.ai.arcface.recognizer import ArcFaceUnavailable, arcface_recognizer
from backend.app.ai.face_mesh.mesh_builder import (
    MeshBuildError,
    build_face_mesh,
    export_glb,
    export_obj,
    export_ply,
)
from backend.app.config import settings
from backend.app.models.face_embedding import FaceEmbedding
from backend.app.models.face_scan import Face3DModel, FaceConsent, FaceScanSession
from backend.app.models.worker import Worker
from backend.app.repositories.worker_repository import worker_repository
from backend.app.schemas.face_scan import (
    FACE_STATUS_NOT_REGISTERED,
    FACE_STATUS_PROCESSING,
    FACE_STATUS_REGISTERED,
    FACE_STATUS_REGISTRATION_FAILED,
    FACE_STATUS_SCANNING,
    FACE_STATUS_WAITING_FOR_MODEL,
    VALID_SCAN_POSES,
    VALID_SCAN_TYPES,
    FaceScanModelInfo,
    FaceScanSessionInfo,
    PoseUploadRequest,
    ScanFrameInput,
)

logger = logging.getLogger(__name__)

_SCAN_ID_RE = re.compile(r"^[0-9a-f]{12,40}$")


class FaceScanService:
    """Business logic cho phiên quét 3D và enrollment ArcFace."""

    REQUIRED_POSES = ("FRONT", "LEFT", "RIGHT", "FINAL")

    # Ngưỡng yaw (độ) để coi là đúng hướng dẫn xoay đầu.
    # Quy ước: yaw > 0 = mũi lệch sang phải ảnh = công nhân quay sang TRÁI của họ.
    POSE_YAW_MIN = {"FRONT": -15.0, "FINAL": -15.0, "LEFT": 12.0, "RIGHT": -90.0}
    POSE_YAW_MAX = {"FRONT": 15.0, "FINAL": 15.0, "LEFT": 90.0, "RIGHT": -12.0}

    # ── Đường dẫn lưu trữ ─────────────────────────────────────────
    def worker_dir(self, worker_id: int) -> str:
        return os.path.join(settings.FACE_SCAN_PATH, f"worker_{worker_id}")

    def _mesh_dir(self, worker_id: int) -> str:
        return os.path.join(self.worker_dir(worker_id), "face_mesh")

    def _model_dir(self, worker_id: int, scan_id: str) -> str:
        return os.path.join(self.worker_dir(worker_id), "face_model", scan_id)

    def _aligned_dir(self, worker_id: int) -> str:
        return os.path.join(self._mesh_dir(worker_id), "aligned")

    def _landmarks_path(self, worker_id: int, scan_id: str) -> str:
        return os.path.join(self._mesh_dir(worker_id), f"{scan_id}_landmarks.json")

    def _topology_path(self, worker_id: int, scan_id: str) -> str:
        return os.path.join(self._mesh_dir(worker_id), f"{scan_id}_topology.json")

    @staticmethod
    def _rel(path: str) -> str:
        return path.replace("\\", "/")

    # ── Giải mã ảnh ──────────────────────────────────────────────
    @staticmethod
    def _decode_image(image_base64: str) -> np.ndarray:
        img_str = (image_base64 or "").strip()
        if "," in img_str:
            img_str = img_str.split(",", 1)[1]
        try:
            raw = base64.b64decode(img_str)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh base64 không hợp lệ.",
            )
        if len(raw) < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh quá nhỏ, không hợp lệ.",
            )
        try:
            with _PILImage.open(BytesIO(raw)) as pil:
                pil.verify()
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Frame gửi lên không phải ảnh hợp lệ.",
            )
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không giải mã được frame bằng OpenCV.",
            )
        return img

    # ── Đánh giá chất lượng frame ────────────────────────────────
    @classmethod
    def _pose_matches(cls, pose: str, yaw: float) -> Tuple[bool, str]:
        """Kiểm tra công nhân có đang thực hiện đúng hướng dẫn xoay đầu hay không."""
        lo = cls.POSE_YAW_MIN.get(pose, -180.0)
        hi = cls.POSE_YAW_MAX.get(pose, 180.0)
        if lo <= yaw <= hi:
            return True, ""
        if pose in ("FRONT", "FINAL"):
            return False, "Chưa nhìn thẳng vào camera — cần đưa khuôn mặt về chính diện."
        if pose == "LEFT":
            return False, "Chưa quay đủ sang trái — vui lòng xoay đầu sang trái thêm."
        return False, "Chưa quay đủ sang phải — vui lòng xoay đầu sang phải thêm."

    def _evaluate_frame(
        self, img: np.ndarray, frame: ScanFrameInput, expected_pose: str
    ) -> Dict[str, Any]:
        h, w = img.shape[:2]
        lm = np.asarray(frame.landmarks, dtype=np.float64) if frame.landmarks else np.empty((0, 3))

        if frame.face_count == 0:
            return {
                "accepted": False,
                "reason": "Không phát hiện khuôn mặt trong khung hình.",
                "quality_score": 0.0,
                "landmark_count": 0,
                "yaw": frame.yaw,
            }
        if frame.face_count > 1:
            return {
                "accepted": False,
                "reason": "Có nhiều khuôn mặt trong khung hình — chỉ để một người.",
                "quality_score": 0.0,
                "landmark_count": int(lm.shape[0]) if lm.size else 0,
                "yaw": frame.yaw,
            }

        if lm.shape[0] < 100 or lm.shape[1] < 3:
            return {
                "accepted": False,
                "reason": "Frame thiếu landmark khuôn mặt (cần >= 100 điểm).",
                "quality_score": 0.0,
                "landmark_count": int(lm.shape[0]) if lm.size else 0,
                "yaw": frame.yaw,
            }

        xs = np.clip(lm[:, 0], 0.0, 1.0) * w
        ys = np.clip(lm[:, 1], 0.0, 1.0) * h
        x0, x1 = int(max(0, xs.min())), int(min(w, xs.max()))
        y0, y1 = int(max(0, ys.min())), int(min(h, ys.max()))
        if x1 - x0 < 8 or y1 - y0 < 8:
            return {
                "accepted": False,
                "reason": "Khuôn mặt nằm ngoài khung hình.",
                "quality_score": 0.0,
                "landmark_count": int(lm.shape[0]),
                "yaw": frame.yaw,
            }

        crop = img[y0:y1, x0:x1]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        brightness = float(gray.mean())
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        face_px = float(max(x1 - x0, y1 - y0))

        size_score = min(1.0, face_px / 240.0)
        sharp_score = min(1.0, sharpness / 80.0)
        light_score = max(0.0, 1.0 - abs(brightness - 130.0) / 130.0)
        pose_score = max(0.0, 1.0 - abs(frame.yaw) / 45.0)
        score = 0.3 * size_score + 0.3 * sharp_score + 0.2 * light_score + 0.2 * pose_score

        reason = "Đạt chất lượng."
        accepted = True
        if face_px < settings.FACE_SCAN_MIN_FACE_PIXELS:
            accepted, reason = False, f"Khuôn mặt quá nhỏ ({face_px:.0f}px < {settings.FACE_SCAN_MIN_FACE_PIXELS}px)."
        elif brightness < settings.FACE_SCAN_MIN_BRIGHTNESS:
            accepted, reason = False, f"Ảnh quá tối (độ sáng {brightness:.0f})."
        elif brightness > settings.FACE_SCAN_MAX_BRIGHTNESS:
            accepted, reason = False, f"Ảnh chói sáng (độ sáng {brightness:.0f})."
        elif sharpness < settings.FACE_SCAN_MIN_SHARPNESS:
            accepted, reason = False, f"Ảnh mờ (độ nét {sharpness:.1f})."
        else:
            pose_ok, pose_msg = self._pose_matches(expected_pose, float(frame.yaw))
            if not pose_ok:
                accepted, reason = False, pose_msg

        return {
            "accepted": accepted,
            "reason": reason,
            "quality_score": round(float(score), 4),
            "landmark_count": int(lm.shape[0]),
            "yaw": float(frame.yaw),
            "pitch": float(frame.pitch),
            "roll": float(frame.roll),
            "face_px": round(face_px, 1),
            "brightness": round(brightness, 1),
            "sharpness": round(sharpness, 1),
        }

    # ── Đọc / ghi landmark JSON ──────────────────────────────────
    def _read_landmarks(self, worker_id: int, scan_id: str) -> Dict[str, Any]:
        path = self._landmarks_path(worker_id, scan_id)
        if not os.path.isfile(path):
            return {"poses": {}, "topology": None}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            logger.warning("[FaceScan] Không đọc được landmark file %s", path)
            return {"poses": {}, "topology": None}

    def _write_landmarks(self, worker_id: int, scan_id: str, data: Dict[str, Any]) -> None:
        os.makedirs(self._mesh_dir(worker_id), exist_ok=True)
        with open(self._landmarks_path(worker_id, scan_id), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    # ── Consent ──────────────────────────────────────────────────
    def get_active_consent(self, db: Session, worker_id: int) -> Optional[FaceConsent]:
        return (
            db.query(FaceConsent)
            .filter(FaceConsent.worker_id == worker_id, FaceConsent.revoked_at.is_(None))
            .order_by(FaceConsent.granted_at.desc())
            .first()
        )

    def grant_consent(
        self,
        db: Session,
        worker: Worker,
        granted_by: str,
        consent_version: str = "1.0",
        method: str = "HR_WITNESSED",
        notes: Optional[str] = None,
    ) -> FaceConsent:
        consent = FaceConsent(
            worker_id=worker.id,
            consent_version=consent_version,
            method=method,
            granted_by=granted_by,
            granted_at=datetime.now(),
            notes=notes,
        )
        db.add(consent)
        db.commit()
        db.refresh(consent)
        logger.info("[FaceScan] Ghi nhận consent cho worker_id=%s bởi %s", worker.id, granted_by)
        return consent

    def revoke_consent(self, db: Session, worker: Worker) -> bool:
        consent = self.get_active_consent(db, worker.id)
        if not consent:
            return False
        consent.revoked_at = datetime.now()
        db.commit()
        return True

    # ── Tạo phiên quét ───────────────────────────────────────────
    def create_session(
        self,
        db: Session,
        worker: Worker,
        created_by: str,
        scan_type: str = "RGB_ESTIMATED_MESH",
        device_info: Optional[Dict[str, Any]] = None,
        is_re_register: bool = False,
    ) -> FaceScanSession:
        if scan_type not in VALID_SCAN_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"scan_type không hợp lệ. Chỉ chấp nhận: {', '.join(VALID_SCAN_TYPES)}.",
            )
        if scan_type == "DEPTH_SENSOR_MESH":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Hệ thống chưa có depth camera được cấu hình. Không thể ghi nhận "
                    "mô hình có chiều sâu thực (DEPTH_SENSOR_MESH)."
                ),
            )

        if not self.get_active_consent(db, worker.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Chưa có xác nhận đồng ý thu thập dữ liệu sinh trắc học cho công nhân này. "
                    "Vui lòng ghi nhận đồng ý trước khi quét khuôn mặt."
                ),
            )

        # Hủy các phiên SCANNING cũ còn treo của cùng công nhân.
        stale = (
            db.query(FaceScanSession)
            .filter(
                FaceScanSession.worker_id == worker.id,
                FaceScanSession.status == "SCANNING",
            )
            .all()
        )
        for s in stale:
            s.status = "CANCELLED"
            s.notes = "Tự động hủy do có phiên quét mới."
        if stale:
            db.commit()

        scan_id = uuid.uuid4().hex
        session = FaceScanSession(
            scan_id=scan_id,
            worker_id=worker.id,
            status="SCANNING",
            scan_type=scan_type,
            poses_received=[],
            pose_coverage={},
            created_by=created_by,
            device_info=device_info or {},
            storage_dir=self._rel(self.worker_dir(worker.id)),
            started_at=datetime.now(),
        )
        db.add(session)
        worker_repository.update(
            db,
            worker,
            {
                "face_registration_status": FACE_STATUS_SCANNING,
                "face_registration_notes": (
                    f"Đang quét khuôn mặt 3D (phiên {scan_id[:8]}). "
                    "Mô hình ước lượng từ webcam RGB."
                ),
            },
        )
        db.commit()
        db.refresh(session)

        os.makedirs(self._mesh_dir(worker.id), exist_ok=True)
        os.makedirs(self._model_dir(worker.id, scan_id), exist_ok=True)
        self._write_landmarks(worker.id, scan_id, {"poses": {}, "topology": None, "created_at": datetime.now().isoformat()})

        logger.info("[FaceScan] Tạo phiên quét %s cho worker_id=%s", scan_id, worker.id)
        return session

    # ── Lấy phiên ────────────────────────────────────────────────
    def get_session(self, db: Session, worker_id: int, scan_id: str) -> FaceScanSession:
        if not _SCAN_ID_RE.match(scan_id or ""):
            raise HTTPException(status_code=400, detail="scan_id không hợp lệ.")
        session = (
            db.query(FaceScanSession)
            .filter(
                FaceScanSession.scan_id == scan_id,
                FaceScanSession.worker_id == worker_id,
            )
            .first()
        )
        if not session:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên quét.")
        return session

    def latest_session(self, db: Session, worker_id: int) -> Optional[FaceScanSession]:
        return (
            db.query(FaceScanSession)
            .filter(FaceScanSession.worker_id == worker_id)
            .order_by(FaceScanSession.started_at.desc())
            .first()
        )

    def list_sessions(self, db: Session, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Danh sách phiên quét kèm thông số kỹ thuật — CHỈ dùng cho trang kỹ thuật của ADMIN.
        Không trả về vector embedding hay đường dẫn crop.
        """
        rows = (
            db.query(FaceScanSession, Worker)
            .join(Worker, Worker.id == FaceScanSession.worker_id)
            .order_by(FaceScanSession.started_at.desc())
            .limit(max(1, min(limit, 500)))
            .all()
        )
        out: List[Dict[str, Any]] = []
        for s, w in rows:
            out.append(
                {
                    "scan_id": s.scan_id,
                    "worker_id": s.worker_id,
                    "worker_code": w.worker_code,
                    "worker_name": w.full_name,
                    "status": s.status,
                    "scan_type": s.scan_type,
                    "vertex_count": s.vertex_count,
                    "triangle_count": s.triangle_count,
                    "landmark_count": s.landmark_count,
                    "quality_score": s.quality_score,
                    "frames_accepted": s.frames_accepted,
                    "frames_rejected": s.frames_rejected,
                    "arcface_status": s.arcface_status,
                    "arcface_model_version": s.arcface_model_version,
                    "embeddings_created": s.embeddings_created,
                    "resulting_face_status": s.resulting_face_status,
                    "created_by": s.created_by,
                    "started_at": s.started_at.isoformat() if s.started_at else None,
                    "completed_at": s.completed_at.isoformat() if s.completed_at else None,
                    "error_message": s.error_message,
                }
            )
        return out

    # ── Nhận dữ liệu một góc quét ────────────────────────────────
    def save_pose(
        self,
        db: Session,
        session: FaceScanSession,
        payload: PoseUploadRequest,
    ) -> Dict[str, Any]:
        pose = (payload.pose or "").strip().upper()
        if pose not in VALID_SCAN_POSES:
            raise HTTPException(
                status_code=400,
                detail=f"Góc quét '{payload.pose}' không hợp lệ. Chỉ chấp nhận {', '.join(VALID_SCAN_POSES)}.",
            )
        if session.status != "SCANNING":
            raise HTTPException(
                status_code=409,
                detail=f"Phiên quét đang ở trạng thái {session.status}, không nhận thêm dữ liệu.",
            )

        store = self._read_landmarks(session.worker_id, session.scan_id)
        if payload.topology_edges:
            store["topology"] = payload.topology_edges

        aligned_dir = self._aligned_dir(session.worker_id)
        if settings.FACE_SCAN_KEEP_ALIGNED_CROPS:
            os.makedirs(aligned_dir, exist_ok=True)

        accepted: List[Dict[str, Any]] = []
        results: List[Dict[str, Any]] = []
        rejected = 0

        for idx, frame in enumerate(payload.frames):
            img = self._decode_image(frame.image_base64)
            ev = self._evaluate_frame(img, frame, pose)
            ev["frame_index"] = idx
            ev["pose"] = pose
            results.append(ev)
            if not ev["accepted"]:
                rejected += 1
                continue

            aligned_path = None
            if settings.FACE_SCAN_KEEP_ALIGNED_CROPS and len(frame.keypoints5) == 5:
                aligned = arcface_recognizer.align(img, frame.keypoints5)
                if aligned is not None:
                    fname = f"{session.scan_id}_{pose.lower()}_{idx}.jpg"
                    fpath = os.path.join(aligned_dir, fname)
                    cv2.imwrite(fpath, aligned, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                    aligned_path = self._rel(fpath)

            accepted.append(
                {
                    "pose": pose,
                    "frame_index": idx,
                    "landmarks": [[round(float(v), 6) for v in p[:3]] for p in frame.landmarks],
                    "keypoints5": [[round(float(v), 3) for v in p[:2]] for p in frame.keypoints5],
                    "transform": [float(v) for v in frame.transform_matrix] if frame.transform_matrix else None,
                    "yaw": float(frame.yaw),
                    "pitch": float(frame.pitch),
                    "roll": float(frame.roll),
                    "quality": float(ev["quality_score"]),
                    "sharpness": ev["sharpness"],
                    "brightness": ev["brightness"],
                    "face_px": ev["face_px"],
                    "aligned_path": aligned_path,
                    "timestamp_ms": frame.timestamp_ms,
                }
            )

        if not accepted:
            db.refresh(session)
            return {
                "accepted": 0,
                "rejected": rejected,
                "results": results,
                "session": session,
            }

        # Chỉ giữ tối đa N frame tốt nhất cho mỗi góc (tránh phình dữ liệu).
        existing = store["poses"].get(pose, [])
        merged = existing + accepted
        merged.sort(key=lambda f: f.get("quality", 0.0), reverse=True)
        store["poses"][pose] = merged[: settings.FACE_SCAN_MAX_FRAMES_PER_POSE]
        self._write_landmarks(session.worker_id, session.scan_id, store)

        poses_received = sorted(store["poses"].keys(), key=lambda p: VALID_SCAN_POSES.index(p) if p in VALID_SCAN_POSES else 99)
        yaws = [f["yaw"] for frames in store["poses"].values() for f in frames]
        pitches = [f["pitch"] for frames in store["poses"].values() for f in frames]
        coverage = {
            "poses": {
                p: {
                    "frames": len(frames),
                    "best_quality": round(max(f["quality"] for f in frames), 4),
                }
                for p, frames in store["poses"].items()
            },
            "yaw_min": round(min(yaws), 2) if yaws else None,
            "yaw_max": round(max(yaws), 2) if yaws else None,
            "yaw_span": round(max(yaws) - min(yaws), 2) if yaws else 0.0,
            "pitch_min": round(min(pitches), 2) if pitches else None,
            "pitch_max": round(max(pitches), 2) if pitches else None,
            "client_coverage": payload.coverage or {},
        }

        session.poses_received = poses_received
        session.pose_coverage = coverage
        session.frames_accepted = (session.frames_accepted or 0) + len(accepted)
        session.frames_rejected = (session.frames_rejected or 0) + rejected
        session.landmark_count = max((len(f["landmarks"]) for frames in store["poses"].values() for f in frames), default=0)
        if session.status == "SCANNING" and len(poses_received) >= len(self.REQUIRED_POSES):
            session.status = "SCAN_COMPLETED"
        db.commit()
        db.refresh(session)

        return {
            "accepted": len(accepted),
            "rejected": rejected,
            "results": results,
            "session": session,
        }

    # ── Hoàn tất phiên quét ──────────────────────────────────────
    def complete_session(
        self, db: Session, session: FaceScanSession, worker: Worker
    ) -> Dict[str, Any]:
        if session.status in ("COMPLETED", "FAILED"):
            raise HTTPException(
                status_code=409,
                detail=f"Phiên quét đã kết thúc ở trạng thái {session.status}.",
            )
        if session.status == "PROCESSING":
            raise HTTPException(status_code=409, detail="Phiên quét đang được xử lý.")

        store = self._read_landmarks(session.worker_id, session.scan_id)
        poses = store.get("poses", {})
        missing = [p for p in self.REQUIRED_POSES if p not in poses]
        warnings: List[str] = []
        if missing:
            # Lỗi kiểm tra dữ liệu (chưa đủ góc) KHÔNG kết thúc phiên: giữ nguyên
            # trạng thái SCANNING để HR tiếp tục quét bổ sung. Chỉ khi quy trình
            # xử lý thực sự hỏng mới chuyển sang FAILED.
            session.error_message = f"Thiếu dữ liệu góc quét: {', '.join(missing)}."
            db.commit()
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Chưa quét đủ 4 bước (FRONT/LEFT/RIGHT/FINAL). Còn thiếu: {', '.join(missing)}."
                ),
            )

        session.status = "PROCESSING"
        worker_repository.update(
            db,
            worker,
            {
                "face_registration_status": FACE_STATUS_PROCESSING,
                "face_registration_notes": f"Đang dựng mô hình 3D và tạo embedding (phiên {session.scan_id[:8]}).",
            },
        )
        db.commit()

        try:
            # 1) Hợp nhất đa góc -> lưới ước lượng
            views: List[Dict[str, Any]] = []
            for pose in self.REQUIRED_POSES:
                frames = sorted(poses.get(pose, []), key=lambda f: f.get("quality", 0), reverse=True)
                for f in frames[:2]:
                    views.append(
                        {
                            "pose": pose,
                            "landmarks": f["landmarks"],
                            "transform": f.get("transform"),
                            "yaw": f.get("yaw", 0.0),
                            "quality": f.get("quality", 0.5),
                        }
                    )

            mesh = build_face_mesh(views, store.get("topology"))
            if mesh["yaw_span"] < settings.FACE_SCAN_MIN_YAW_SPAN:
                warnings.append(
                    f"Biên độ quay đầu chỉ {mesh['yaw_span']:.1f}° (< {settings.FACE_SCAN_MIN_YAW_SPAN}°); "
                    "độ bao phủ 3D thấp, nên quét lại nếu cần mô hình đầy đủ hơn."
                )

            # 2) Xuất mô hình 3D
            model_dir = self._model_dir(session.worker_id, session.scan_id)
            os.makedirs(model_dir, exist_ok=True)
            artifacts: List[Dict[str, Any]] = []

            glb_bytes = export_glb(mesh["vertices"], mesh["faces"], mesh["normals"])
            obj_bytes = export_obj(mesh["vertices"], mesh["faces"], mesh["normals"])
            ply_bytes = export_ply(mesh["vertices"], mesh["faces"])

            for fmt, data, primary in (
                ("GLB", glb_bytes, True),
                ("OBJ", obj_bytes, False),
                ("PLY", ply_bytes, False),
            ):
                fpath = os.path.join(model_dir, f"face_mesh.{fmt.lower()}")
                with open(fpath, "wb") as fh:
                    fh.write(data)
                artifacts.append(
                    {
                        "format": fmt,
                        "path": fpath,
                        "size": len(data),
                        "primary": primary,
                    }
                )

            # 3) Metadata phiên quét
            meta = {
                "worker_id": worker.id,
                "worker_code": worker.worker_code,
                "scan_id": session.scan_id,
                "scan_date": datetime.now().isoformat(timespec="seconds"),
                "scan_type": session.scan_type,
                "scan_status": "COMPLETED",
                "scan_quality": round(
                    float(np.mean([f.get("quality", 0) for fr in poses.values() for f in fr])), 4
                ),
                "model_format": ["GLB", "OBJ", "PLY"],
                "model_version": settings.FACE_MESH_MODEL_VERSION,
                "topology_source": mesh["topology_source"],
                "vertex_count": mesh["vertex_count"],
                "triangle_count": mesh["triangle_count"],
                "landmark_count": session.landmark_count,
                "views_used": mesh["views_used"],
                "view_weights": mesh["view_weights"],
                "yaw_span": round(mesh["yaw_span"], 2),
                "coverage": session.pose_coverage,
                "disclaimer": (
                    "MESH ƯỚC LƯỢNG từ webcam RGB (MediaPipe Face Landmarker 478 điểm). "
                    "KHÔNG phải dữ liệu chiều sâu thật, không dùng cho đo lường sinh trắc hình học."
                ),
                "depth_source": "RGB_ESTIMATED",
            }
            with open(os.path.join(model_dir, "metadata.json"), "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False, indent=2)

            for art in artifacts:
                db.add(
                    Face3DModel(
                        session_id=session.id,
                        worker_id=worker.id,
                        scan_id=session.scan_id,
                        model_format=art["format"],
                        file_path=self._rel(art["path"]),
                        file_size_bytes=art["size"],
                        vertex_count=mesh["vertex_count"],
                        triangle_count=mesh["triangle_count"],
                        point_count=mesh["vertex_count"],
                        is_primary=art["primary"],
                        model_version=settings.FACE_MESH_MODEL_VERSION,
                    )
                )

            session.vertex_count = mesh["vertex_count"]
            session.triangle_count = mesh["triangle_count"]
            session.quality_score = meta["scan_quality"]
            session.status = "COMPLETED"
            session.completed_at = datetime.now()
            db.commit()

            # 4) ArcFace embedding từ các crop 112x112 đã align
            arc = self._create_embeddings(db, session, worker, poses)

            if arc["created"] > 0:
                final_status = FACE_STATUS_REGISTERED
                arc_status = "COMPLETED"
                msg = (
                    f"Đã dựng mô hình 3D ước lượng ({mesh['vertex_count']} đỉnh / "
                    f"{mesh['triangle_count']} mặt) và tạo {arc['created']} embedding ArcFace. "
                    "Đăng ký khuôn mặt hoàn tất."
                )
            else:
                final_status = FACE_STATUS_WAITING_FOR_MODEL
                arc_status = "UNAVAILABLE" if not arc["available"] else "FAILED"
                msg = (
                    "Đã dựng và lưu mô hình 3D ước lượng, nhưng CHƯA tạo được embedding ArcFace "
                    f"({arc['reason']}). Phiên quét được giữ ở trạng thái WAITING_FOR_MODEL — "
                    "chưa thể dùng để nhận diện danh tính."
                )

            session.arcface_status = arc_status
            session.arcface_model_version = arc["model_version"]
            session.embeddings_created = arc["created"]
            session.resulting_face_status = final_status
            session.notes = msg
            db.commit()

            worker_updates: Dict[str, Any] = {
                "face_registration_status": final_status,
                "face_registration_notes": msg,
            }
            if final_status == FACE_STATUS_REGISTERED:
                worker_updates["face_registered_at"] = datetime.now()
                if arc["primary_embedding"] is not None:
                    worker_updates["face_embedding"] = json.dumps(arc["primary_embedding"])
            worker_repository.update(db, worker, worker_updates)
            self._write_worker_metadata(worker)
            db.refresh(session)

            return {
                "session": session,
                "registered": final_status == FACE_STATUS_REGISTERED,
                "arcface_integrated": arc["available"],
                "warnings": warnings + arc["warnings"],
                "message": msg,
            }

        except HTTPException:
            raise
        except (MeshBuildError, Exception) as exc:  # noqa: BLE001
            logger.exception("[FaceScan] Lỗi khi hoàn tất phiên quét %s", session.scan_id)
            session.status = "FAILED"
            session.error_message = str(exc)
            session.resulting_face_status = self._fail_worker_status(worker)
            db.commit()
            worker_repository.update(
                db,
                worker,
                {
                    "face_registration_status": session.resulting_face_status,
                    "face_registration_notes": f"Quét 3D thất bại: {exc}",
                },
            )
            raise HTTPException(
                status_code=500,
                detail=f"Không thể hoàn tất phiên quét: {exc}",
            )

    def _fail_worker_status(self, worker: Worker) -> str:
        """Giữ REGISTERED nếu đã có sinh trắc học hoạt động, ngược lại REGISTRATION_FAILED."""
        return FACE_STATUS_REGISTERED if worker.face_embedding else FACE_STATUS_REGISTRATION_FAILED

    # ── ArcFace ──────────────────────────────────────────────────
    def _create_embeddings(
        self,
        db: Session,
        session: FaceScanSession,
        worker: Worker,
        poses: Dict[str, List[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        warnings: List[str] = []
        info = arcface_recognizer.info()
        if not info["available"]:
            return {
                "available": False,
                "created": 0,
                "reason": info.get("error") or "Chưa có trọng số ArcFace",
                "model_version": None,
                "primary_embedding": None,
                "warnings": [
                    "Chưa có trọng số ArcFace (models/arcface/*.onnx). Không tạo embedding giả.",
                ],
            }

        candidates: List[Dict[str, Any]] = []
        for pose in self.REQUIRED_POSES:
            frames = sorted(poses.get(pose, []), key=lambda f: f.get("quality", 0), reverse=True)
            picked = 0
            for f in frames:
                if picked >= settings.FACE_SCAN_EMBEDDINGS_PER_POSE:
                    break
                aligned_path = f.get("aligned_path")
                if not aligned_path or not os.path.isfile(aligned_path):
                    continue
                img = cv2.imread(aligned_path)
                if img is None:
                    continue
                try:
                    emb = arcface_recognizer.embed_aligned(img)
                except ArcFaceUnavailable as exc:
                    warnings.append(f"Không tạo được embedding cho góc {pose}: {exc}")
                    continue
                ok_emb, why = arcface_recognizer.is_valid_embedding(emb)
                if not ok_emb:
                    warnings.append(f"Embedding góc {pose} không hợp lệ: {why}")
                    continue
                candidates.append(
                    {
                        "pose": pose,
                        "frame_index": f.get("frame_index", 0),
                        "quality": f.get("quality", 0.0),
                        "embedding": [round(float(v), 6) for v in emb],
                        "aligned_path": aligned_path,
                    }
                )
                picked += 1

        if not candidates:
            return {
                "available": True,
                "created": 0,
                "reason": "Không có crop 112x112 hợp lệ (bật FACE_SCAN_KEEP_ALIGNED_CROPS để tạo embedding)",
                "model_version": info["model_version"],
                "primary_embedding": None,
                "warnings": warnings,
            }

        # Chỉ vô hiệu hóa embedding cũ SAU KHI đã tạo được embedding mới.
        db.query(FaceEmbedding).filter(
            FaceEmbedding.worker_id == worker.id, FaceEmbedding.is_active.is_(True)
        ).update({FaceEmbedding.is_active: False}, synchronize_session=False)

        for c in candidates:
            db.add(
                FaceEmbedding(
                    worker_id=worker.id,
                    embedding=c["embedding"],
                    model_name="ArcFace",
                    model_version=info["model_version"],
                    pose_type=c["pose"],
                    quality_score=c["quality"],
                    is_active=True,
                    scan_id=session.scan_id,
                    frame_index=c["frame_index"],
                    aligned_path=c["aligned_path"],
                )
            )
        db.commit()

        primary = max(candidates, key=lambda c: c["quality"])
        return {
            "available": True,
            "created": len(candidates),
            "reason": "OK",
            "model_version": info["model_version"],
            "primary_embedding": primary["embedding"],
            "warnings": warnings,
        }

    # ── Metadata cấp worker ──────────────────────────────────────
    def _write_worker_metadata(self, worker: Worker) -> None:
        """Ghi storage/face_scans/worker_{id}/metadata.json (tổng hợp phiên mới nhất)."""
        try:
            wdir = self.worker_dir(worker.id)
            os.makedirs(wdir, exist_ok=True)
            model_root = os.path.join(wdir, "face_model")
            scans: List[Dict[str, Any]] = []
            if os.path.isdir(model_root):
                for name in sorted(os.listdir(model_root)):
                    meta_path = os.path.join(model_root, name, "metadata.json")
                    if os.path.isfile(meta_path):
                        try:
                            with open(meta_path, "r", encoding="utf-8") as fh:
                                scans.append(json.load(fh))
                        except (OSError, json.JSONDecodeError):
                            continue
            payload = {
                "worker_id": worker.id,
                "worker_code": worker.worker_code,
                "full_name": worker.full_name,
                "face_registration_status": worker.face_registration_status,
                "face_registered_at": worker.face_registered_at.isoformat() if worker.face_registered_at else None,
                "model_version": settings.FACE_MESH_MODEL_VERSION,
                "scan_count": len(scans),
                "latest_scan": scans[-1] if scans else None,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            with open(os.path.join(wdir, "metadata.json"), "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.warning("[FaceScan] Không ghi được metadata worker %s: %s", worker.id, exc)

    # ── Serialize ────────────────────────────────────────────────
    def to_info(self, session: FaceScanSession, worker: Optional[Worker] = None) -> FaceScanSessionInfo:
        models = [
            FaceScanModelInfo(
                model_format=m.model_format,
                file_path=m.file_path,
                file_size_bytes=m.file_size_bytes,
                vertex_count=m.vertex_count,
                triangle_count=m.triangle_count,
                point_count=m.point_count,
                is_primary=bool(m.is_primary),
                model_version=m.model_version,
                download_url=(
                    f"/api/workers/{session.worker_id}/face-scan/sessions/{session.scan_id}/model"
                    f"?format={m.model_format.lower()}"
                ),
            )
            for m in (session.models or [])
        ]
        poses = session.poses_received or []
        if isinstance(poses, str):
            try:
                poses = json.loads(poses)
            except json.JSONDecodeError:
                poses = []
        progress = int(round(len(poses) / len(self.REQUIRED_POSES) * 100)) if poses else 0
        if session.status in ("COMPLETED",):
            progress = 100

        return FaceScanSessionInfo(
            scan_id=session.scan_id,
            worker_id=session.worker_id,
            worker_code=worker.worker_code if worker else "",
            status=session.status,
            scan_type=session.scan_type,
            poses_received=list(poses),
            progress_percent=progress,
            frames_accepted=session.frames_accepted or 0,
            frames_rejected=session.frames_rejected or 0,
            landmark_count=session.landmark_count,
            vertex_count=session.vertex_count,
            triangle_count=session.triangle_count,
            quality_score=session.quality_score,
            pose_coverage=session.pose_coverage,
            arcface_status=session.arcface_status or "PENDING",
            arcface_model_version=session.arcface_model_version,
            embeddings_created=session.embeddings_created or 0,
            face_registration_status=(
                worker.face_registration_status if worker else (session.resulting_face_status or FACE_STATUS_NOT_REGISTERED)
            ),
            models=models,
            message=session.notes or "",
            error_message=session.error_message,
            started_at=session.started_at,
            completed_at=session.completed_at,
        )

    # ── Xóa dữ liệu quét ────────────────────────────────────────
    def delete_session(self, db: Session, session: FaceScanSession, worker: Worker) -> int:
        """
        Xóa dữ liệu quét của một phiên.

        - Phiên CHƯA hoàn tất (đang quét / thất bại): giữ lại bản ghi với trạng thái
          CANCELLED để có dấu vết kiểm toán, chỉ xóa tệp trên đĩa và embedding.
        - Phiên ĐÃ hoàn tất: xóa hẳn bản ghi (yêu cầu xóa dữ liệu sinh trắc học).
        """
        deleted = 0
        for path in (
            self._model_dir(session.worker_id, session.scan_id),
            self._landmarks_path(session.worker_id, session.scan_id),
            self._topology_path(session.worker_id, session.scan_id),
        ):
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
                deleted += 1
            elif os.path.isfile(path):
                try:
                    os.remove(path)
                    deleted += 1
                except OSError:
                    pass

        aligned_dir = self._aligned_dir(session.worker_id)
        if os.path.isdir(aligned_dir):
            for name in os.listdir(aligned_dir):
                if name.startswith(session.scan_id):
                    try:
                        os.remove(os.path.join(aligned_dir, name))
                        deleted += 1
                    except OSError:
                        pass

        db.query(FaceEmbedding).filter(FaceEmbedding.scan_id == session.scan_id).delete(
            synchronize_session=False
        )

        was_completed = session.status == "COMPLETED"
        if was_completed:
            db.delete(session)
        else:
            # Phiên chưa hoàn tất -> đánh dấu hủy, giữ dấu vết kiểm toán.
            session.status = "CANCELLED"
            session.error_message = session.error_message or "Phiên quét đã bị hủy."
            session.completed_at = session.completed_at or datetime.now()
        db.commit()

        # Nếu không còn embedding hoạt động -> hạ trạng thái công nhân
        remaining = (
            db.query(FaceEmbedding)
            .filter(FaceEmbedding.worker_id == worker.id, FaceEmbedding.is_active.is_(True))
            .count()
        )
        if remaining == 0:
            worker_repository.update(
                db,
                worker,
                {
                    "face_registration_status": FACE_STATUS_NOT_REGISTERED,
                    "face_registration_notes": "Đã xóa dữ liệu quét khuôn mặt theo yêu cầu.",
                    "face_embedding": None,
                    "face_registered_at": None,
                },
                allow_none_keys={"face_embedding", "face_registered_at"},
            )
        self._write_worker_metadata(worker)
        logger.info("[FaceScan] Đã xóa phiên %s của worker_id=%s", session.scan_id, worker.id)
        return deleted

    # ── Capabilities ────────────────────────────────────────────
    @staticmethod
    def capabilities() -> Dict[str, Any]:
        info = arcface_recognizer.info()
        return {
            "arcface": info,
            "face_mesh": {
                "engine": "MediaPipe Face Landmarker (Tasks Vision, WASM)",
                "landmark_count": 478,
                "model_version": settings.FACE_MESH_MODEL_VERSION,
                "mesh_type": "RGB_ESTIMATED_MESH",
                "output_formats": ["GLB", "OBJ", "PLY", "JSON"],
            },
            "depth_supported": False,
        }


face_scan_service = FaceScanService()
