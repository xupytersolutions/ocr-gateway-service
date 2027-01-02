from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SettingsValidationError(ValueError):
    """Raised when runtime settings fail validation."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Application
    app_name: str = Field(min_length=1)
    app_env: str = Field(min_length=1)
    host: str = Field(min_length=1)
    port: int = Field(gt=0)
    api_prefix: str = Field(min_length=1)
    cors_origins: list[str] = Field(min_length=1)

    # Database
    database_url: str = Field(min_length=1)

    # Logging
    log_enabled: bool
    log_level: str = Field(min_length=1)
    log_format: str = Field(min_length=1)
    log_destination: str = Field(min_length=1)
    log_max_bytes: int = Field(gt=0)

    # Security
    rate_limit_enabled: bool
    rate_limit_requests: int = Field(gt=0)
    rate_limit_window_seconds: int = Field(gt=0)
    csrf_enabled: bool = True
    bootstrap_token: str = Field(min_length=16)

    # Admin session
    session_cookie_name: str = "ogs_admin_session"
    csrf_cookie_name: str = "ogs_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    session_ttl_hours: int = Field(default=12, gt=0)
    cookie_secure: bool = False

    # Pagination and readiness
    default_page_size: int = Field(default=20, ge=1)
    max_page_size: int = Field(default=100, ge=1, le=500)
    ready_timeout_seconds: float = Field(default=2.0, gt=0, le=30)

    # Worker / runtime guardrails
    worker_id: str = "worker-1"
    worker_heartbeat_interval_seconds: int = Field(default=10, gt=0)
    worker_heartbeat_ttl_seconds: int = Field(default=30, gt=0)
    ocr_max_concurrency: int = Field(default=2, gt=0)
    ort_intra_op_threads: int = Field(default=2, gt=0)
    ort_inter_op_threads: int = Field(default=1, gt=0)
    malloc_arena_max: int = Field(default=2, gt=0)

    # Job queue reliability (leases, heartbeat, reclaim, backoff)
    job_lease_seconds: int = Field(default=300, gt=0)
    job_heartbeat_interval_seconds: int = Field(default=30, gt=0)
    job_reconcile_interval_seconds: int = Field(default=30, gt=0)
    job_retry_base_seconds: float = Field(default=5.0, gt=0)
    job_retry_cap_seconds: float = Field(default=300.0, gt=0)
    job_max_attempts: int = Field(default=3, ge=1, le=20)

    # Outbound webhooks (HMAC-signed deliveries with retries + dead state)
    webhook_signing_secret: str = Field(min_length=16)
    webhook_max_attempts: int = Field(default=5, ge=1, le=20)
    webhook_retry_base_seconds: float = Field(default=5.0, gt=0)
    webhook_retry_cap_seconds: float = Field(default=3600.0, gt=0)
    webhook_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    webhook_batch_size: int = Field(default=10, ge=1, le=100)
    webhook_lease_seconds: int = Field(default=120, gt=0)
    webhook_poll_interval_seconds: float = Field(default=1.0, gt=0)
    webhook_timestamp_tolerance_seconds: int = Field(default=300, gt=0)

    # Content-hash dedupe window for identical resubmissions without idempotency key
    content_dedupe_ttl_hours: int = Field(default=24, ge=0)

    # Upload / SSRF
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=20, gt=0)
    url_fetch_timeout_seconds: int = Field(default=10, gt=0)
    url_fetch_max_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    url_allow_http: bool = False

    # OCR provider / pipeline
    ocr_provider: str = "rapidocr"
    ocr_temp_dir: str = "/var/tmp/ocr-gateway-service"
    temp_ttl_seconds: int = Field(default=3600, gt=0)
    sync_timeout_seconds: float = Field(default=55.0, gt=0)
    sync_poll_interval_seconds: float = Field(default=0.2, gt=0)
    pdf_dpi: int = Field(default=250, ge=200, le=300)
    ocr_confidence_threshold: float = Field(default=0.85, ge=0, le=1)
    ocr_skew_threshold_degrees: float = Field(default=0.5, ge=0)
    rapidocr_rec_medium_model_path: str | None = None

    # Table extraction (worker only; see docs/modules/ocr/decisions.md D4)
    tables_enabled: bool = True
    doclayout_model_path: str | None = None
    slanet_model_path: str | None = None
    table_max_regions: int = Field(default=4, gt=0, le=16)
    table_stage_budget_seconds: float = Field(default=10.0, gt=0)

    @field_validator("app_env")
    @classmethod
    def validate_app_env(cls, value: str) -> str:
        allowed = {"development", "test", "production"}
        if value not in allowed:
            raise SettingsValidationError(f"app_env must be one of {sorted(allowed)}")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            raise SettingsValidationError(f"log_level must be one of {sorted(allowed)}")
        return normalized

    @field_validator("log_format")
    @classmethod
    def validate_log_format(cls, value: str) -> str:
        allowed = {"json", "text"}
        if value not in allowed:
            raise SettingsValidationError(f"log_format must be one of {sorted(allowed)}")
        return value

    @field_validator(
        "rapidocr_rec_medium_model_path", "doclayout_model_path", "slanet_model_path", mode="before"
    )
    @classmethod
    def empty_model_path_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("ocr_provider")
    @classmethod
    def validate_ocr_provider(cls, value: str) -> str:
        allowed = {"rapidocr", "fake"}
        normalized = value.strip().lower()
        if normalized not in allowed:
            raise SettingsValidationError(f"ocr_provider must be one of {sorted(allowed)}")
        return normalized

    @field_validator("log_destination")
    @classmethod
    def validate_log_destination(cls, value: str) -> str:
        allowed = {"stdout"}
        if value not in allowed:
            raise SettingsValidationError(f"log_destination must be one of {sorted(allowed)}")
        return value


def load_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]


settings = load_settings()
