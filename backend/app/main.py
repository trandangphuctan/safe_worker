from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.routers.auth import router as auth_router
from backend.app.routers.accounts import router as accounts_router
from backend.app.routers.attendance import router as attendance_router
from backend.app.routers.workers import router as workers_router
from backend.app.routers.gate_pass import router as gate_pass_router
from backend.app.routers.departments import router as departments_router
from backend.app.routers.work_areas import router as work_areas_router
from backend.app.routers.settings import router as settings_router
from backend.app.routers.audit_logs import router as audit_logs_router
from backend.app.routers.ppe import router as ppe_router
from backend.app.routers.liveness import router as liveness_router
from backend.app.routers.face_scan import meta_router as face_scan_meta_router
from backend.app.routers.face_scan import router as face_scan_router
from backend.app.services.auth_service import auth_service
from backend.app.repositories.admin_repository import admin_repository


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Startup: Tự động khởi tạo tài khoản admin và hr mặc định nếu chưa có
    db = SessionLocal()
    try:
        admin = auth_service.seed_default_admin(db)
        if admin:
            print(f"[*] Đã khởi tạo tài khoản quản trị mặc định: username='{admin.username}', password='admin123'")

        # Khởi tạo tài khoản HR demo nếu chưa có tài khoản HR nào
        if admin_repository.count(db, role="HR") == 0:
            hr_pw = auth_service.hash_password("hr123")
            hr_user = admin_repository.create(
                db=db,
                username="hr_demo",
                password_hash=hr_pw,
                full_name="Quản lý Nhân sự Demo",
                role="HR",
                status="ACTIVE",
                department_scope="ALL",
                email="hr@safeworker.vn",
                phone="0912345678",
            )
            print(f"[*] Đã khởi tạo tài khoản HR demo: username='{hr_user.username}', password='hr123'")
    except Exception as e:
        print(f"[!] Cảnh báo kiểm tra tài khoản hệ thống: {e}")
    finally:
        db.close()

    yield
    # Shutdown logic


app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API for Safe Worker - Automated Attendance and PPE Detection System with Admin & HR Roles",
    version="2.0.0",
    lifespan=lifespan
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(auth_router, prefix=settings.API_PREFIX)
app.include_router(accounts_router, prefix=settings.API_PREFIX)
app.include_router(attendance_router, prefix=settings.API_PREFIX)
app.include_router(workers_router, prefix=settings.API_PREFIX)
app.include_router(face_scan_router, prefix=settings.API_PREFIX)
app.include_router(face_scan_meta_router, prefix=settings.API_PREFIX)
app.include_router(gate_pass_router, prefix=settings.API_PREFIX)
app.include_router(departments_router, prefix=settings.API_PREFIX)
app.include_router(work_areas_router, prefix=settings.API_PREFIX)
app.include_router(settings_router, prefix=settings.API_PREFIX)
app.include_router(audit_logs_router, prefix=settings.API_PREFIX)
app.include_router(ppe_router, prefix=settings.API_PREFIX)
app.include_router(liveness_router, prefix=settings.API_PREFIX)


# ── Static files: phục vụ ảnh hồ sơ công nhân cho Kiosk ──
# /static/workers/... → storage/workers/... (chỉ đọc, chỉ thư mục workers)
from fastapi.staticfiles import StaticFiles  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

_WORKERS_IMG_DIR = Path("storage") / "workers"
_WORKERS_IMG_DIR.mkdir(parents=True, exist_ok=True)
app.mount(
    "/static/workers",
    StaticFiles(directory=str(_WORKERS_IMG_DIR)),
    name="workers_images",
)


@app.get("/health", tags=["System"])
def health_check():
    """Technical health check endpoint to verify backend server status."""
    return {
        "status": "healthy",
        "app_name": settings.APP_NAME,
        "app_env": settings.APP_ENV,
        "version": "2.0.0",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=True)
