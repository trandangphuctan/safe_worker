# Safe Worker

### Webcam và kiểm thử giao diện

Home sử dụng webcam thật qua trình duyệt. Không cần cấu hình chế độ camera. Bấm **Bật Webcam** và cấp quyền truy cập camera; bấm **Tắt Webcam** để dừng. Máy không có webcam vẫn mở được Home, nhưng không thể hiển thị video khi bật camera.

Đồng hồ header hiển thị `DD/MM/YYYY • HH:mm:ss` theo `Asia/Ho_Chi_Minh`, cập nhật bằng JavaScript mà không rerun Streamlit mỗi giây.

Chạy bộ test UI, không cần webcam, backend hay MySQL:

```powershell
.\venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p "test_*.py" -v
```

Các test JavaScript cần Node.js trong PATH (dùng thư viện có sẵn, không cần `npm install`). Nếu thiếu Node.js, test JavaScript được báo **SKIP**. Thiết bị camera và DOM chỉ được thay thế bên trong bộ test; ứng dụng không có mock camera. Xem phạm vi và các bước kiểm thử thực tế trong [docs/webcam_test_cases.md](docs/webcam_test_cases.md).

YOLO hiện vẫn đang thử nghiệm; MiniFASNet chưa tích hợp.

**Đăng ký khuôn mặt (v2.1):** HR quét khuôn mặt 3D trực tiếp trên webcam (MediaPipe Face
Landmarker 478 điểm, lưới mesh theo thời gian thực, xoay đầu FRONT → LEFT → RIGHT → FINAL)
thay cho việc chụp 3 ảnh thủ công. Backend dựng mô hình 3D **ước lượng** (GLB/OBJ/PLY) và
tạo embedding **ArcFace** thật (w600k_r50, 512-d). Chi tiết: [docs/face_scan_3d.md](docs/face_scan_3d.md).

---

Hệ thống chấm công tự động và kiểm tra đồ bảo hộ (PPE) cho công nhân bằng AI.

---

## 1. Cấu trúc dự án

```text
safe-worker/
│
├── backend/
│   └── app/
│       ├── __init__.py
│       ├── main.py                     # Entry point khởi chạy FastAPI & health check
│       ├── config.py                   # Cấu hình môi trường (Pydantic Settings / .env)
│       ├── database.py                 # Cấu hình SQLAlchemy Engine & DB Session
│       │
│       ├── models/                     # SQLAlchemy ORM Models
│       │   ├── __init__.py
│       │   ├── admin.py
│       │   ├── worker.py
│       │   ├── face_embedding.py
│       │   ├── attendance.py
│       │   └── attendance_check.py
│       │
│       ├── schemas/                    # Pydantic Schemas (validation request/response)
│       │   └── __init__.py
│       │
│       ├── routers/                    # FastAPI Routers (giao tiếp HTTP)
│       │   └── __init__.py
│       │
│       ├── services/                   # Business Logic Layer
│       │   └── __init__.py
│       │
│       ├── repositories/               # Data Access Layer (thao tác Database)
│       │   └── __init__.py
│       │
│       └── ai/                         # Module tích hợp các model AI
│           ├── __init__.py
│           ├── arcface/                # ArcFace ONNX 512-d + align 5 điểm
│           ├── face_mesh/              # Hợp nhất landmark đa góc -> OBJ/PLY/GLB
│           ├── anti_spoofing/          # MiniFASNet (Liveness Detection)
│           └── ppe/                    # YOLOv11 (Helmet & Vest Detection)
│
├── frontend/
│   ├── Home.py                         # Trang khởi chạy chính Streamlit
│   ├── face_scan_component.py          # Wrapper Streamlit cho trình quét 3D
│   ├── components/face_scan_3d/        # MediaPipe Face Landmarker (WASM, chạy offline)
│   └── pages/                          # Các trang phụ trợ Streamlit
│
├── models/                             # Nơi lưu trữ trọng số/weights các model AI
│   ├── yolo/
│   ├── minifasnet/
│   └── arcface/                        # w600k_r50.onnx (tự tải, xem docs/model_weights.md)
│
├── storage/                            # Lưu trữ hình ảnh runtime
│   ├── workers/                        # Ảnh chân dung khuôn mặt công nhân đăng ký
│   ├── attendance/                     # Ảnh chụp snapshot khi check-in/check-out
│   └── face_scans/                     # Mô hình 3D + landmark theo worker (xem docs/face_scan_3d.md)
│
├── database/
│   ├── init.sql                        # Script khởi tạo Database & Tables MySQL
│   └── migrate_v2_2_face_scan_3d.py    # Migration bảng quét 3D (idempotent)
│
├── .env.example                        # File mẫu biến môi trường
├── .gitignore
├── requirements.txt                    # Thư viện phụ thuộc
└── README.md                           # Hướng dẫn dự án
```

---

## 2. Hướng dẫn cài đặt và khởi chạy

### Bước 1: Tạo và kích hoạt môi trường ảo (Virtual Environment)

> [!TIP]
> Trên Windows, bạn có thể dùng lệnh `python` hoặc `py` (Python Launcher) tùy theo cấu hình máy.

- **Trên Windows (PowerShell / CMD)**:
  ```powershell
  # Tạo venv (dùng python hoặc py)
  python -m venv venv
  # HOẶC nếu máy chưa nhận lệnh python:
  py -m venv venv

  # Kích hoạt venv trên PowerShell:
  .\venv\Scripts\Activate.ps1
  # (Nếu dùng CMD: venv\Scripts\activate.bat)
  ```
  *(Lưu ý: Nếu PowerShell báo lỗi `running scripts is disabled`, hãy chạy lệnh: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` rồi kích hoạt lại).*

- **Trên Linux / macOS**:
  ```bash
  python3 -m venv venv
  source venv/bin/activate
  ```

---

### Bước 2: Cài đặt dependencies
Sau khi đã kích hoạt `(venv)`:
```bash
pip install -r requirements.txt
```

---

### Bước 3: Cấu hình biến môi trường
Sao chép `.env.example` thành `.env`:
```powershell
# Trên Windows (PowerShell / CMD)
copy .env.example .env

# Trên Linux / macOS
cp .env.example .env
```

---

### Bước 4: Cấu hình MySQL & Khởi tạo Database
1. Mở file `.env` và kiểm tra thông tin kết nối MySQL:
   ```env
   DB_HOST=127.0.0.1
   DB_PORT=3306
   DB_USER=root
   DB_PASSWORD=
   DB_NAME=safe_worker
   ```
2. Thực thi script khởi tạo database:
   - **Cách 1 (Khuyên dùng - Tiện nhất)**: Chạy script Python tự động:
     ```powershell
     # Khi đã kích hoạt venv:
     python database/init_db.py

     # Hoặc nếu chưa kích hoạt venv:
     py database/init_db.py
     ```
   - **Cách 2**: Dùng MySQL CLI (nếu đã cấu hình PATH):
     ```powershell
     # Trên PowerShell
     Get-Content database/init.sql | mysql -u root -p
     ```
   - **Cách 3**: Import file `database/init.sql` qua phpMyAdmin / MySQL Workbench / DBeaver / Navicat.

3. Nếu database đã tồn tại từ phiên bản trước, chạy migration bổ sung bảng quét 3D
   (idempotent, không xóa/đổi bảng cũ):
   ```powershell
   .\venv\Scripts\python.exe database/migrate_v2_2_face_scan_3d.py
   ```

---

### Bước 5: Khởi chạy Backend (FastAPI)
Trong terminal đã kích hoạt `(venv)`:
```powershell
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```
- API Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- API Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

---

### Bước 6: Khởi chạy Frontend (Streamlit)
Mở một terminal mới, kích hoạt `venv` và chạy:
```powershell
.\venv\Scripts\Activate.ps1
streamlit run frontend/Home.py
```
- Giao diện Streamlit: [http://localhost:8501](http://localhost:8501)

---

## 3. Kiến trúc luồng hệ thống

```text
Streamlit (Frontend)
    │
    ▼
FastAPI Router (backend/app/routers)
    │
    ▼
Service Layer (backend/app/services) ──► AI Modules (backend/app/ai)
    │
    ▼
Repository Layer (backend/app/repositories)
    │
    ▼
SQLAlchemy Models (backend/app/models)
    │
    ▼
MySQL Database (safe_worker_db)
```
