"""Enumerations shared across the database schema.

Stored as plain strings in SQLite (SQLAlchemy `Enum` with `native_enum=False`)
so the schema stays portable and human-readable when inspected directly.
"""
from __future__ import annotations

import enum


class UserStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DISABLED = "disabled"
    PENDING_ENROLLMENT = "pending_enrollment"


class Modality(str, enum.Enum):
    KEYSTROKE = "keystroke"
    MOUSE = "mouse"
    APPLICATION_USAGE = "application_usage"
    GUI_INTERACTION = "gui_interaction"
    SESSION_CONTEXT = "session_context"


class EnrollmentStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    INSUFFICIENT_DATA = "insufficient_data"


class FeatureVectorSource(str, enum.Enum):
    ENROLLMENT = "enrollment"
    LIVE = "live"
    RESEARCH = "research"


class RiskLevel(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PolicyAction(str, enum.Enum):
    ALLOW = "allow"
    LOG = "log"
    WARN = "warn"
    STEP_UP = "step_up"
    LOCK = "lock"


class RetentionScope(str, enum.Enum):
    NEVER = "never"
    TEMPORARY = "temporary"
    ENROLLMENT_ONLY = "enrollment_only"
    DEBUG_ONLY = "debug_only"
    RESEARCH_WITH_EXPIRY = "research_with_expiry"


class SettingScope(str, enum.Enum):
    GLOBAL = "global"
    USER = "user"
