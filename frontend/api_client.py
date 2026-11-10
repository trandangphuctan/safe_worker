import os
import requests
from typing import Optional, Dict, Any, Tuple, List

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api")
BACKEND_HEALTH_URL = os.getenv("BACKEND_HEALTH_URL", "http://127.0.0.1:8000/health")


def _auth_headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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
# Auth API (Chung cho Admin & HR)
# ==========================================

def login_admin(username: str, password: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Gửi yêu cầu đăng nhập tới backend (Admin hoặc HR)."""
    url = f"{API_BASE_URL}/auth/login"
    try:
        response = requests.post(url, json={"username": username, "password": password}, timeout=5)
        if response.status_code == 200:
            data = response.json()
            return True, data, "Đăng nhập thành công!"
        elif response.status_code in (401, 403):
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
    """Xác minh token và lấy thông tin tài khoản hiện tại."""
    url = f"{API_BASE_URL}/auth/me"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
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
    """Đổi mật khẩu tài khoản đang đăng nhập."""
    url = f"{API_BASE_URL}/auth/change-password"
    try:
        response = requests.put(
            url,
            json={
                "old_password": old_password,
                "new_password": new_password,
                "confirm_password": confirm_password,
            },
            headers=_auth_headers(token),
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
# Account Management API (Admin only)
# ==========================================

def get_accounts_list(token: str, role: Optional[str] = None, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"skip": skip, "limit": limit}
    if role:
        params["role"] = role
    url = f"{API_BASE_URL}/accounts"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def create_account(account_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/accounts"
    try:
        res = requests.post(url, json=account_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Tạo tài khoản thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def update_account(account_id: int, account_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/accounts/{account_id}"
    try:
        res = requests.put(url, json=account_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Cập nhật tài khoản thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def delete_account(account_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/accounts/{account_id}"
    try:
        res = requests.delete(url, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã xóa tài khoản"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


# ==========================================
# Worker API (Admin & HR)
# ==========================================

def register_worker(worker_data: Dict[str, Any], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/workers"
    try:
        response = requests.post(url, json=worker_data, headers=_auth_headers(token), timeout=15)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đăng ký công nhân thành công")
        return False, None, data.get("detail", f"Lỗi đăng ký: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend để đăng ký công nhân."


def get_workers_list(token: str, department: Optional[str] = None, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"skip": skip, "limit": limit}
    if department:
        params["department"] = department
    url = f"{API_BASE_URL}/workers"
    try:
        response = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi lấy danh sách: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_worker_detail(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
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
    url = f"{API_BASE_URL}/workers/{worker_id}"
    try:
        response = requests.delete(url, headers=_auth_headers(token), timeout=5)
        data = response.json()
        if response.status_code == 200:
            return True, data, data.get("message", "Đã xóa công nhân")
        elif response.status_code == 403:
            return False, None, "Chỉ Quản trị viên (ADMIN) mới có quyền xóa công nhân."
        elif response.status_code == 404:
            return False, None, "Không tìm thấy công nhân."
        return False, None, data.get("detail", f"Lỗi xóa: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def check_worker_code_exists(worker_code: str, token: str) -> Tuple[bool, bool]:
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
    """Ghi nhận chấm công từ kiosk (2 đợt CHECK_IN hoặc CHECK_OUT)."""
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


def get_today_attendance(token: str, department: Optional[str] = None, skip: int = 0, limit: int = 200) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"skip": skip, "limit": limit}
    if department:
        params["department"] = department
    url = f"{API_BASE_URL}/attendance/today"
    try:
        response = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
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
    url = f"{API_BASE_URL}/attendance/stats"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi lấy thống kê: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến Backend."


def get_admin_dashboard_metrics(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/attendance/admin-dashboard"
    try:
        res = requests.get(url, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_hr_dashboard_metrics(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/attendance/hr-dashboard"
    try:
        res = requests.get(url, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_unmarked_workers(token: str, department: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {}
    if department:
        params["department"] = department
    url = f"{API_BASE_URL}/attendance/unmarked"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_late_workers(token: str, department: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {}
    if department:
        params["department"] = department
    url = f"{API_BASE_URL}/attendance/late"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


# ==========================================
# Gate Pass API (Yêu cầu ra ngoài)
# ==========================================

def create_gate_pass(data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/gate-pass"
    try:
        res = requests.post(url, json=data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Tạo yêu cầu ra ngoài thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_gate_passes(
    token: str,
    status_filter: Optional[str] = None,
    department: Optional[str] = None,
    date_str: Optional[str] = None,
    skip: int = 0,
    limit: int = 100
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if status_filter:
        params["status_filter"] = status_filter
    if department:
        params["department"] = department
    if date_str:
        params["date_str"] = date_str
    url = f"{API_BASE_URL}/gate-pass"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def approve_gate_pass(request_id: int, status_choice: str, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/gate-pass/{request_id}/approve"
    try:
        res = requests.put(url, json={"status": status_choice, "notes": notes}, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã cập nhật trạng thái duyệt"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def mark_gate_pass_outside(request_id: int, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/gate-pass/{request_id}/mark-outside"
    try:
        res = requests.put(url, json={"notes": notes}, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã ghi nhận ra ngoài"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def mark_gate_pass_returned(request_id: int, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/gate-pass/{request_id}/mark-returned"
    try:
        res = requests.put(url, json={"notes": notes}, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã ghi nhận quay lại"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


# ==========================================
# Departments & Work Areas API
# ==========================================

def get_departments_list(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/departments?limit=200"
    try:
        res = requests.get(url, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def create_department(dept_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/departments"
    try:
        res = requests.post(url, json=dept_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Tạo phòng ban thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def update_department(dept_id: int, dept_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/departments/{dept_id}"
    try:
        res = requests.put(url, json=dept_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Cập nhật phòng ban thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def delete_department(dept_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/departments/{dept_id}"
    try:
        res = requests.delete(url, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã xóa phòng ban"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_work_areas_list(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/work-areas?limit=200"
    try:
        res = requests.get(url, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def create_work_area(area_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/work-areas"
    try:
        res = requests.post(url, json=area_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Tạo khu vực thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def update_work_area(area_id: int, area_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/work-areas/{area_id}"
    try:
        res = requests.put(url, json=area_data, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Cập nhật khu vực thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def delete_work_area(area_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/work-areas/{area_id}"
    try:
        res = requests.delete(url, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Đã xóa khu vực"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


# ==========================================
# System Settings & Audit Logs API
# ==========================================

def get_system_settings(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/settings"
    try:
        res = requests.get(url, headers=_auth_headers(token), timeout=5)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def update_system_settings(settings_dict: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}/settings"
    try:
        res = requests.put(url, json={"settings": settings_dict}, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "Cập nhật cấu hình thành công"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


def get_audit_logs(token: str, action: Optional[str] = None, role: Optional[str] = None, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if action:
        params["action"] = action
    if role:
        params["role"] = role
    url = f"{API_BASE_URL}/audit-logs"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=10)
        if res.status_code == 200:
            return True, res.json(), "OK"
        return False, None, res.json().get("detail", f"Lỗi: {res.status_code}")
    except Exception as e:
        return False, None, str(e)


# ==========================================
# PPE Detection API
# ==========================================

def detect_ppe_from_image(image_base64: str, return_annotated: bool = True) -> Tuple[bool, Optional[Dict[str, Any]], str]:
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
    url = f"{API_BASE_URL}/ppe/info"
    try:
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            return True, response.json(), "OK"
        return False, None, f"Lỗi: {response.status_code}"
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối Backend."
