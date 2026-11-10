from typing import Optional, List, Dict
from sqlalchemy.orm import Session

from backend.app.models.system_setting import SystemSetting


class SystemSettingRepository:
    """Data access layer cho bảng system_settings."""

    @staticmethod
    def get(db: Session, key: str, default: Optional[str] = None) -> Optional[str]:
        setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        return setting.value if setting else default

    @staticmethod
    def set(db: Session, key: str, value: str, description: Optional[str] = None) -> SystemSetting:
        setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if setting:
            setting.value = value
            if description:
                setting.description = description
        else:
            setting = SystemSetting(key=key, value=value, description=description)
            db.add(setting)
        db.commit()
        db.refresh(setting)
        return setting

    @staticmethod
    def get_all(db: Session) -> List[SystemSetting]:
        return db.query(SystemSetting).order_by(SystemSetting.key.asc()).all()

    @staticmethod
    def get_dict(db: Session) -> Dict[str, str]:
        settings = db.query(SystemSetting).all()
        return {s.key: s.value for s in settings}


system_setting_repository = SystemSettingRepository()

