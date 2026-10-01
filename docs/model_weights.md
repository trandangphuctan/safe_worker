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
