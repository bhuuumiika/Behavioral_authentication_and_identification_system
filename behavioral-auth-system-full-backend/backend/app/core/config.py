"""
Centralized configuration for the Behavioral Biometrics Authentication System.

Configuration is loaded from environment variables (with sane development
defaults) via pydantic-settings. This is the single source of truth for:

- Database connection details
- Encryption key material for at-rest protection of behavioral profiles
- Data retention policy defaults
- ML / windowing defaults

Following the Configuration Management principle called out in the project
requirements, no module below should read `os.environ` directly — everything
flows through this `Settings` singleton.
"""
from __future__ import annotations

import base64
import hashlib
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class RetentionPolicy:
    """Enumerates supported raw-event retention strategies (see DATA STORAGE STRATEGY)."""

    NEVER = "never"
    TEMPORARY = "temporary"
    ENROLLMENT_ONLY = "enrollment_only"
    DEBUG_ONLY = "debug_only"
    RESEARCH_WITH_EXPIRY = "research_with_expiry"


class Settings(BaseSettings):
    """Application-wide settings, populated from environment / .env file."""

    model_config = SettingsConfigDict(env_prefix="BBA_", env_file=".env", extra="ignore")

    # --- General ---
    app_name: str = "Behavioral Biometrics Continuous Authentication System"
    environment: str = "development"  # development | production
    debug: bool = False

    # --- Database ---
    database_dir: str = str(Path.home() / ".bbacs" / "data")
    database_filename: str = "bbacs.db"
    database_echo: bool = False

    # --- Security / Encryption ---
    # In production this MUST be supplied via the BBA_ENCRYPTION_KEY env var and
    # sourced from a secure secret store (DPAPI / Windows Credential Manager).
    # A deterministic development key is derived here ONLY so the system is
    # runnable out-of-the-box for local research use; it is intentionally
    # unsuitable for production (logged as a warning at startup).
    encryption_key: str | None = None

    # --- Data retention (privacy-first defaults) ---
    default_retention_policy: str = RetentionPolicy.NEVER
    raw_event_processing_window_seconds: int = 60  # 30-120s per spec
    research_mode_enabled: bool = False
    research_data_expiry_days: int = 30

    # --- Feature extraction defaults ---
    rolling_window_sizes_seconds: tuple[int, ...] = (15, 30, 60, 120)

    # --- Model management ---
    model_storage_dir: str = str(Path.home() / ".bbacs" / "models")
    min_enrollment_samples_isolation_forest: int = 30
    isolation_forest_contamination: float = 0.02
    isolation_forest_n_estimators: int = 150

    # --- Continuous / periodic retraining ---
    retrain_min_new_live_samples: int = 100
    retrain_min_interval_hours: float = 24
    retrain_min_modality_confidence: float = 0.60
    retrain_lookback_days: int = 30

    # --- Fusion reliability floor ---
    min_reliable_training_samples_for_fusion: int = 25

    # --- API security ---
    # Shared secret the Electron shell must present (X-Internal-Api-Key header)
    # on every request. Like the encryption key, an unset value falls back to
    # a deterministic per-machine dev secret — fine for local development,
    # NOT for production (set BBA_INTERNAL_API_SHARED_SECRET explicitly).
    internal_api_shared_secret: str | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    
    @property
    def database_path(self) -> Path:
        path = Path(self.database_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path / self.database_filename

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.database_path}"

    @property
    def model_storage_path(self) -> Path:
        path = Path(self.model_storage_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_internal_api_secret(self) -> str:
        """
        Shared secret validated on every API request from the Electron shell
        (see app.api.deps.require_internal_api_key). Falls back to a
        deterministic per-machine dev value for the same reason as
        `resolved_encryption_key` — convenience in development only.
        """
        if self.internal_api_shared_secret:
            return self.internal_api_shared_secret

        seed = f"bbacs-dev-api-secret::{Path.home()}".encode("utf-8")
        return hashlib.sha256(seed).hexdigest()

    @property
    def resolved_encryption_key(self) -> bytes:
        """
        Return a urlsafe-base64 32-byte key suitable for Fernet.

        If no key is configured, derive a stable local development key from the
        machine's home directory path. This is NOT a security guarantee — it
        exists purely so the application boots in a fresh dev environment
        without manual setup. Production deployments must set BBA_ENCRYPTION_KEY.
        """
        if self.encryption_key:
            return self.encryption_key.encode("utf-8")

        # Deterministic (per-machine) fallback derivation for development only.
        seed = f"bbacs-dev-key::{Path.home()}".encode("utf-8")
        digest = hashlib.sha256(seed).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide cached Settings instance."""
    return Settings()
