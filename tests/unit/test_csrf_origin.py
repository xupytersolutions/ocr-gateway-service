from starlette.requests import Request

from app.config import settings
from app.core.auth import is_trusted_origin


def _request(origin: str | None) -> Request:
    headers = [(b"origin", origin.encode())] if origin else []
    scope: dict[str, object] = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "headers": headers,
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
    }
    return Request(scope)  # pyright: ignore[reportArgumentType]


def test_missing_origin_allowed_for_non_browser_clients() -> None:
    assert is_trusted_origin(_request(None)) is True


def test_configured_cors_origin_trusted() -> None:
    assert is_trusted_origin(_request(settings.cors_origins[0])) is True


def test_same_origin_trusted() -> None:
    assert is_trusted_origin(_request("http://testserver")) is True


def test_untrusted_origin_rejected() -> None:
    assert is_trusted_origin(_request("https://evil.example")) is False
