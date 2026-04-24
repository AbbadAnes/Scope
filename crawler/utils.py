from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from ipaddress import ip_address
from urllib.parse import urlparse, urlunparse

from publicsuffix2 import get_sld


def canonicalize_url(url: str) -> str:
    value = url.strip()
    parsed = urlparse(value)
    scheme = parsed.scheme.lower() if parsed.scheme else "http"
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    preserve_trailing_slash = netloc.endswith("facebook.com") and path.startswith("/search/")
    if path != "/" and not preserve_trailing_slash:
        path = path.rstrip("/") or "/"
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def url_hash(url: str) -> str:
    return sha256(url.encode("utf-8")).hexdigest()


def get_domain(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    return host.lower()


def _normalize_host(host: str) -> str:
    return host.strip().lower().strip("[]")


def is_ip_address(host: str) -> bool:
    normalized = _normalize_host(host)
    if not normalized:
        return False
    try:
        ip_address(normalized)
    except ValueError:
        return False
    return True


@lru_cache(maxsize=100_000)
def _registrable_domain_cached(normalized: str) -> str:
    try:
        return str(ip_address(normalized))
    except ValueError:
        pass
    try:
        sld = get_sld(normalized)
        return sld or normalized
    except (ValueError, AttributeError):
        parts = normalized.split(".")
        if len(parts) >= 2:
            return ".".join(parts[-2:])
        return normalized


def get_registrable_domain(host: str) -> str:
    normalized = _normalize_host(host)
    if not normalized:
        return ""
    return _registrable_domain_cached(normalized)


def domain_matches(host: str, patterns: list[str]) -> bool:
    if not host:
        return False
    host = host.lower()
    for pattern in patterns:
        pattern = pattern.lower()
        if pattern == "*":
            return True
        if host == pattern or host.endswith(f".{pattern}"):
            return True
    return False
