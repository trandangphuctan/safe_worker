"""
Kiểm thử quy trình quét khuôn mặt 3D + ArcFace enrollment (v2.1).

Phạm vi:
    1. Capabilities: báo đúng trạng thái weights ArcFace, không hỗ trợ depth thật.
    2. RBAC: chỉ HR được tạo phiên quét; ADMIN chỉ đọc; bắt buộc consent.
    3. Vòng đời phiên: SCANNING -> SCAN_COMPLETED -> PROCESSING -> COMPLETED.
    4. Dựng mô hình: GLB/OBJ/PLY hợp lệ, metadata ghi rõ đây là mesh ƯỚC LƯỢNG.
    5. ArcFace: embedding 512-d chuẩn hoá L2 lưu vào face_embeddings.
    6. Tải mô hình có phân quyền + audit log; xóa dữ liệu quét.

Dữ liệu landmark: `tests/fixtures/face_landmarks_real.json` là kết quả thật của
MediaPipe Face Landmarker trên một ảnh khuôn mặt có sẵn trong storage/workers.
Các góc LEFT/RIGHT/FINAL được tạo bằng cách áp phép quay quanh trục Y vào
ma trận biến đổi + co hình chiếu landmark — chỉ phục vụ test, không phải dữ liệu
webcam thật và không được dùng để tuyên bố hệ thống đã kiểm thử với người thật.
"""

import base64
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import settings
from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.audit_log import AuditLog
from backend.app.models.face_embedding import FaceEmbedding
from backend.app.models.face_scan import Face3DModel, FaceScanSession
from backend.app.models.worker import Worker
from backend.app.repositories.admin_repository import admin_repository
from backend.app.services.auth_service import auth_service

FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "face_landmarks_real.json"
FACE_IMAGE = PROJECT_ROOT / "storage" / "workers" / "KHDL2411033_20261110_181556.jpg"


def _rot_y_matrix(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    return m


def _pose_frame(image_b64: str, fixture: dict, yaw: float) -> dict:
    """Tạo payload 1 frame cho góc quay `yaw` từ landmark thật."""
    lm = np.asarray(fixture["landmarks"], dtype=np.float64).copy()
    matrix = np.asarray(fixture["transform_matrix"], dtype=np.float64).reshape(4, 4, order="F")
    if yaw:
        cx = lm[:, 0].mean()
        lm[:, 0] = cx + (lm[:, 0] - cx) * math.cos(math.radians(abs(yaw)))
        lm[:, 2] = lm[:, 2] - 0.05 * math.sin(math.radians(yaw))
    rotated = (matrix @ _rot_y_matrix(yaw)).reshape(-1, order="F")
    return {
        "image_base64": image_b64,
        "landmarks": [[round(float(v), 6) for v in p] for p in lm],
        "keypoints5": fixture["keypoints5"],
        "transform_matrix": [float(v) for v in rotated],
        "yaw": yaw,
        "pitch": 0.0,
        "roll": 0.0,
        "timestamp_ms": 1000,
        "quality_hint": 0.8,
    }


def _topology_edges(fixture: dict) -> list:
    """
    Danh sách cạnh dùng cho test, dựng từ chính landmark thật.

    Trình duyệt gửi tesselation gốc của MediaPipe; ở test (không có browser) ta
    dựng một lưới tam giác hợp lệ trên cùng tập 478 điểm để kiểm tra nhánh
    "edges -> triangles" của backend với số cạnh tương đương thực tế.
    """
    from backend.app.ai.face_mesh.mesh_builder import delaunay_2d

    pts = np.asarray(fixture["landmarks"], dtype=np.float64)
    faces = delaunay_2d(pts)
    edges = set()
    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        for u, v in ((a, b), (b, c), (c, a)):
            edges.add((min(u, v), max(u, v)))
    return [list(e) for e in sorted(edges)]


class TestFaceScan3D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_storage = tempfile.mkdtemp(prefix="sw_facescan_")
        cls._prev_scan_path = settings.FACE_SCAN_PATH
        settings.FACE_SCAN_PATH = os.path.join(cls.tmp_storage, "face_scans")

        cls.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        def override_get_db():
            db = cls.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls._prev_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)

        db = cls.TestingSessionLocal()
        try:
            admin_repository.create(
                db, username="admin_fs", password_hash=auth_service.hash_password("admin123"),
                full_name="Admin FS", role="ADMIN", status="ACTIVE", department_scope="ALL",
            )
            admin_repository.create(
                db, username="hr_fs", password_hash=auth_service.hash_password("hr123"),
                full_name="HR FS", role="HR", status="ACTIVE", department_scope="ALL",
            )
            w = Worker(worker_code="FS001", full_name="Người Quét Thử", status="ACTIVE",
                       face_registration_status="NOT_REGISTERED")
            db.add(w)
            db.commit()
            cls.worker_id = w.id
        finally:
            db.close()

        cls.hr_token = cls._login("hr_fs", "hr123")
        cls.admin_token = cls._login("admin_fs", "admin123")

    @classmethod
    def _login(cls, username: str, password: str) -> str:
        res = cls.client.post("/api/auth/login", json={"username": username, "password": password})
        assert res.status_code == 200, res.text
        return res.json()["access_token"]

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = cls._prev_override
        settings.FACE_SCAN_PATH = cls._prev_scan_path
        shutil.rmtree(cls.tmp_storage, ignore_errors=True)

    def _hr(self):
        return {"Authorization": f"Bearer {self.hr_token}"}

    def _adm(self):
        return {"Authorization": f"Bearer {self.admin_token}"}

    def _image_b64(self) -> str:
        if FACE_IMAGE.exists():
            return "data:image/jpeg;base64," + base64.b64encode(FACE_IMAGE.read_bytes()).decode()
        self.skipTest("Thiếu ảnh khuôn mặt mẫu thật trong storage/workers")
        return ""

    def _db(self):
        return self.TestingSessionLocal()

    # ── 1. Capabilities ─────────────────────────────────────────
    def test_01_capabilities_report_honestly(self):
        res = self.client.get("/api/face-scan/capabilities", headers=self._hr())
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertIn("arcface", body)
        self.assertFalse(body["depth_supported"])
        self.assertIn("ước lượng", body["disclaimer"].lower())
        self.assertEqual(body["face_mesh"]["landmark_count"], 478)
        self.assertEqual(body["face_mesh"]["mesh_type"], "RGB_ESTIMATED_MESH")

    # ── 2. Consent & RBAC ───────────────────────────────────────
    def test_02_consent_required_and_rbac(self):
        # Chưa có consent + không ack -> 409
        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": False, "scan_type": "RGB_ESTIMATED_MESH"},
            headers=self._hr(),
        )
        self.assertEqual(res.status_code, 409)

        # ADMIN không được tạo phiên quét
        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True},
            headers=self._adm(),
        )
        self.assertEqual(res.status_code, 403)

        # Depth camera chưa có -> từ chối trung thực
        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True, "scan_type": "DEPTH_SENSOR_MESH"},
            headers=self._hr(),
        )
        self.assertIn(res.status_code, (400, 409))

        # Ghi nhận consent hợp lệ
        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-consent",
            json={"consent_version": "1.0", "method": "HR_WITNESSED", "granted": True},
            headers=self._hr(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["consent_granted"])

    # ── 3. Vòng đời đầy đủ ──────────────────────────────────────
    def test_03_full_scan_lifecycle(self):
        if not FIXTURE.exists():
            self.skipTest("Thiếu fixture landmark")

        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        img_b64 = self._image_b64()

        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True, "is_re_register": False,
                  "device_info": {"test": "unittest"}},
            headers=self._hr(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        scan = res.json()["session"]
        scan_id = scan["scan_id"]
        self.assertEqual(scan["status"], "SCANNING")
        self.assertEqual(scan["face_registration_status"], "SCANNING")
        self.assertEqual(scan["scan_type"], "RGB_ESTIMATED_MESH")

        poses = {"FRONT": 0.0, "LEFT": 25.0, "RIGHT": -25.0, "FINAL": 3.0}
        topology = _topology_edges(fixture)
        for pose, yaw in poses.items():
            payload = {
                "pose": pose,
                "frames": [_pose_frame(img_b64, fixture, yaw)],
                "coverage": {"frames": 1},
            }
            if pose == "FRONT":
                payload["topology_edges"] = topology
            r = self.client.put(
                f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/poses",
                json=payload, headers=self._hr(),
            )
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(r.json()["success"], r.text)

        r_state = self.client.get(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}", headers=self._adm()
        )
        self.assertEqual(r_state.json()["status"], "SCAN_COMPLETED")
        self.assertEqual(r_state.json()["progress_percent"], 100)
        self.assertEqual(sorted(r_state.json()["poses_received"]),
                         ["FINAL", "FRONT", "LEFT", "RIGHT"])

        r_done = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/complete",
            headers=self._hr(),
        )
        self.assertEqual(r_done.status_code, 200, r_done.text)
        body = r_done.json()
        sess = body["session"]

        self.assertEqual(sess["status"], "COMPLETED")
        self.assertGreater(sess["vertex_count"], 400)
        self.assertGreater(sess["triangle_count"], 100)

        # ArcFace thật -> phải đăng ký được; nếu máy không có weights -> WAITING_FOR_MODEL
        cap = self.client.get("/api/face-scan/capabilities", headers=self._hr()).json()
        expect_arc = bool(cap["arcface"]["available"])
        self.assertEqual(body["arcface_integrated"], expect_arc)
        if body["arcface_integrated"]:
            self.assertTrue(body["registered"])
            self.assertGreater(sess["embeddings_created"], 0)
            self.assertEqual(sess["face_registration_status"], "REGISTERED")
        else:
            self.assertFalse(body["registered"])
            self.assertEqual(sess["face_registration_status"], "WAITING_FOR_MODEL")
            self.assertEqual(sess["embeddings_created"], 0)

        # File mô hình tồn tại + đúng định dạng
        formats = {m["model_format"] for m in sess["models"]}
        self.assertEqual(formats, {"GLB", "OBJ", "PLY"})
        for m in sess["models"]:
            path = PROJECT_ROOT / m["file_path"]
            self.assertTrue(path.exists(), m["file_path"])
            self.assertGreater(m["file_size_bytes"], 0)

        glb_path = next(PROJECT_ROOT / m["file_path"] for m in sess["models"] if m["model_format"] == "GLB")
        data = glb_path.read_bytes()
        magic, version, length = struct.unpack("<4sII", data[:12])
        self.assertEqual(magic, b"glTF")
        self.assertEqual(version, 2)
        self.assertEqual(length, len(data))

        obj_text = next(
            PROJECT_ROOT / m["file_path"] for m in sess["models"] if m["model_format"] == "OBJ"
        ).read_text(encoding="utf-8")
        self.assertIn("v ", obj_text)
        self.assertIn("f ", obj_text)
        self.assertIn("estimated", obj_text)

        ply_text = next(
            PROJECT_ROOT / m["file_path"] for m in sess["models"] if m["model_format"] == "PLY"
        ).read_text(encoding="utf-8")
        self.assertTrue(ply_text.startswith("ply\nformat ascii 1.0"))

        # metadata.json: ghi rõ loại mô hình ước lượng
        meta_path = glb_path.parent / "metadata.json"
        self.assertTrue(meta_path.exists())
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["scan_type"], "RGB_ESTIMATED_MESH")
        self.assertEqual(meta["depth_source"], "RGB_ESTIMATED")
        self.assertIn("ƯỚC LƯỢNG", meta["disclaimer"])
        self.assertEqual(meta["worker_id"], self.worker_id)

        # Metadata cấp worker
        worker_meta = Path(settings.FACE_SCAN_PATH) / f"worker_{self.worker_id}" / "metadata.json"
        self.assertTrue(worker_meta.exists())
        wm = json.loads(worker_meta.read_text(encoding="utf-8"))
        self.assertEqual(wm["worker_id"], self.worker_id)
        self.assertGreaterEqual(wm["scan_count"], 1)

        # DB: embeddings + trạng thái worker
        db = self.TestingSessionLocal()
        try:
            worker = db.query(Worker).filter(Worker.id == self.worker_id).first()
            self.assertEqual(worker.face_registration_status, sess["face_registration_status"])
            embs = (
                db.query(FaceEmbedding)
                .filter(FaceEmbedding.worker_id == self.worker_id, FaceEmbedding.is_active.is_(True))
                .all()
            )
            if body["arcface_integrated"]:
                self.assertGreaterEqual(len(embs), 1)
                vec = np.asarray(embs[0].embedding, dtype=np.float32)
                self.assertEqual(vec.shape[0], settings.ARCFACE_EMBEDDING_DIM)
                self.assertAlmostEqual(float(np.linalg.norm(vec)), 1.0, places=3)
                self.assertEqual(embs[0].model_name, "ArcFace")
                self.assertEqual(embs[0].scan_id, scan_id)
                self.assertTrue(worker.face_embedding)
            else:
                self.assertEqual(len(embs), 0)
                self.assertIsNone(worker.face_embedding)

            models = db.query(Face3DModel).filter(Face3DModel.scan_id == scan_id).all()
            self.assertEqual(len(models), 3)
        finally:
            db.close()

        # 4. Tải mô hình + audit
        r_dl = self.client.get(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/model?format=glb",
            headers=self._hr(),
        )
        self.assertEqual(r_dl.status_code, 200)
        self.assertEqual(r_dl.content[:4], b"glTF")

        db = self.TestingSessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "DOWNLOAD_FACE_3D_MODEL").all()
            self.assertGreaterEqual(len(logs), 1)
            starts = db.query(AuditLog).filter(AuditLog.action == "START_FACE_SCAN_3D").all()
            self.assertGreaterEqual(len(starts), 1)
        finally:
            db.close()

        # 5. Xóa dữ liệu quét
        r_del = self.client.delete(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}", headers=self._adm()
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(glb_path.exists())

        db = self.TestingSessionLocal()
        try:
            self.assertIsNone(db.query(FaceScanSession).filter(FaceScanSession.scan_id == scan_id).first())
            remaining = (
                db.query(FaceEmbedding).filter(FaceEmbedding.scan_id == scan_id).count()
            )
            self.assertEqual(remaining, 0)
            worker = db.query(Worker).filter(Worker.id == self.worker_id).first()
            self.assertEqual(worker.face_registration_status, "NOT_REGISTERED")
        finally:
            db.close()

    # ── 4. Thiếu góc quét -> không được hoàn tất ─────────────────
    def test_04_incomplete_scan_cannot_complete(self):
        if not FIXTURE.exists():
            self.skipTest("Thiếu fixture landmark")
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        img_b64 = self._image_b64()

        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True}, headers=self._hr(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        scan_id = res.json()["session"]["scan_id"]

        self.client.put(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/poses",
            json={"pose": "FRONT", "frames": [_pose_frame(img_b64, fixture, 0.0)]},
            headers=self._hr(),
        )
        r = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/complete",
            headers=self._hr(),
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("FRONT/LEFT/RIGHT/FINAL", r.json()["detail"])

    # ── 4b. Thiếu góc KHÔNG được kết thúc phiên: vẫn quét tiếp được ──
    def test_04b_incomplete_scan_stays_resumable(self):
        """
        Regression: complete() thiếu góc trước đây set status=FAILED vĩnh viễn,
        khiến HR không thể quét bổ sung (mọi PUT /poses trả 409).
        Lỗi kiểm tra dữ liệu phải giữ phiên ở SCANNING.
        """
        if not FIXTURE.exists():
            self.skipTest("Thiếu fixture landmark")
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        img_b64 = self._image_b64()

        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True}, headers=self._hr(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        scan_id = res.json()["session"]["scan_id"]

        self.client.put(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/poses",
            json={"pose": "FRONT", "frames": [_pose_frame(img_b64, fixture, 0.0)]},
            headers=self._hr(),
        )
        # Cố hoàn tất khi còn thiếu góc -> lỗi 400
        r = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/complete",
            headers=self._hr(),
        )
        self.assertEqual(r.status_code, 400)

        # Phiên phải vẫn SCANNING -> vẫn gửi được góc tiếp theo
        s = self.client.get(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}",
            headers=self._hr(),
        ).json()
        self.assertEqual(s.get("status"), "SCANNING")

        r = self.client.put(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/poses",
            json={"pose": "LEFT", "frames": [_pose_frame(img_b64, fixture, 26.0)]},
            headers=self._hr(),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["accepted_frames"], 1)

    # ── 4c. Hủy phiên chưa hoàn tất: giữ dấu vết kiểm toán, chặn gửi thêm ──
    def test_04c_cancelled_session_kept_for_audit(self):
        """Regression: xóa phiên chưa hoàn tất phải đánh dấu CANCELLED, không xóa hẳn bản ghi."""
        res = self.client.post(
            f"/api/workers/{self.worker_id}/face-scan/sessions",
            json={"consent_ack": True}, headers=self._hr(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        scan_id = res.json()["session"]["scan_id"]

        r = self.client.delete(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}",
            headers=self._hr(),
        )
        self.assertEqual(r.status_code, 200, r.text)

        # Vẫn tra cứu được để kiểm toán, trạng thái = CANCELLED
        s = self.client.get(
            f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}",
            headers=self._hr(),
        )
        self.assertEqual(s.status_code, 200)
        self.assertEqual(s.json().get("status"), "CANCELLED")

        # Không nhận thêm dữ liệu sau khi hủy
        if FIXTURE.exists():
            fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
            r = self.client.put(
                f"/api/workers/{self.worker_id}/face-scan/sessions/{scan_id}/poses",
                json={"pose": "FRONT", "frames": [_pose_frame(self._image_b64(), fixture, 0.0)]},
                headers=self._hr(),
            )
            self.assertEqual(r.status_code, 409)

        db = self._db()
        try:
            row = db.query(FaceScanSession).filter(FaceScanSession.scan_id == scan_id).first()
            self.assertIsNotNone(row)
            self.assertEqual(row.status, "CANCELLED")
        finally:
            db.close()

    # ── 4d. ArcFace không sẵn sàng -> WAITING_FOR_MODEL, không tạo embedding giả ──
    def test_04d_invalid_embedding_rejected(self):
        """Embedding rỗng / sai chiều / NaN phải bị chặn trước khi ghi DB."""
        from backend.app.ai.arcface.recognizer import arcface_recognizer

        ok, reason = arcface_recognizer.is_valid_embedding(np.zeros(512, dtype=np.float32))
        self.assertFalse(ok)
        self.assertTrue(reason)

        ok, reason = arcface_recognizer.is_valid_embedding(np.random.rand(256).astype(np.float32))
        self.assertFalse(ok)
        self.assertIn("256", reason)

        ok, reason = arcface_recognizer.is_valid_embedding(
            np.full(512, np.nan, dtype=np.float32)
        )
        self.assertFalse(ok)

        good = np.random.rand(512).astype(np.float32)
        good /= np.linalg.norm(good)
        ok, reason = arcface_recognizer.is_valid_embedding(good)
        self.assertTrue(ok, reason)


class TestMeshBuilderUnits(unittest.TestCase):
    """Đơn vị thuần: topology, GLB, và việc từ chối dựng lưới khi thiếu pose."""

    def test_edges_to_triangles(self):
        from backend.app.ai.face_mesh.mesh_builder import triangles_from_edges

        tris = triangles_from_edges([[0, 1], [1, 2], [0, 2], [2, 3], [1, 3]], 4)
        self.assertEqual(tris.tolist(), [[0, 1, 2], [1, 2, 3]])

    def test_glb_structure(self):
        from backend.app.ai.face_mesh.mesh_builder import export_glb

        verts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
        faces = np.array([[0, 1, 2]], dtype=np.int32)
        data = export_glb(verts, faces)
        magic, version, length = struct.unpack("<4sII", data[:12])
        self.assertEqual((magic, version), (b"glTF", 2))
        self.assertEqual(length, len(data))
        jlen, jtype = struct.unpack("<I4s", data[12:20])
        self.assertEqual(jtype, b"JSON")
        gltf = json.loads(data[20:20 + jlen])
        self.assertEqual(gltf["accessors"][0]["count"], 3)
        self.assertEqual(gltf["accessors"][2]["count"], 3)

    def test_fuse_requires_transform(self):
        from backend.app.ai.face_mesh.mesh_builder import MeshBuildError, build_face_mesh

        fake = {
            "pose": "FRONT",
            "landmarks": [[0.5, 0.5, 0.0]] * 478,
            "transform": None,
            "yaw": 0.0,
            "quality": 0.5,
        }
        with self.assertRaises(MeshBuildError):
            build_face_mesh([fake], None)

    def test_arcface_unavailable_when_no_weights(self):
        from backend.app.ai.arcface.recognizer import ArcFaceRecognizer

        rec = ArcFaceRecognizer(model_dir="/tmp/khong_ton_tai", model_file="missing.onnx")
        self.assertFalse(rec.available)
        self.assertIn("Không tìm thấy", rec.load_error or "")
        with self.assertRaises(Exception):
            rec.embed_aligned(np.zeros((112, 112, 3), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main(verbosity=2)
