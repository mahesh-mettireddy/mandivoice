"""HTTP origin and local-cookie checks used by inbound adapters."""

from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import Request


def loopback_address(value: str | None) -> bool:
    if not value:
        return False
    try:
        return ip_address(value).is_loopback
    except ValueError:
        return False


def loopback_host(value: str | None) -> bool:
    return value == "localhost" or loopback_address(value)


def secure_origin(value: str) -> str:
    if not value:
        return ""
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("PUBLIC_BASE_URL must be an HTTPS origin")
    return value


def local_cookie_transport(request: Request) -> bool:
    return (
        request.url.scheme == "http"
        and loopback_host(request.url.hostname)
        and request.client is not None
        and loopback_address(request.client.host)
    )
