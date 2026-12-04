import os
from typing import Optional, Dict, Any, Tuple, List
import requests

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api")
BACKEND_HEALTH_URL = os.getenv("BACKEND_HEALTH_URL", "http://127.0.0.1:8000/health")


def _auth_headers(token: Optional[str]) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def _safe_json(response: requests.Response) -> Optional[Dict[str, Any]]:
    try:
        return response.json()
    except Exception:
        return None


def _extract_error(response: requests.Response, default_msg: Optional[str] = None) -> str:
    payload = _safe_json(response)
    if isinstance(payload, dict) and payload.get("detail"):
        return str(payload["detail"])
    return default_msg or f"Lỗi máy chủ (HTTP {response.status_code})"


def _request_json(
    method: str,
    path: str,
    token: Optional[str] = None,
    json: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 10,
    success_msg: str = "OK",
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    url = f"{API_BASE_URL}{path}"
    try:
        res = requests.request(
            method=method,
            url=url,
            headers=_auth_headers(token),
            json=json,
            params=params,
            timeout=timeout,
        )
        data = _safe_json(res)
        if res.status_code == 200:
            msg = data.get("message", success_msg) if isinstance(data, dict) else success_msg
            return True, data, msg
        return False, data, _extract_error(res)
    except requests.exceptions.Timeout:
        return False, None, "Hết thời gian chờ kết nối máy chủ Backend."
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến máy chủ Backend."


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
        res = requests.post(url, json={"username": username, "password": password}, timeout=5)
        data = _safe_json(res)
        if res.status_code == 200:
            return True, data, "Đăng nhập thành công!"
        if res.status_code in (401, 403):
            return False, data, _extract_error(res, "Tài khoản hoặc mật khẩu không chính xác.")
        return False, data, _extract_error(res, f"Lỗi máy chủ (HTTP {res.status_code})")
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối đến máy chủ Backend."


def get_current_admin_info(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Xác minh token và lấy thông tin tài khoản hiện tại."""
    url = f"{API_BASE_URL}/auth/me"
    try:
        response = requests.get(url, headers=_auth_headers(token), timeout=5)
        if response.status_code == 200:
            return True, _safe_json(response), "OK"
        if response.status_code == 401:
            return False, None, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."
        return False, None, _extract_error(response, f"Lỗi xác thực: {response.status_code}")
    except requests.exceptions.RequestException:
        return False, None, "Mất kết nối tới Backend."


def change_admin_password(
    token: str,
    old_password: str,
    new_password: str,
    confirm_password: str,
) -> Tuple[bool, str]:
    """Đổi mật khẩu tài khoản đang đăng nhập."""
    ok, _, msg = _request_json(
        "PUT",
        "/auth/change-password",
        token=token,
        json={
            "old_password": old_password,
            "new_password": new_password,
            "confirm_password": confirm_password,
        },
        timeout=5,
        success_msg="Đổi mật khẩu thành công.",
    )
    return ok, msg


def logout_session(token: str) -> Tuple[bool, str]:
    """Ghi nhận đăng xuất phía backend (audit log)."""
    if not token:
        return True, "OK"
    ok, _, msg = _request_json("POST", "/auth/logout", token=token, timeout=3)
    return ok, msg


# ==========================================
# Account Management API (Admin only)
# ==========================================

def get_accounts_list(token: str, role: Optional[str] = None, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if role:
        params["role"] = role
    return _request_json("GET", "/accounts", token=token, params=params)


def create_account(account_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", "/accounts", token=token, json=account_data, success_msg="Tạo tài khoản thành công")


def update_account(account_id: int, account_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/accounts/{account_id}", token=token, json=account_data, success_msg="Cập nhật tài khoản thành công")


def delete_account(account_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("DELETE", f"/accounts/{account_id}", token=token, success_msg="Đã xóa tài khoản")


# ==========================================
# Worker & Face Registration Prep API
# ==========================================

def register_worker(worker_data: Dict[str, Any], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", "/workers", token=token, json=worker_data, timeout=15, success_msg="Đăng ký công nhân thành công")


def get_workers_list(
    token: str,
    department: Optional[str] = None,
    work_area: Optional[str] = None,
    status: Optional[str] = None,
    face_registration_status: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if department:
        params["department"] = department
    if work_area:
        params["work_area"] = work_area
    if status:
        params["status"] = status
    if face_registration_status:
        params["face_registration_status"] = face_registration_status
    if search:
        params["search"] = search
    return _request_json("GET", "/workers", token=token, params=params)


def get_workers_summary(token: str, department: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"department": department} if department else None
    return _request_json("GET", "/workers/summary", token=token, params=params, timeout=5)


def get_worker_detail(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", f"/workers/{worker_id}", token=token, timeout=5)


def update_worker(worker_id: int, update_data: Dict[str, Any], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/workers/{worker_id}", token=token, json=update_data, timeout=15, success_msg="Cập nhật thành công")


def delete_worker(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("DELETE", f"/workers/{worker_id}", token=token, timeout=5, success_msg="Đã xóa công nhân")


def check_worker_code_exists(worker_code: str, token: str) -> Tuple[bool, bool]:
    ok, data, _ = _request_json("GET", f"/workers/check-code/{worker_code}", token=token, timeout=5)
    if ok and isinstance(data, dict):
        return True, bool(data.get("exists", False))
    return False, False


def prepare_face_registration(
    worker_id: int,
    frames: List[Dict[str, str]],
    is_re_register: bool,
    token: str,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "POST",
        f"/workers/{worker_id}/face-registration/prepare",
        token=token,
        json={"frames": frames, "is_re_register": is_re_register},
        timeout=20,
        success_msg="Đã thu thập frame khuôn mặt chuẩn bị cho Phase 2.",
    )


def cancel_face_registration(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", f"/workers/{worker_id}/face-registration/cancel", token=token, timeout=10)


# ==========================================
# 3D Face Scan & ArcFace Enrollment API (v2.1)
# ==========================================

def get_face_scan_capabilities(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Năng lực hiện có của pipeline (ArcFace weights, engine Face Mesh)."""
    return _request_json("GET", "/face-scan/capabilities", token=token, timeout=30)


def get_face_scan_technical_logs(token: str, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Nhật ký kỹ thuật các phiên quét — chỉ ADMIN (trang kỹ thuật)."""
    return _request_json("GET", "/face-scan/sessions", token=token, params={"limit": limit}, timeout=30)


def get_face_consent(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", f"/workers/{worker_id}/face-consent", token=token, timeout=10)


def grant_face_consent(
    worker_id: int,
    token: str,
    consent_version: str = "1.0",
    notes: Optional[str] = None,
    granted: bool = True,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "POST",
        f"/workers/{worker_id}/face-consent",
        token=token,
        json={
            "consent_version": consent_version,
            "method": "HR_WITNESSED",
            "notes": notes,
            "granted": granted,
        },
        timeout=15,
        success_msg="Đã ghi nhận đồng ý sinh trắc học.",
    )


def start_face_scan(
    worker_id: int,
    token: str,
    is_re_register: bool = False,
    scan_type: str = "RGB_ESTIMATED_MESH",
    consent_ack: bool = True,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "POST",
        f"/workers/{worker_id}/face-scan/sessions",
        token=token,
        json={
            "is_re_register": is_re_register,
            "scan_type": scan_type,
            "consent_ack": consent_ack,
        },
        timeout=90,
        success_msg="Đã tạo phiên quét 3D.",
    )


def get_face_scan_session(worker_id: int, scan_id: str, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", f"/workers/{worker_id}/face-scan/sessions/{scan_id}", token=token, timeout=15)


def get_latest_face_scan(worker_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", f"/workers/{worker_id}/face-scan/latest", token=token, timeout=15)


def complete_face_scan(worker_id: int, scan_id: str, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "POST",
        f"/workers/{worker_id}/face-scan/sessions/{scan_id}/complete",
        token=token,
        timeout=120,
        success_msg="Hoàn tất quét 3D.",
    )


def delete_face_scan(worker_id: int, scan_id: str, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "DELETE",
        f"/workers/{worker_id}/face-scan/sessions/{scan_id}",
        token=token,
        timeout=30,
        success_msg="Đã xóa dữ liệu quét.",
    )


def download_face_scan_model(
    worker_id: int, scan_id: str, token: str, fmt: str = "glb"
) -> Tuple[bool, Optional[bytes], str]:
    """Tải mô hình 3D (GLB/OBJ/PLY) — backend kiểm tra quyền và ghi audit log."""
    url = f"{API_BASE_URL}/workers/{worker_id}/face-scan/sessions/{scan_id}/model"
    try:
        res = requests.get(url, params={"format": fmt}, headers=_auth_headers(token), timeout=60)
        if res.status_code == 200:
            return True, res.content, "OK"
        return False, None, _extract_error(res)
    except requests.exceptions.RequestException:
        return False, None, "Không thể kết nối tới Backend để tải mô hình."


# ==========================================
# Attendance, PPE Monitoring, Face Logs & Reports API
# ==========================================

def capture_attendance(
    worker_code: str,
    action_type: str,
    image_base64: str,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Ghi nhận chấm công từ kiosk (2 đợt CHECK_IN hoặc CHECK_OUT)."""
    return _request_json(
        "POST",
        "/attendance/capture",
        json={"worker_code": worker_code, "action_type": action_type, "image_base64": image_base64},
        timeout=15,
        success_msg="Ghi nhận chấm công thành công",
    )


def verify_face_before_capture(
    worker_code: str,
    image_base64: str,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Kiểm tra Liveness trước khi gửi chấm công (giao diện Kiosk)."""
    return _request_json(
        "POST",
        "/attendance/capture/face-verify",
        json={"worker_code": worker_code, "action_type": "CHECK_IN", "image_base64": image_base64},
        timeout=15,
        success_msg="Khuôn mặt hợp lệ",
    )


def get_today_attendance(token: str, department: Optional[str] = None, skip: int = 0, limit: int = 200) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if department:
        params["department"] = department
    return _request_json("GET", "/attendance/today", token=token, params=params)


def get_attendance_history(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    worker_code: Optional[str] = None,
    department: Optional[str] = None,
    work_area: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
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
    if work_area:
        params["work_area"] = work_area
    if status:
        params["status"] = status
    if search:
        params["search"] = search
    return _request_json("GET", "/attendance/history", token=token, params=params)


def get_attendance_stats(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/attendance/stats", token=token, timeout=5)


def get_admin_dashboard_metrics(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {}
    if from_date:
        params["from_date"] = from_date
    if to_date:
        params["to_date"] = to_date
    return _request_json("GET", "/attendance/admin-dashboard", token=token, params=params or None, timeout=5)


def get_hr_dashboard_metrics(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/attendance/hr-dashboard", token=token, timeout=5)


def get_unmarked_workers(token: str, department: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"department": department} if department else None
    return _request_json("GET", "/attendance/unmarked", token=token, params=params, timeout=5)


def get_late_workers(token: str, department: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params = {"department": department} if department else None
    return _request_json("GET", "/attendance/late", token=token, params=params, timeout=5)


def get_ppe_logs(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    result: Optional[str] = None,
    helmet_status: Optional[str] = None,
    vest_status: Optional[str] = None,
    department: Optional[str] = None,
    work_area: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    for k, v in {
        "from_date": from_date,
        "to_date": to_date,
        "result": result,
        "helmet_status": helmet_status,
        "vest_status": vest_status,
        "department": department,
        "work_area": work_area,
        "search": search,
    }.items():
        if v:
            params[k] = v
    return _request_json("GET", "/attendance/ppe-logs", token=token, params=params)


def get_face_logs(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if from_date:
        params["from_date"] = from_date
    if to_date:
        params["to_date"] = to_date
    return _request_json("GET", "/attendance/face-logs", token=token, params=params)


def get_attendance_reports(
    token: str,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group_by: str = "day",
    department: Optional[str] = None,
    work_area: Optional[str] = None,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"group_by": group_by}
    if from_date:
        params["from_date"] = from_date
    if to_date:
        params["to_date"] = to_date
    if department:
        params["department"] = department
    if work_area:
        params["work_area"] = work_area
    return _request_json("GET", "/attendance/reports", token=token, params=params)


def download_attendance_report(
    token: str,
    fmt: str = "csv",
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    group_by: str = "day",
    department: Optional[str] = None,
    work_area: Optional[str] = None,
) -> Tuple[bool, Optional[bytes], str, str]:
    params: Dict[str, Any] = {"format": fmt, "group_by": group_by}
    if from_date:
        params["from_date"] = from_date
    if to_date:
        params["to_date"] = to_date
    if department:
        params["department"] = department
    if work_area:
        params["work_area"] = work_area
    url = f"{API_BASE_URL}/attendance/reports/export"
    try:
        res = requests.get(url, params=params, headers=_auth_headers(token), timeout=15)
        if res.status_code == 200:
            cd = res.headers.get("content-disposition", "")
            filename = f"safe_worker_report_{group_by}.{fmt}"
            if "filename=" in cd:
                filename = cd.split("filename=")[-1].strip().strip('"')
            return True, res.content, filename, "OK"
        return False, None, "", _extract_error(res)
    except requests.exceptions.RequestException:
        return False, None, "", "Không thể kết nối tới Backend để xuất báo cáo."


# ==========================================
# Gate Pass API (Yêu cầu ra ngoài)
# ==========================================

def create_gate_pass(data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", "/gate-pass", token=token, json=data, success_msg="Tạo yêu cầu ra ngoài thành công")


def get_gate_passes(
    token: str,
    status_filter: Optional[str] = None,
    department: Optional[str] = None,
    date_str: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if status_filter:
        params["status_filter"] = status_filter
    if department:
        params["department"] = department
    if date_str:
        params["date_str"] = date_str
    return _request_json("GET", "/gate-pass", token=token, params=params)


def approve_gate_pass(request_id: int, status_choice: str, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/gate-pass/{request_id}/approve", token=token, json={"status": status_choice, "notes": notes}, success_msg="Đã cập nhật trạng thái duyệt")


def mark_gate_pass_outside(request_id: int, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/gate-pass/{request_id}/mark-outside", token=token, json={"notes": notes}, success_msg="Đã ghi nhận ra ngoài")


def mark_gate_pass_returned(request_id: int, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/gate-pass/{request_id}/mark-returned", token=token, json={"notes": notes}, success_msg="Đã ghi nhận quay lại")


def cancel_gate_pass(request_id: int, notes: Optional[str], token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/gate-pass/{request_id}/cancel", token=token, json={"notes": notes}, success_msg="Đã hủy yêu cầu ra ngoài")


# ==========================================
# Departments & Work Areas API
# ==========================================

def get_departments_list(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/departments?limit=200", token=token, timeout=5)


def create_department(dept_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", "/departments", token=token, json=dept_data, success_msg="Tạo phòng ban thành công")


def update_department(dept_id: int, dept_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/departments/{dept_id}", token=token, json=dept_data, success_msg="Cập nhật phòng ban thành công")


def delete_department(dept_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("DELETE", f"/departments/{dept_id}", token=token, success_msg="Đã xóa phòng ban")


def get_work_areas_list(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/work-areas?limit=200", token=token, timeout=5)


def create_work_area(area_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("POST", "/work-areas", token=token, json=area_data, success_msg="Tạo khu vực thành công")


def update_work_area(area_id: int, area_data: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", f"/work-areas/{area_id}", token=token, json=area_data, success_msg="Cập nhật khu vực thành công")


def delete_work_area(area_id: int, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("DELETE", f"/work-areas/{area_id}", token=token, success_msg="Đã xóa khu vực")


# ==========================================
# System Settings & Audit Logs API
# ==========================================

def get_system_settings(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/settings", token=token, timeout=5)


def update_system_settings(settings_dict: dict, token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("PUT", "/settings", token=token, json={"settings": settings_dict}, success_msg="Cập nhật cấu hình thành công")


def get_audit_logs(token: str, action: Optional[str] = None, role: Optional[str] = None, skip: int = 0, limit: int = 100) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    params: Dict[str, Any] = {"skip": skip, "limit": limit}
    if action:
        params["action"] = action
    if role:
        params["role"] = role
    return _request_json("GET", "/audit-logs", token=token, params=params)


# ==========================================
# PPE Detection API
# ==========================================

def detect_ppe_from_image(image_base64: str, return_annotated: bool = True) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json(
        "POST",
        "/ppe/detect",
        json={"image_base64": image_base64, "return_annotated": return_annotated},
        timeout=10,
    )


def get_ppe_model_info() -> Tuple[bool, Optional[Dict[str, Any]], str]:
    return _request_json("GET", "/ppe/info", timeout=5)
