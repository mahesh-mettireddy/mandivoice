"""HTTP origin, trusted-proxy client IP, and local-cookie checks used by inbound adapters."""

import os
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from urllib.parse import urlsplit

from fastapi import Request


def _parsed_ip(value: str | None) -> IPv4Address | IPv6Address | None:
    if not value:
        return None
    try:
        return ip_address(value.strip())
    except ValueError:
        return None


def _trusted_networks(raw: str) -> tuple[IPv4Network | IPv6Network, ...]:
    networks: list[IPv4Network | IPv6Network] = []
    for item in raw.split(","):
        token = item.strip()
        if not token:
            continue
        try:
            networks.append(ip_network(token, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def client_ip(request: Request, trusted_proxies: str | None = None) -> str:
    """Resolve rate-limit client IP from right-most non-trusted X-Forwarded-For hop only when peer is trusted."""
    peer_raw = request.client.host if request.client else ""
    if not peer_raw:
        return "unknown"
    peer = _parsed_ip(peer_raw)
    trusted = _trusted_networks(os.getenv("TRUSTED_PROXY_IPS", "") if trusted_proxies is None else trusted_proxies)
    if peer is None or not any(peer in net for net in trusted):
        return peer_raw
    forwarded = request.headers.get("x-forwarded-for", "")
    for raw_hop in reversed(forwarded.split(",")):
        hop = _parsed_ip(raw_hop)
        if hop is not None and not any(hop in net for net in trusted):
            return str(hop)
    return peer_raw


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
    if request.url.scheme != "http" or not loopback_host(request.url.hostname) or request.client is None:
        return False
    if loopback_address(request.client.host):
        return True
    # Explicit Docker Compose local HTTP opt-in only; never active in hosted environments.
    if (
        os.getenv("MV_DOCKER_LOCAL") == "1"
        and os.getenv("APP_ENV") == "local"
        and os.getenv("COOKIE_SECURE") == "0"
        and not os.getenv("K_SERVICE")
        and not os.getenv("PUBLIC_BASE_URL")
    ):
        peer = _parsed_ip(request.client.host)
        return peer is not None and peer.is_private
    return False
