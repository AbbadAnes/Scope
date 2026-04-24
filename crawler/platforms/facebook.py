from __future__ import annotations

import re
from urllib.parse import parse_qs, quote_plus, unquote_plus, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from social import guess_platform
from utils import canonicalize_url, get_domain

from .base import PlatformHandler
from .facebook_payloads import CandidateLink, _looks_like_template_candidate, extract_candidate_link_objects

_QUERY_TOKEN_RE = re.compile(r"[A-Za-z0-9]{3,}")


class FacebookHandler(PlatformHandler):
    _COMMENT_QUERY_KEYS = {
        "comment_id",
        "reply_comment_id",
        "view_comment_id",
        "comment_tracking",
    }

    def _is_comment_permalink(self, parsed) -> bool:
        params = parse_qs(parsed.query or "")
        keys = {str(key).lower() for key in params.keys()}
        if keys & self._COMMENT_QUERY_KEYS:
            return True
        fragment = (parsed.fragment or "").lower()
        return fragment.startswith("comment-")

    def _normalize_publication_permalink(self, parsed) -> str:
        path = parsed.path or "/"
        params = parse_qs(parsed.query or "")
        if "/posts/" in path:
            query_items = []
        elif path in ("/watch", "/watch/"):
            query_items = [("v", value) for value in params.get("v", []) if value]
        elif path in ("/story.php", "/permalink.php", "/profile.php", "/photo.php"):
            keep = ("story_fbid", "fbid", "id", "set", "v")
            query_items = [
                (key, value)
                for key in keep
                for value in params.get(key, [])
                if value
            ]
        else:
            query_items = [
                (key, value)
                for key, values in params.items()
                for value in values
                if str(key).lower() not in self._COMMENT_QUERY_KEYS and not str(key).lower().startswith("__")
            ]
        return urlunparse(
            (
                "https",
                "www.facebook.com",
                parsed.path,
                parsed.params,
                urlencode(query_items, doseq=True),
                "",
            )
        )

    # Tracking/session params that are safe to strip from Facebook search URLs.
    _SEARCH_STRIP_PARAMS = frozenset({"__rsidv2__", "__epa__", "__eps__"})

    def normalize_link(self, url: str) -> str:
        try:
            parsed = urlparse(url)
        except ValueError:
            return url
        host = parsed.netloc.lower()
        path = parsed.path or ""
        if host in ("l.facebook.com", "lm.facebook.com", "l.messenger.com") or path == "/l.php":
            params = parse_qs(parsed.query or "")
            target = params.get("u", [None])[0]
            if target:
                url = unquote_plus(str(target))
                try:
                    parsed = urlparse(url)
                except ValueError:
                    return url
                host = parsed.netloc.lower()
                path = parsed.path or ""
        if host.endswith("facebook.com") and (
            self._is_comment_permalink(parsed) or self.is_publication_url(url)
        ):
            return self._normalize_publication_permalink(parsed)
        # Normalize mobile/basic Facebook search URLs to www and strip session tracking params.
        if host.endswith("facebook.com") and path.startswith("/search/"):
            normalized_host = "www.facebook.com"
            params = parse_qs(parsed.query or "", keep_blank_values=True)
            stripped = {k: v for k, v in params.items() if k not in self._SEARCH_STRIP_PARAMS}
            new_query = urlencode({k: v[0] for k, v in stripped.items()}, quote_via=quote_plus) if stripped else ""
            return urlunparse(("https", normalized_host, path, "", new_query, ""))
        # Always redirect m.facebook.com and mbasic.facebook.com to www.
        if host in ("m.facebook.com", "mbasic.facebook.com", "web.facebook.com"):
            return urlunparse(("https", "www.facebook.com", path, "", parsed.query or "", ""))
        return url

    def is_publication_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        if self._is_comment_permalink(parsed):
            return False
        if path in ("/watch", "/watch/"):
            params = parse_qs(parsed.query or "")
            if "v" not in params:
                return False
            ref_value = str((params.get("ref") or [""])[0]).strip().lower()
            if ref_value == "search" or "external_log_id" in params or "q" in params:
                return False
            return True
        if path.startswith("/share/"):
            return True
        if path in ("/profile.php", "/permalink.php"):
            params = parse_qs(parsed.query or "")
            if "story_fbid" in params or "fbid" in params:
                return True
        return super().is_publication_url(url)

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or "/"
        if self._is_comment_permalink(parsed):
            return False
        if path in ("/watch", "/watch/"):
            return False
        return super().is_profile_url(url)

    def should_skip_url(self, url: str) -> bool:
        parsed = urlparse(url)
        return self._is_comment_permalink(parsed)

    def is_search_url(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path or ""
        return (
            path.startswith("/search/posts")
            or path.startswith("/search/top")
            or path.startswith("/search/videos")
        )

    def allow_seed_based_discovery(self, current_url: str, link_url: str, depth: int, config) -> bool:
        if not self.is_search_url(current_url):
            return False
        if not self.is_search_url(link_url):
            return False
        # Only follow search URLs with an actual query (q= param).
        # __cft__ tracking URLs resolve to generic search pages and flood the frontier.
        parsed = urlparse(link_url)
        if "q" not in parse_qs(parsed.query or ""):
            return False
        return depth <= getattr(config, "facebook_search_max_depth", 0)

    def extract_links(
        self,
        html: str,
        base_url: str,
        limit: int = 50,
        soup=None,
        network_json=None,
    ) -> list[str]:
        return [
            str(item.get("url") or "")
            for item in self.extract_link_records(
                html,
                base_url,
                limit=limit,
                soup=soup,
                network_json=network_json,
            )
            if str(item.get("url") or "")
        ]

    def extract_link_records(
        self,
        html: str,
        base_url: str,
        limit: int = 50,
        soup=None,
        network_json=None,
    ) -> list[dict]:
        if not html or limit <= 0:
            return []
        if soup is None:
            try:
                soup = BeautifulSoup(html, "html.parser")
            except Exception:
                soup = None
        candidates_by_url: dict[str, CandidateLink] = {}
        score_by_url: dict[str, tuple[int, int, float, int]] = {}
        search_query_terms = self._search_query_terms(base_url)
        search_primary_terms = self._search_primary_terms(base_url)

        def _merge(values: list[CandidateLink]) -> None:
            if not values:
                return
            for candidate in values:
                value = candidate.url
                if not value:
                    continue
                value = self.normalize_link(value)
                if value.startswith(("http://", "https://")):
                    value = canonicalize_url(value)
                kind = self.classify_url(value)
                query_score = self._candidate_query_score(
                    value,
                    candidate.context,
                    search_query_terms,
                )
                match_count = self._candidate_query_match_count(
                    value,
                    candidate.context,
                    search_primary_terms,
                )
                score = (
                    match_count,
                    query_score,
                    2 if kind == "publication" else 1 if kind in {"discovery", "profile"} else 0,
                    float(candidate.confidence or 0.0),
                    len(candidate.context or ""),
                )
                if value in score_by_url and score <= score_by_url[value]:
                    continue
                score_by_url[value] = score
                candidates_by_url[value] = CandidateLink(
                    url=value,
                    source=candidate.source,
                    confidence=candidate.confidence,
                    context=(candidate.context or "").strip(),
                )

        _merge(
            [
                CandidateLink(url=value, source="html", confidence=0.55)
                for value in self.extract_links_from_html(html, base_url, limit=max(limit, 50), soup=soup)
            ]
        )
        unescaped = html.replace("\\u002F", "/").replace("\\/", "/")
        if unescaped != html:
            _merge(
                [
                    CandidateLink(url=value, source="html_unescaped", confidence=0.6)
                    for value in self.extract_links_from_html(
                        unescaped,
                        base_url,
                        limit=max(limit, 50),
                        soup=soup,
                    )
                ]
            )
        _merge(
            extract_candidate_link_objects(
                html,
                base_url,
                network_json=network_json,
                limit=max(limit, 50),
            )
        )
        _merge(self._extract_links_from_soup(soup, base_url, limit=max(limit, 50)))
        _merge(self._extract_embedded_urls(html, limit=max(limit, 50)))

        candidates = list(candidates_by_url.values())
        candidates.sort(
            key=lambda item: (
                self.classify_url(item.url) == "publication",
                self._candidate_query_match_count(item.url, item.context, search_primary_terms),
                self._candidate_query_score(item.url, item.context, search_query_terms),
                float(item.confidence or 0.0),
                len(item.context or ""),
            ),
            reverse=True,
        )
        if self.is_search_url(base_url):
            # On a search results page, trust Facebook's own relevance ranking:
            # include ALL publication URLs found, regardless of whether the extracted
            # HTML context contains the query terms. Many valid scam posts use images
            # or short text that doesn't include the query terms in the card HTML, but
            # the post itself clearly contains the keywords when crawled individually.
            # The post-level seed validation (_evaluate_seed_signals) is the quality gate.
            all_publications = [item for item in candidates if self.classify_url(item.url) == "publication"]
            if all_publications:
                candidates = all_publications
        selected = candidates[:limit]
        found = [item.url for item in selected]
        if len(found) < limit and self.is_search_url(base_url) and not any(
            self.classify_url(url) == "publication" for url in found
        ):
            for fallback in self._search_surface_fallbacks(base_url, limit=limit - len(found)):
                if fallback not in found:
                    found.append(fallback)
                    selected.append(CandidateLink(url=fallback, source="search_surface_fallback", confidence=0.2))
        return [
            {
                "url": item.url,
                "source": item.source,
                "confidence": float(item.confidence or 0.0),
                "context": str(item.context or "").strip(),
            }
            for item in selected
            if item.url
        ]

    def _search_query_terms(self, url: str) -> set[str]:
        if not self.is_search_url(url):
            return set()
        try:
            parsed = urlparse(url)
        except ValueError:
            return set()
        query_value = (parse_qs(parsed.query or "").get("q") or [""])[0]
        if not query_value:
            return set()
        decoded = unquote_plus(str(query_value)).strip().lower()
        if not decoded:
            return set()
        terms = {
            token
            for token in _QUERY_TOKEN_RE.findall(decoded)
            if len(token) >= 3
        }
        compact = re.sub(r"\s+", "", decoded)
        if len(compact) >= 4:
            terms.add(compact)
        return terms

    def _search_primary_terms(self, url: str) -> list[str]:
        if not self.is_search_url(url):
            return []
        try:
            parsed = urlparse(url)
        except ValueError:
            return []
        query_value = (parse_qs(parsed.query or "").get("q") or [""])[0]
        if not query_value:
            return []
        decoded = unquote_plus(str(query_value)).strip().lower()
        if not decoded:
            return []
        seen: set[str] = set()
        terms: list[str] = []
        for token in _QUERY_TOKEN_RE.findall(decoded):
            token = token.strip().lower()
            if len(token) < 3 or token in seen:
                continue
            seen.add(token)
            terms.append(token)
        return terms

    def _search_min_query_matches(self, url: str) -> int:
        primary_terms = self._search_primary_terms(url)
        if not primary_terms:
            return 0
        return 1

    def _candidate_query_score(self, url: str, context: str, query_terms: set[str]) -> int:
        if not query_terms:
            return 0
        haystack = " ".join(part for part in (unquote_plus(url), context) if part).lower()
        if not haystack:
            return 0
        compact = re.sub(r"[^a-z0-9]+", "", haystack)
        score = 0
        for term in query_terms:
            if term in compact:
                score += 3
                continue
            if term in haystack:
                score += 2
        return score

    def _candidate_query_match_count(self, url: str, context: str, primary_terms: list[str]) -> int:
        if not primary_terms:
            return 0
        haystack = " ".join(part for part in (unquote_plus(url), context) if part).lower()
        if not haystack:
            return 0
        compact = re.sub(r"[^a-z0-9]+", "", haystack)
        matched = 0
        for term in primary_terms:
            if term in compact or term in haystack:
                matched += 1
        return matched

    def _extract_links_from_soup(self, soup, base_url: str, limit: int) -> list[CandidateLink]:
        if soup is None or limit <= 0:
            return []
        links: list[CandidateLink] = []
        seen: set[str] = set()
        for tag in soup.find_all("a", href=True):
            href = tag.get("href")
            if not href:
                continue
            href = href.strip()
            if not href or href.startswith("#"):
                continue
            if href.startswith(("mailto:", "javascript:", "tel:")):
                continue
            absolute = urljoin(base_url, href)
            absolute = self.normalize_link(absolute)
            if not absolute:
                continue
            if _looks_like_template_candidate(absolute):
                continue
            canon = canonicalize_url(absolute)
            domain = get_domain(canon)
            if guess_platform(domain) != "facebook":
                continue
            if self.classify_url(canon) != "publication":
                continue
            if canon in seen:
                continue
            seen.add(canon)
            try:
                context = tag.get_text(" ", strip=True)
            except AttributeError:
                context = ""
            links.append(CandidateLink(url=canon, source="soup_anchor", confidence=0.85, context=context))
            if len(links) >= limit:
                break
        return links

    def _extract_embedded_urls(self, raw_html: str, limit: int) -> list[CandidateLink]:
        if not raw_html or limit <= 0:
            return []
        text = raw_html.replace("\\u002F", "/").replace("\\/", "/")
        pattern = re.compile(
            r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/[^\"\\s<>]+"
        )
        found: list[CandidateLink] = []
        seen: set[str] = set()
        for match in pattern.finditer(text):
            value = match.group(0).rstrip("\"'<>),.;")
            value = self.normalize_link(value)
            if not value:
                continue
            if _looks_like_template_candidate(value):
                continue
            if value in seen:
                continue
            seen.add(value)
            found.append(CandidateLink(url=value, source="embedded_url", confidence=0.7))
            if len(found) >= limit:
                break
        return found

    def _search_surface_fallbacks(self, base_url: str, limit: int) -> list[str]:
        if limit <= 0:
            return []
        parsed = urlparse(base_url)
        path = parsed.path or ""
        if not path.startswith("/search/"):
            return []
        scheme = parsed.scheme or "https"
        current_host = parsed.netloc.lower()
        hosts = ["www.facebook.com", "m.facebook.com", "mbasic.facebook.com"]
        links: list[str] = []
        for host in hosts:
            if host == current_host:
                continue
            links.append(urlunparse((scheme, host, path, "", parsed.query, "")))
            if len(links) >= limit:
                break
        return links


def build() -> FacebookHandler:
    return FacebookHandler(
        name="facebook",
        content_hosts={
            "facebook.com",
            "www.facebook.com",
            "m.facebook.com",
            "mbasic.facebook.com",
            "web.facebook.com",
            "fb.watch",
        },
        non_content_hosts={"developers.facebook.com", "business.facebook.com"},
        publication_patterns=[
            re.compile(r"^/.+/posts/.+"),
            re.compile(r"^/story\\.php$"),
            re.compile(r"^/permalink\\.php$"),
            re.compile(r"^/photo\\.php$"),
            re.compile(r"^/watch/?$"),
            re.compile(r"^/videos/[^/]+/?$"),
            re.compile(r"^/reel/[^/]+/?$"),
            re.compile(r"^/groups/[^/]+/permalink/\\d+/?$"),
        ],
        discovery_patterns=[
            re.compile(r"^/hashtag/[^/]+/?$"),
            re.compile(r"^/groups/[^/]+/?$"),
            re.compile(r"^/public/[^/]+/?$"),
            re.compile(r"^/search/?$"),
            re.compile(r"^/search/.+"),
        ],
        profile_patterns=[re.compile(r"^/[^/]+/?$")],
        link_patterns=[
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/[^/\\s]+/posts/[^\"'\\s<>]+"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/story\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/permalink\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/photo\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/profile\\.php\\?[^\"'\\s<>]*story_fbid=\\d+[^\"'\\s<>]*"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/profile\\.php\\?[^\"'\\s<>]*fbid=\\d+[^\"'\\s<>]*"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/watch/\\?v=\\d+"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/videos/\\d+/?"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/reel/\\d+/?"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/groups/[^/\\s]+/permalink/\\d+/?"),
            re.compile(r"https?://(?:www\\.|m\\.|mbasic\\.)?facebook\\.com/share/[A-Za-z0-9./_-]+"),
            re.compile(r"https?://(?:www\\.)?fb\\.watch/[A-Za-z0-9_-]+/?"),
            re.compile(r"/[^/\\s]+/posts/[^\"'\\s<>]+"),
            re.compile(r"/story\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"/permalink\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"/photo\\.php\\?[^\"'\\s<>]+"),
            re.compile(r"/profile\\.php\\?[^\"'\\s<>]*story_fbid=\\d+[^\"'\\s<>]*"),
            re.compile(r"/profile\\.php\\?[^\"'\\s<>]*fbid=\\d+[^\"'\\s<>]*"),
            re.compile(r"/watch/\\?v=\\d+"),
            re.compile(r"/videos/\\d+/?"),
            re.compile(r"/reel/\\d+/?"),
            re.compile(r"/groups/[^/\\s]+/permalink/\\d+/?"),
            re.compile(r"/share/[A-Za-z0-9./_-]+"),
        ],
        login_markers=(
            "log in to facebook",
            "log into facebook",
            "log in",
            "facebook login",
        ),
    )
