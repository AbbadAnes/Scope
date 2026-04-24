from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PageSearchResult(BaseModel):
    url: str
    title: Optional[str] = None
    text: Optional[str] = None
    ocr_text: Optional[str] = None
    lang: Optional[str] = None
    snippet: Optional[str] = None
    risk_score: Optional[int] = None
    registrable_domain: Optional[str] = None
    fetched_at: Optional[datetime] = None
    crawl_id: Optional[int] = None


class DomainSearchResult(BaseModel):
    registrable_domain: str
    risk_score_domain: Optional[int] = None
    pages_count: Optional[int] = None
    last_seen_at: Optional[datetime] = None


class SearchResponse(BaseModel):
    items: List[dict]
    page: int = 1
    page_size: int = 20
    total: int = 0


class PageDetail(BaseModel):
    url: str
    final_url: Optional[str] = None
    title: Optional[str] = None
    text: Optional[str] = None
    ocr_text: Optional[str] = None
    lang: Optional[str] = None
    risk_score: Optional[int] = None
    risk_reasons: List[str] = Field(default_factory=list)
    redirect_chain: List[str] = Field(default_factory=list)
    out_links: List[str] = Field(default_factory=list)
    crawl_id: Optional[int] = None


class DomainDetail(BaseModel):
    registrable_domain: str
    risk_score_domain: Optional[int] = None
    top_reasons: List[str] = Field(default_factory=list)
    pages_count: Optional[int] = None
    last_seen_at: Optional[datetime] = None


class FeedbackIn(BaseModel):
    url: str
    label: str
    comment: Optional[str] = None


class PageAnnotationIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    label: str = Field(min_length=1, max_length=64)
    comment: Optional[str] = Field(default=None, max_length=2000)
    verified: bool = False


class PageAnnotationOut(BaseModel):
    status: str
    url: str
    label: str
    comment: Optional[str] = None
    verified: bool = False
    created_at: Optional[datetime] = None


class PageAnnotationItem(BaseModel):
    page_id: Optional[int] = None
    url: str
    title: Optional[str] = None
    text: Optional[str] = None
    ocr_text: Optional[str] = None
    registrable_domain: Optional[str] = None
    domain: Optional[str] = None
    crawl_id: Optional[int] = None
    risk_score: Optional[int] = None
    fetched_at: Optional[datetime] = None
    annotation_label: Optional[str] = None
    annotation_comment: Optional[str] = None
    annotation_verified: Optional[bool] = None
    annotation_created_at: Optional[datetime] = None


class PageAnnotationVerifyIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    verified: bool


class PageAnnotationVerifyOut(BaseModel):
    status: str
    url: str
    verified: bool
    created_at: Optional[datetime] = None


class PageAnnotationsResponse(BaseModel):
    items: List[PageAnnotationItem]
    page: int
    page_size: int
    total: int


class PageAnnotationsOptions(BaseModel):
    domains: List[str]
    crawl_ids: List[int]
    annotation_labels: List[str]
    annotation_categories: List[str] = Field(default_factory=list)
    annotation_ai_configured: bool = False
    annotation_ai_model_key: Optional[str] = None
    annotation_ai_model_label: Optional[str] = None


class PageAnnotationsCsvImportIn(BaseModel):
    csv_content: str = Field(min_length=1)


class PageAnnotationsCsvImportError(BaseModel):
    row: int
    page_id: Optional[int] = None
    message: str


class PageAnnotationsCsvImportOut(BaseModel):
    status: str
    received: int
    imported: int
    failed: int
    errors: List[PageAnnotationsCsvImportError] = Field(default_factory=list)


class AnnotationAiProfileIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    base_url: Optional[str] = Field(default=None, max_length=500)
    model_name: str = Field(default="", max_length=200)
    timeout_seconds: int = Field(default=60, ge=5, le=300)


class AnnotationAiSettingsIn(BaseModel):
    categories: List[str] = Field(default_factory=list)
    active_model_key: str = Field(default="glm_47_flash", max_length=120)
    profiles: Dict[str, AnnotationAiProfileIn] = Field(default_factory=dict)


class AnnotationAiBuiltinModelOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    key: str
    label: str
    provider: str
    size_label: str
    description: str
    default_model_name: str
    endpoint_hint: str
    supports_local_service: bool = False


class AnnotationAiProfileOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    key: str
    label: str
    provider: str
    size_label: str
    description: str
    base_url: Optional[str] = None
    model_name: str
    timeout_seconds: int
    configured: bool = False
    supports_local_service: bool = False


class AnnotationAiSettingsOut(BaseModel):
    categories: List[str] = Field(default_factory=list)
    active_model_key: str
    active_model_label: str
    profiles: Dict[str, AnnotationAiProfileOut] = Field(default_factory=dict)
    available_models: List[AnnotationAiBuiltinModelOut] = Field(default_factory=list)
    configured: bool


class PageAnnotationSuggestIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)


class PageAnnotationSuggestOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    status: str
    url: str
    category: str
    explanation: str
    model: str
    model_key: Optional[str] = None
    model_label: Optional[str] = None


class UrlhausKeyIn(BaseModel):
    auth_key: str = Field(min_length=10, max_length=256)


class SerpapiKeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=256)


class SecretStatus(BaseModel):
    configured: bool


class CoverageStats(BaseModel):
    coverage_internal: dict
    coverage_reference: dict
    coverage_estimated: dict


class CrawlStatus(BaseModel):
    running: bool
    status: str
    started_at: Optional[datetime] = None
    last_url: Optional[str] = None
    last_domain: Optional[str] = None
    last_status: Optional[str] = None
    last_http_status: Optional[int] = None
    last_message: Optional[str] = None
    last_heartbeat: Optional[datetime] = None
    current_run_id: Optional[int] = None
    counts: dict
    progress: float


class CrawlLogEntry(BaseModel):
    created_at: Optional[datetime] = None
    url: Optional[str] = None
    domain: Optional[str] = None
    status: Optional[str] = None
    message: Optional[str] = None
    crawl_id: Optional[int] = None


class CrawlComplianceMode(BaseModel):
    mode: str


class CrawlSocialSubmode(BaseModel):
    mode: str


class CrawlSeedPlatforms(BaseModel):
    platforms: List[str]
    available: List[str]


class CrawlSeedPlatformsUpdate(BaseModel):
    platforms: List[str] = Field(default_factory=list)


class MonitorPageItem(BaseModel):
    url: str
    title: Optional[str] = None
    registrable_domain: Optional[str] = None
    domain: Optional[str] = None
    http_status: Optional[int] = None
    content_type: Optional[str] = None
    risk_score: Optional[int] = None
    crawl_id: Optional[int] = None
    fetched_at: Optional[datetime] = None


class MonitorStats(BaseModel):
    pages: int
    domains: int
    crawls: int
    with_text: int


class MonitorPageResponse(BaseModel):
    items: List[MonitorPageItem]
    page: int
    page_size: int
    total: int
    stats: MonitorStats


class MonitorOptions(BaseModel):
    domains: List[str]
    crawl_ids: List[int]
    http_statuses: List[int]

class XPublicationTotals(BaseModel):
    publications: int
    fetched: int
    blocked: int
    error: int


class XPublicationPage(BaseModel):
    page: str
    publications: int
    last_fetched_at: Optional[datetime] = None


class XPublicationItem(BaseModel):
    url: str
    title: Optional[str] = None
    fetched_at: Optional[datetime] = None
    http_status: Optional[int] = None
    registrable_domain: Optional[str] = None
    domain: Optional[str] = None


class XPublicationsResponse(BaseModel):
    totals: XPublicationTotals
    pages: List[XPublicationPage]
    selected_page: Optional[str] = None
    items: List[XPublicationItem]
    page: int
    page_size: int
    total: int


class SocialSeedIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    platform: Optional[str] = Field(default=None, max_length=32)
    priority: Optional[int] = Field(default=None, ge=1, le=100)
    enabled: bool = True


class SocialSeedOut(BaseModel):
    id: int
    url: str
    platform: Optional[str] = None
    priority: Optional[int] = None
    enabled: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SeedKeywordIn(BaseModel):
    kind: str = Field(min_length=2, max_length=32)
    value: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    weight: Optional[int] = Field(default=None, ge=1, le=100)


class SeedKeywordOut(BaseModel):
    id: int
    kind: str
    value: str
    enabled: bool
    weight: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SeedKeywordInternal(BaseModel):
    kind: str
    value: str
    weight: Optional[int] = None


class SeedAliasIn(BaseModel):
    kind: str = Field(min_length=2, max_length=32)
    value: str = Field(min_length=1, max_length=200)
    canonical: Optional[str] = Field(default=None, max_length=200)
    enabled: bool = True
    weight: Optional[int] = Field(default=None, ge=1, le=100)
    is_candidate: bool = False
    source: Optional[str] = Field(default=None, max_length=64)


class SeedAliasOut(BaseModel):
    id: int
    kind: str
    value: str
    canonical: Optional[str] = None
    enabled: bool
    weight: Optional[int] = None
    is_candidate: bool
    source: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SeedAliasInternal(BaseModel):
    kind: str
    value: str
    canonical: Optional[str] = None
    weight: Optional[int] = None
    is_candidate: bool = False


class SeedBasedUrl(BaseModel):
    url: str
    platform: Optional[str] = None
    priority: Optional[int] = None
    source: str
