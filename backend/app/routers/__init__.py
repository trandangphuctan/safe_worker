from backend.app.routers.auth import router as auth_router
from backend.app.routers.attendance import router as attendance_router

__all__ = [
    "auth_router",
    "attendance_router"
]
