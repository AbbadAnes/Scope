from __future__ import annotations

from dataclasses import dataclass, field
import re
from urllib.parse import urljoin, urlparse


@dataclass
class PlatformHandler:
    name: str
    content_hosts: set[str] = field(default_factory=set)
    non_content_hosts: set[str] = field(default_factory=set)
    publication_patterns: tuple[re.Pattern[str], ...] = ()
    discovery_patterns: tuple[re.Pattern[str], ...] = ()
    profile_patterns: tuple[re.Pattern[str], ...] = ()
    reserved_profile_segments: set[str] = field(default_factory=set)
    link_patterns: tuple[re.Pattern[str], ...] = ()
    login_markers: tuple[str, ...] = ()
    search_patterns: tuple[re.Pattern[str], ...] = ()

    def __post_init__(self) -> None:
        self.publication_patterns = tuple(self.publication_patterns)
        self.discovery_patterns = tuple(self.discovery_patterns)
        self.profile_patterns = tuple(self.profile_patterns)
        self.link_patterns = tuple(self.link_patterns)
        self.login_markers = tuple(marker.lower() for marker in self.login_markers)
        self.search_patterns = tuple(self.search_patterns)

    def normalize_link(self, url: str) -> str:
        return url

    def normalize_dom_link(self, url: str) -> str:
        return self.normalize_link(url)

    def is_content_host(self, host: str) -> bool:
        if not self.content_hosts:
            return True
        return host in self.content_hosts

    def is_blocked_host(self, host: str) -> bool:
        return host in self.non_content_hosts

    def is_publication_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        return any(pattern.match(path) for pattern in self.publication_patterns)

    def is_discovery_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        return any(pattern.match(path) for pattern in self.discovery_patterns)

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        if self.reserved_profile_segments:
            parts = [part for part in path.split("/") if part]
            if len(parts) == 1:
                return parts[0].lower() not in self.reserved_profile_segments
        return any(pattern.match(path) for pattern in self.profile_patterns)

    def classify_url(self, url: str) -> str:
        host = urlparse(url).netloc.lower()
        if self.non_content_hosts and host in self.non_content_hosts:
            return "other"
        if self.content_hosts and host not in self.content_hosts:
            return "other"
        if self.is_publication_url(url):
            return "publication"
        if self.is_discovery_url(url):
            return "discovery"
        if self.is_profile_url(url):
            return "profile"
        return "other"

    def is_search_url(self, url: str) -> bool:
        if not self.search_patterns:
            return False
        parsed = urlparse(url)
        path = parsed.path or "/"
        return any(pattern.match(path) for pattern in self.search_patterns)

    def is_login_page(self, html: str) -> bool:
        if not html or not self.login_markers:
            return False
        text = html.lower()
        return any(marker in text for marker in self.login_markers)

    def allow_seed_based_discovery(self, current_url: str, link_url: str, depth: int, config) -> bool:
        _ = current_url
        _ = link_url
        _ = depth
        _ = config
        return False

    def should_skip_url(self, url: str) -> bool:
        _ = url
        return False

    def extract_links_from_html(
        self,
        html: str,
        base_url: str,
        limit: int = 50,
        soup=None,
    ) -> list[str]:
        _ = soup
        if not html or limit <= 0:
            return []
        if not self.link_patterns:
            return []
        found: list[str] = []
        seen: set[str] = set()
        for pattern in self.link_patterns:
            for match in pattern.finditer(html):
                value = match.group(0).rstrip("\"'<>),.;")
                if value.startswith("/"):
                    value = urljoin(base_url, value)
                value = self.normalize_link(value)
                if not value:
                    continue
                if value in seen:
                    continue
                seen.add(value)
                found.append(value)
                if len(found) >= limit:
                    return found
        return found

    def extract_links(
        self,
        html: str,
        base_url: str,
        limit: int = 50,
        soup=None,
        network_json=None,
    ) -> list[str]:
        _ = network_json
        return self.extract_links_from_html(html, base_url, limit=limit, soup=soup)

    def extract_link_records(
        self,
        html: str,
        base_url: str,
        limit: int = 50,
        soup=None,
        network_json=None,
    ) -> list[dict]:
        return [{"url": value} for value in self.extract_links(html, base_url, limit=limit, soup=soup, network_json=network_json)]
