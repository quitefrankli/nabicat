from __future__ import annotations

import socket
from unittest.mock import patch

import pytest

from web_app.web_targets import TargetValidationError, resolve_web_target


def _addrinfo(*addresses: str):
    return [
        (
            socket.AF_INET6 if ":" in address else socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            (address, 443),
        )
        for address in addresses
    ]


def _resolves_to(*addresses: str):
    return patch("web_app.web_targets.socket.getaddrinfo", return_value=_addrinfo(*addresses))


def test_web_target_is_normalized_and_dns_pinned():
    with _resolves_to("1.1.1.1", "8.8.8.8"):
        target = resolve_web_target("EXAMPLE.com/check?mode=full#secret")

    assert target.url == "https://example.com/check?mode=full"
    assert target.hostname == "example.com"
    assert target.addresses == ("1.1.1.1", "8.8.8.8")


def test_web_target_rejects_credentials_and_any_non_public_address():
    with _resolves_to("93.184.216.34"), pytest.raises(TargetValidationError):
        resolve_web_target("https://user:password@example.com/")
    with _resolves_to("93.184.216.34", "127.0.0.1"), pytest.raises(TargetValidationError):
        resolve_web_target("https://example.com/")


@pytest.mark.parametrize("url", ["http://100.64.0.1/", "http://[fec0::1]/", "http://localhost/"])
def test_web_target_rejects_non_global_addresses(url):
    with pytest.raises(TargetValidationError, match="public"):
        resolve_web_target(url)
