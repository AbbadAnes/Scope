from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable, Optional
from urllib.parse import quote_plus, urlparse


SOCIAL_PLATFORMS = ("x", "instagram", "facebook", "tiktok", "linkedin", "reddit", "youtube")

PLATFORM_DOMAINS: dict[str, str] = {
    "x.com": "x",
    "twitter.com": "x",
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "tiktok.com": "tiktok",
    "linkedin.com": "linkedin",
    "reddit.com": "reddit",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
}

DEFAULT_SOCIAL_KEYWORDS = (
    "support",
    "verification",
    "account",
    "login",
    "security",
    "help",
    "customer service",
    "password",
)

DEFAULT_PLATFORM_PRIORITIES = {
    "x": 85,
    "instagram": 82,
    "tiktok": 82,
    "reddit": 78,
    "youtube": 76,
    "facebook": 72,
    "linkedin": 68,
}

BASE_SEEDS = {
    "x": [
        "https://x.com/",
        "https://x.com/explore",
    ],
    "instagram": [
        "https://www.instagram.com/",
        "https://www.instagram.com/explore/",
    ],
    "facebook": [
        "https://www.facebook.com/",
        "https://www.facebook.com/public/",
    ],
    "tiktok": [
        "https://www.tiktok.com/",
        "https://www.tiktok.com/explore",
    ],
    "linkedin": [
        "https://www.linkedin.com/",
        "https://www.linkedin.com/search/results/all/?keywords=support",
    ],
    "reddit": [],
    "youtube": [
        "https://www.youtube.com/",
    ],
}

SEARCH_TEMPLATES = {
    # X: multiple sort/filter variants to maximise discovery
    "x": [
        "https://x.com/search?q={query}&f=live",           # latest tweets first
        "https://x.com/search?q={query}&f=top",            # top/popular tweets
        "https://x.com/search?q={query}",                  # default (mixed)
    ],
    "instagram": "https://www.instagram.com/explore/tags/{tag}/",
    "facebook": [
        "https://www.facebook.com/search/top/?q={query}",
        "https://www.facebook.com/search/posts/?q={query}",
        "https://www.facebook.com/search/videos/?q={query}",
    ],
    "tiktok": "https://www.tiktok.com/tag/{tag}",
    "linkedin": "https://www.linkedin.com/search/results/all/?keywords={query}",
    # Reddit: JSON API endpoints avoid bot detection and don't require a browser session.
    # .json suffix returns structured data directly; raw_json=1 avoids HTML entity encoding.
    "reddit": [
        "https://www.reddit.com/search.json?q={query}&sort=new&raw_json=1",
        "https://www.reddit.com/search.json?q={query}&sort=top&t=month&raw_json=1",
        "https://www.reddit.com/search.json?q={query}&sort=relevance&raw_json=1",
    ],
    "youtube": "https://www.youtube.com/results?search_query={query}",
}


@dataclass(frozen=True)
class SocialSeed:
    url: str
    platform: str


@dataclass(frozen=True)
class SeedTerm:
    value: str
    weight: int = 1


@dataclass(frozen=True)
class SeedQuery:
    query: str
    score: int
    combo: str


SEED_BASED_MAX_QUERIES_PER_PLATFORM = 80
_SEED_COMBO_SCORES = {
    "person_orga_key": 60,
    "person_key": 50,
    "orga_key": 45,
    "person_orga": 40,
    "person": 30,
    "orga": 25,
    "key": 10,
}

_SEED_COMBO_PRIORITY_BONUS = {
    "person_orga_key": 12,
    "person_key": 9,
    "orga_key": 8,
    "person_orga": 7,
    "person": 4,
    "orga": 3,
    "key": 1,
}

_PLATFORM_REQUIRED_SEED_PARTS: dict[str, frozenset[str]] = {
    # Reddit search gets noisy very quickly on person-only or org-only queries.
    "reddit": frozenset({"key"}),
}

_PLATFORM_REQUIRED_SEED_PARTS_IF_KEYS: dict[str, frozenset[str]] = {
    # Tag and search pages on these platforms become very noisy when a stronger key exists.
    "instagram": frozenset({"key"}),
    "facebook": frozenset({"key"}),
}


def build_social_seeds(
    platforms: Iterable[str],
    keywords: Iterable[str],
    include_defaults: bool = True,
    seed_file: str | None = None,
) -> list[SocialSeed]:
    platform_set = {p.strip().lower() for p in platforms if p and p.strip()}
    seeds: list[SocialSeed] = []

    if include_defaults:
        for platform, urls in BASE_SEEDS.items():
            if platform not in platform_set:
                continue
            for url in urls:
                seeds.append(SocialSeed(url=url, platform=platform))

        for platform in platform_set:
            template = SEARCH_TEMPLATES.get(platform)
            if not template:
                continue
            for keyword in keywords:
                url = _build_keyword_url(platform, template, keyword)
                if url:
                    seeds.append(SocialSeed(url=url, platform=platform))

    if seed_file:
        seeds.extend(_load_seed_file(seed_file, platform_set))

    deduped: list[SocialSeed] = []
    seen: set[str] = set()
    for seed in seeds:
        if seed.platform not in platform_set:
            continue
        if seed.url in seen:
            continue
        seen.add(seed.url)
        deduped.append(seed)
    return deduped


def build_seed_based_urls(
    *,
    platforms: Iterable[str],
    persons: Iterable[SeedTerm],
    orgs: Iterable[SeedTerm],
    keys: Iterable[SeedTerm],
    max_queries_per_platform: int = SEED_BASED_MAX_QUERIES_PER_PLATFORM,
    include_triples: bool = True,
    platform_priorities: Optional[dict[str, int]] = None,
) -> list[dict]:
    platform_set = {p.strip().lower() for p in platforms if p and p.strip()}
    priorities = platform_priorities or dict(DEFAULT_PLATFORM_PRIORITIES)
    person_terms = list(persons)
    org_terms = list(orgs)
    key_terms = list(keys)
    queries = build_seed_based_queries(
        persons=person_terms,
        orgs=org_terms,
        keys=key_terms,
        max_queries=max_queries_per_platform,
        include_triples=include_triples,
    )
    has_key_terms = any(term.value and term.value.strip() for term in key_terms)
    urls: list[dict] = []
    seen: set[str] = set()
    for platform in platform_set:
        template = SEARCH_TEMPLATES.get(platform)
        if not template:
            continue
        templates = template if isinstance(template, list) else [template]
        for seed in queries:
            if not _platform_allows_seed_combo(platform, seed.combo, has_key_terms=has_key_terms):
                continue
            for template_item in templates:
                url = _build_seed_query_url(platform, template_item, seed.query)
                if not url or url in seen:
                    continue
                seen.add(url)
                base_priority = priorities.get(platform, 60)
                bonus = _SEED_COMBO_PRIORITY_BONUS.get(seed.combo, 0)
                priority = min(99, base_priority + bonus)
                urls.append(
                    {
                        "url": url,
                        "platform": platform,
                        "priority": priority,
                        "source": f"seed_based:{seed.combo}",
                    }
                )
    return urls


def build_seed_based_queries(
    *,
    persons: Iterable[SeedTerm],
    orgs: Iterable[SeedTerm],
    keys: Iterable[SeedTerm],
    max_queries: int,
    include_triples: bool = True,
) -> list[SeedQuery]:
    persons_sorted = _sort_seed_terms(persons)
    orgs_sorted = _sort_seed_terms(orgs)
    keys_sorted = _sort_seed_terms(keys)
    has_person_or_orga = bool(persons_sorted or orgs_sorted)
    queries: list[SeedQuery] = []
    seen: set[str] = set()

    def add(combo: str, parts: list[SeedTerm]) -> bool:
        query = _format_seed_query([part.value for part in parts])
        if not query or query in seen:
            return False
        seen.add(query)
        score = _SEED_COMBO_SCORES.get(combo, 0) + sum(max(1, part.weight) for part in parts)
        queries.append(SeedQuery(query=query, score=score, combo=combo))
        return True

    def reached() -> bool:
        return len(queries) >= max_queries

    if include_triples and persons_sorted and orgs_sorted and keys_sorted:
        for person in persons_sorted:
            for orga in orgs_sorted:
                for key in keys_sorted:
                    add("person_orga_key", [person, orga, key])
                    if reached():
                        return queries

    if persons_sorted and keys_sorted:
        for person in persons_sorted:
            for key in keys_sorted:
                add("person_key", [person, key])
                if reached():
                    return queries

    if orgs_sorted and keys_sorted:
        for orga in orgs_sorted:
            for key in keys_sorted:
                add("orga_key", [orga, key])
                if reached():
                    return queries

    if persons_sorted and orgs_sorted:
        for person in persons_sorted:
            for orga in orgs_sorted:
                add("person_orga", [person, orga])
                if reached():
                    return queries

    for person in persons_sorted:
        add("person", [person])
        if reached():
            return queries

    for orga in orgs_sorted:
        add("orga", [orga])
        if reached():
            return queries

    if not has_person_or_orga:
        for key in keys_sorted:
            add("key", [key])
            if reached():
                return queries

    return queries


def parse_platform_priorities(raw: str | None) -> dict[str, int]:
    if not raw or not raw.strip():
        return dict(DEFAULT_PLATFORM_PRIORITIES)
    output: dict[str, int] = {}
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        if "=" in item:
            key, value = item.split("=", 1)
        elif ":" in item:
            key, value = item.split(":", 1)
        else:
            continue
        key = key.strip().lower()
        try:
            output[key] = int(value.strip())
        except ValueError:
            continue
    return output or dict(DEFAULT_PLATFORM_PRIORITIES)


def parse_csv(raw: str | None, fallback: Iterable[str]) -> list[str]:
    if not raw:
        return [item for item in fallback]
    items = [item.strip().lower() for item in raw.split(",") if item.strip()]
    return items or [item for item in fallback]


def _build_keyword_url(platform: str, template: str, keyword: str) -> str | None:
    if not keyword:
        return None
    keyword = keyword.strip()
    if not keyword:
        return None
    if platform in ("instagram", "tiktok"):
        slug = keyword.replace(" ", "").replace("#", "").lower()
        return template.format(tag=slug)
    query = quote_plus(keyword)
    return template.format(query=query)


_TAG_SLUG_RE = re.compile(r"[^0-9A-Za-z_]+")


def _build_seed_query_url(platform: str, template: str, query: str) -> str | None:
    if not query:
        return None
    if platform in ("instagram", "tiktok"):
        slug = _slugify_tag(query)
        if not slug:
            return None
        return template.format(tag=slug)
    return template.format(query=quote_plus(query))


def _slugify_tag(query: str) -> str:
    cleaned = query.replace("#", "").replace('"', "").replace("'", "")
    cleaned = cleaned.strip()
    if not cleaned:
        return ""
    cleaned = _TAG_SLUG_RE.sub("", cleaned)
    return cleaned.lower()


def _format_seed_query(parts: list[str]) -> str:
    items: list[str] = []
    for part in parts:
        value = part.strip().replace('"', "")
        if not value:
            continue
        if " " in value:
            items.append(f"\"{value}\"")
        else:
            items.append(value)
    return " ".join(items).strip()


def _platform_allows_seed_combo(platform: str, combo: str, *, has_key_terms: bool = False) -> bool:
    required_parts = _PLATFORM_REQUIRED_SEED_PARTS.get(platform)
    combo_parts = {part for part in combo.split("_") if part}
    if required_parts and not required_parts.issubset(combo_parts):
        return False
    required_when_keys = _PLATFORM_REQUIRED_SEED_PARTS_IF_KEYS.get(platform)
    if has_key_terms and required_when_keys and not required_when_keys.issubset(combo_parts):
        return False
    return True


def _sort_seed_terms(terms: Iterable[SeedTerm]) -> list[SeedTerm]:
    output = [SeedTerm(value=term.value.strip(), weight=max(1, term.weight)) for term in terms if term.value and term.value.strip()]
    output.sort(key=lambda term: (-term.weight, term.value.lower()))
    return output


def _load_seed_file(path: str, platform_set: set[str]) -> list[SocialSeed]:
    seeds: list[SocialSeed] = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                item = line.strip()
                if not item or item.startswith("#"):
                    continue
                platform, url = _parse_seed_line(item)
                if not url:
                    continue
                if platform is None:
                    platform = guess_platform(url)
                if platform and platform in platform_set:
                    seeds.append(SocialSeed(url=url, platform=platform))
    except FileNotFoundError:
        return []
    return seeds


def _parse_seed_line(line: str) -> tuple[Optional[str], Optional[str]]:
    if "," in line:
        first, second = line.split(",", 1)
        platform = first.strip().lower()
        url = second.strip()
        if platform in SOCIAL_PLATFORMS and url:
            return platform, url
    return None, line


def guess_platform(url: str) -> Optional[str]:
    host = urlparse(url).hostname or ""
    host = host.lower()
    for domain, platform in PLATFORM_DOMAINS.items():
        if host == domain or host.endswith(f".{domain}"):
            return platform
    return None
