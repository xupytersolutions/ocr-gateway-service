import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, cast

from app.config import settings

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)
user_id_ctx: ContextVar[str | None] = ContextVar("user_id", default=None)
tenant_id_ctx: ContextVar[str | None] = ContextVar("tenant_id", default=None)

SENSITIVE_KEYS = {"password", "secret", "token", "authorization", "cookie", "api_key", "apikey"}


def _redact(value: object) -> object:
    if isinstance(value, dict):
        value_dict = cast(dict[object, object], value)
        redacted: dict[str, object] = {}
        for raw_key, raw_value in value_dict.items():
            key = str(raw_key)
            redacted[key] = "[REDACTED]" if key.lower() in SENSITIVE_KEYS else _redact(raw_value)
        return redacted
    if isinstance(value, list):
        value_list = cast(list[object], value)
        return [_redact(item) for item in value_list]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": settings.app_name,
            "request_id": request_id_ctx.get(),
            "correlation_id": correlation_id_ctx.get(),
            "user_id": user_id_ctx.get(),
            "tenant_id": tenant_id_ctx.get(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            extra_dict = cast(dict[object, object], extra)
            redacted = _redact(extra_dict)
            if isinstance(redacted, dict):
                payload.update(cast(dict[str, object], redacted))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True, default=str)


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        record.correlation_id = correlation_id_ctx.get()
        record.user_id = user_id_ctx.get()
        record.tenant_id = tenant_id_ctx.get()
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(settings.log_level.upper() if settings.log_enabled else logging.CRITICAL)
    if not settings.log_enabled:
        root.addHandler(logging.NullHandler())
        return

    handler: logging.Handler = logging.StreamHandler(sys.stdout)
    if settings.log_format.lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s "
                "request_id=%(request_id)s correlation_id=%(correlation_id)s"
            )
        )
    handler.addFilter(ContextFilter())
    root.addHandler(handler)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
