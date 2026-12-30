from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    bootstrap_token: str = Field(min_length=16)

    # Admin session
    session_cookie_name: str = "ogs_admin_session"
    csrf_cookie_name: str = "ogs_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    session_ttl_hours: int = Field(default=12, gt=0)
    cookie_secure: bool = False

    # Worker / runtime guardrails
    worker_id: str = "worker-1"
    worker_heartbeat_interval_seconds: int = Field(default=10, gt=0)
    worker_heartbeat_ttl_seconds: int = Field(default=30, gt=0)
    ocr_max_concurrency: int = Field(default=2, gt=0)
    ort_intra_op_threads: int = Field(default=2, gt=0)
    ort_inter_op_threads: int = Field(default=1, gt=0)
    malloc_arena_max: int = Field(default=2, gt=0)

    # Upload / SSRF
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=20, gt=0)
    url_fetch_timeout_seconds: int = Field(default=10, gt=0)
    url_fetch_max_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    url_allow_http: bool = False

    @field_validator("app_env")
    @classmethod
    def validate_app_env(cls, value: str) -> str:
        allowed = {"development", "test", "production"}
        if value not in allowed:
            raise ValueError(f"app_env must be one of {sorted(allowed)}")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return normalized

    @field_validator("log_format")
    @classmethod
    def validate_log_format(cls, value: str) -> str:
        allowed = {"json", "text"}
        if value not in allowed:
            raise ValueError(f"log_format must be one of {sorted(allowed)}")
        return value

    @field_validator("log_destination")
    @classmethod
    def validate_log_destination(cls, value: str) -> str:
        allowed = {"stdout"}
        if value not in allowed:
            raise ValueError(f"log_destination must be one of {sorted(allowed)}")
        return value


def load_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]


settings = load_settings()
