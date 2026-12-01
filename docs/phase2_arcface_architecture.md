# Kiến trúc Chuẩn bị Tích hợp ArcFace & MiniFASNet (Phase 2) — Safe Worker

> Tài liệu này mô tả thiết kế kỹ thuật để tích hợp nhận diện khuôn mặt 1:N (**InsightFace SCRFD + ArcFace**) và chống giả mạo (**MiniFASNet**) vào Safe Worker v2.0 mà không phá vỡ kiến trúc hiện tại.
> *Lưu ý: Phase hiện tại mới triển khai phần chuẩn bị database, API thu thập frame 3 góc cho HR và placeholder logs; chưa nạp trọng số ArcFace/MiniFASNet.*

---

## 1. Luồng Đăng ký Khuôn mặt (HR Portal → Backend → `face_embeddings`)

1. **Thu thập tại HR (`frontend/shared_admin.py`):**
   - HR chọn công nhân và thu thập 3 góc chuẩn: `FRONT`, `LEFT`, `RIGHT`.
   - Gọi `POST /api/workers/{worker_id}/face-registration/prepare`.
   - Hiện tại (`WorkerService.prepare_face_registration`): kiểm tra chất lượng cơ bản bằng OpenCV (`width/height >= 160x160`, `blur_score >= 20.0`, `30 <= brightness <= 235`), lưu ảnh vào `storage/workers/prep/{worker_code}/`, chuyển `face_registration_status` thành `REGISTERING`.
2. **Khi tích hợp ArcFace (Phase 2):**
   - Với mỗi góc (`FRONT`, `LEFT`, `RIGHT`):
     1. Chạy **SCRFD** phát hiện khuôn mặt & 5 điểm landmark (2 mắt, mũi, 2 khóe miệng); từ chối nếu có 0 hoặc >1 khuôn mặt.
     2. Chạy **Face Alignment** chuẩn hóa về `112x112`.
     3. Chạy **ArcFace** trích xuất vector embedding `512-dim` đã chuẩn hóa L2.
   - Lưu từng vector vào bảng `face_embeddings` (`worker_id`, `embedding`, `model_name`, `model_version`, `pose_type`, `quality_score`, `is_active=True`).
   - Sau khi đủ 3 góc hợp lệ thành công:
     - Gắn `is_active = False` cho các bản ghi `face_embeddings` cũ (nếu là đăng ký lại).
     - Cập nhật `workers.face_registration_status = "REGISTERED"` và `workers.face_registered_at = NOW()`.
   - Nếu thất bại ở bất kỳ bước nào: **không xóa embedding cũ đang `is_active=True`**.

---

## 2. Luồng Điểm danh 1:N tại Kiosk (`Home.py` → `/api/attendance/capture`)

1. **Phát hiện & Chống giả mạo:**
   - Nhận ảnh từ Kiosk (tương lai không cần `worker_code` bắt buộc; cho phép `worker_code: Optional[str] = None` khi `ArcFace` bật).
   - Chạy **SCRFD** lấy face box lớn nhất/chính diện nhất.
   - Chạy **MiniFASNet** tính `liveness_score`; nếu `< LIVENESS_THRESHOLD` → trả `FAILED` (`LIVENESS_FAILED`), ghi log vào `attendance_checks`.
2. **Nhận diện 1:N:**
   - Trích xuất embedding `512-dim` từ **ArcFace**.
   - So khớp Cosine Similarity chỉ với tập công nhân thỏa mãn đồng thời:
     - `workers.status == "ACTIVE"`
     - `workers.face_registration_status == "REGISTERED"`
     - `face_embeddings.is_active == True`
   - Nếu `max_similarity < threshold`: trả `FAILED` (`UNKNOWN_FACE`).
3. **Kiểm tra PPE & Ghi nhận:**
   - Nếu `action_type == "CHECK_IN"`: bắt buộc chạy **YOLOv11 PPE** và chỉ ghi `check_in` khi `overall_status == "PASS"`.
   - Lưu đầy đủ `face_similarity`, `liveness_score`, `face_status`, `helmet_status`, `vest_status`, `ppe_confidence`, `result` vào `attendance_checks`.

---

## 3. Kế hoạch Đánh giá Ngưỡng (Không dùng mặc định 0.5 khi chưa đo)

Trước khi đưa vào vận hành thực tế, cần chạy benchmark trên tập ảnh thực địa công trường (đủ điều kiện sáng/tối, đội mũ/không đội mũ, đeo khẩu trang/không đeo):
- **FAR (False Acceptance Rate):** Tỷ lệ nhận nhầm người lạ thành công nhân khác (mục tiêu `< 0.1%`).
- **FRR (False Rejection Rate):** Tỷ lệ từ chối nhầm công nhân thật đã đăng ký (mục tiêu `< 3%`).
- **Recognition Accuracy & Processing Latency (ms/frame):** Đảm bảo tổng thời gian `SCRFD + MiniFASNet + ArcFace + YOLO11` phù hợp trải nghiệm Kiosk (`< 500–800ms` trên CPU/GPU mục tiêu).
