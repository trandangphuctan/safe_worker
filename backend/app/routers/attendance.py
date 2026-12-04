"""
Attendance Router - Chấm công, giám sát PPE, Face Logs (Phase 2 ready) & Báo cáo Safe Worker.

QUY TẮC BẮT BUỘC:
- Hệ thống chỉ có 2 đợt chính thức trong ngày: CHECK IN và CHECK OUT.
- Không thêm đợt chấm công thứ 3, 4 hoặc quét mặt giờ nghỉ trưa.
- Chống trùng lặp khi CHECK IN nhiều lần hoặc CHECK OUT nhiều lần, đồng thời có cooldown backend chống spam frame.
- Không cho phép CHECK OUT nếu chưa có lượt CHECK IN hợp lệ trong ngày.
- CHECK IN chỉ ghi nhận thành công khi PPE đạt PASS; FAIL hoặc UNKNOWN bị từ chối nhưng vẫn lưu log PPE.
"""

import base64
import csv
import io
import logging
import os
import threading
import time as py_time
import zipfile
from datetime import date, datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from xml.sax.saxutils import escape as xml_escape

import cv2
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal, get_db
from backend.app.models.admin import Admin
from backend.app.models.worker import Worker
from backend.app.repositories.admin_repository import admin_repository
from backend.app.repositories.attendance_repository import attendance_repository
from backend.app.repositories.gate_pass_repository import gate_pass_repository
from backend.app.repositories.system_setting_repository import system_setting_repository
from backend.app.repositories.worker_repository import worker_repository
from backend.app.schemas.attendance import (
    AdminDashboardMetrics,
    AttendanceCaptureRequest,
    AttendanceCaptureResponse,
    AttendanceCheckResponse,
    AttendanceListResponse,
    AttendanceRecordResponse,
    AttendanceReportResponse,
    AttendanceStatsResponse,
    FaceRecognitionLogItem,
    FaceRecognitionLogListResponse,
    HRDashboardMetrics,
    PPELogItem,
    PPELogListResponse,
    ReportRow,
)
from backend.app.services.auth_service import (
    enforce_department_scope,
    require_admin,
    require_hr_or_admin,
    resolve_department_scope,
)
from backend.app.ai.liveness.face_detect import face_detector, FaceDetectorUnavailable
from backend.app.services.arcface_service import arcface_service
from backend.app.services.liveness_service import liveness_service
from backend.app.services.ppe_detection_service import ppe_detection_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/attendance", tags=["Attendance"])

# Cooldown backend chống spam capture liên tiếp cho cùng công nhân & cùng action
_COOLDOWN_LOCK = threading.Lock()
_LAST_CAPTURE_TS: Dict[Tuple[str, str], float] = {}


def clear_capture_cooldown() -> None:
    """Xóa bộ nhớ tạm cooldown (chủ yếu dùng trong kiểm thử)."""
    with _COOLDOWN_LOCK:
        _LAST_CAPTURE_TS.clear()


def _get_cooldown_seconds(db: Session) -> float:
    try:
        raw = system_setting_repository.get(db, "capture_cooldown_seconds", "5")
        val = float(raw)
        return max(0.0, val)
    except Exception:
        return 5.0


def _check_capture_cooldown(worker_code: str, action: str, cooldown_secs: float) -> Optional[float]:
    """Trả về số giây còn lại nếu đang trong cooldown, ngược lại trả None."""
    if cooldown_secs <= 0:
        return None
    now_mono = py_time.monotonic()
    with _COOLDOWN_LOCK:
        last_ts = _LAST_CAPTURE_TS.get((worker_code, action))
        if last_ts is not None:
            elapsed = now_mono - last_ts
            if elapsed < cooldown_secs:
                return round(cooldown_secs - elapsed, 1)
    return None


def _mark_capture_cooldown(worker_code: str, action: str) -> None:
    with _COOLDOWN_LOCK:
        _LAST_CAPTURE_TS[(worker_code, action)] = py_time.monotonic()


def _extract_ppe_summary(ppe_res: Dict[str, Any]) -> Tuple[str, str, Optional[float], List[str]]:
    """
    Trích xuất helmet_status, vest_status, ppe_confidence và danh sách reasons từ kết quả PPE.
    Đảm bảo ppe_confidence không bị None khi có detection hoặc worker confidence.
    """
    overall = str(ppe_res.get("overall_status") or "UNKNOWN").upper()
    helmet_bool = ppe_res.get("helmet")
    vest_bool = ppe_res.get("safety_vest")

    helmet_status = ppe_res.get("helmet_status")
    if not helmet_status:
        if helmet_bool is True:
            helmet_status = "COMPLIANT"
        elif overall == "FAIL" and helmet_bool is False:
            helmet_status = "NON_COMPLIANT"
        else:
            helmet_status = "UNKNOWN"

    vest_status = ppe_res.get("vest_status")
    if not vest_status:
        if vest_bool is True:
            vest_status = "COMPLIANT"
        elif overall == "FAIL" and vest_bool is False:
            vest_status = "NON_COMPLIANT"
        else:
            vest_status = "UNKNOWN"

    reasons: List[str] = []
    conf_values: List[float] = []
    for w in ppe_res.get("workers", []) or []:
        reasons.extend(w.get("reasons", []) or [])
        conf_dict = w.get("confidence") or {}
        if isinstance(conf_dict, dict):
            for k in ("helmet", "vest", "person"):
                v = conf_dict.get(k)
                if isinstance(v, (int, float)) and v > 0:
                    conf_values.append(float(v))
        p_conf = w.get("person_confidence")
        if isinstance(p_conf, (int, float)) and p_conf > 0 and not conf_values:
            conf_values.append(float(p_conf))

    raw_conf = ppe_res.get("confidence")
    if isinstance(raw_conf, (int, float)):
        ppe_conf: Optional[float] = round(float(raw_conf), 4)
    elif conf_values:
        ppe_conf = round(sum(conf_values) / len(conf_values), 4)
    else:
        det_confs = [
            float(d["confidence"])
            for d in (ppe_res.get("detections") or [])
            if isinstance(d.get("confidence"), (int, float))
        ]
        ppe_conf = round(sum(det_confs) / len(det_confs), 4) if det_confs else None

    unique_reasons = list(dict.fromkeys(str(r) for r in reasons if r))
    return str(helmet_status), str(vest_status), ppe_conf, unique_reasons


# ── Xác minh khuôn mặt (Liveness + danh tính) ──────────────────────────

# face_status lưu vào attendance_checks (cột String(30) đã có sẵn — KHÔNG đổi DB)
FACE_STATUS_LIVE = "LIVENESS_PASSED"
FACE_STATUS_SPOOF = "LIVENESS_SPOOF"
FACE_STATUS_UNCERTAIN = "LIVENESS_UNCERTAIN"
FACE_STATUS_ERROR = "LIVENESS_ERROR"
FACE_STATUS_UNAVAILABLE = "LIVENESS_UNAVAILABLE"
FACE_STATUS_NOT_REQUIRED = "LIVENESS_NOT_REQUIRED"
FACE_STATUS_DISABLED = "LIVENESS_DISABLED"
FACE_STATUS_NOT_INTEGRATED = "NOT_INTEGRATED"

_LIVENESS_STATUS_TO_FACE_STATUS = {
    "LIVE": FACE_STATUS_LIVE,
    "SPOOF": FACE_STATUS_SPOOF,
    "UNCERTAIN": FACE_STATUS_UNCERTAIN,
    "ERROR": FACE_STATUS_ERROR,
    "UNAVAILABLE": FACE_STATUS_UNAVAILABLE,
    "DISABLED": FACE_STATUS_DISABLED,
}


def _empty_face_check(face_status: str, liveness_status: Optional[str] = None) -> Dict[str, Any]:
    return {
        "face_status": face_status,
        "liveness_status": liveness_status,
        "liveness_score": None,
        "liveness_message": None,
        "liveness_required": False,
        "identity_status": None,
        "blocks": False,
        "block_message": None,
    }


def _blocking_message(status: str, consumer_message: str) -> str:
    """Thông báo tiếng Việt khi phải từ chối chấm công vì xác minh khuôn mặt."""
    if status == "UNAVAILABLE":
        return (
            "Không thể xác minh khuôn mặt vì model Liveness chưa sẵn sàng. "
            "Vui lòng liên hệ quản trị viên."
        )
    if status == "ERROR":
        return "Không thể xác minh khuôn mặt do lỗi xử lý. Vui lòng thử lại sau ít phút."
    if status == "SPOOF":
        return "Không thể xác minh khuôn mặt: phát hiện ảnh/màn hình thay cho khuôn mặt thật."
    if status == "UNCERTAIN":
        return (
            "Không thể xác minh khuôn mặt. Vui lòng nhìn thẳng vào camera, "
            "đủ ánh sáng và thử lại."
        )
    return consumer_message or "Không thể xác minh khuôn mặt."


def _verify_face(image_bytes: bytes, worker: Worker) -> Dict[str, Any]:
    """
    Bước 4 trong luồng Kiosk: phát hiện khuôn mặt -> MiniFASNet liveness
    -> (nếu LIVE và công nhân đã đăng ký) ArcFace xác nhận đúng người.

    KHÔNG bypass: khi `LIVENESS_REQUIRE_ON_ATTENDANCE=true`, mọi trạng thái khác
    LIVE đều chặn chấm công. Khi model lỗi/thiếu -> trả trạng thái rõ ràng, không
    giả lập điểm và không tự xác nhận chấm công.

    Trả về dict phẳng, không chứa dữ liệu sinh trắc (không bbox, không landmark,
    không embedding) để an toàn khi log.
    """
    enabled = bool(getattr(settings, "LIVENESS_ENABLED", False))
    required = bool(getattr(settings, "LIVENESS_REQUIRE_ON_ATTENDANCE", False))

    if not enabled:
        # Module liveness tắt: giữ nguyên hành vi cũ (không chặn, không bịa điểm).
        return _empty_face_check(FACE_STATUS_NOT_INTEGRATED, "DISABLED")

    img = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        res = _empty_face_check(FACE_STATUS_ERROR, "ERROR")
        res.update({"liveness_required": required, "blocks": required,
                    "block_message": "Không đọc được ảnh chấm công. Vui lòng chụp lại."})
        return res

    try:
        result = liveness_service.check_image(img)
    except Exception as exc:  # không để lỗi AI làm hỏng toàn bộ luồng chấm công
        logger.error("[Attendance] Lỗi không xác định khi kiểm tra Liveness: %s", exc)
        res = _empty_face_check(FACE_STATUS_ERROR, "ERROR")
        res.update({"liveness_required": required, "blocks": required,
                    "block_message": _blocking_message("ERROR", "")})
        return res

    face_status = _LIVENESS_STATUS_TO_FACE_STATUS.get(result.status, FACE_STATUS_ERROR)
    out: Dict[str, Any] = {
        "face_status": face_status,
        "liveness_status": result.status,
        "liveness_score": None if result.score is None else round(float(result.score), 4),
        "liveness_message": result.message,
        "liveness_required": required,
        "identity_status": None,
        "blocks": bool(result.blocks_attendance),
        "block_message": None,
    }

    # Ghi log trạng thái + latency + phiên bản model (KHÔNG log điểm ảnh/vector)
    logger.info(
        "[Liveness] status=%s score=%s throttle=%s latency_ms=%.1f model=%s reason=%s required=%s",
        result.status,
        "null" if result.score is None else f"{result.score:.4f}",
        "null",
        result.latency_ms,
        result.model_version,
        result.reason_code,
        required,
    )

    if result.blocks_attendance:
        out["block_message"] = _blocking_message(result.status, result.message)
        return out

    # Chỉ xác thực danh tính khi Liveness đạt (LIVE)
    if result.status == "LIVE":
        out["identity_status"] = _verify_identity(img, worker, result)
    elif result.status == "DISABLED":
        out["face_status"] = FACE_STATUS_DISABLED
    elif result.status not in _LIVENESS_STATUS_TO_FACE_STATUS:
        out["face_status"] = FACE_STATUS_UNCERTAIN

    return out


def _verify_identity(img, worker: Worker, liveness_result) -> str:
    """
    ArcFace 1:N khi công nhân đã đăng ký khuôn mặt.
    Chỉ trả trạng thái — KHÔNG lưu/log embedding.

    Trạng thái: VERIFIED | MISMATCH | NOT_REGISTERED | SKIPPED | UNAVAILABLE
    """
    try:
        if getattr(worker, "face_registration_status", None) != "REGISTERED":
            return "NOT_REGISTERED"
        if not arcface_service.is_available:
            return "UNAVAILABLE"
        # YuNet detect → keypoints5 để align ArcFace (cùng phân phối embedding đăng ký)
        keypoints5 = None
        try:
            det = face_detector.detect(img)
            if det is not None:
                keypoints5 = det.get("keypoints5")
        except Exception:
            pass
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        if not ok:
            return "SKIPPED"
        res = arcface_service.identify(SessionLocal(), buf.tobytes(), keypoints5)
        if not res.get("arcface_integrated"):
            return "UNAVAILABLE"
        if res.get("matched") and res.get("worker_id") == worker.id:
            return "VERIFIED"
        return "MISMATCH"
    except Exception as exc:
        logger.warning("[Attendance] Không xác thực được danh tính bằng ArcFace: %s", exc)
        return "UNAVAILABLE"


def _build_record_response(att) -> AttendanceRecordResponse:
    worker: Worker = att.worker
    checks = [
        AttendanceCheckResponse(
            id=c.id,
            action_type=c.action_type,
            face_similarity=c.face_similarity,
            liveness_score=c.liveness_score,
            face_status=getattr(c, "face_status", None),
            helmet_detected=c.helmet_detected,
            vest_detected=c.vest_detected,
            helmet_status=getattr(c, "helmet_status", None),
            vest_status=getattr(c, "vest_status", None),
            ppe_confidence=c.ppe_confidence,
            result=c.result,
            failure_reason=getattr(c, "failure_reason", None),
            work_area=getattr(c, "work_area", None),
            image_path=c.image_path,
            created_at=c.created_at,
        )
        for c in (att.checks or [])
    ]
    duration_mins: Optional[int] = None
    if att.check_in and att.check_out and att.check_out >= att.check_in:
        duration_mins = int((att.check_out - att.check_in).total_seconds() // 60)

    return AttendanceRecordResponse(
        id=att.id,
        worker_id=att.worker_id,
        worker_code=worker.worker_code if worker else "—",
        worker_name=worker.full_name if worker else "—",
        department=worker.department if worker else None,
        work_area=getattr(worker, "work_area", None) if worker else None,
        work_date=att.work_date,
        check_in=att.check_in,
        check_out=att.check_out,
        work_duration_minutes=duration_mins,
        status=att.status,
        checks=checks,
        created_at=att.created_at,
    )


def _parse_date_range(from_date: Optional[str], to_date: Optional[str], default_days: int = 6) -> Tuple[date, date]:
    today = date.today()
    try:
        fd = date.fromisoformat(from_date) if from_date else today - timedelta(days=default_days)
        td = date.fromisoformat(to_date) if to_date else today
    except ValueError:
        raise HTTPException(status_code=400, detail="Định dạng ngày không hợp lệ. Dùng YYYY-MM-DD.")
    if fd > td:
        raise HTTPException(status_code=400, detail="from_date phải nhỏ hơn hoặc bằng to_date.")
    return fd, td


def _build_minimal_xlsx_bytes(headers: List[str], rows: List[List[Any]], sheet_name: str = "Report") -> bytes:
    """Tạo file .xlsx OOXML hợp lệ bằng Python chuẩn (không phụ thuộc openpyxl)."""
    def _col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    sheet_rows = [headers] + rows
    row_xml_parts: List[str] = []
    for r_idx, row_vals in enumerate(sheet_rows, start=1):
        cells_xml: List[str] = []
        for c_idx, val in enumerate(row_vals):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                txt = xml_escape("" if val is None else str(val))
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{txt}</t></is></c>')
        row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        '</worksheet>'
    )
    safe_sheet = xml_escape(sheet_name[:31] or "Report")
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────
# POST /capture  —  Ghi nhận chấm công (kiosk, 2 đợt CHECK IN & CHECK OUT)
# ──────────────────────────────────────────────────────────────
@router.post(
    "/capture",
    response_model=AttendanceCaptureResponse,
    summary="Ghi nhận chấm công từ kiosk (CHECK IN / CHECK OUT)",
)
def capture_attendance(data: AttendanceCaptureRequest, db: Session = Depends(get_db)):
    """
    Tiếp nhận ảnh từ kiosk chấm công.
    Hệ thống chuẩn hóa quy trình 2 đợt:
    - Đợt 1 (CHECK IN): Yêu cầu công nhân ACTIVE, PPE ĐẠT PASS. Chống check-in trùng và có cooldown chống spam.
    - Đợt 2 (CHECK OUT): Yêu cầu phải có lượt CHECK IN hợp lệ trong ngày. Không cho check-out trùng.
    """
    action = data.action_type.strip().upper()
    if action not in ("CHECK_IN", "CHECK_OUT"):
        raise HTTPException(status_code=400, detail="action_type phải là CHECK_IN hoặc CHECK_OUT.")

    # 1. Xác minh worker tồn tại và đang hoạt động
    worker_code = data.worker_code.strip().upper()
    if not worker_code:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp mã công nhân.")

    worker = worker_repository.get_by_worker_code(db, worker_code)
    if not worker:
        raise HTTPException(
            status_code=404,
            detail=f"Mã công nhân '{worker_code}' không tồn tại trong hệ thống.",
        )
    if worker.status != "ACTIVE":
        raise HTTPException(
            status_code=403,
            detail=f"Công nhân '{worker_code}' không còn hoạt động (trạng thái: {worker.status}).",
        )

    now = datetime.now()
    today = now.date()

    # 2. Kiểm tra quy tắc 2 đợt và chống trùng lặp theo ngày TRƯỚC cooldown
    existing_att = attendance_repository.get_by_worker_and_date(db, worker.id, today)

    if action == "CHECK_IN":
        if existing_att and existing_att.check_in is not None:
            ci_time = existing_att.check_in.strftime("%H:%M:%S")
            return AttendanceCaptureResponse(
                success=True,
                action_type=action,
                message=f"Công nhân {worker.full_name} ({worker_code}) đã CHECK IN vào ca hôm nay lúc {ci_time}. Không ghi nhận trùng lặp.",
                timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
                worker_code=worker_code,
                worker_name=worker.full_name,
                image_filename="",
                ppe_pass=True,
                ppe_status="Đã vào ca trước đó",
                overall_status="PASS",
                helmet_status="COMPLIANT",
                vest_status="COMPLIANT",
                reasons=["Đã ghi nhận CHECK IN trong ngày"],
            )
    else:  # CHECK_OUT
        if not existing_att or existing_att.check_in is None:
            raise HTTPException(
                status_code=400,
                detail=f"Từ chối ra ca: Công nhân {worker.full_name} ({worker_code}) chưa có lượt CHECK IN vào ca hợp lệ trong ngày hôm nay.",
            )
        if existing_att.check_out is not None:
            co_time = existing_att.check_out.strftime("%H:%M:%S")
            return AttendanceCaptureResponse(
                success=True,
                action_type=action,
                message=f"Công nhân {worker.full_name} ({worker_code}) đã CHECK OUT ra ca hôm nay lúc {co_time}. Không ghi nhận trùng lặp.",
                timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
                worker_code=worker_code,
                worker_name=worker.full_name,
                image_filename="",
                ppe_pass=True,
                ppe_status="Đã ra ca trước đó",
                overall_status="PASS",
                helmet_status="COMPLIANT",
                vest_status="COMPLIANT",
                reasons=["Đã ghi nhận CHECK OUT trong ngày"],
            )

    # 3. Cooldown backend chống quét liên tục / spam frame
    cooldown_secs = _get_cooldown_seconds(db)
    remaining = _check_capture_cooldown(worker_code, action, cooldown_secs)
    if remaining is not None:
        return AttendanceCaptureResponse(
            success=False,
            action_type=action,
            message=f"Thao tác quá nhanh cho {worker.full_name} ({worker_code}). Vui lòng chờ {remaining:.1f}s trước khi quét lại.",
            timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
            worker_code=worker_code,
            worker_name=worker.full_name,
            image_filename="",
            ppe_pass=False,
            ppe_status="Đang trong thời gian chờ giữa hai lần quét",
            overall_status="UNKNOWN",
            helmet_status="UNKNOWN",
            vest_status="UNKNOWN",
            cooldown_active=True,
            reasons=["CAPTURE_COOLDOWN_ACTIVE"],
        )

    # 4. Decode và lưu ảnh snapshot
    img_str = data.image_base64
    raw_base64 = img_str.split(",", 1)[1] if "," in img_str else img_str
    try:
        image_bytes = base64.b64decode(raw_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh base64 không hợp lệ.")
    if len(image_bytes) < 32:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh quá nhỏ hoặc trống.")

    os.makedirs(settings.ATTENDANCE_IMAGE_PATH, exist_ok=True)
    timestamp_str = now.strftime("%Y%m%d_%H%M%S_%f")[:19]
    filename = f"{worker_code}_{action.lower()}_{timestamp_str}.jpg"
    file_path = os.path.join(settings.ATTENDANCE_IMAGE_PATH, filename)
    with open(file_path, "wb") as f:
        f.write(image_bytes)

    # 5. Kiểm tra PPE với YOLO11
    ppe_res = ppe_detection_service.detect_base64(raw_base64, return_annotated=False)
    overall_status = str(ppe_res.get("overall_status") or "UNKNOWN").upper()
    ppe_pass = bool(ppe_res.get("ppe_pass", False))
    status_msg = ppe_res.get("status_message", "Chưa xác định")
    helmet_status, vest_status, ppe_confidence, reasons = _extract_ppe_summary(ppe_res)
    helmet_detected = ppe_res.get("helmet")
    vest_detected = ppe_res.get("safety_vest")

    # 5b. Xác minh khuôn mặt (Liveness + danh tính) — chạy TRƯỚC quyết định nghiệp vụ
    face_check = _verify_face(image_bytes, worker)

    # 6. Quyết định nghiệp vụ
    liveness_block_msg = face_check["block_message"] if face_check["blocks"] else None
    face_status = face_check["face_status"]

    if action == "CHECK_IN":
        if liveness_block_msg:
            # Xác minh khuôn mặt thất bại/không khả dụng trong khi bắt buộc xác minh
            is_success = False
            check_result = "FAIL"
            failure_reason = liveness_block_msg
            msg = f"Từ chối vào ca: {liveness_block_msg}"
        elif overall_status == "PASS" and ppe_pass:
            is_success = True
            check_result = "PASS"
            failure_reason = None
            msg = f"Vào ca thành công! Đạt chuẩn an toàn PPE ({worker.full_name})"
        elif overall_status == "FAIL":
            is_success = False
            check_result = "FAIL"
            failure_reason = "; ".join(reasons) if reasons else status_msg
            msg = f"Từ chối vào ca: Vi phạm bảo hộ ({status_msg}). Vui lòng trang bị đủ mũ và áo bảo hộ!"
        else:
            is_success = False
            check_result = "UNKNOWN"
            failure_reason = "; ".join(reasons) if reasons else status_msg
            msg = f"Chưa thể xác nhận vào ca: {status_msg}. Vui lòng đứng ngay ngắn trước camera và chụp lại!"
    else:  # CHECK_OUT
        if liveness_block_msg:
            # CHECK OUT cũng phải xác minh danh tính/liveness khi được cấu hình bắt buộc
            is_success = False
            check_result = "FAIL"
            failure_reason = liveness_block_msg
            msg = f"Từ chối ra ca: {liveness_block_msg}"
        else:
            is_success = True
            check_result = "PASS" if (overall_status == "PASS" and ppe_pass) else ("FAIL" if overall_status == "FAIL" else "UNKNOWN")
            failure_reason = None if check_result == "PASS" else ("; ".join(reasons) if reasons else status_msg)
            msg = f"Ra ca thành công! Trạng thái bảo hộ: {status_msg} ({worker.full_name})"

    # 7. Ghi vào Database (luôn lưu attendance_check kể cả khi CHECK_IN FAIL/UNKNOWN)
    if is_success:
        att_status = "PRESENT"
        if action == "CHECK_IN":
            work_start = system_setting_repository.get(db, "work_start_time", "08:00")
            grace_mins = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))
            try:
                sh, sm = map(int, work_start.split(":"))
                limit_time = datetime.combine(today, datetime.min.time().replace(hour=sh, minute=sm)) + timedelta(minutes=grace_mins)
                if now > limit_time:
                    att_status = "LATE"
            except Exception:
                pass

        if existing_att is None:
            existing_att = attendance_repository.create(
                db=db,
                worker_id=worker.id,
                work_date=today,
                check_in=now if action == "CHECK_IN" else None,
                check_out=now if action == "CHECK_OUT" else None,
                status=att_status,
            )
        else:
            if action == "CHECK_IN":
                existing_att = attendance_repository.update_check_in(db, existing_att, now, status=att_status)
            else:
                existing_att = attendance_repository.update_check_out(db, existing_att, now)
    else:
        # Chưa có bản ghi trong ngày thì tạo bản ghi trạng thái CHECK_IN_FAILED (check_in vẫn là None!)
        if existing_att is None:
            existing_att = attendance_repository.create(
                db=db,
                worker_id=worker.id,
                work_date=today,
                check_in=None,
                check_out=None,
                status="CHECK_IN_FAILED",
            )

    attendance_repository.create_check(
        db=db,
        attendance_id=existing_att.id,
        action_type=action,
        result=check_result,
        helmet_detected=helmet_detected,
        vest_detected=vest_detected,
        helmet_status=helmet_status,
        vest_status=vest_status,
        ppe_confidence=ppe_confidence,
        face_status=face_status,
        liveness_score=face_check["liveness_score"],
        failure_reason=failure_reason,
        work_area=getattr(worker, "work_area", None),
        image_path=f"{settings.ATTENDANCE_IMAGE_PATH}/{filename}".replace("\\", "/"),
    )

    _mark_capture_cooldown(worker_code, action)
    logger.info(
        f"[Attendance] {action}: worker={worker_code}, success={is_success}, "
        f"ppe={check_result} (H={helmet_status}, V={vest_status}, conf={ppe_confidence}), "
        f"liveness={face_check['face_status']}, identity={face_check['identity_status']}"
    )

    return AttendanceCaptureResponse(
        success=is_success,
        action_type=action,
        message=msg,
        timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
        worker_code=worker_code,
        worker_name=worker.full_name,
        image_filename=filename,
        ppe_pass=ppe_pass,
        ppe_status=status_msg,
        overall_status=overall_status,
        helmet_status=helmet_status,
        vest_status=vest_status,
        helmet=helmet_detected,
        safety_vest=vest_detected,
        ppe_confidence=ppe_confidence,
        reasons=reasons,
        liveness_status=face_check["liveness_status"],
        liveness_score=face_check["liveness_score"],
        liveness_message=face_check["liveness_message"],
        liveness_required=bool(face_check["liveness_required"]),
        identity_status=face_check["identity_status"],
    )


# ──────────────────────────────────────────────────────────────
# POST /capture/identify  —  Nhận diện khuôn mặt 1:N (không cần nhập mã)
# Dùng cho Kiosk tự động: ArcFace tìm worker từ gallery, MiniFASNet liveness check.
# KHÔNG ghi nhận chấm công, KHÔNG lưu ảnh — chỉ trả danh tính + liveness.
# ──────────────────────────────────────────────────────────────

class IdentifyRequest(BaseModel):
    """Request nhận diện khuôn mặt không cần worker_code."""
    image_base64: str = Field(..., description="Ảnh webcam dạng Base64 (JPEG)")


@router.post(
    "/capture/identify",
    summary="Nhận diện khuôn mặt 1:N (Kiosk tự động, không cần nhập mã)",
)
def identify_face(data: IdentifyRequest, db: Session = Depends(get_db)):
    """
    Kiosk tự động nhận diện công nhân từ ảnh webcam:
      1. MiniFASNet kiểm tra Liveness (nếu bật).
      2. ArcFace 1:N khớp gallery face_embeddings.
      3. Trả thông tin công nhân + trạng thái liveness.

    Không ghi nhận chấm công, không lưu ảnh.
    Không bypass khi LIVENESS_REQUIRE_ON_ATTENDANCE=true.
    Nếu ArcFace chưa tích hợp hoặc gallery rỗng → trả arcface_integrated=false.
    """
    img_str = data.image_base64 or ""
    raw_b64 = img_str.split(",", 1)[1] if "," in img_str else img_str
    try:
        image_bytes = base64.b64decode(raw_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh base64 không hợp lệ.")
    if len(image_bytes) < 32:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh quá nhỏ hoặc trống.")

    img_bgr = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise HTTPException(status_code=400, detail="Không giải mã được ảnh JPEG.")

    # ── Bước 1: Liveness ──────────────────────────────────────
    liveness_status = "DISABLED"
    liveness_message = "Kiểm tra khuôn mặt chưa được bật."
    liveness_passed = True   # mặc định cho qua nếu tắt
    liveness_score = None
    liveness_required = bool(getattr(settings, "LIVENESS_REQUIRE_ON_ATTENDANCE", False))

    if bool(getattr(settings, "LIVENESS_ENABLED", False)):
        try:
            live_res = liveness_service.check_image(img_bgr)
            liveness_status = live_res.status
            liveness_message = live_res.message
            liveness_score = None if live_res.score is None else round(float(live_res.score), 4)
            liveness_passed = not live_res.blocks_attendance
        except Exception as exc:
            logger.error("[identify] Lỗi Liveness: %s", exc)
            liveness_status = "ERROR"
            liveness_message = "Lỗi kiểm tra khuôn mặt."
            liveness_passed = not liveness_required  # nếu bắt buộc → chặn

    # ── Bước 2: ArcFace 1:N ──────────────────────────────────
    worker_code: Optional[str] = None
    worker_name: Optional[str] = None
    worker_department: Optional[str] = None
    worker_face_image: Optional[str] = None
    worker_status_val: Optional[str] = None
    similarity: Optional[float] = None
    arcface_integrated = False
    identity_status = "NOT_INTEGRATED"

    # Phát hiện khuôn mặt bằng YuNet → keypoints5 để align ArcFace đúng.
    # KHÔNG resize toàn ảnh: embedding phải cùng phân phối với embedding đăng ký
    # (align 112x112 quanh 5 điểm landmark).
    keypoints5 = None
    try:
        det = face_detector.detect(img_bgr)
        if det is not None:
            keypoints5 = det.get("keypoints5")
    except Exception as exc:
        logger.warning("[identify] YuNet detect lỗi (tiếp tục không align): %s", exc)

    try:
        arc_res = arcface_service.identify(db=db, image_bytes=image_bytes, keypoints5=keypoints5)
        arcface_integrated = bool(arc_res.get("arcface_integrated", False))

        if arcface_integrated:
            if arc_res.get("matched"):
                wid = arc_res.get("worker_id")
                w = worker_repository.get_by_id(db, wid) if wid else None
                if w:
                    worker_code = w.worker_code
                    worker_name = w.full_name
                    worker_department = w.department
                    worker_face_image = w.face_image
                    worker_status_val = w.status
                    similarity = arc_res.get("similarity")
                    identity_status = "MATCHED"
                else:
                    identity_status = "NOT_FOUND"
            else:
                identity_status = "NOT_FOUND"
                similarity = arc_res.get("similarity")
        else:
            identity_status = "NOT_INTEGRATED"
    except Exception as exc:
        logger.error("[identify] Lỗi ArcFace: %s", exc)
        identity_status = "ERROR"

    # ── Quyết định passed ─────────────────────────────────────
    identified = identity_status == "MATCHED" and worker_code is not None
    passed = liveness_passed and identified

    return {
        "passed": passed,
        "liveness_status": liveness_status,
        "liveness_score": liveness_score,
        "liveness_message": liveness_message,
        "liveness_required": liveness_required,
        "arcface_integrated": arcface_integrated,
        "identity_status": identity_status,
        "similarity": round(float(similarity), 4) if similarity is not None else None,
        "worker_code": worker_code,
        "worker_name": worker_name,
        "worker_department": worker_department,
        "worker_face_image": worker_face_image,
        "worker_status": worker_status_val,
        "message": (
            f"Nhận diện thành công: {worker_name} ({worker_code})"
            if passed
            else (
                liveness_message if not liveness_passed
                else (
                    "Không tìm thấy công nhân trong hệ thống." if identity_status == "NOT_FOUND"
                    else "Nhận diện khuôn mặt chưa sẵn sàng." if identity_status == "NOT_INTEGRATED"
                    else "Không thể nhận diện khuôn mặt."
                )
            )
        ),
    }


# ──────────────────────────────────────────────────────────────
# POST /capture/face-verify  —  Kiểm tra khuôn mặt trước khi chấm công
# ──────────────────────────────────────────────────────────────
@router.post(
    "/capture/face-verify",
    summary="Kiểm tra Liveness (và danh tính nếu đã đăng ký) cho Kiosk",
)
def verify_face_before_capture(data: AttendanceCaptureRequest, db: Session = Depends(get_db)):
    """
    Kiểm tra khuôn mặt trước khi ghi nhận chấm công — dùng cho bước hiển thị
    "Đang kiểm tra khuôn mặt..." ở Kiosk.

    KHÔNG ghi nhận chấm công và KHÔNG lưu ảnh. Chỉ trả trạng thái đơn giản.
    Không bypass khi LIVENESS_REQUIRE_ON_ATTENDANCE=true.
    """
    worker_code = (data.worker_code or "").strip().upper()
    if not worker_code:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp mã công nhân.")

    worker = worker_repository.get_by_worker_code(db, worker_code)
    if not worker:
        raise HTTPException(
            status_code=404,
            detail=f"Mã công nhân '{worker_code}' không tồn tại trong hệ thống.",
        )

    img_str = data.image_base64 or ""
    raw_b64 = img_str.split(",", 1)[1] if "," in img_str else img_str
    try:
        image_bytes = base64.b64decode(raw_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh base64 không hợp lệ.")
    if len(image_bytes) < 32:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh quá nhỏ hoặc trống.")

    face_check = _verify_face(image_bytes, worker)
    liveness_ok = face_check["face_status"] in (FACE_STATUS_LIVE, FACE_STATUS_NOT_INTEGRATED)

    return {
        "success": True,
        "worker_code": worker_code,
        "worker_name": worker.full_name,
        "liveness_status": face_check["liveness_status"],
        "liveness_message": face_check["liveness_message"],
        "liveness_required": bool(face_check["liveness_required"]),
        "identity_status": face_check["identity_status"],
        "passed": bool(liveness_ok and not face_check["blocks"]),
        "can_attend": not face_check["blocks"],
        "message": (
            "Khuôn mặt hợp lệ." if (liveness_ok and not face_check["blocks"])
            else (face_check["block_message"] or face_check["liveness_message"] or "Không thể xác minh khuôn mặt.")
        ),
    }


# ──────────────────────────────────────────────────────────────
# GET /today  —  Danh sách chấm công hôm nay
# ──────────────────────────────────────────────────────────────
@router.get(
    "/today",
    response_model=AttendanceListResponse,
    summary="Danh sách chấm công hôm nay",
)
def get_today_attendance(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy toàn bộ bản ghi chấm công trong ngày hôm nay."""
    filter_dept = resolve_department_scope(current_user, department)
    today = date.today()
    records, total = attendance_repository.get_by_date(
        db, today, department=filter_dept, skip=skip, limit=limit
    )
    return AttendanceListResponse(
        success=True,
        total=total,
        date_filter=today.strftime("%d/%m/%Y"),
        data=[_build_record_response(r) for r in records],
    )


# ──────────────────────────────────────────────────────────────
# GET /history  —  Lịch sử chấm công theo khoảng ngày
# ──────────────────────────────────────────────────────────────
@router.get(
    "/history",
    response_model=AttendanceListResponse,
    summary="Lịch sử chấm công theo khoảng ngày",
)
def get_attendance_history(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD), mặc định 7 ngày trước"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD), mặc định hôm nay"),
    worker_code: Optional[str] = Query(None, description="Lọc theo mã công nhân"),
    department: Optional[str] = Query(None, description="Lọc theo bộ phận"),
    work_area: Optional[str] = Query(None, description="Lọc theo khu vực làm việc"),
    status: Optional[str] = Query(None, description="Lọc theo trạng thái (PRESENT, LATE, CHECK_IN_FAILED)"),
    search: Optional[str] = Query(None, description="Tìm kiếm mã/tên công nhân"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lịch sử chấm công theo khoảng ngày, lọc theo công nhân, bộ phận, khu vực hoặc trạng thái."""
    fd, td = _parse_date_range(from_date, to_date, default_days=6)
    filter_dept = resolve_department_scope(current_user, department)

    worker_id = None
    if worker_code and worker_code.strip():
        w = worker_repository.get_by_worker_code(db, worker_code.strip().upper())
        if not w:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy công nhân '{worker_code}'.")
        enforce_department_scope(current_user, w.department, "lịch sử chấm công của công nhân")
        worker_id = w.id

    records, total = attendance_repository.get_range(
        db=db,
        from_date=fd,
        to_date=td,
        worker_id=worker_id,
        department=filter_dept,
        work_area=work_area,
        status=status,
        search=search,
        skip=skip,
        limit=limit,
    )
    return AttendanceListResponse(
        success=True,
        total=total,
        date_filter=f"{fd.strftime('%d/%m/%Y')} – {td.strftime('%d/%m/%Y')}",
        data=[_build_record_response(r) for r in records],
    )


# ──────────────────────────────────────────────────────────────
# GET /unmarked & /late
# ──────────────────────────────────────────────────────────────
@router.get(
    "/unmarked",
    summary="Danh sách công nhân chưa CHECK IN hôm nay",
)
def get_unmarked_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    filter_dept = resolve_department_scope(current_user, department)
    today = date.today()
    unmarked = attendance_repository.get_unmarked_workers(db, today, department=filter_dept)
    return {
        "success": True,
        "date": today.strftime("%d/%m/%Y"),
        "total": len(unmarked),
        "data": [
            {
                "id": w.id,
                "worker_code": w.worker_code,
                "full_name": w.full_name,
                "department": w.department,
                "work_area": getattr(w, "work_area", None),
                "phone": w.phone,
                "status": "NOT_CHECKED_IN",
            }
            for w in unmarked
        ],
    }


@router.get(
    "/late",
    summary="Danh sách công nhân đi trễ hôm nay",
)
def get_late_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    filter_dept = resolve_department_scope(current_user, department)
    today = date.today()
    work_start = system_setting_repository.get(db, "work_start_time", "08:00")
    grace = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))
    late_records = attendance_repository.get_late_workers(
        db, today, work_start_time=work_start, grace_minutes=grace, department=filter_dept
    )
    return {
        "success": True,
        "date": today.strftime("%d/%m/%Y"),
        "total": len(late_records),
        "data": [_build_record_response(r) for r in late_records],
    }


# ──────────────────────────────────────────────────────────────
# GET /admin-dashboard & /hr-dashboard & /stats
# ──────────────────────────────────────────────────────────────
@router.get(
    "/admin-dashboard",
    response_model=AdminDashboardMetrics,
    summary="Số liệu tổng quan cho Dashboard ADMIN",
)
def get_admin_dashboard_metrics(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD), mặc định hôm nay"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD), mặc định hôm nay"),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    today = date.today()
    fd, td = _parse_date_range(from_date, to_date, default_days=0)

    total_workers = worker_repository.count(db, status="ACTIVE")
    total_workers_all = worker_repository.count(db)
    total_hr = admin_repository.count(db, role="HR")

    records, _ = attendance_repository.get_range(db, from_date=fd, to_date=td, skip=0, limit=5000)
    ci_count = sum(1 for r in records if r.check_in is not None)
    co_count = sum(1 for r in records if r.check_out is not None)
    on_time_count = sum(1 for r in records if r.check_in is not None and r.status != "LATE")
    late_count = sum(1 for r in records if r.check_in is not None and r.status == "LATE")
    failed_att_count = sum(1 for r in records if r.check_in is None)

    today_ci = attendance_repository.count_today_check_in(db, today)
    not_ci_count = max(0, total_workers - today_ci)

    pending_gp = gate_pass_repository.count_by_status(db, "PENDING")
    outside_gp = gate_pass_repository.count_by_status(db, "OUTSIDE")
    overdue_gp = gate_pass_repository.count_by_status(db, "OVERDUE")

    ppe_counts = attendance_repository.count_ppe_results_range(db, fd, td)
    ppe_pass = ppe_counts.get("PASS", 0)
    ppe_fail = ppe_counts.get("FAIL", 0)
    ppe_unknown = ppe_counts.get("UNKNOWN", 0)
    ppe_total = ppe_pass + ppe_fail + ppe_unknown

    ppe_pass_rate = round((ppe_pass / ppe_total * 100), 1) if ppe_total > 0 else 0.0
    ppe_fail_rate = round((ppe_fail / ppe_total * 100), 1) if ppe_total > 0 else 0.0
    ppe_unknown_rate = round((ppe_unknown / ppe_total * 100), 1) if ppe_total > 0 else 0.0

    rate = round((today_ci / total_workers * 100), 1) if total_workers > 0 else 0.0

    return AdminDashboardMetrics(
        today=today.strftime("%d/%m/%Y") if fd == td == today else f"{fd.strftime('%d/%m/%Y')} – {td.strftime('%d/%m/%Y')}",
        total_workers=total_workers,
        total_workers_all=total_workers_all,
        total_hr_accounts=total_hr,
        checked_in_count=ci_count,
        not_checked_in_count=not_ci_count,
        checked_out_count=co_count,
        on_time_count=on_time_count,
        late_count=late_count,
        failed_attendance_count=failed_att_count,
        pending_gate_pass_count=pending_gp,
        outside_workers_count=outside_gp,
        overdue_gate_pass_count=overdue_gp,
        ppe_alerts_today=ppe_fail,
        ppe_pass_count=ppe_pass,
        ppe_fail_count=ppe_fail,
        ppe_unknown_count=ppe_unknown,
        ppe_pass_rate=ppe_pass_rate,
        ppe_fail_rate=ppe_fail_rate,
        ppe_unknown_rate=ppe_unknown_rate,
        attendance_rate=rate,
    )


@router.get(
    "/hr-dashboard",
    response_model=HRDashboardMetrics,
    summary="Số liệu tổng quan cho Dashboard HR",
)
def get_hr_dashboard_metrics(
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    today = date.today()
    filter_dept = resolve_department_scope(current_user, None)

    summary = worker_repository.get_hr_summary(db, department=filter_dept)
    total_workers = summary["active_workers"]
    ci_count = attendance_repository.count_today_check_in(db, today, department=filter_dept)
    co_count = attendance_repository.count_today_check_out(db, today, department=filter_dept)
    not_ci_count = max(0, total_workers - ci_count)

    work_start = system_setting_repository.get(db, "work_start_time", "08:00")
    work_end = system_setting_repository.get(db, "work_end_time", "17:00")
    lunch_start = system_setting_repository.get(db, "lunch_break_start", "12:00")
    lunch_end = system_setting_repository.get(db, "lunch_break_end", "13:00")
    grace = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))

    late_records = attendance_repository.get_late_workers(
        db, today, work_start_time=work_start, grace_minutes=grace, department=filter_dept
    )
    late_count = len(late_records)

    pending_gp = gate_pass_repository.count_by_status(db, "PENDING", department=filter_dept)
    outside_gp = gate_pass_repository.count_by_status(db, "OUTSIDE", department=filter_dept)
    overdue_gp = gate_pass_repository.count_by_status(db, "OVERDUE", department=filter_dept)
    ppe_fails = attendance_repository.count_ppe_result_today(db, today, "FAIL", department=filter_dept)

    return HRDashboardMetrics(
        today=today.strftime("%d/%m/%Y"),
        managed_workers_count=total_workers,
        total_workers_all=summary["total_workers"],
        inactive_workers_count=summary["inactive_workers"],
        checked_in_count=ci_count,
        not_checked_in_count=not_ci_count,
        checked_out_count=co_count,
        late_workers_count=late_count,
        pending_gate_pass_count=pending_gp,
        outside_workers_count=outside_gp,
        overdue_gate_pass_count=overdue_gp,
        ppe_alerts_today=ppe_fails,
        face_not_registered=summary["face_not_registered"],
        face_registering=summary["face_registering"],
        face_registered=summary["face_registered"],
        face_registration_failed=summary["face_registration_failed"],
        lunch_break_info=f"{lunch_start} - {lunch_end}",
        work_time_info=f"{work_start} - {work_end}",
    )


@router.get(
    "/stats",
    response_model=AttendanceStatsResponse,
    summary="Thống kê chấm công tổng quan",
)
def get_attendance_stats(
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    filter_dept = resolve_department_scope(current_user, None)
    today = date.today()
    total_check_in = attendance_repository.count_today_check_in(db, today, department=filter_dept)
    total_check_out = attendance_repository.count_today_check_out(db, today, department=filter_dept)
    total_ppe_pass = attendance_repository.count_ppe_result_today(db, today, "PASS", department=filter_dept)
    total_ppe_fail = attendance_repository.count_ppe_result_today(db, today, "FAIL", department=filter_dept)
    total_workers = worker_repository.count(db, department=filter_dept, status="ACTIVE")
    attendance_rate = round((total_check_in / total_workers * 100), 1) if total_workers else 0.0

    return AttendanceStatsResponse(
        today=today.strftime("%d/%m/%Y"),
        total_check_in=total_check_in,
        total_check_out=total_check_out,
        total_ppe_pass=total_ppe_pass,
        total_ppe_fail=total_ppe_fail,
        total_workers=total_workers,
        attendance_rate=attendance_rate,
    )


# ──────────────────────────────────────────────────────────────
# GET /ppe-logs & /face-logs & /reports & /reports/export
# ──────────────────────────────────────────────────────────────
@router.get(
    "/ppe-logs",
    response_model=PPELogListResponse,
    summary="Lịch sử kiểm tra PPE chi tiết (Admin PPE Monitoring)",
)
def get_ppe_monitoring_logs(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD)"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD)"),
    result: Optional[str] = Query(None, description="PASS, FAIL, UNKNOWN"),
    helmet_status: Optional[str] = Query(None, description="COMPLIANT, NON_COMPLIANT, UNKNOWN"),
    vest_status: Optional[str] = Query(None, description="COMPLIANT, NON_COMPLIANT, UNKNOWN"),
    department: Optional[str] = Query(None, description="Lọc phòng ban"),
    work_area: Optional[str] = Query(None, description="Lọc khu vực"),
    search: Optional[str] = Query(None, description="Tìm theo mã / tên công nhân"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    fd, td = _parse_date_range(from_date, to_date, default_days=6)
    filter_dept = resolve_department_scope(current_user, department)
    rows, total = attendance_repository.get_ppe_checks(
        db=db,
        from_date=fd,
        to_date=td,
        result=result,
        helmet_status=helmet_status,
        vest_status=vest_status,
        department=filter_dept,
        work_area=work_area,
        search=search,
        skip=skip,
        limit=limit,
    )
    items: List[PPELogItem] = []
    for chk, att, w in rows:
        ov = (chk.result or "UNKNOWN").upper()
        h_st = chk.helmet_status or ("COMPLIANT" if chk.helmet_detected else ("NON_COMPLIANT" if ov == "FAIL" and chk.helmet_detected is False else "UNKNOWN"))
        v_st = chk.vest_status or ("COMPLIANT" if chk.vest_detected else ("NON_COMPLIANT" if ov == "FAIL" and chk.vest_detected is False else "UNKNOWN"))
        items.append(
            PPELogItem(
                id=chk.id,
                attendance_id=att.id,
                work_date=att.work_date,
                worker_id=w.id,
                worker_code=w.worker_code,
                worker_name=w.full_name,
                department=w.department,
                work_area=chk.work_area or w.work_area,
                action_type=chk.action_type,
                helmet_status=h_st,
                vest_status=v_st,
                overall_status=ov,
                ppe_confidence=chk.ppe_confidence,
                failure_reason=chk.failure_reason,
                image_path=chk.image_path,
                created_at=chk.created_at,
            )
        )
    return PPELogListResponse(success=True, total=total, data=items)


@router.get(
    "/face-logs",
    response_model=FaceRecognitionLogListResponse,
    summary="Nhật ký nhận diện khuôn mặt (Chuẩn bị Phase 2 ArcFace & MiniFASNet)",
)
def get_face_recognition_logs(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD)"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    """
    Trả về nhật ký nhận diện khuôn mặt thực tế từ database.
    Trong Phase 1 khi chưa tích hợp ArcFace và MiniFASNet, trả rõ trạng thái chưa tích hợp
    và không tự sinh điểm similarity/liveness giả lập.
    """
    fd, td = _parse_date_range(from_date, to_date, default_days=6)
    rows, total = attendance_repository.get_ppe_checks(db=db, from_date=fd, to_date=td, skip=skip, limit=limit)
    data = [
        FaceRecognitionLogItem(
            id=chk.id,
            created_at=chk.created_at,
            worker_code=w.worker_code if w else "Unknown",
            worker_name=w.full_name if w else "Unknown",
            action_type=chk.action_type,
            similarity=chk.face_similarity,
            liveness_score=chk.liveness_score,
            face_status=chk.face_status or "NOT_INTEGRATED",
            failure_reason=chk.failure_reason,
        )
        for chk, _, w in rows
    ]
    return FaceRecognitionLogListResponse(
        success=True,
        arcface_integrated=False,
        minifasnet_integrated=False,
        status_message="ArcFace và MiniFASNet chưa tích hợp (Phase 2). Đang hiển thị lịch sử xác thực thực tế không có dữ liệu sinh trắc học giả.",
        total=total,
        data=data,
    )


@router.get(
    "/reports",
    response_model=AttendanceReportResponse,
    summary="Báo cáo chấm công & PPE theo ngày/tuần/tháng/phòng ban/khu vực",
)
def get_attendance_reports(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD)"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD)"),
    group_by: str = Query("day", description="Nhóm theo: day, week, month, department, work_area"),
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    work_area: Optional[str] = Query(None, description="Lọc theo khu vực làm việc"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    valid_groups = ("day", "week", "month", "department", "work_area")
    grp = group_by.strip().lower()
    if grp not in valid_groups:
        raise HTTPException(status_code=400, detail=f"group_by phải là một trong: {', '.join(valid_groups)}")

    fd, td = _parse_date_range(from_date, to_date, default_days=29)
    filter_dept = resolve_department_scope(current_user, department)
    rows = attendance_repository.get_report_rows(
        db=db,
        from_date=fd,
        to_date=td,
        group_by=grp,
        department=filter_dept,
        work_area=work_area,
    )
    return AttendanceReportResponse(
        success=True,
        group_by=grp,
        from_date=fd.isoformat(),
        to_date=td.isoformat(),
        total_groups=len(rows),
        rows=[ReportRow(**r) for r in rows],
    )


@router.get(
    "/reports/export",
    summary="Xuất báo cáo chấm công & PPE ra file CSV hoặc Excel (.xlsx)",
)
def export_attendance_reports(
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    group_by: str = Query("day"),
    department: Optional[str] = Query(None),
    work_area: Optional[str] = Query(None),
    fmt: str = Query("csv", alias="format", description="Định dạng xuất: csv hoặc xlsx"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    valid_groups = ("day", "week", "month", "department", "work_area")
    grp = group_by.strip().lower()
    if grp not in valid_groups:
        raise HTTPException(status_code=400, detail=f"group_by phải là một trong: {', '.join(valid_groups)}")

    fmt_clean = fmt.strip().lower()
    if fmt_clean not in ("csv", "xlsx"):
        raise HTTPException(status_code=400, detail="format phải là csv hoặc xlsx.")

    fd, td = _parse_date_range(from_date, to_date, default_days=29)
    filter_dept = resolve_department_scope(current_user, department)
    rows = attendance_repository.get_report_rows(
        db=db,
        from_date=fd,
        to_date=td,
        group_by=grp,
        department=filter_dept,
        work_area=work_area,
    )

    headers = [
        "Nhóm",
        "Tổng bản ghi",
        "Lượt CHECK_IN",
        "Lượt CHECK_OUT",
        "Đúng giờ",
        "Đi trễ",
        "Vào ca thất bại",
        "PPE PASS",
        "PPE FAIL",
        "PPE UNKNOWN",
        "Tỷ lệ PPE PASS (%)",
    ]
    matrix = [
        [
            r["group_key"],
            r["total_records"],
            r["check_in_count"],
            r["check_out_count"],
            r["on_time_count"],
            r["late_count"],
            r["failed_count"],
            r["ppe_pass_count"],
            r["ppe_fail_count"],
            r["ppe_unknown_count"],
            r["ppe_pass_rate"],
        ]
        for r in rows
    ]

    filename_base = f"safe_worker_report_{grp}_{fd.isoformat()}_{td.isoformat()}"
    if fmt_clean == "csv":
        sio = io.StringIO()
        writer = csv.writer(sio)
        writer.writerow(headers)
        writer.writerows(matrix)
        csv_bytes = sio.getvalue().encode("utf-8-sig")
        return StreamingResponse(
            io.BytesIO(csv_bytes),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.csv"'},
        )

    xlsx_bytes = _build_minimal_xlsx_bytes(headers, matrix, sheet_name=f"Report_{grp}")
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'},
    )
