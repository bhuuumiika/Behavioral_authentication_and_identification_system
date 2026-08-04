"""
ORM model package.

Every model must be imported here so that `Base.metadata` is fully populated
before `create_all()` (or Alembic autogenerate) runs. Import this module
(directly or transitively via `app.db.session`) before creating tables.
"""
from app.db.models.auth_log import AuthenticationLog
from app.db.models.enrollment import EnrollmentSession
from app.db.models.enums import (
    EnrollmentStatus,
    FeatureVectorSource,
    Modality,
    PolicyAction,
    RetentionScope,
    RiskLevel,
    SettingScope,
    UserStatus,
)
from app.db.models.feature_vector import FeatureVector
from app.db.models.ml_model import MLModel
from app.db.models.raw_event_archive import RawEventArchive
from app.db.models.risk_event import RiskEvent
from app.db.models.setting import Setting
from app.db.models.user import User

__all__ = [
    "AuthenticationLog",
    "EnrollmentSession",
    "EnrollmentStatus",
    "FeatureVector",
    "FeatureVectorSource",
    "MLModel",
    "Modality",
    "PolicyAction",
    "RawEventArchive",
    "RetentionScope",
    "RiskEvent",
    "RiskLevel",
    "Setting",
    "SettingScope",
    "User",
    "UserStatus",
]
