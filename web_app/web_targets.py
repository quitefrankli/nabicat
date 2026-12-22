from __future__ import annotations

import ipaddress
import socket
from collections.abc import Collection
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse


class TargetValidationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ResolvedWebTarget:
    url: str
    hostname: str
    addresses: tuple[str, ...]


def _is_site_local(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return isinstance(address, ipaddress.IPv6Address) and address.is_site_local


def _is_unsafe_special_ip(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    return bool(
        _is_site_local(address)
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _resolve_host(hostname: str, port: int | None) -> tuple[str, ...]:
    try:
        addresses = (str(ipaddress.ip_address(hostname)),)
    except ValueError:
        try:
            infos = socket.getaddrinfo(
                hostname,
                port or 443,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as error:
            raise TargetValidationError("Could not resolve target host") from error
        addresses = tuple(sorted({info[4][0] for info in infos}))
    if not addresses:
        raise TargetValidationError("Could not resolve target host")
    parsed_addresses = tuple(ipaddress.ip_address(address) for address in addresses)
    if hostname in {"localhost", "localhost.localdomain"} or any(
        _is_unsafe_special_ip(address) or not address.is_global
        for address in parsed_addresses
    ):
        raise TargetValidationError("Target must resolve only to public addresses")
    return addresses


def resolve_web_target(
    raw_url: str,
    *,
    blocked_hostnames: Collection[str] = (),
) -> ResolvedWebTarget:
    """Normalize a web target and pin its hostname to safe DNS results."""
    raw = (raw_url or "").strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        parsed = urlparse(raw)
        parsed_port = parsed.port
    except ValueError as error:
        raise TargetValidationError("URL must include a valid host") from error
    if parsed.scheme.lower() not in {"http", "https"}:
        raise TargetValidationError("URL must start with http:// or https://")
    if not parsed.hostname:
        raise TargetValidationError("URL must include a valid host")
    if parsed.username is not None or parsed.password is not None:
        raise TargetValidationError("URLs containing credentials are not allowed")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in {candidate.rstrip(".").lower() for candidate in blocked_hostnames}:
        raise TargetValidationError("Cloud metadata targets are not allowed")

    addresses = _resolve_host(hostname, parsed_port)
    host_for_netloc = f"[{hostname}]" if ":" in hostname else hostname
    if parsed_port is not None:
        host_for_netloc = f"{host_for_netloc}:{parsed_port}"
    normalized = urlunparse(
        (
            parsed.scheme.lower(),
            host_for_netloc,
            parsed.path or "/",
            "",
            parsed.query,
            "",
        )
    )
    return ResolvedWebTarget(
        url=normalized,
        hostname=hostname,
        addresses=addresses,
    )
