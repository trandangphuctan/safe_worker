from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.routers.auth import router as auth_router
from backend.app.routers.attendance import router as attendance_router
from backend.app.routers.workers import router as workers_router
from backend.app.routers.ppe import router as ppe_router
from backend.app.services.auth_service import auth_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Startup: Tự động khởi tạo tài khoản admin mặc định nếu chưa có
    db = SessionLocal()
    try:
        admin = auth_service.seed_default_admin(db)
        if admin:
            print(f"[*] Đã khởi tạo tài khoản quản trị mặc định: username='{admin.username}', password='admin123'")
    except Exception as e:
        print(f"[!] Cảnh báo kiểm tra tài khoản admin: {e}")
    finally:
        db.close()

    yield
    # Shutdown logic (nếu có)


app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API for Safe Worker - Automated Attendance and PPE Detection System",
    version="1.0.0",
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
app.include_router(attendance_router, prefix=settings.API_PREFIX)
app.include_router(workers_router, prefix=settings.API_PREFIX)
app.include_router(ppe_router, prefix=settings.API_PREFIX)



@app.get("/health", tags=["System"])
def health_check():
    """Technical health check endpoint to verify backend server status."""
    return {
        "status": "healthy",
        "app_name": settings.APP_NAME,
        "app_env": settings.APP_ENV
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=True)
