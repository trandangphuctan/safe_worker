# Safe Worker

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
│       └── ai/                         # Module tích hợp các model AI sau này
│           ├── __init__.py
│           ├── arcface/                # ArcFace / InsightFace (Face Recognition)
│           ├── anti_spoofing/          # MiniFASNet (Liveness Detection)
│           └── ppe/                    # YOLOv11 (Helmet & Vest Detection)
│
├── frontend/
│   ├── Home.py                         # Trang khởi chạy chính Streamlit
│   └── pages/                          # Các trang phụ trợ Streamlit
│
├── models/                             # Nơi lưu trữ trọng số/weights các model AI
│   ├── yolo/
│   ├── minifasnet/
│   └── arcface/
│
├── storage/                            # Lưu trữ hình ảnh runtime
│   ├── workers/                        # Ảnh chân dung khuôn mặt công nhân đăng ký
│   └── attendance/                     # Ảnh chụp snapshot khi check-in/check-out
│
├── database/
│   └── init.sql                        # Script khởi tạo Database & Tables MySQL
│
├── .env.example                        # File mẫu biến môi trường
├── .gitignore
├── requirements.txt                    # Thư viện phụ thuộc
└── README.md                           # Hướng dẫn dự án
```

---

## 2. Hướng dẫn cài đặt và khởi chạy

### Bước 1: Tạo Virtual Environment
```bash
# Trên Windows
python -m venv venv
venv\Scripts\activate

# Trên Linux / macOS
python3 -m venv venv
source venv/bin/activate
```

### Bước 2: Cài đặt dependencies
```bash
pip install -r requirements.txt
```

### Bước 3: Cấu hình biến môi trường
Sao chép `.env.example` thành `.env`:
```bash
# Trên Windows CMD / PowerShell
copy .env.example .env

# Trên Linux / macOS / Git Bash
cp .env.example .env
```

### Bước 4: Cấu hình MySQL & Khởi tạo Database
1. Mở file `.env` và cập nhật thông tin kết nối MySQL của bạn (XAMPP / Laragon / MySQL Service):
   ```env
   DB_HOST=127.0.0.1
   DB_PORT=3306
   DB_USER=root
   DB_PASSWORD=
   DB_NAME=safe_worker_db
   ```
2. Thực thi script khởi tạo database trong thư mục `database/init.sql`:
   - Dùng MySQL CLI:
     ```bash
     mysql -u root -p < database/init.sql
     ```
   - Hoặc import file `database/init.sql` qua phpMyAdmin / MySQL Workbench / DBeaver / Navicat.

### Bước 5: Khởi chạy Backend (FastAPI)
```bash
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```
- API Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- API Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### Bước 6: Khởi chạy Frontend (Streamlit)
Mở một terminal mới (đã kích hoạt venv):
```bash
streamlit run frontend/Home.py
```
- Giao diện Streamlit sẽ mở tại: [http://localhost:8501](http://localhost:8501)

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
