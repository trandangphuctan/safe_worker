import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Safe Worker"
    APP_ENV: str = "development"
    API_PREFIX: str = "/api"

    # Database settings
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = ""
    DB_NAME: str = "safe_worker"

    # AI Thresholds (for future integration)
    FACE_MATCH_THRESHOLD: float = 0.5
    LIVENESS_THRESHOLD: float = 0.6
    CONFIDENCE_THRESHOLD: float = 0.5

    # Storage paths
    STORAGE_PATH: str = "storage"
    WORKER_IMAGE_PATH: str = "storage/workers"
    ATTENDANCE_IMAGE_PATH: str = "storage/attendance"
    FACE_SCAN_PATH: str = "storage/face_scans"

    # ── 3D Face Scan (v2.1) ────────────────────────────────────────────
    # Số frame tối đa được nhận cho mỗi góc (FRONT/LEFT/RIGHT/FINAL).
    FACE_SCAN_MAX_FRAMES_PER_POSE: int = 6
    # Số frame tốt nhất mỗi góc được dùng để tạo embedding ArcFace.
    FACE_SCAN_EMBEDDINGS_PER_POSE: int = 2
    # Lưu ảnh crop 112x112 đã align để có thể tạo embedding sau khi có weights.
    FACE_SCAN_KEEP_ALIGNED_CROPS: bool = True
    # Lưu nguyên frame webcam gốc (mặc định TẮT vì lý do quyền riêng tư).
    FACE_SCAN_KEEP_RAW_FRAMES: bool = False
    # Ngưỡng chất lượng tối thiểu (dùng OpenCV, thang điểm nội bộ).
    FACE_SCAN_MIN_FACE_PIXELS: int = 110
    FACE_SCAN_MIN_SHARPNESS: float = 12.0
    FACE_SCAN_MIN_BRIGHTNESS: float = 35.0
    FACE_SCAN_MAX_BRIGHTNESS: float = 232.0
    # Độ bao phủ yaw tối thiểu (độ) để coi phiên quét là hợp lệ.
    FACE_SCAN_MIN_YAW_SPAN: float = 30.0

    # ── ArcFace ────────────────────────────────────────────────────────
    ARCFACE_MODEL_PATH: str = "models/arcface"
    ARCFACE_MODEL_FILE: str = "w600k_r50.onnx"
    ARCFACE_MODEL_VERSION: str = "buffalo_l/w600k_r50"
    ARCFACE_EMBEDDING_DIM: int = 512
    FACE_MESH_MODEL_VERSION: str = "mediapipe-face-landmarker-478/v1"

    # Security settings
    JWT_SECRET: str = "safe_worker_super_secret_jwt_key_2026"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @property
    def database_url(self) -> str:
        password_part = f":{self.DB_PASSWORD}" if self.DB_PASSWORD else ""
        return f"mysql+pymysql://{self.DB_USER}{password_part}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"


settings = Settings()
