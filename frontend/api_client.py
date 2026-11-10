import os
import requests
from typing import Optional, Dict, Any, Tuple, List

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api")
BACKEND_HEALTH_URL = os.getenv("BACKEND_HEALTH_URL", "http://127.0.0.1:8000/health")


# ==========================================
# Health
# ==========================================

def check_backend_health() -> Tuple[bool, str]:
    """Check if FastAPI backend is healthy and reachable."""
    try:
        response = requests.get(BACKEND_HEALTH_URL, timeout=3)
        if response.status_code == 200:
            return True, "Backend đang hoạt động bình thường"
        return False, f"Backend phản hồi mã lỗi {response.status_code}"
    except requests.exceptions.RequestException:
        return False, "Không thể kết nối đến Backend (FastAPI). Hãy đảm bảo Backend đang chạy tại http://127.0.0.1:8000"


# ==========================================
# Auth API
# ==========================================

def login_admin(username: str, password: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Gửi yêu cầu đăng nhập tới backend."""
    url = f"{API_BASE_URL}/auth/login"
    try:
        response = requests.post(url, json={"username": username, "password": password}, timeout=5)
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
                detail = f"Lỗi máy chủ (HTTP {response.status_code})"
            return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến máy chủ Backend."


def get_current_admin_info(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Xác minh token và lấy thông tin admin hiện tại."""
    url = f"{API_BASE_URL}/auth/me"
    try:
        response = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        elif response.status_code == 401:
            return False, None, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."
        return False, None, f"Lỗi xác thực: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Mất kết nối tới Backend."


def change_admin_password(
    token: str,
    old_password: str,
    new_password: str,
    confirm_password: str,
) -> Tuple[bool, str]:
    """Đổi mật khẩu admin đang đăng nhập."""
    url = f"{API_BASE_URL}/auth/change-password"
    try:
        response = requests.put(
            url,
            json={
                "old_password": old_password,
                "new_password": new_password,
                "confirm_password": confirm_password,
            },
            headers={"Authorization": f"Bearer {token}"},
            timeout=5,
        )
        if response.status_code == 200:
            return True, response.json().get("message", "Đổi mật khẩu thành công.")
        try:
            detail = response.json().get("detail", f"Lỗi: {response.status_code}")
        except Exception:
            detail = f"Lỗi: {response.status_code}"
        return False, detail
    except requests.exceptions.RequestException:
        return False, "Không thể kết nối đến Backend."


# ==========================================
# Worker API
# ==========================================

def _auth_headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_worker(worker_data: Dict[str, Any], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Gửi yêu cầu đăng ký công nhân mới."""
    url = f"{API_BASE_URL}/workers"
    try:
        response = requests.post(url, json=worker_data, headers=_auth_headers(token), timeout=15)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đăng ký công nhân thành công")
        return False, None, data.get("detail", f"Lỗi đăng ký: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend để đăng ký công nhân."


def get_workers_list(token: str, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy danh sách công nhân."""
    url = f"{API_BASE_URL}/workers?skip={skip}&limit={limit}"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=10)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi lấy danh sách: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_worker_detail(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy thông tin chi tiết công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        elif response.status_code == 404:
            return False, None, "Không tìm thấy công nhân."
        return False, None, f"Lỗi: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def update_worker(worker_id: int, update_data: Dict[str, Any], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Cập nhật thông tin công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.put(url, json=update_data, headers=_auth_headers(token), timeout=15)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Cập nhật thành công")
        return False, None, data.get("detail", f"Lỗi cập nhật: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def delete_worker(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Xóa công nhân."""
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.delete(url, headers=_auth_headers(token), timeout=5)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đã xóa công nhân")
        elif response.status_code == 404:
            return False, None, "Không tìm thấy công nhân."
        return False, None, data.get("detail", f"Lỗi xóa: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def check_worker_code_exists(worker_code: str, token: str) -> Tuple[bool, bool]:
    """
    Kiểm tra mã công nhân đã tồn tại chưa.
    Returns: (success, exists)
    """
    url = f"{API_BASE_URL}/workers/check-code/{worker_code}"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
        if response.status_code == 200:
            return True, response.json().get("exists", False)
        return False, False
    except requests.exceptions.RequestException:
        return False, False


# ==========================================
# Attendance API
# ==========================================

def capture_attendance(
    worker_code: str,
    action_type: str,
    image_base64: str,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Ghi nhận chấm công từ kiosk (không cần token - endpoint công khai).
    action_type: CHECK_IN hoặc CHECK_OUT
    """
    url = f"{API_BASE_URL}/attendance/capture"
    try:
        response = requests.post(
            url,
            json={
                "worker_code": worker_code,
                "action_type": action_type,
                "image_base64": image_base64,
            },
            timeout=15,
        )
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Ghi nhận chấm công thành công")
        return False, data, data.get("detail", f"Lỗi chấm công: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_today_attendance(token: str, skip: int = 0, limit: int = 200) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy danh sách chấm công hôm nay."""
    url = f"{API_BASE_URL}/attendance/today?skip={skip}&limit={limit}"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=10)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi lấy dữ liệu: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_attendance_history(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    worker_code: Optional[str] = None,
    department: Optional[str] = None,
    skip: int = 0,
    limit: int = 200,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy lịch sử chấm công theo khoảng ngày."""
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if from_date:
        params["from_date"] = from_date
    if to_date:
        params["to_date"] = to_date
    if worker_code:
        params["worker_code"] = worker_code
    if department:
        params["department"] = department

    url = f"{API_BASE_URL}/attendance/history"
    try:
        response = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
        if response.status_code == 200:
            return True, response.json(), "OK"
        try:
            detail = response.json().get("detail", f"Lỗi: {response.status_code}")
        except Exception:
            detail = f"Lỗi: {response.status_code}"
        return False, None, detail
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_attendance_stats(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Lấy thống kê chấm công tổng quan cho dashboard."""
    url = f"{API_BASE_URL}/attendance/stats"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi lấy thống kê: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


# ==========================================
# PPE Detection API
# ==========================================

def detect_ppe_from_image(image_base64: str, return_annotated: bool = True) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Gửi ảnh base64 lên endpoint /api/ppe/detect để chạy YOLO11 PPE Detection."""
    url = f"{API_BASE_URL}/ppe/detect"
    try:
        response = requests.post(
            url,
            json={"image_base64": image_base64, "return_annotated": return_annotated},
            timeout=10,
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
