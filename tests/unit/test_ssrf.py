import socket

import pytest

from app.core import ssrf
from app.core.ssrf import (
    UnsafeUrlError,
    UrlResolutionError,
    validate_http_url_syntax,
    validate_public_http_url,
)


def test_syntax_rejects_bad_scheme_without_dns() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_http_url_syntax("ftp://example.com/x", allow_http=True)


def test_syntax_rejects_localhost() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_http_url_syntax("http://localhost/hook", allow_http=True)


def test_private_ip_is_policy_block(monkeypatch: pytest.MonkeyPatch) -> None:
    def private_dns(
        host: str, port: int | None = None, *args: object, **kwargs: object
    ) -> list[object]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("10.0.0.5", 0))]

    monkeypatch.setattr(ssrf.socket, "getaddrinfo", private_dns)
    with pytest.raises(UnsafeUrlError):
        validate_public_http_url("https://internal.example/hook", allow_http=True)


def test_dns_failure_is_resolution_error_not_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*a: object, **k: object) -> object:
        raise socket.gaierror("Name or service not known")

    monkeypatch.setattr(ssrf.socket, "getaddrinfo", fail)
    with pytest.raises(UrlResolutionError):
        validate_public_http_url("https://missing.example/hook", allow_http=True)
