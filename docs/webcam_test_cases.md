# Kiểm thử webcam và đồng hồ Home

## Tự động, không cần thiết bị

Chạy từ thư mục gốc, sau khi cài các thư viện trong `requirements.txt`:

```powershell
.\venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

- Dùng `unittest` của Python và `node:test` của Node.js; không cần pytest hay npm packages.
- `test_frontend_ui.py` chạy Home bằng Streamlit AppTest và kiểm tra cảnh báo khi backend offline.
- `webcam_logic.cjs` thực thi JavaScript lấy từ component thật để kiểm tra OFF, bật/tắt lặp lại, giải phóng camera/timer, thiếu webcam, từ chối quyền và đồng hồ qua nửa đêm theo giờ Việt Nam.
- Camera, DOM và thời gian chỉ được thay thế trong bộ test. Ứng dụng luôn dùng camera thật, không còn chế độ mock.
- Bộ test không gọi API, không chạy inference, không lưu ảnh và không truy cập MySQL.
- Thiếu Node.js sẽ báo **SKIP** phần JavaScript; SKIP không có nghĩa là PASS.
- DOM tối giản không kiểm tra được ảnh video thật, quyền trình duyệt, CSS/layout hay việc Streamlit rerun trong trình duyệt. Các mục đó cần kiểm thử thủ công bên dưới.

## Test case thủ công

Chạy `streamlit run frontend/Home.py`, mở địa chỉ localhost mà terminal hiển thị. Máy có webcam cần camera đang rảnh. Để quan sát lỗi thiết bị, dùng máy không có webcam hoặc từ chối quyền trong trình duyệt. Chỉ kiểm tra giao diện; không bấm Vào ca/Ra ca trong bộ test này.

| ID | Điều kiện và thao tác | Kết quả mong đợi |
|---|---|---|
| UI-01 | Mở Home, chưa bấm Bật Webcam | Placeholder TẮT, nút Bật Webcam; không tự xin quyền camera |
| UI-02 | Máy có webcam: bấm Bật Webcam và cấp quyền | Hiển thị video thật, placeholder ẩn, nút Tắt Webcam xuất hiện |
| UI-03 | Đang bật: bấm Tắt Webcam | Video dừng, thiết bị được giải phóng, placeholder OFF trở lại |
| UI-04 | Lặp UI-02 và UI-03 ba lần | Không kẹt trạng thái, không giữ camera sau khi tắt |
| UI-05 | Máy không có webcam: bấm Bật Webcam | Báo lỗi truy cập camera; giao diện giữ OFF, không báo chấm công thành công |
| UI-06 | Bấm Bật Webcam rồi từ chối quyền | Báo lỗi; vẫn ở OFF và có thể thử lại sau khi sửa quyền |
| UI-07 | Quan sát header ít nhất 5 giây | DD/MM/YYYY • HH:mm:ss, giây thay đổi theo giờ Việt Nam |
| UI-08 | Bật webcam và quan sát đồng hồ ít nhất 5 giây | Video không bị đặt lại; nút/trạng thái giữ nguyên; không có Streamlit rerun mỗi giây |
| UI-09 | Xem cửa sổ rộng và thu nhỏ đến màn hình điện thoại | Khung 4:3 responsive, không che nút; header và cột mô tả không chồng lên nhau |
| UI-10 | Tắt backend rồi mở Home | Có cảnh báo kết nối; Home và đồng hồ vẫn hiển thị |

Trạng thái các test thủ công: **chưa thực hiện trên trình duyệt và webcam thật**. Chỉ đánh dấu PASS sau khi trực tiếp quan sát kết quả.

YOLO pretrained vẫn đang thử nghiệm. Bộ test này không xác nhận độ chính xác PPE, ArcFace, MiniFASNet hoặc chấm công AI.
