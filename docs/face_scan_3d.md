# Quét khuôn mặt 3D & Đăng ký ArcFace (v2.1)

Tài liệu này mô tả chức năng **quét khuôn mặt 3D trực tiếp** thay thế hoàn toàn quy trình
"chụp 3 ảnh FRONT / LEFT / RIGHT" trước đây.

---

## 0. Tuyên bố kỹ thuật bắt buộc (đọc trước)

| Câu hỏi | Trả lời trung thực |
|---|---|
| Có phải quét 3D có chiều sâu thật? | **Không**, nếu chỉ có webcam RGB. |
| Vậy mô hình 3D là gì? | **Lưới ước lượng** (`RGB_ESTIMATED_MESH`) dựng từ 478 landmark của MediaPipe Face Landmarker + ma trận biến đổi đầu của từng góc quay, hợp nhất đa góc có trọng số. |
| Có tạo dữ liệu depth giả không? | **Không.** Backend từ chối `scan_type = DEPTH_SENSOR_MESH` khi chưa cấu hình depth camera (HTTP 400). |
| Có tạo embedding giả khi thiếu weights không? | **Không.** Thiếu weights → phiên quét ở `WAITING_FOR_MODEL`, `workers.face_embedding = NULL`, không báo đăng ký thành công. |
| ArcFace nhận lưới 3D? | **Không.** ArcFace chỉ nhận ảnh 2D 112×112 đã align từ frame webcam. |

Mọi `metadata.json` của mô hình đều ghi `scan_type`, `depth_source: RGB_ESTIMATED` và
`disclaimer` để không ai hiểu nhầm đây là bản quét hình học chính xác.

---

## 1. Kiến trúc

```text
┌──────────────────────── Trình duyệt (Streamlit component) ────────────────────────┐
│ MediaPipe Face Landmarker (WASM, vendor cục bộ)                                   │
│   • 478 landmark + facialTransformationMatrixes mỗi frame                          │
│   • Vẽ lưới tesselation 2.556 cạnh lên canvas (hiệu ứng thị sai 3D theo yaw)       │
│   • Máy trạng thái 4 bước: FRONT → LEFT → RIGHT → FINAL                            │
│   • Tự chọn 3 frame tốt nhất mỗi góc (độ nét Laplacian + kích thước mặt + pose)     │
└───────────────┬───────────────────────────────────────────────────────────────────┘
                │ fetch (Bearer token HR)
                ▼
┌──────────────────────── FastAPI backend ──────────────────────────────────────────┐
│ routers/face_scan.py        – phân quyền, consent, audit log                       │
│ services/face_scan_service.py – vòng đời phiên, kiểm chất lượng, lưu trữ           │
│ ai/face_mesh/mesh_builder.py  – hợp nhất đa góc, OBJ/PLY/GLB                        │
│ ai/arcface/recognizer.py      – align 5 điểm + ArcFace ONNX 512-d                  │
└───────────────┬───────────────────────────────────────────────────────────────────┘
                ▼
   MySQL (face_scan_sessions, face_3d_models, face_consents, face_embeddings)
   storage/face_scans/worker_{id}/...
```

### Vì sao MediaPipe chạy ở trình duyệt?

- Webcam chỉ tồn tại ở phía client; chạy landmarker ngay trên frame video cho phép vẽ
  lưới theo thời gian thực (30 FPS) mà không phải stream video lên server.
- Không cần cài `mediapipe` Python (bản Python hiện không có wheel cho Python 3.14).
- Toàn bộ WASM + model `.task` được đóng gói trong `frontend/components/face_scan_3d/vendor/`
  nên **không phụ thuộc CDN**, chạy được offline.

---

## 2. Dựng mô hình 3D (thuật toán)

`backend/app/ai/face_mesh/mesh_builder.py`

1. **Back-project**: với mỗi frame, landmark chuẩn hoá `(x, y, z)` được đưa về không gian
   camera với tiêu cự giả định (HFOV ≈ 63°) và `depth = Z0 − z`.
2. **Về head space**: dùng ma trận quay `R` của frame (`p_head = Rᵀ · (p_cam − centroid)`)
   rồi xoay về hệ của frame FRONT: `p_ref = Rᵀ_view · R_ref · p_head`.
   Chỉ dùng **phép quay + căn tâm**, không dùng translation thô (đơn vị khác nhau giữa
   canonical model và landmark ảnh).
3. **Hợp nhất có trọng số**: trọng số mỗi góc = `cos(yaw) × (0.5 + 0.5·quality)`,
   chuẩn hoá tổng = 1. Đây là điểm khác biệt thật so với "chỉ lấy ảnh FRONT": các góc
   LEFT/RIGHT đóng góp biên dạng hai bên má.
4. **Topology**: trình duyệt gửi danh sách cạnh tesselation (2.556 cạnh); backend khôi phục
   tam giác bằng 3-chu trình trong đồ thị cạnh, rồi lọc mặt suy biến / cạnh > 0.35.
   Nếu thiếu topology → fallback Delaunay 2.5D trên hình chiếu trước.
5. **Chuẩn hoá tỉ lệ**: chia cho kích thước lớn nhất (đơn vị tuỳ ý, không phải mm/cm).

Đầu ra: `vertices (478×3)`, `faces (≈900×3)`, `normals`, `yaw_span`, `view_weights`.

---

## 3. ArcFace

`backend/app/ai/arcface/recognizer.py`

```text
Frame JPEG (RAM) → decode OpenCV → 5 điểm landmark (mắt×2, mũi, khoé miệng×2)
→ estimateAffinePartial2D về template 112×112 chuẩn InsightFace
→ ArcFace ONNX (w600k_r50) → vector 512-d → chuẩn hoá L2 → face_embeddings
```

- Model: `models/arcface/w600k_r50.onnx` (InsightFace buffalo_l, recognition).
- Runtime: `onnxruntime` CPU, không cần build Cython như gói `insightface`.
- Số embedding: tối đa `FACE_SCAN_EMBEDDINGS_PER_POSE` (mặc định 2) cho mỗi góc,
  ưu tiên frame có `quality` cao nhất → tối đa 8 embedding/phiên (4 góc).
- Ghi vào `face_embeddings`: `worker_id`, `embedding`, `model_name='ArcFace'`,
  `model_version`, `pose_type`, `quality_score`, `scan_id`, `frame_index`, `aligned_path`,
  `is_active=1`.
- **Đăng ký lại**: chỉ set `is_active=0` cho embedding cũ **sau khi** đã tạo xong embedding
  mới. Thất bại → giữ nguyên dữ liệu cũ.
- `workers.face_embedding` (cột legacy) được ghi vector tốt nhất để luồng kiosk cũ vẫn đọc được.

Kiểm chứng thực tế trên ảnh có sẵn trong `storage/workers/`:
cùng người ≈ `1.000`, khác người ≈ `0.047` (cosine) → tách biệt rõ với ngưỡng 0.5.

---

## 4. Trạng thái

`workers.face_registration_status`:

| Trạng thái | Ý nghĩa |
|---|---|
| `NOT_REGISTERED` | Chưa có dữ liệu sinh trắc học |
| `SCANNING` | Đang trong phiên quét 3D |
| `SCAN_COMPLETED` | Đã nhận đủ 4 góc, chưa xử lý |
| `PROCESSING` | Đang dựng mesh + tạo embedding |
| `REGISTERED` | Đã có embedding ArcFace hoạt động |
| `WAITING_FOR_MODEL` | Đã lưu mesh, **chưa** có embedding (thiếu weights) |
| `REGISTRATION_FAILED` | Phiên quét lỗi và không có dữ liệu cũ để giữ |
| `REGISTERING` | Legacy của API `face-registration/prepare` (v2.0) |

`face_scan_sessions.status`: `SCANNING → SCAN_COMPLETED → PROCESSING → COMPLETED`
(hoặc `FAILED` / `CANCELLED`).

---

## 5. API

Tất cả nằm dưới `/api`, yêu cầu Bearer token.

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| GET | `/face-scan/capabilities` | HR, ADMIN | Trạng thái weights ArcFace, engine mesh, `depth_supported=false` |
| POST | `/workers/{id}/face-consent` | HR | Ghi nhận / thu hồi đồng ý sinh trắc học |
| GET | `/workers/{id}/face-consent` | HR, ADMIN | Trạng thái consent |
| POST | `/workers/{id}/face-scan/sessions` | HR | Khởi tạo phiên (bắt buộc consent) |
| PUT | `/workers/{id}/face-scan/sessions/{scan_id}/poses` | HR | Gửi 1 góc (FRONT/LEFT/RIGHT/FINAL) + topology |
| GET | `/workers/{id}/face-scan/sessions/{scan_id}` | HR, ADMIN | Trạng thái phiên |
| GET | `/workers/{id}/face-scan/latest` | HR, ADMIN | Phiên + mô hình mới nhất (metadata only) |
| POST | `/workers/{id}/face-scan/sessions/{scan_id}/complete` | HR | Dựng mesh + tạo embedding |
| GET | `/workers/{id}/face-scan/sessions/{scan_id}/model?format=glb` | HR, ADMIN | Tải GLB/OBJ/PLY (ghi audit log) |
| DELETE | `/workers/{id}/face-scan/sessions/{scan_id}` | HR (scope), ADMIN | Xóa mesh + landmark + embedding của phiên |

Giữ nguyên (không tạo trùng lặp):
`POST /api/workers/{id}/face-registration/prepare`, `.../cancel` — API legacy v2.0 vẫn hoạt động
nhưng **không còn xuất hiện trên giao diện HR**.

Không endpoint nào trả embedding ra ngoài.

---

## 6. Lưu trữ

```text
storage/face_scans/
└── worker_{worker_id}/
    ├── metadata.json                     # tổng hợp: trạng thái, danh sách phiên, scan mới nhất
    ├── face_mesh/
    │   ├── {scan_id}_landmarks.json      # landmark + transform + chất lượng từng frame
    │   ├── {scan_id}_topology.json       # (tuỳ chọn) danh sách cạnh
    │   └── aligned/
    │       └── {scan_id}_{pose}_{i}.jpg  # crop 112×112 đã align (phục vụ ArcFace)
    └── face_model/
        └── {scan_id}/
            ├── face_mesh.glb             # hiển thị 3D (glTF 2.0 binary)
            ├── face_mesh.obj             # hình học + pháp tuyến
            ├── face_mesh.ply             # point cloud / mesh ASCII
            └── metadata.json             # worker_id, scan_id, scan_date, scan_quality,
                                          # scan_type, model_format, model_version, scan_status
```

- `metadata.json` (cấp phiên) chứa đủ các trường yêu cầu: `worker_id`, `scan_id`,
  `scan_date`, `scan_quality`, `scan_type`, `model_format`, `model_version`, `scan_status`,
  cộng thêm `topology_source`, `views_used`, `view_weights`, `disclaimer`.
- **Không lưu frame webcam gốc** (`FACE_SCAN_KEEP_RAW_FRAMES=false`).
  Chỉ lưu crop 112×112 đã align (`FACE_SCAN_KEEP_ALIGNED_CROPS=true`) để có thể tạo embedding
  sau khi bổ sung weights mà không cần quét lại. Tắt bằng biến môi trường nếu không muốn giữ.

---

## 7. Bảo mật & quyền riêng tư

- **Ghi dữ liệu khuôn mặt: chỉ HR** (`require_hr`). ADMIN nhận 403 khi cố tạo phiên/gửi frame/hoàn tất.
- **Đọc/tải/xóa: HR trong `department_scope` + ADMIN** (ADMIN chỉ giám sát, mọi thao tác đều ghi `audit_logs`).
- **Consent bắt buộc**: không có `face_consents` đang hiệu lực → HTTP 409 khi tạo phiên.
- Chặn path traversal khi tải mô hình (file phải nằm trong `storage/face_scans`).
- Không lưu frame trong `localStorage`/`sessionStorage`; dữ liệu chỉ ở RAM tab rồi gửi thẳng backend.

---

## 8. Cấu hình (`.env`)

```env
FACE_SCAN_PATH=storage/face_scans
FACE_SCAN_MAX_FRAMES_PER_POSE=6
FACE_SCAN_EMBEDDINGS_PER_POSE=2
FACE_SCAN_KEEP_ALIGNED_CROPS=true
FACE_SCAN_KEEP_RAW_FRAMES=false
FACE_SCAN_MIN_FACE_PIXELS=110
FACE_SCAN_MIN_SHARPNESS=12
FACE_SCAN_MIN_BRIGHTNESS=35
FACE_SCAN_MAX_BRIGHTNESS=232
FACE_SCAN_MIN_YAW_SPAN=30
ARCFACE_MODEL_PATH=models/arcface
ARCFACE_MODEL_FILE=w600k_r50.onnx
ARCFACE_MODEL_VERSION=buffalo_l/w600k_r50
```

---

## 9. Cài đặt

```powershell
# 1. Thư viện
.\venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Migration (idempotent, không phá bảng cũ)
.\venv\Scripts\python.exe database/migrate_v2_2_face_scan_3d.py

# 3. Trọng số ArcFace: đặt w600k_r50.onnx vào models/arcface/
#    (không commit vào git; xem docs/model_weights.md)

# 4. Chạy
.\run_backend.bat
.\run_frontend.bat
```

Nếu **không** có `models/arcface/w600k_r50.onnx`: hệ thống vẫn quét và lưu mesh 3D, nhưng
`/api/face-scan/capabilities` trả `arcface.available = false` và phiên quét kết thúc ở
`WAITING_FOR_MODEL`.

---

## 10. Giới hạn đã biết

- Mesh là **ước lượng**, không dùng được cho đo khoảng cách/thể tích hay so khớp hình học.
- Không có depth camera → không thể "ghép đám mây điểm thật"; `DEPTH_SENSOR_MESH` bị chặn.
- MediaPipe cần WebGL/WASM; trình duyệt quá cũ hoặc chặn WebAssembly sẽ không chạy được.
- Chất lượng phụ thuộc ánh sáng: ngưỡng mặc định từ chối frame tối/mờ/răng cưa.
- Ngưỡng nhận diện 1:N vẫn là `FACE_MATCH_THRESHOLD = 0.5` (mặc định), **chưa** hiệu chỉnh
  trên tập ảnh công trường thật (xem `docs/phase2_arcface_architecture.md` mục 3).
