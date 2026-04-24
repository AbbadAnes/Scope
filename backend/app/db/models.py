from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Date, Float, Integer, String, Text, JSON, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FrontierUrl(Base):
    __tablename__ = "frontier_urls"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String, unique=True, index=True)
    url_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    domain: Mapped[str] = mapped_column(String, index=True)
    registrable_domain: Mapped[str] = mapped_column(String, index=True)

    source: Mapped[str] = mapped_column(String, index=True)
    sources: Mapped[List[str]] = mapped_column(JSON, default=list)

    priority: Mapped[int] = mapped_column(Integer, default=50)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    status: Mapped[str] = mapped_column(String, default="NEW")
    last_fetch_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    content_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    etag: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_modified: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    redirect_chain: Mapped[List[str]] = mapped_column(JSON, default=list)
    final_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    crawl_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String, unique=True, index=True)
    url_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    final_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    domain: Mapped[Optional[str]] = mapped_column(String, index=True, nullable=True)
    registrable_domain: Mapped[Optional[str]] = mapped_column(String, index=True, nullable=True)

    title: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ocr_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    lang: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    simhash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    raw_html: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    out_links: Mapped[List[str]] = mapped_column(JSON, default=list)
    entities: Mapped[dict] = mapped_column(JSON, default=dict)

    risk_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    risk_reasons: Mapped[List[str]] = mapped_column(JSON, default=list)

    fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    source: Mapped[Optional[str]] = mapped_column(String, index=True, nullable=True)
    sources: Mapped[List[str]] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    crawl_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(primary_key=True)
    registrable_domain: Mapped[str] = mapped_column(String, unique=True, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    risk_score_domain: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    top_reasons: Mapped[List[str]] = mapped_column(JSON, default=list)

    pages_count: Mapped[int] = mapped_column(Integer, default=0)
    unique_urls_count: Mapped[int] = mapped_column(Integer, default=0)


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String, index=True)
    label: Mapped[str] = mapped_column(String, index=True)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AnnotationSettings(Base):
    __tablename__ = "annotation_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    categories: Mapped[List[str]] = mapped_column(JSON, default=list)
    llm_active_model_key: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    llm_profiles: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    glm_base_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    glm_model: Mapped[str] = mapped_column(String, default="glm-4.7-flash")
    glm_timeout_seconds: Mapped[int] = mapped_column(Integer, default=60)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Secret(Base):
    __tablename__ = "secrets"

    id: Mapped[int] = mapped_column(primary_key=True)
    key_name: Mapped[str] = mapped_column(String, unique=True, index=True)
    encrypted_value: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SocialAuthStatus(Base):
    __tablename__ = "social_auth_status"

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String, unique=True, index=True)
    status: Mapped[str] = mapped_column(String, default="unknown")
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_ok_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CrawlerState(Base):
    __tablename__ = "crawler_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String, default="IDLE")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_domain: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    current_run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    crawl_mode: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    social_submode: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    seed_platforms: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    compliance_mode: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    bootstrap_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    control_status: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class CrawlerLog(Base):
    __tablename__ = "crawler_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    domain: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    crawl_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)


class CrawlRun(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String, default="RUNNING")
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    urls_fetched: Mapped[int] = mapped_column(Integer, default=0)
    urls_discovered: Mapped[int] = mapped_column(Integer, default=0)
    pages_indexed: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class BootstrapRun(Base):
    __tablename__ = "bootstrap_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    crawl_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    inserted_count: Mapped[int] = mapped_column(Integer, default=0)
    urls: Mapped[List[dict]] = mapped_column(JSON, default=list)


class SocialSeed(Base):
    __tablename__ = "social_seeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True, index=True)
    platform: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    priority: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SeedKeyword(Base):
    __tablename__ = "seed_keywords"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String, index=True)
    value: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)
    weight: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SeedAlias(Base):
    __tablename__ = "seed_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String, index=True)
    value: Mapped[str] = mapped_column(Text)
    value_norm: Mapped[str] = mapped_column(String, index=True)
    canonical: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    weight: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_candidate: Mapped[bool] = mapped_column(default=False)
    source: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class OcrCache(Base):
    __tablename__ = "ocr_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    image_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class PageComment(Base):
    """Comments/replies extracted from a crawled publication."""

    __tablename__ = "page_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_url_hash: Mapped[str] = mapped_column(String(64), index=True)
    page_url: Mapped[str] = mapped_column(Text, index=True)
    platform: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    comment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    parent_comment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    crawl_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)


class ExtractionSettings(Base):
    """User-controlled extraction feature flags."""

    __tablename__ = "extraction_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    extract_date: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    extract_author: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    extract_comments: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    max_comments_per_page: Mapped[int] = mapped_column(Integer, default=20)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ---------------------------------------------------------------------------
# Lead Generator mode
# ---------------------------------------------------------------------------


class LeadRun(Base):
    """Session de génération de leads."""

    __tablename__ = "lead_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    submode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    niche: Mapped[str] = mapped_column(Text)
    country: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target: Mapped[int] = mapped_column(Integer, default=300)
    score_min: Mapped[int] = mapped_column(Integer, default=60)
    segment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    leads_found: Mapped[int] = mapped_column(Integer, default=0)
    leads_qualified: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadB2B(Base):
    """Lead boutique Shopify enrichi."""

    __tablename__ = "leads_b2b"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    domain: Mapped[str] = mapped_column(Text, index=True)
    shop_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email_status: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    products_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    has_ads: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    tech_stack: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    pagespeed_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    social_profiles: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    payment_signals: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    niche: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sub_niche: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    niche_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    delta_flag: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadB2C(Base):
    """Lead consommateur issu des réseaux sociaux."""

    __tablename__ = "leads_b2c"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    social_handle: Mapped[str] = mapped_column(Text)
    full_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    platform: Mapped[str] = mapped_column(String(20), index=True)
    profile_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email_status: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    rgpd_basis: Mapped[str] = mapped_column(String(30))
    opt_in_source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    opt_in_date: Mapped[Optional[datetime]] = mapped_column(Date, nullable=True)
    followers_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    engagement_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    platform_list: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    niche: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sub_niche: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    niche_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    delta_flag: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadDelta(Base):
    """Changements détectés entre deux runs."""

    __tablename__ = "lead_delta"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    submode: Mapped[str] = mapped_column(String(10))
    lead_id_b2b: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    lead_id_b2c: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    change_type: Mapped[str] = mapped_column(String(30))
    previous_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recommended_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadGroup(Base):
    """Sous-groupe de leads généré après scoring."""

    __tablename__ = "lead_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    submode: Mapped[str] = mapped_column(String(10))
    group_key: Mapped[str] = mapped_column(Text)
    label: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    main_signal: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    secondary_signals: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    lead_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadAngle(Base):
    """Brief d'approche généré par Claude API pour un groupe."""

    __tablename__ = "lead_angles"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    visible_problem: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    opening_angle: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email_subject: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    best_timing: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_response: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LeadGeneratorSettings(Base):
    """Configuration du mode Lead Generator (une seule ligne)."""

    __tablename__ = "lead_generator_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    score_min: Mapped[int] = mapped_column(Integer, default=60)
    delay_min: Mapped[float] = mapped_column(Float, default=2.0)
    delay_max: Mapped[float] = mapped_column(Float, default=5.0)
    rgpd_mode: Mapped[str] = mapped_column(String(15), default="strict")
    sources_b2b: Mapped[List[str]] = mapped_column(JSON, default=lambda: ["bing", "reddit", "appstore", "builtwith"])
    sources_b2c: Mapped[List[str]] = mapped_column(JSON, default=lambda: ["reddit", "pinterest", "amazon"])
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
