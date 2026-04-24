from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AnnotationSettings, Page

DEFAULT_ANNOTATION_CATEGORIES = ["scam", "not_scam", "unknown"]
DEFAULT_LLM_MODEL_KEY = "glm_47_flash"
DEFAULT_LLM_TIMEOUT_SECONDS = 60

_NONE_ANNOTATION_LABELS = {"", "none", "null", "unannotated", "not_annotated", "non_annote"}
_LEGACY_IMPORT_ALIASES = {
    "phishing": "scam",
    "fraud": "scam",
    "fake": "scam",
    "spam": "scam",
    "malicious": "scam",
    "impersonation": "scam",
    "arnaque": "scam",
    "notscam": "not_scam",
    "not_scamme": "not_scam",
    "pas_scam": "not_scam",
    "safe": "not_scam",
    "legit": "not_scam",
    "benign": "not_scam",
    "incertain": "unknown",
    "uncertain": "unknown",
    "unsure": "unknown",
}


class AnnotationAiError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BuiltinLlmModel:
    key: str
    label: str
    provider: str
    size_label: str
    description: str
    default_model_name: str
    endpoint_hint: str
    supports_local_service: bool = False


@dataclass(slots=True)
class ResolvedLlmProfile:
    key: str
    label: str
    provider: str
    size_label: str
    description: str
    supports_local_service: bool
    base_url: str | None
    model_name: str
    timeout_seconds: int

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model_name)


@dataclass(slots=True)
class ResolvedAnnotationSettings:
    categories: list[str]
    active_model_key: str
    llm_profiles: dict[str, ResolvedLlmProfile]

    @property
    def active_profile(self) -> ResolvedLlmProfile:
        return self.llm_profiles[self.active_model_key]

    @property
    def configured(self) -> bool:
        return bool(self.categories and self.active_profile.configured)

    @property
    def active_model_label(self) -> str:
        return self.active_profile.label

    @property
    def llm_base_url(self) -> str | None:
        return self.active_profile.base_url

    @property
    def llm_model(self) -> str:
        return self.active_profile.model_name

    @property
    def llm_timeout_seconds(self) -> int:
        return self.active_profile.timeout_seconds

    # Backward-compatible aliases for legacy route code and persisted fields.
    @property
    def glm_base_url(self) -> str | None:
        return self.llm_base_url

    @property
    def glm_model(self) -> str:
        return self.llm_model

    @property
    def glm_timeout_seconds(self) -> int:
        return self.llm_timeout_seconds


BUILTIN_LLM_MODELS: tuple[BuiltinLlmModel, ...] = (
    BuiltinLlmModel(
        key="glm_47_flash",
        label="GLM-4.7 Flash",
        provider="Z.ai",
        size_label="30B-A3B MoE",
        description="Current local runner profile managed by the macOS launch agent.",
        default_model_name="glm47flash-iq1",
        endpoint_hint="http://host.docker.internal:11435/v1",
        supports_local_service=True,
    ),
    BuiltinLlmModel(
        key="qwen3_4b_instruct_2507",
        label="Qwen3 4B Instruct 2507",
        provider="Qwen",
        size_label="4B",
        description="Smaller multilingual instruction model with a dedicated local llama-server runtime.",
        default_model_name="qwen3-4b-instruct-2507",
        endpoint_hint="http://host.docker.internal:11437/v1",
        supports_local_service=True,
    ),
    BuiltinLlmModel(
        key="phi_4_mini_instruct",
        label="Phi-4 Mini Instruct",
        provider="Microsoft",
        size_label="3.8B",
        description="Compact profile with a dedicated local llama-server runtime for lower memory usage.",
        default_model_name="phi-4-mini-instruct",
        endpoint_hint="http://host.docker.internal:11438/v1",
        supports_local_service=True,
    ),
)
BUILTIN_LLM_MODEL_INDEX = {model.key: model for model in BUILTIN_LLM_MODELS}


def list_builtin_llm_models() -> list[BuiltinLlmModel]:
    return list(BUILTIN_LLM_MODELS)


def normalize_annotation_value(value: str | None) -> str:
    normalized = re.sub(r"[^\w]+", "_", (value or "").strip().lower())
    return re.sub(r"_+", "_", normalized).strip("_")


def normalize_annotation_categories(
    values: Iterable[str] | None,
    *,
    fallback_to_default: bool = False,
) -> list[str]:
    normalized_values: list[str] = []
    seen: set[str] = set()
    for raw_value in values or []:
        value = normalize_annotation_value(raw_value)
        if not value:
            continue
        if len(value) > 64:
            raise ValueError("Annotation categories must be 64 characters or fewer")
        if value in seen:
            continue
        normalized_values.append(value)
        seen.add(value)
    if not normalized_values:
        if fallback_to_default:
            return list(DEFAULT_ANNOTATION_CATEGORIES)
        raise ValueError("At least one annotation category is required")
    if len(normalized_values) > 20:
        raise ValueError("A maximum of 20 annotation categories is allowed")
    return normalized_values


def resolve_annotation_label(value: str | None, categories: Iterable[str]) -> str | None:
    normalized = normalize_annotation_value(value)
    if not normalized:
        return None
    for category in categories:
        if normalize_annotation_value(category) == normalized:
            return category
    return None


def normalize_import_annotation_label(value: str, categories: Iterable[str]) -> str | None:
    normalized = normalize_annotation_value(value)
    if normalized in _NONE_ANNOTATION_LABELS:
        return ""
    direct_match = resolve_annotation_label(normalized, categories)
    if direct_match is not None:
        return direct_match
    legacy_target = _LEGACY_IMPORT_ALIASES.get(normalized)
    if legacy_target is not None:
        return resolve_annotation_label(legacy_target, categories)
    return None


def is_unannotated_label(value: str | None) -> bool:
    return normalize_annotation_value(value) in _NONE_ANNOTATION_LABELS


def get_annotation_settings(db: Session) -> ResolvedAnnotationSettings:
    row = db.scalar(select(AnnotationSettings).where(AnnotationSettings.id == 1))
    categories = normalize_annotation_categories(
        row.categories if row and row.categories is not None else None,
        fallback_to_default=True,
    )
    stored_profiles = row.llm_profiles if row and isinstance(row.llm_profiles, dict) else {}
    active_model_key = _normalize_llm_model_key(
        row.llm_active_model_key if row else None,
        fallback_to_default=True,
    )
    llm_profiles: dict[str, ResolvedLlmProfile] = {}
    for model in BUILTIN_LLM_MODELS:
        raw_profile = stored_profiles.get(model.key) if isinstance(stored_profiles, dict) else None
        legacy_base_url = row.glm_base_url if row and model.key == DEFAULT_LLM_MODEL_KEY else None
        legacy_model_name = row.glm_model if row and model.key == DEFAULT_LLM_MODEL_KEY else None
        legacy_timeout = row.glm_timeout_seconds if row and model.key == DEFAULT_LLM_MODEL_KEY else None
        llm_profiles[model.key] = _resolve_llm_profile(
            model,
            raw_profile,
            legacy_base_url=legacy_base_url,
            legacy_model_name=legacy_model_name,
            legacy_timeout_seconds=legacy_timeout,
        )
    return ResolvedAnnotationSettings(
        categories=categories,
        active_model_key=active_model_key,
        llm_profiles=llm_profiles,
    )


def save_annotation_settings(
    db: Session,
    *,
    categories: Iterable[str],
    active_model_key: str | None = None,
    profiles: dict[str, dict[str, Any]] | None = None,
    glm_base_url: str | None = None,
    glm_model: str | None = None,
    glm_timeout_seconds: int | None = None,
) -> ResolvedAnnotationSettings:
    normalized_categories = normalize_annotation_categories(categories)
    normalized_active_key = _normalize_llm_model_key(active_model_key)
    normalized_profiles = _normalize_llm_profiles(
        profiles,
        legacy_base_url=glm_base_url,
        legacy_model_name=glm_model,
        legacy_timeout_seconds=glm_timeout_seconds,
    )
    active_profile = normalized_profiles[normalized_active_key]

    row = db.scalar(select(AnnotationSettings).where(AnnotationSettings.id == 1))
    if row is None:
        row = AnnotationSettings(
            id=1,
            categories=normalized_categories,
            glm_base_url=active_profile.base_url,
            glm_model=active_profile.model_name,
            glm_timeout_seconds=active_profile.timeout_seconds,
            llm_active_model_key=normalized_active_key,
            llm_profiles=_serialize_llm_profiles(normalized_profiles),
        )
        db.add(row)
    else:
        row.categories = normalized_categories
        row.glm_base_url = active_profile.base_url
        row.glm_model = active_profile.model_name
        row.glm_timeout_seconds = active_profile.timeout_seconds
        row.llm_active_model_key = normalized_active_key
        row.llm_profiles = _serialize_llm_profiles(normalized_profiles)
    db.commit()
    return get_annotation_settings(db)


def request_annotation_suggestion(
    page: Page,
    *,
    settings: ResolvedAnnotationSettings,
) -> tuple[str, str]:
    if not settings.configured:
        raise AnnotationAiError("The active LLM profile is not configured")
    if not (page.text or "").strip() and not (page.ocr_text or "").strip():
        raise AnnotationAiError("Page does not contain text or OCR content to classify")

    chat_completions_url = _build_chat_completions_url(settings.llm_base_url)
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "max_tokens": 180,
        "messages": _build_annotation_messages(page=page, categories=settings.categories),
    }

    try:
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            response = client.post(chat_completions_url, json=payload)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text.strip()
        if len(detail) > 400:
            detail = f"{detail[:400]}..."
        raise AnnotationAiError(
            f"LLM request failed with status {exc.response.status_code}: {detail or 'No response body'}"
        ) from exc
    except httpx.HTTPError as exc:
        raise AnnotationAiError(f"LLM request failed: {exc}") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise AnnotationAiError("LLM response is not valid JSON") from exc

    content = _extract_message_content(data)
    return parse_annotation_response(content, settings.categories)


def parse_annotation_response(content: str, categories: Iterable[str]) -> tuple[str, str]:
    payload = _extract_json_payload(content)
    raw_category = payload.get("category") or payload.get("label")
    category = resolve_annotation_label(str(raw_category or ""), categories)
    if category is None:
        raise AnnotationAiError("LLM returned a category outside the configured list")
    raw_explanation = payload.get("explanation") or payload.get("reason") or payload.get("comment")
    explanation = re.sub(r"\s+", " ", str(raw_explanation or "")).strip()
    if not explanation:
        raise AnnotationAiError("LLM response is missing a short explanation")
    return category, explanation[:500]


def _normalize_glm_base_url(value: str | None) -> str | None:
    normalized = (value or "").strip().rstrip("/")
    if not normalized:
        return None
    if not normalized.startswith(("http://", "https://")):
        raise ValueError("LLM base URL must start with http:// or https://")
    return normalized


def _normalize_llm_model_key(value: str | None, *, fallback_to_default: bool = False) -> str:
    normalized = normalize_annotation_value(value)
    if not normalized:
        return DEFAULT_LLM_MODEL_KEY
    if normalized not in BUILTIN_LLM_MODEL_INDEX:
        if fallback_to_default:
            return DEFAULT_LLM_MODEL_KEY
        allowed = ", ".join(model.key for model in BUILTIN_LLM_MODELS)
        raise ValueError(f"Unsupported LLM model key. Allowed values: {allowed}")
    return normalized


def _normalize_timeout_seconds(value: Any, *, default: int = DEFAULT_LLM_TIMEOUT_SECONDS) -> int:
    timeout_seconds = default if value in (None, "") else int(value)
    if timeout_seconds < 5 or timeout_seconds > 300:
        raise ValueError("LLM timeout must be between 5 and 300 seconds")
    return timeout_seconds


def _resolve_llm_profile(
    model: BuiltinLlmModel,
    raw_profile: Any,
    *,
    legacy_base_url: str | None,
    legacy_model_name: str | None,
    legacy_timeout_seconds: Any,
) -> ResolvedLlmProfile:
    profile_data = raw_profile if isinstance(raw_profile, dict) else {}
    base_url = _normalize_glm_base_url(profile_data.get("base_url")) if profile_data else _normalize_glm_base_url(legacy_base_url)
    model_name = str(
        profile_data.get("model_name")
        or legacy_model_name
        or model.default_model_name
    ).strip() or model.default_model_name
    timeout_seconds = _normalize_timeout_seconds(
        profile_data.get("timeout_seconds") if profile_data else legacy_timeout_seconds,
    )
    return ResolvedLlmProfile(
        key=model.key,
        label=model.label,
        provider=model.provider,
        size_label=model.size_label,
        description=model.description,
        supports_local_service=model.supports_local_service,
        base_url=base_url,
        model_name=model_name,
        timeout_seconds=timeout_seconds,
    )


def _normalize_llm_profiles(
    profiles: dict[str, dict[str, Any]] | None,
    *,
    legacy_base_url: str | None,
    legacy_model_name: str | None,
    legacy_timeout_seconds: Any,
) -> dict[str, ResolvedLlmProfile]:
    profile_map = profiles if isinstance(profiles, dict) else {}
    normalized_profiles: dict[str, ResolvedLlmProfile] = {}
    for model in BUILTIN_LLM_MODELS:
        raw_profile = profile_map.get(model.key)
        normalized_profiles[model.key] = _resolve_llm_profile(
            model,
            raw_profile,
            legacy_base_url=legacy_base_url if model.key == DEFAULT_LLM_MODEL_KEY else None,
            legacy_model_name=legacy_model_name if model.key == DEFAULT_LLM_MODEL_KEY else None,
            legacy_timeout_seconds=legacy_timeout_seconds if model.key == DEFAULT_LLM_MODEL_KEY else None,
        )
    return normalized_profiles


def _serialize_llm_profiles(
    profiles: dict[str, ResolvedLlmProfile],
) -> dict[str, dict[str, str | int | None]]:
    return {
        key: {
            "base_url": profile.base_url,
            "model_name": profile.model_name,
            "timeout_seconds": profile.timeout_seconds,
        }
        for key, profile in profiles.items()
    }


def _build_chat_completions_url(base_url: str | None) -> str:
    if not base_url:
        raise AnnotationAiError("LLM base URL is missing")
    if base_url.endswith("/chat/completions"):
        return base_url
    return f"{base_url}/chat/completions"


def _build_annotation_messages(*, page: Page, categories: list[str]) -> list[dict[str, str]]:
    title = _compact_text(page.title, max_chars=400) or "[missing]"
    page_text = _compact_text(page.text, max_chars=12000) or "[missing]"
    ocr_text = _compact_text(page.ocr_text, max_chars=6000) or "[missing]"
    category_lines = "\n".join(f"- {category}" for category in categories)
    return [
        {
            "role": "system",
            "content": (
                "You classify webpage content for analysts. "
                "Reply with a single JSON object only, using the keys "
                '"category" and "explanation".'
            ),
        },
        {
            "role": "user",
            "content": (
                "Task: choose the single best category for the page using the text and OCR.\n\n"
                f"Allowed categories:\n{category_lines}\n\n"
                f"Page URL: {page.url}\n"
                f"Page title: {title}\n\n"
                f"Main text:\n{page_text}\n\n"
                f"OCR text:\n{ocr_text}\n\n"
                "Rules:\n"
                "- Use exactly one category from the allowed list.\n"
                "- Base the decision on explicit evidence from the text or OCR.\n"
                "- Keep explanation concrete and under 240 characters.\n"
                "- Return JSON only. No markdown, no code fence."
            ),
        },
    ]


def _compact_text(value: str | None, *, max_chars: int) -> str:
    compacted = re.sub(r"\s+", " ", (value or "")).strip()
    if not compacted:
        return ""
    if len(compacted) <= max_chars:
        return compacted
    return f"{compacted[:max_chars]}..."


def _extract_message_content(data: dict) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise AnnotationAiError("LLM response does not contain choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise AnnotationAiError("LLM response does not contain a message")
    content = message.get("content")
    return _content_to_text(content)


def _content_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue
            if isinstance(item, dict):
                text_part = item.get("text")
                if isinstance(text_part, str):
                    parts.append(text_part)
        return "\n".join(part for part in parts if part).strip()
    if isinstance(content, dict):
        text_part = content.get("text")
        if isinstance(text_part, str):
            return text_part
    raise AnnotationAiError("LLM response content is empty")


def _extract_json_payload(content: str) -> dict:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise AnnotationAiError("LLM response does not contain a JSON object") from None
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AnnotationAiError("LLM response JSON could not be parsed") from exc
    if not isinstance(parsed, dict):
        raise AnnotationAiError("LLM response JSON must be an object")
    return parsed
