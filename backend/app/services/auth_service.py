import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, Tuple

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.admin_repository import admin_repository
from backend.app.schemas.admin import AdminLoginRequest

security_scheme = HTTPBearer(auto_error=False)


class AuthService:
    """Authentication and security services for Admin & HR users."""

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash password using PBKDF2 with SHA-256 and a random salt."""
        salt = secrets.token_hex(16)
        iterations = 100_000
        key = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations
        )
        return f"pbkdf2:sha256:{iterations}${salt}${key.hex()}"

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Verify plain password against hashed password string."""
        try:
            algorithm_part, salt, original_hash = hashed_password.split("$")
            _, _, iterations_str = algorithm_part.split(":")
            iterations = int(iterations_str)

            key = hashlib.pbkdf2_hmac(
                "sha256",
                plain_password.encode("utf-8"),
                salt.encode("utf-8"),
                iterations
            )
            return hmac.compare_digest(key.hex(), original_hash)
        except Exception:
            return False

    @staticmethod
    def _b64url_encode(data: bytes) -> str:
        """Helper to URL-safe base64 encode without padding."""
        return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")

    @staticmethod
    def _b64url_decode(data_str: str) -> bytes:
        """Helper to URL-safe base64 decode with proper padding."""
        padding = 4 - (len(data_str) % 4)
        if padding != 4:
            data_str += "=" * padding
        return base64.urlsafe_b64decode(data_str.encode("utf-8"))

    @classmethod
    def create_access_token(cls, data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
        """Generate a standard HMAC-SHA256 JWT access token."""
        header = {"alg": "HS256", "typ": "JWT"}

        now = datetime.now(timezone.utc)
        if expires_delta:
            expire = now + expires_delta
        else:
            expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        payload = data.copy()
        payload["exp"] = int(expire.timestamp())
        payload["iat"] = int(now.timestamp())

        header_b64 = cls._b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        payload_b64 = cls._b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))

        signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
        signature = hmac.new(
            settings.JWT_SECRET.encode("utf-8"),
            signing_input,
            hashlib.sha256
        ).digest()
        signature_b64 = cls._b64url_encode(signature)

        return f"{header_b64}.{payload_b64}.{signature_b64}"

    @classmethod
    def decode_access_token(cls, token: str) -> Optional[Dict[str, Any]]:
        """Decode and verify standard HMAC-SHA256 JWT token."""
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None
            header_b64, payload_b64, signature_b64 = parts

            signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
            expected_signature = hmac.new(
                settings.JWT_SECRET.encode("utf-8"),
                signing_input,
                hashlib.sha256
            ).digest()
            expected_signature_b64 = cls._b64url_encode(expected_signature)

            if not hmac.compare_digest(signature_b64, expected_signature_b64):
                return None

            payload_bytes = cls._b64url_decode(payload_b64)
            payload = json.loads(payload_bytes.decode("utf-8"))

            # Check expiration
            exp = payload.get("exp")
            if exp and int(time.time()) > exp:
                return None

            return payload
        except Exception:
            return None

    @classmethod
    def authenticate_admin(cls, db: Session, login_data: AdminLoginRequest) -> Tuple[Admin, str]:
        """Authenticate user (Admin or HR) and return user entity with access token."""
        user = admin_repository.get_by_username(db, login_data.username.strip())
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not cls.verify_password(login_data.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if getattr(user, "status", "ACTIVE") == "LOCKED":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản của bạn đã bị khóa. Vui lòng liên hệ Quản trị viên hệ thống.",
            )

        token = cls.create_access_token(
            data={
                "sub": user.username,
                "user_id": user.id,
                "admin_id": user.id,
                "full_name": user.full_name,
                "role": getattr(user, "role", "ADMIN"),
                "department_scope": getattr(user, "department_scope", "ALL"),
            }
        )
        return user, token

    @classmethod
    def seed_default_admin(cls, db: Session) -> Optional[Admin]:
        """Seed default administrator and HR demo accounts if none exist."""
        admin_count = admin_repository.count(db, role="ADMIN")
        if admin_count == 0:
            default_username = "admin"
            default_password = "admin123"
            default_name = "Quản trị viên hệ thống"

            hashed = cls.hash_password(default_password)
            admin = admin_repository.create(
                db=db,
                username=default_username,
                password_hash=hashed,
                full_name=default_name,
                role="ADMIN",
                status="ACTIVE",
                department_scope="ALL",
            )
            return admin
        return None


auth_service = AuthService()


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> Admin:
    """Dependency to retrieve currently authenticated user (Admin or HR) from Bearer token."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để truy cập tài nguyên này.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = auth_service.decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username: Optional[str] = payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không chứa thông tin định danh hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = admin_repository.get_by_username(db, username=username)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại trong hệ thống.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if getattr(user, "status", "ACTIVE") == "LOCKED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản của bạn đã bị khóa. Vui lòng liên hệ Quản trị viên hệ thống.",
        )

    return user


def require_admin(current_user: Admin = Depends(get_current_user)) -> Admin:
    """Dependency ensuring the user possesses ADMIN role."""
    if getattr(current_user, "role", "ADMIN") != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Truy cập bị từ chối: Chức năng này chỉ dành cho Quản trị viên (ADMIN)."
        )
    return current_user


def require_hr_or_admin(current_user: Admin = Depends(get_current_user)) -> Admin:
    """Dependency allowing both HR and ADMIN roles."""
    if getattr(current_user, "role", "ADMIN") not in ("ADMIN", "HR"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Truy cập bị từ chối: Yêu cầu vai trò ADMIN hoặc HR."
        )
    return current_user


def _normalized_scope(user: Admin) -> Optional[str]:
    """Trả về department_scope đã chuẩn hóa nếu HR bị giới hạn phòng ban, ngược lại trả None."""
    if getattr(user, "role", "ADMIN") != "HR":
        return None
    scope = (getattr(user, "department_scope", None) or "ALL").strip()
    if not scope or scope.upper() == "ALL":
        return None
    return scope


def resolve_department_scope(
    current_user: Admin,
    requested_department: Optional[str] = None,
) -> Optional[str]:
    """
    Xác định bộ lọc phòng ban hiệu lực dựa trên quyền và department_scope của người dùng.
    Nếu HR bị giới hạn phạm vi phòng ban mà cố tình yêu cầu phòng ban khác -> HTTP 403.
    """
    scoped_dept = _normalized_scope(current_user)
    req_dept = requested_department.strip() if requested_department else None
    if req_dept and req_dept.upper() == "ALL":
        req_dept = None

    if scoped_dept is not None:
        if req_dept and req_dept.lower() != scoped_dept.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Truy cập bị từ chối: Tài khoản HR chỉ được phép thao tác trong phạm vi phòng ban '{scoped_dept}'."
            )
        return scoped_dept

    return req_dept


def enforce_department_scope(
    current_user: Admin,
    target_department: Optional[str],
    action_label: str = "dữ liệu này",
) -> None:
    """Chặn HR truy cập hoặc chỉnh sửa bản ghi thuộc phòng ban ngoài department_scope."""
    scoped_dept = _normalized_scope(current_user)
    if scoped_dept is None:
        return
    target = (target_department or "").strip()
    if not target or target.lower() != scoped_dept.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Truy cập bị từ chối: Bạn chỉ được phép thao tác với {action_label} "
                f"thuộc phòng ban '{scoped_dept}'."
            ),
        )


# For backward compatibility
get_current_admin = get_current_user
