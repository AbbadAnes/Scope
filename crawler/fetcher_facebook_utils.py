from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote_plus, urlparse


@dataclass(frozen=True)
class FacebookSearchTarget:
    query: str
    surface: str = "top"


_FACEBOOK_SEARCHBOX_SELECTORS = (
    'input[aria-label*="Search" i]',
    'input[placeholder*="Search" i]',
    'input[aria-label*="Recherch" i]',
    'input[placeholder*="Recherch" i]',
    'input[type="search"]',
    '[role="search"] input:not([type="hidden"]):not([type="password"])',
)
_FACEBOOK_TAB_LABELS = {
    "top": re.compile(r"(top|tout|all)", re.IGNORECASE),
    "posts": re.compile(r"(posts|publications)", re.IGNORECASE),
    "videos": re.compile(r"(videos|vidéos)", re.IGNORECASE),
}
_FACEBOOK_LOGIN_MARKERS = (
    "se connecter",
    "mot de passe",
    "log in",
    "email or phone",
    "create new account",
    "créer un nouveau compte",
)
_FACEBOOK_QUERY_TOKEN_RE = re.compile(r"[A-Za-z0-9]{3,}")
_FACEBOOK_SEARCH_NOISE_RE = re.compile(
    r"(voir la traduction|people|personnes|amis|photos|videos|vidéos|reels?|stories?|comment|j['']aime|like|suivre|follow|notifications?|groups/discover|watch/hashtag|/hashtag/)",
    re.IGNORECASE,
)
_FACEBOOK_TEXT_BLOCK_NOISE_RE = re.compile(
    r"(commenter|commentaires|partager|partages|envoyer un message|en savoir plus|publications du fil|créer une publication|créer une story|voir la traduction|voir l['']original|notez cette traduction|nous rencontrons des problèmes pour lire cette vidéo|se souvenir du mot de passe|remember password|plus tard|later|not now|photo de profil|profile picture|partagez une photo ou un message|share a photo or message|lors de votre prochaine connexion|next time you log in)",
    re.IGNORECASE,
)
# Facebook ML-generated alt text for images/videos — never real post content
_FACEBOOK_ALT_TEXT_RE = re.compile(
    r"^(?:peut[- ]être|pourrait être|may be|might be)\s+(?:une?|an?)\s+(?:image|photo|vid[eé]o|picture)\s+(?:de|of)\b",
    re.IGNORECASE,
)
_FACEBOOK_PROFILE_PATH_RE = re.compile(
    r"facebook\.com/(?!search/|groups/|watch/|reel/|videos/|stories/|story\.php|permalink\.php|photo\.php)([^/?#]+)($|[?#/])",
    re.IGNORECASE,
)
_FACEBOOK_GIBBERISH_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{18,}$")


def _parse_facebook_search_target(url: str) -> FacebookSearchTarget | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.netloc or "").lower()
    if host not in ("facebook.com", "www.facebook.com"):
        return None
    path = (parsed.path or "").rstrip("/") or "/"
    if not path.startswith("/search/"):
        return None
    params = parse_qs(parsed.query or "")
    query_value = (params.get("q") or [""])[0]
    query = unquote_plus(str(query_value or "")).strip()
    if not query:
        return None
    surface = "top"
    if path.startswith("/search/posts"):
        surface = "posts"
    elif path.startswith("/search/videos"):
        surface = "videos"
    return FacebookSearchTarget(query=query, surface=surface)


def _should_use_facebook_ui_search(platform: str | None, use_auth: bool, url: str) -> bool:
    if platform != "facebook" or not use_auth:
        return False
    return _parse_facebook_search_target(url) is not None


def _facebook_query_terms(query: str) -> set[str]:
    decoded = unquote_plus(str(query or "")).strip().lower()
    if not decoded:
        return set()
    terms = {token for token in _FACEBOOK_QUERY_TOKEN_RE.findall(decoded) if len(token) >= 3}
    compact = re.sub(r"\s+", "", decoded)
    if len(compact) >= 4:
        terms.add(compact)
    return terms


def _facebook_primary_query_terms(query: str) -> list[str]:
    decoded = unquote_plus(str(query or "")).strip().lower()
    if not decoded:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for token in _FACEBOOK_QUERY_TOKEN_RE.findall(decoded):
        token = token.strip().lower()
        if len(token) < 3 or token in seen:
            continue
        seen.add(token)
        terms.append(token)
    return terms


def _facebook_query_required_matches(primary_terms: list[str]) -> int:
    if not primary_terms:
        return 0
    return 1


def _facebook_query_score_text(query_terms: set[str], *values: str) -> int:
    if not query_terms:
        return 0
    haystack = " ".join(str(value or "") for value in values if value).lower()
    if not haystack:
        return 0
    compact = re.sub(r"[^a-z0-9]+", "", haystack)
    score = 0
    for term in query_terms:
        if term in compact:
            score += 4
        elif term in haystack:
            score += 2
    if _FACEBOOK_SEARCH_NOISE_RE.search(haystack):
        score -= 2
    return score


def _facebook_query_match_count(primary_terms: list[str], *values: str) -> int:
    if not primary_terms:
        return 0
    haystack = " ".join(str(value or "") for value in values if value).lower()
    if not haystack:
        return 0
    compact = re.sub(r"[^a-z0-9]+", "", haystack)
    matched = 0
    for term in primary_terms:
        if term in compact or term in haystack:
            matched += 1
    return matched


def _facebook_text_block_is_useful(value: str) -> bool:
    cleaned = " ".join(str(value or "").split()).strip()
    if not cleaned:
        return False
    if _FACEBOOK_TEXT_BLOCK_NOISE_RE.search(cleaned):
        return False
    if _FACEBOOK_ALT_TEXT_RE.match(cleaned):
        return False
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}", cleaned)
    if not tokens:
        return False
    if len(tokens) == 1 and _FACEBOOK_GIBBERISH_TOKEN_RE.fullmatch(tokens[0]):
        return False
    letters = len(re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]", cleaned))
    if letters < 4:
        return False
    return True


def _looks_like_facebook_publication_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.netloc or "").lower()
    if host and "facebook.com" not in host and host != "fb.watch":
        return False
    path = parsed.path or "/"
    if "/posts/" in path or path.startswith("/reel/") or path.startswith("/videos/"):
        return True
    if path in ("/story.php", "/permalink.php", "/photo.php", "/watch", "/watch/"):
        return True
    if path.startswith("/groups/") and "/permalink/" in path:
        return True
    if path.startswith("/share/"):
        return True
    if path == "/profile.php":
        params = parse_qs(parsed.query or "")
        return "story_fbid" in params or "fbid" in params
    return False


def _looks_like_facebook_profile_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.netloc or "").lower()
    if host and "facebook.com" not in host:
        return False
    value = url.strip()
    if not value or _looks_like_facebook_publication_url(value):
        return False
    path = parsed.path or "/"
    if path in ("/", "/watch", "/watch/"):
        return False
    return _FACEBOOK_PROFILE_PATH_RE.search(value) is not None
