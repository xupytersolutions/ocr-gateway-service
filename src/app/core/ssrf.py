from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.core.errors import AppError


class UnsafeUrlError(AppError):
    def __init__(self, message: str = "URL is not allowed"):
        super().__init__(code="UNSAFE_URL", message=message, status_code=400)


class UrlResolutionError(AppError):
    def __init__(self, message: str = "URL host could not be resolved"):
        super().__init__(code="URL_RESOLUTION_FAILED", message=message, status_code=502)


def _is_private_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_http_url_syntax(url: str, *, allow_http: bool) -> str:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"https", "http"}:
        raise UnsafeUrlError("Only http/https URLs are allowed")
    if scheme == "http" and not allow_http:
        raise UnsafeUrlError("Only https URLs are allowed")
    host = parsed.hostname
    if not host:
        raise UnsafeUrlError("URL host is required")
    if host.lower() in {"localhost"}:
        raise UnsafeUrlError("Localhost URLs are not allowed")
    return url


def validate_public_http_url(url: str, *, allow_http: bool) -> str:
    validate_http_url_syntax(url, allow_http=allow_http)
    parsed = urlparse(url)
    host = parsed.hostname or ""

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise UrlResolutionError() from exc

    if not infos:
        raise UnsafeUrlError("URL host could not be resolved")

    for info in infos:
        ip = str(info[4][0])
        if _is_private_ip(ip):
            raise UnsafeUrlError("Private or local network URLs are not allowed")
    return url
