import os
import requests
from typing import Optional, Dict, Any, Tuple

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api")
BACKEND_HEALTH_URL = os.getenv("BACKEND_HEALTH_URL", "http://127.0.0.1:8000/health")


def check_backend_health() -> Tuple[bool, str]:
    """Check if FastAPI backend is healthy and reachable."""
    try:
        response = requests.get(BACKEND_HEALTH_URL, timeout=3)
        if response.status_code == 200:
            return True, "Backend đang hoạt động bình thường"
        return False, f"Backend phản hồi mã lỗi {response.status_code}"
    except requests.exceptions.RequestException:
        return False, "Không thể kết nối đến Backend (FastAPI). Hãy đảm bảo Backend đang chạy tại http://127.0.0.1:8000"


def login_admin(username: str, password: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Send login request to backend auth endpoint."""
    url = f"{API_BASE_URL}/auth/login"
    try:
        response = requests.post(
            url,
            json={"username": username, "password": password},
            timeout=5
        )
        if response.status_code == 200:
            data = response.json()
            return True, data, "Đăng nhập thành công!"
        elif response.status_code == 401:
            detail = response.json().get("detail", "Tài khoản hoặc mật khẩu không chính xác.")
            return False, None, detail
        else:
            detail = response.json().get("detail", f"Lỗi hệ thống: {response.status_code}")
            return False, None, detail
    except requests.exceptions.RequestException as e:
        return False, None, "Không thể kết nối đến máy chủ Backend. Vui lòng kiểm tra lại dịch vụ FastAPI."


def get_current_admin_info(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Verify token and get current admin info."""
    url = f"{API_BASE_URL}/auth/me"
    try:
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=5
        )
        if response.status_code == 200:
            return True, response.json(), "OK"
        elif response.status_code == 401:
            return False, None, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."
        return False, None, f"Lỗi xác thực: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Mất kết nối tới Backend."
