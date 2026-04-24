from __future__ import annotations

import re
import unicodedata
from typing import Iterable

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{4,}")
_ALPHA_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
_FACEBOOK_VIEWS_ONLY_RE = re.compile(
    r"^\s*[\d.,\s\xa0KkMm]+(?:vues?|views?)\s*$",
    re.IGNORECASE,
)
_FACEBOOK_VIEWS_PREFIX_RE = re.compile(
    r"^\s*(?:[\d.,\s\xa0KkMm]+\s*(?:vues?|views?|r[eé]actions?|commentaires?|comments?|partages?|shares?|j['']aime|likes?)\s*[·\u00b7]?\s*)+\|\s*",
    re.IGNORECASE,
)
_FACEBOOK_SEE_MORE_RE = re.compile(
    r"\s*(?:\.\.\.|…)?\s*(?:en voir plus|see more|en savoir plus)\s*$",
    re.IGNORECASE,
)
_FACEBOOK_INTERACTION_RE = re.compile(
    r"^\s*(?:[\d.,\s\xa0KkMm·\u00b7]*\s*(?:commentaires?|comments?|partages?|shares?|mentions j[‘’]aime|likes?|vues?|views?|r[eé]actions?)\s*[·\u00b7]?\s*)+$",
    re.IGNORECASE,
)
_FACEBOOK_ALT_TEXT_RE = re.compile(
    r"^(?:peut[- ]être|pourrait être|may be|might be)\s+(?:une?|an?)\s+(?:image|photo|vid[eé]o|picture)\s+(?:de|of)\b",
    re.IGNORECASE,
)
# Garbled OCR: lines consisting only of letters/dashes/spaces where dashes dominate.
# Matches patterns like "-L--earn ----M--o--------r----e", "Lea-r-n -M-------or--------e---".
def _is_garbled_ocr_line(text: str) -> bool:
    s = text.strip()
    if not s:
        return False
    if not re.match(r"^[A-Za-z\-\s]+$", s):
        return False
    dashes = s.count("-")
    letters = sum(1 for c in s if c.isalpha())
    if letters == 0 or dashes < 3:
        return False
    return dashes / (dashes + letters) > 0.28


def _is_garbled_ocr_block(text: str) -> bool:
    """Return True if *text* looks like garbled OCR from a screenshot of a complex image.

    OCR on meme/photo images produces output like:
        "} / ee ' a ™ oe ay ae, Buy ee Ray ise hy BScsse 4 * te a a he ..."
        "re oar aera | a) oleae | | ui ee re a See a (3 S12) ge RB] rc) ;"

    These are characterised by very few tokens containing 4+ consecutive Latin letters.
    Real sentences have ≥30 % of their tokens containing a 4-letter word.
    """
    tokens = text.split()
    if len(tokens) < 6:
        return False
    quality = sum(
        1 for t in tokens if len(re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", t)) >= 4
    )
    return quality / len(tokens) < 0.30


# Bare URL/domain patterns that should not be used as a title (e.g. "EFwNIk.com", "t.co/abc")
_BARE_URL_RE = re.compile(
    r"^(?:https?://)?[A-Za-z0-9][\w.\-]{0,60}\.[a-z]{2,8}(/\S*)?$",
    re.IGNORECASE,
)
_FACEBOOK_NOISE_MARKERS = (
    "trouver vos",
    "cette page n est pas disponible",
    "acceder au fil",
    "acceder aux pages d aide",
    "voir plus sur facebook",
    "see more on facebook",
    "log in or sign up",
    "rechercher sur facebook",
    "creer une publication",
    "creer une story",
    "publications du fil",
    "envoyer un message",
    "se souvenir du mot de passe",
    "remember password",
    "plus tard",
    "later",
    "not now",
    "photo de profil",
    "profile picture",
    "partagez une photo ou un message",
    "share a photo or message",
    "lors de votre prochaine connexion",
    "next time you log in",
    "commenter",
    "partager",
    "nous rencontrons des problemes pour lire cette video",
    "voir la traduction",
    "voir l original",
    "see translation",
    "notez cette traduction",
    "rate this translation",
    "trouver des amis",
    "find friends",
    "sports et loisirs",
    "telecharger",
    "telechargement",
    "download",
    "commenter en tant que",
    "comment as",
    "ecrire un commentaire",
    "write a comment",
    "repondre",
    "reply",
    "whatsapp",
    "messenger",
    "envoyer par messenger",
    "share via",
    "vous aimerez peut etre",
    "you might also like",
    "aucune description de photo disponible",
    "no photo description available",
    "ceci peut se produire en raison",
    "this may happen due to a technical",
    "nous avons detecte une nouvelle connexion",
    "we detected a new login",
    "photos de la publication de",
    "erreur technique que nous sommes",
    "abonner a",
    "subscribe to",
    "s abonner",

    "actualiser la page",
    "refresh the page",
    "videos enregistrees",
    "saved videos",
    "voir les notifications",
    "see previous notifications",
)
# Short exact-match UI labels that are too common to use as substring markers.
# Matched against the normalised key of the full line (exact equality).
_FACEBOOK_EXACT_NOISE_LABELS: frozenset[str] = frozenset({
    "j aime",               # "J'aime" like button
    "notifications",
    "non lu",               # "Unread" notification header
    "nouveau",              # "New" label
    "voir tout",            # "See all" button
    "nouveau voir tout",
    "plus tot",             # "Earlier" feed section header
    "photos",               # standalone "Photos" label
    "suivre",               # "Follow" button (standalone only)
    "abonner",              # "Subscribe" button
    "en savoir plus",       # "Learn more" button (standalone line)
    "en voir plus",         # "See more" link
    "en direct",            # "Go Live" button (video page nav)
    "parcourir",            # "Browse" (video page nav)
    "vue d ensemble",       # "Overview" tab (video page)
    "plus pertinents",      # "Most relevant" (comment sort)
    "suivi e s",            # "Suivi(e)s" — Following (normalised: parens stripped)
    "suivis",
    "suivies",
})


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\xa0", " ")
    text = text.replace("\r", " ").replace("\t", " ")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    lines = [line for line in lines if line]
    return "\n".join(lines).strip()


def _iter_unique(values: Iterable[object]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = _clean_text(value)
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(cleaned)
    return output


def _noise_key(value: object) -> str:
    text = _clean_text(value).lower()
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.replace("’", "'").replace("`", "'")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _facebook_ui_noise(text: object) -> bool:
    raw = _clean_text(text)
    if _FACEBOOK_ALT_TEXT_RE.match(raw):
        return True
    key = _noise_key(raw)
    if not key:
        return True
    if key in {"facebook", "retour"}:
        return True
    if key in _FACEBOOK_EXACT_NOISE_LABELS:
        return True
    if any(marker in key for marker in _FACEBOOK_NOISE_MARKERS):
        return True
    # "Voir [les] N réponse(s)/commentaire(s)" — reply/comment count buttons
    if re.match(r"^voir (?:les? )?\d+ (?:reponses?|commentaires?|reactions?|partages?)$", key):
        return True
    if re.match(r"^view \d+ (?:repl|comment|reaction|share)", key):
        return True
    # Standalone Facebook date stamps: "13 janvier", "13 janvier 2024", "le 13 mars a 20 09"
    _MONTHS = (
        "janvier", "fevrier", "mars", "avril", "mai", "juin",
        "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
        "january", "february", "march", "april", "june", "july",
        "august", "september", "october", "november", "december",
    )
    if re.match(
        r"^(?:le )?\d{1,2} (?:" + "|".join(_MONTHS) + r")(?:\s.*)?$", key
    ):
        return True
    return False


def _facebook_alpha_tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{3,}", text or "")


def _facebook_content_like(text: str, *, min_tokens: int = 2, min_letters: int = 8) -> bool:
    letters = len(_ALPHA_RE.findall(text or ""))
    if letters < min_letters:
        return False
    return len(_facebook_alpha_tokens(text)) >= min_tokens


def _clean_facebook_title(value: object) -> str:
    raw = _clean_text(value)
    if not raw:
        return ""
    text = _FACEBOOK_VIEWS_PREFIX_RE.sub("", raw)
    text = _FACEBOOK_SEE_MORE_RE.sub("", text).strip(" |")
    if not text:
        return ""
    parts = [part.strip() for part in text.split("|") if part and part.strip()]
    cleaned_parts = [
        part
        for part in parts
        if not _FACEBOOK_VIEWS_ONLY_RE.match(part) and not _facebook_ui_noise(part)
    ]
    if cleaned_parts:
        text = cleaned_parts[0]
    if _facebook_ui_noise(text):
        return ""
    if _BARE_URL_RE.match(text):
        return ""
    if not _facebook_content_like(text, min_tokens=1, min_letters=4):
        return ""
    return text


def _clean_facebook_text(value: object) -> str:
    raw = _clean_text(value)
    if not raw:
        return ""
    lines: list[str] = []
    seen: set[str] = set()
    for line in raw.split("\n"):
        cleaned = line.strip(" |")
        if not cleaned:
            continue
        cleaned = _FACEBOOK_VIEWS_PREFIX_RE.sub("", cleaned).strip(" |")
        cleaned = _FACEBOOK_SEE_MORE_RE.sub("", cleaned).strip(" |")
        if not cleaned or _FACEBOOK_VIEWS_ONLY_RE.match(cleaned):
            continue
        if _FACEBOOK_INTERACTION_RE.match(cleaned):
            continue
        if _facebook_ui_noise(cleaned):
            continue
        if _BARE_URL_RE.match(cleaned):
            continue
        if _is_garbled_ocr_line(cleaned):
            continue
        if not _facebook_content_like(cleaned, min_tokens=1, min_letters=4):
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        lines.append(cleaned)
    if lines:
        return "\n".join(lines).strip()
    if _facebook_ui_noise(raw):
        return ""
    if _BARE_URL_RE.match(raw.strip()):
        return ""
    return raw if _facebook_content_like(raw, min_tokens=2, min_letters=10) else ""


def _extract_title_candidates(entities: dict) -> list[str]:
    if not isinstance(entities, dict):
        return []
    platform_data = entities.get("platform_data")
    post = platform_data.get("post") if isinstance(platform_data, dict) else {}
    meta = entities.get("meta") if isinstance(entities.get("meta"), dict) else {}
    og = meta.get("og") if isinstance(meta.get("og"), dict) else {}
    twitter = meta.get("twitter") if isinstance(meta.get("twitter"), dict) else {}
    platform_name = str(entities.get("platform") or "").strip().lower()
    page_title = _clean_page_title(
        entities.get("platform") if isinstance(entities, dict) else None,
        entities.get("page_title") if isinstance(entities, dict) else None,
    )
    candidates = [
        page_title,
        post.get("title"),
        og.get("og:title"),
        twitter.get("twitter:title"),
        post.get("description"),
    ]
    if platform_name == "instagram":
        candidates = [
            post.get("title"),
            og.get("og:title"),
            twitter.get("twitter:title"),
            page_title,
            post.get("description"),
        ]
    if platform_name == "facebook":
        return _iter_unique(_clean_facebook_title(value) for value in candidates)
    return _iter_unique(candidates)


def _extract_text_candidates(entities: dict) -> list[str]:
    if not isinstance(entities, dict):
        return []
    platform_data = entities.get("platform_data")
    post = platform_data.get("post") if isinstance(platform_data, dict) else {}
    meta = entities.get("meta") if isinstance(entities.get("meta"), dict) else {}
    og = meta.get("og") if isinstance(meta.get("og"), dict) else {}
    twitter = meta.get("twitter") if isinstance(meta.get("twitter"), dict) else {}
    page_title = _clean_page_title(
        entities.get("platform") if isinstance(entities, dict) else None,
        entities.get("page_title") if isinstance(entities, dict) else None,
    )

    visible_blocks = entities.get("visible_text_blocks")
    page_hints = entities.get("page_hints") if isinstance(entities.get("page_hints"), dict) else {}
    hint_blocks = page_hints.get("text_blocks") if isinstance(page_hints.get("text_blocks"), list) else []
    media_blocks = page_hints.get("media_text_blocks") if isinstance(page_hints.get("media_text_blocks"), list) else []
    platform_name = str(entities.get("platform") or "").strip().lower()
    if platform_name == "facebook":
        # For Facebook, prioritise actual post content over page/group title.
        # page_title is typically the group or page name (e.g. "Mr Beast Giveaway free"),
        # not the post text — put it last so it doesn't contaminate the text field.
        values = [
            post.get("text"),
            post.get("caption"),
            entities.get("visible_text"),
            "\n".join(str(value).strip() for value in visible_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in hint_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in media_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("signal_texts") or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("image_contexts") or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("video_contexts") or [] if str(value or "").strip()),
            post.get("description"),
            post.get("title"),
            og.get("og:description"),
            twitter.get("twitter:description"),
            og.get("og:title"),
            twitter.get("twitter:title"),
            page_title,
        ]
        return _iter_unique(_clean_facebook_text(value) for value in values)
    if platform_name == "x":
        # For X, prioritise tweet text extracted from network_json GraphQL responses.
        # page_title / visible_text / og tags are stripped (they contain boilerplate or
        # the wrong tweet's text from replies/quoted tweets visible on the page).
        values = [
            post.get("text"),
            post.get("caption"),
            post.get("description"),
        ]
    else:
        values = [
            page_title,
            entities.get("visible_text"),
            "\n".join(str(value).strip() for value in visible_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in hint_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in media_blocks or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("signal_texts") or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("image_contexts") or [] if str(value or "").strip()),
            "\n".join(str(value).strip() for value in post.get("video_contexts") or [] if str(value or "").strip()),
            post.get("text"),
            post.get("caption"),
            post.get("description"),
            post.get("title"),
            og.get("og:description"),
            twitter.get("twitter:description"),
            og.get("og:title"),
            twitter.get("twitter:title"),
        ]
    return _iter_unique(values)


def _clean_page_title(platform: object, value: object) -> str:
    raw = _clean_text(value)
    if not raw:
        return ""
    text = raw
    platform_name = str(platform or "").strip().lower()
    if platform_name == "instagram":
        if re.fullmatch(r"\(\d+\)\s*instagram", text, flags=re.IGNORECASE):
            return ""
        if text.lower() == "instagram":
            return ""
    if platform_name == "facebook":
        text = re.sub(r"^\(\d+\)\s*", "", text).strip()
        if "|" in text:
            text = text.split("|", 1)[0].strip()
        text = re.sub(r"\s*facebook\s*$", "", text, flags=re.IGNORECASE).strip()
        text = _clean_facebook_title(text)
        if not text:
            return ""
    if platform_name == "reddit":
        lower = text.lower()
        if "the heart of the internet" in lower or "dive into anything" in lower:
            return ""
        if lower == "reddit":
            return ""
    if platform_name == "x":
        # X page titles look like "Username on X: 'tweet text' / X" — they may
        # refer to a reply/quoted tweet visible in the thread, not the requested
        # tweet. Suppress them entirely; tweet text comes from network_json.
        return ""
    text = re.sub(r"\s+\.\.\.\s*$", "", text).strip()
    return text


def _token_set(value: str) -> set[str]:
    return {token.lower() for token in _TOKEN_RE.findall(value or "")}


def filter_ocr_text(
    *,
    entities: dict | None,
    ocr_text: str | None,
    min_shared_tokens: int = 1,
) -> str:
    ocr_clean = _clean_text(ocr_text)
    if not ocr_clean:
        return ""
    data = entities if isinstance(entities, dict) else {}
    platform = str(data.get("platform") or "").strip().lower()
    if platform != "facebook":
        return ocr_clean
    ocr_clean = _clean_facebook_text(ocr_clean)
    if not ocr_clean:
        return ""
    if _is_garbled_ocr_block(ocr_clean):
        return ""
    context_parts = _iter_unique(
        _extract_text_candidates(data) + _extract_title_candidates(data)
    )
    context = "\n".join(context_parts).strip()
    if not context:
        # No page context at all means the page was likely blocked (login wall).
        # Require high-quality OCR to avoid storing random visual noise.
        return ocr_clean if _facebook_content_like(ocr_clean, min_tokens=5, min_letters=30) else ""
    ocr_tokens = _token_set(ocr_clean)
    ctx_tokens = _token_set(context)
    if not ocr_tokens or not ctx_tokens:
        return ocr_clean if _facebook_content_like(ocr_clean, min_tokens=2, min_letters=10) else ""
    shared = len(ocr_tokens.intersection(ctx_tokens))
    if shared < max(1, int(min_shared_tokens or 1)) and not _facebook_content_like(
        ocr_clean,
        min_tokens=3,
        min_letters=16,
    ):
        return ""
    return ocr_clean


def build_page_enrichment(
    *,
    entities: dict | None,
    ocr_text: str | None,
    max_text_chars: int = 5000,
    snippet_len: int = 280,
) -> dict[str, str | None]:
    entities = entities if isinstance(entities, dict) else {}
    title_candidates = _extract_title_candidates(entities)
    text_candidates = _extract_text_candidates(entities)
    ocr_clean = filter_ocr_text(entities=entities, ocr_text=ocr_text)

    def _normalize_ws(s: str) -> str:
        return " ".join(s.split()).lower()

    chunks: list[str] = []
    for value in text_candidates:
        if len("\n\n".join(chunks + [value])) > max_text_chars:
            break
        norm_value = _normalize_ws(value)
        # Skip if an existing chunk already contains this value (value is a prefix/subset)
        if any(norm_value and _normalize_ws(c).startswith(norm_value) for c in chunks):
            continue
        # Replace any existing chunk that is a prefix of this new (longer) value
        chunks = [c for c in chunks if not (norm_value.startswith(_normalize_ws(c)) and _normalize_ws(c))]
        chunks.append(value)

    if ocr_clean:
        current = "\n\n".join(chunks)
        if ocr_clean.lower() not in current.lower():
            merged = f"{current}\n\n{ocr_clean}" if current else ocr_clean
            chunks = [merged[:max_text_chars].strip()]

    text_value = "\n\n".join(chunks).strip()
    platform_name = str(entities.get("platform") or "").strip().lower()
    if platform_name == "facebook":
        platform_data = entities.get("platform_data")
        post = platform_data.get("post") if isinstance(platform_data, dict) else {}
        post_text = str(post.get("text") or post.get("caption") or "").strip() if isinstance(post, dict) else ""
        # Skip ML-generated image descriptions and bare URL-only strings as title
        if post_text and not _FACEBOOK_ALT_TEXT_RE.match(post_text) and not _BARE_URL_RE.match(post_text) and not _facebook_ui_noise(post_text):
            _post_title = _FACEBOOK_SEE_MORE_RE.sub("", post_text).strip(" |")
            title_value = _post_title[:100].strip() or None
        elif text_value:
            # Scan lines for the first one that looks like real content (not UI noise or a bare URL)
            title_value = None
            for _line in text_value.split("\n"):
                _line = _line.strip()
                if _line and not _BARE_URL_RE.match(_line) and not _facebook_ui_noise(_line) and _facebook_content_like(_line, min_tokens=2, min_letters=8):
                    title_value = _line[:100] or None
                    break
        else:
            title_value = None
    else:
        title_value = title_candidates[0] if title_candidates else None
        if not title_value and text_value:
            title_value = text_value.split("\n", 1)[0][:120].strip() or None
    snippet_value = None
    if text_value:
        snippet_value = (
            f"{text_value[:snippet_len]}..." if len(text_value) > snippet_len else text_value
        )

    return {
        "title": title_value,
        "text": text_value or None,
        "snippet": snippet_value or None,
    }
