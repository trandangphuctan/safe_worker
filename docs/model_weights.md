# Model PPE 5 class dùng cho demo

- Trọng số đang dùng: `models/yolo/best.pt` (87.653.114 byte).
- Nguồn: [princeprajapati01/YOLO-Safety-and-OCR-Pipelines](https://github.com/princeprajapati01/YOLO-Safety-and-OCR-Pipelines).
- File gốc: `ppe_safety_detection/best.pt`.
- Theo README nguồn: model PPE thuộc dòng YOLOv8. Đây không phải YOLO11 hay trọng số gốc của thành viên nhóm.
- Revision: `2342bd8b9bd034490399851d53f40e750658ded5`.
- [Link tải cố định](https://raw.githubusercontent.com/princeprajapati01/YOLO-Safety-and-OCR-Pipelines/2342bd8b9bd034490399851d53f40e750658ded5/ppe_safety_detection/best.pt).
- SHA-256: `29cfa537b9bb9853fa0834e6640c55c233928a8a601e7c8418a3603cd84fd395`.
- Git blob SHA-1: `ef2c07ee02a12f8cabca48e5960bb5173c0c0b53` (đã đối chiếu GitHub API).
- README nguồn ghi mục đích nghiên cứu/demo, không công bố mã giấy phép cụ thể.

Danh sách nhãn và đầu ra 5 class đã được kiểm tra trực tiếp trong trọng số:

| ID | Nhãn model | Chức năng | Nhãn trong code |
|---|---|---|---|
| 0 | helmet | Mũ bảo hộ | helmet |
| 1 | no-helmet | Không có mũ bảo hộ | no_helmet |
| 2 | no-vest | Không mặc áo bảo hộ | no_vest |
| 3 | person | Người trong ảnh | person |
| 4 | vest | Áo bảo hộ | safety_vest |

Code hiện tại ánh xạ được cả 5 nhãn, không cần sửa logic AI. Class person không xác định danh tính hoặc xác nhận người đó là công nhân đã đăng ký.

Đã kiểm tra nạp model, số class ở detection head và inference CPU với ảnh trống 640×480; kết quả NO_WORKER. Chưa đánh giá độ chính xác trên ảnh PPE thật hoặc webcam. Không train lại hoặc thay threshold.

Bản 14 class trước được giữ tại `models/yolo/best_14class_backup.pt`; nguồn cũ nằm trong `model_source_14class_backup.json`. Metadata bản đang dùng nằm trong `model_source.json`. Tất cả các file này bị bỏ qua bởi .gitignore; máy khác phải tải trọng số riêng.

Khởi động lại backend để nạp model mới. Lỗi thiếu import Optional có sẵn trong `backend/app/routers/attendance.py` chưa được sửa trong tác vụ tải trọng số này.

---

# Trọng số ArcFace (nhận diện khuôn mặt)

- File: `models/arcface/w600k_r50.onnx` (174.383.860 byte).
- Nguồn: gói **InsightFace buffalo_l**, nhánh `recognition/model.onnx` (ArcFace R50, WebFace600K).
  Tải từ mirror công khai `https://huggingface.co/immich-app/buffalo_l` (resolve `recognition/model.onnx`).
- SHA-256: `4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43`.
- Input: `input.1` shape `[N, 3, 112, 112]`, float32, RGB, chuẩn hoá `(x - 127.5) / 127.5`.
- Output: `683` shape `[N, 512]` — embedding 512 chiều, **chưa** chuẩn hoá L2 (code tự chuẩn hoá).
- Runtime: `onnxruntime` (CPUExecutionProvider). Không cần cài gói `insightface`
  (gói này cần build Cython và không cần thiết vì phần detect/align do MediaPipe + OpenCV đảm nhiệm).
- Giấy phép: theo InsightFace (chỉ dùng cho nghiên cứu/đánh giá; liên hệ tác giả cho mục đích thương mại).
- File bị `.gitignore` bỏ qua (`models/arcface/*`); máy khác phải tự tải.
  Nếu thiếu file, hệ thống chuyển phiên quét sang `WAITING_FOR_MODEL` và **không** tạo embedding.

Kiểm chứng nhanh sau khi đặt weights:

```
.\venv\Scripts\python.exe -c "from backend.app.ai.arcface.recognizer import arcface_recognizer as r; print(r.info())"
```

---

# MediaPipe Face Landmarker (đóng gói trong frontend)

- Thư mục: `frontend/components/face_scan_3d/vendor/`
  - `vision_bundle.mjs` — `@mediapipe/tasks-vision@0.10.21`
  - `wasm/vision_wasm_internal.{js,wasm}`, `wasm/vision_wasm_nosimd_internal.{js,wasm}`
  - `face_landmarker.task` — model Face Landmarker float16 (3.758.596 byte), 478 landmark
- Nguồn: `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/` và
  `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`
- Chạy hoàn toàn cục bộ (không gọi CDN khi vận hành) để dùng được offline.
- Giấy phép: Apache-2.0 (MediaPipe).
