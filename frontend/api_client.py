import os
import requests
from typing import Optional, Dict, Any, Tuple, List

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
            try:
                detail = response.json().get("detail", "Tài khoản hoặc mật khẩu không chính xác.")
            except Exception:
                detail = "Tài khoản hoặc mật khẩu không chính xác."
            return False, None, detail
        else:
            try:
                detail = response.json().get("detail", f"Lỗi máy chủ (HTTP {response.status_code})")
            except Exception:
                detail = f"Lỗi máy chủ (HTTP {response.status_code}): Vui lòng kiểm tra MySQL và Backend logs."
            return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến máy chủ Backend. Vui lòng đảm bảo FastAPI đang chạy (port 8000)."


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


# ==========================================
# Worker API Functions
# ==========================================

def register_worker(worker_data: Dict[str, Any]) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Gửi yêu cầu đăng ký công nhân mới."""
    url = f"{API_BASE_URL}/workers"
    try:
        response = requests.post(url, json=worker_data, timeout=15)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đăng ký công nhân thành công")
        else:
            detail = data.get("detail", f"Lỗi đăng ký: {response.status_code}")
            return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend để đăng ký công nhân."


def get_workers_list(skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy danh sách công nhân."""
    url = f"{API_BASE_URL}/workers?skip={skip}&limit={limit}"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            return True, data, "OK"
        return False, None, f"Lỗi lấy danh sách: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_worker_detail(worker_id: int) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy thông tin chi tiết công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        elif response.status_code == 404:
            return False, None, "Không tìm thấy công nhân."
        return False, None, f"Lỗi: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def update_worker(worker_id: int, update_data: Dict[str, Any]) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Cập nhật thông tin công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.put(url, json=update_data, timeout=15)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Cập nhật thành công")
        else:
            detail = data.get("detail", f"Lỗi cập nhật: {response.status_code}")
            return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def delete_worker(worker_id: int) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Xóa công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.delete(url, timeout=5)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đã xóa công nhân")
        elif response.status_code == 404:
            return False, None, "Không tìm thấy công nhân."
        else:
            detail = data.get("detail", f"Lỗi xóa: {response.status_code}")
            return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def check_worker_code_exists(worker_code: str) -> Tuple[bool, bool]:
    """
    Kiểm tra mã công nhân đã tồn tại chưa.
    Returns: (success, exists)
    """
    url = f"{API_BASE_URL}/workers/check-code/{worker_code}"
    try:
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            data = response.json()
            return True, data.get("exists", False)
        return False, False
    except requests.exceptions.RequestException:
        return False, False


# ==========================================
# PPE Detection API Functions
# ==========================================

def detect_ppe_from_image(image_base64: str, return_annotated: bool = True) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Gửi ảnh base64 lên endpoint /api/ppe/detect để chạy YOLO11 PPE Detection.
    """
    url = f"{API_BASE_URL}/ppe/detect"
    try:
        response = requests.post(
            url,
            json={"image_base64": image_base64, "return_annotated": return_annotated},
            timeout=10
        )
        if response.status_code == 200:
            return True, response.json(), "OK"
        detail = response.json().get("detail", f"Lỗi phân tích PPE: {response.status_code}")
        return False, None, detail
    except requests.exceptions.RequestException as e:
        return False, None, f"Không thể kết nối Backend PPE API: {str(e)}"


def get_ppe_model_info() -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy thông tin cấu hình model YOLO PPE từ Backend."""
    url = f"{API_BASE_URL}/ppe/info"
    try:
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối Backend."

