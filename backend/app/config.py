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
    DB_NAME: str = "safe_worker_db"

    # AI Thresholds (for future integration)
    FACE_MATCH_THRESHOLD: float = 0.5
    LIVENESS_THRESHOLD: float = 0.6
    CONFIDENCE_THRESHOLD: float = 0.5

    # Storage paths
    STORAGE_PATH: str = "storage"
    WORKER_IMAGE_PATH: str = "storage/workers"
    ATTENDANCE_IMAGE_PATH: str = "storage/attendance"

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
