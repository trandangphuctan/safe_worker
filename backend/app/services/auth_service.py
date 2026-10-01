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
    """Authentication and security services for Admin users."""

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
        """Authenticate admin credentials and return admin entity with access token."""
        admin = admin_repository.get_by_username(db, login_data.username.strip())
        if not admin:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not cls.verify_password(login_data.password, admin.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token = cls.create_access_token(
            data={
                "sub": admin.username,
                "admin_id": admin.id,
                "full_name": admin.full_name
            }
        )
        return admin, token

    @classmethod
    def seed_default_admin(cls, db: Session) -> Optional[Admin]:
        """Seed a default administrator account if none exists."""
        if admin_repository.count(db) == 0:
            default_username = "admin"
            default_password = "admin123"
            default_name = "Quản trị viên hệ thống"

            hashed = cls.hash_password(default_password)
            admin = admin_repository.create(
                db=db,
                username=default_username,
                password_hash=hashed,
                full_name=default_name
            )
            return admin
        return None


auth_service = AuthService()


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> Admin:
    """Dependency to retrieve currently authenticated admin from Bearer token."""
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

    admin = admin_repository.get_by_username(db, username=username)
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản quản trị không tồn tại trong hệ thống.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return admin
