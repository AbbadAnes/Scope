import csv
import io
import json
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, or_, select, text
from sqlalchemy.orm import Session

from app.annotation_ai import (
    AnnotationAiError,
    get_annotation_settings,
    is_unannotated_label,
    list_builtin_llm_models,
    normalize_annotation_value,
    normalize_import_annotation_label,
    request_annotation_suggestion,
    resolve_annotation_label,
    save_annotation_settings,
)
from app.api.schemas import (
    AnnotationAiSettingsIn,
    AnnotationAiSettingsOut,
    CoverageStats,
    CrawlComplianceMode,
    CrawlSeedPlatforms,
    CrawlSeedPlatformsUpdate,
    CrawlSocialSubmode,
    CrawlLogEntry,
    CrawlStatus,
    DomainDetail,
    FeedbackIn,
    MonitorPageResponse,
    MonitorStats,
    MonitorPageItem,
    MonitorOptions,
    XPublicationItem,
    XPublicationPage,
    XPublicationTotals,
    XPublicationsResponse,
    PageDetail,
    PageAnnotationIn,
    PageAnnotationOut,
    PageAnnotationSuggestIn,
    PageAnnotationSuggestOut,
    PageAnnotationsOptions,
    PageAnnotationsCsvImportError,
    PageAnnotationsCsvImportIn,
    PageAnnotationsCsvImportOut,
    PageAnnotationsResponse,
    PageAnnotationVerifyIn,
    PageAnnotationVerifyOut,
    SearchResponse,
    SecretStatus,
    SocialSeedIn,
    SocialSeedOut,
    SeedBasedUrl,
    SeedAliasIn,
    SeedAliasInternal,
    SeedAliasOut,
    SeedKeywordIn,
    SeedKeywordInternal,
    SeedKeywordOut,
    UrlhausKeyIn,
    SerpapiKeyIn,
)
from app.api.normalizers import (
    SOCIAL_AUTH_KEYS,
    X_COOKIE_HEADER_KEY,
    X_STORAGE_STATE_KEY,
    normalize_compliance_mode as _normalize_compliance_mode,
    normalize_crawl_mode as _normalize_crawl_mode,
    normalize_lead_submode as _normalize_lead_submode,
    normalize_seed_kind as _normalize_seed_kind,
    normalize_seed_platforms as _normalize_seed_platforms,
    normalize_social_platform as _normalize_social_platform,
    normalize_social_submode as _normalize_social_submode,
    normalize_x_handle as _normalize_x_handle,
    parse_csv_ints as _parse_csv_ints,
    parse_csv_values as _parse_csv_values,
    parse_iso_datetime as _parse_iso_datetime,
    seed_value_norm as _seed_value_norm,
    social_auth_keys as _social_auth_keys,
)
from app.db.deps import get_db
from app.db.models import (
    BootstrapRun,
    CrawlRun,
    CrawlerLog,
    CrawlerState,
    Domain,
    ExtractionSettings,
    Feedback,
    FrontierUrl,
    Page,
    PageComment,
    SocialAuthStatus,
    SocialSeed,
    SeedKeyword,
    SeedAlias,
)
from app.feeds.social import SOCIAL_PLATFORMS, SeedTerm, build_seed_based_urls
from app.settings.secrets import clear_secret, get_secret, has_secret, set_secret
from app.utils.crypto import CryptoError
from app.utils.url import (
    canonicalize_url,
    get_domain as get_url_domain,
    get_registrable_domain,
    is_ip_address,
    url_hash,
)

router = APIRouter()


def _reset_social_auth_health(db: Session, platform: str, *, message: str = "credentials_updated") -> None:
    row = db.scalar(select(SocialAuthStatus).where(SocialAuthStatus.platform == platform))
    if row is None:
        row = SocialAuthStatus(platform=platform, status="unknown")
        db.add(row)
    row.status = "unknown"
    row.message = message
    row.last_checked_at = None


def _annotation_ai_settings_out(settings) -> AnnotationAiSettingsOut:
    return AnnotationAiSettingsOut(
        categories=settings.categories,
        active_model_key=settings.active_model_key,
        active_model_label=settings.active_model_label,
        profiles={
            key: {
                "key": profile.key,
                "label": profile.label,
                "provider": profile.provider,
                "size_label": profile.size_label,
                "description": profile.description,
                "base_url": profile.base_url,
                "model_name": profile.model_name,
                "timeout_seconds": profile.timeout_seconds,
                "configured": profile.configured,
                "supports_local_service": profile.supports_local_service,
            }
            for key, profile in settings.llm_profiles.items()
        },
        available_models=[
            {
                "key": model.key,
                "label": model.label,
                "provider": model.provider,
                "size_label": model.size_label,
                "description": model.description,
                "default_model_name": model.default_model_name,
                "endpoint_hint": model.endpoint_hint,
                "supports_local_service": model.supports_local_service,
            }
            for model in list_builtin_llm_models()
        ],
        configured=settings.configured,
    )


def _build_auth_probe_url(db: Session, platform: str) -> str | None:
    rows = db.execute(select(SeedKeyword).where(SeedKeyword.enabled.is_(True))).scalars().all()
    persons: list[SeedTerm] = []
    orgs: list[SeedTerm] = []
    keys: list[SeedTerm] = []
    for row in rows:
        term = SeedTerm(value=row.value, weight=row.weight or 1)
        if row.kind == "person":
            persons.append(term)
        elif row.kind == "orga":
            orgs.append(term)
        else:
            keys.append(term)
    if not (persons or orgs or keys):
        keys = [SeedTerm(value="support", weight=1)]
    urls = build_seed_based_urls(
        platforms=[platform],
        persons=persons,
        orgs=orgs,
        keys=keys,
        max_queries_per_platform=3,
        include_triples=True,
    )
    if not urls:
        return None
    urls.sort(key=lambda item: item.get("priority", 0), reverse=True)
    return urls[0]["url"]


def _queue_frontier_url(db: Session, url: str, source: str, priority: int) -> FrontierUrl:
    canon = canonicalize_url(url)
    hashed = url_hash(canon)
    row = db.scalar(select(FrontierUrl).where(FrontierUrl.url_hash == hashed))
    domain = get_url_domain(canon)
    registrable = get_registrable_domain(domain)
    now = datetime.utcnow()
    if row is None:
        row = FrontierUrl(
            url=canon,
            url_hash=hashed,
            domain=domain,
            registrable_domain=registrable,
            source=source,
            sources=[source],
            priority=priority,
            depth=0,
            discovered_at=now,
            status="NEW",
        )
        db.add(row)
        return row
    if source not in (row.sources or []):
        row.sources = (row.sources or []) + [source]
    row.last_seen_at = now
    row.priority = max(row.priority or 0, priority)
    row.status = "NEW"
    row.last_fetch_at = None
    row.http_status = None
    row.content_type = None
    row.error = None
    row.final_url = None
    return row




@router.get("/search/pages", response_model=SearchResponse)
def search_pages(
    q: str | None = None,
    risk_min: int | None = Query(default=None, ge=0, le=100),
    lang: str | None = None,
    entity: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> SearchResponse:
    filters = []
    rank_expr = None
    if q:
        raw = q.strip()
        tokens = [token for token in raw.split() if token]
        pattern = f"%{raw}%"
        if tokens:
            pattern = f"%{'%'.join(tokens)}%"
        vector = func.to_tsvector(
            "simple",
            func.concat_ws(
                " ",
                func.coalesce(Page.title, ""),
                func.coalesce(Page.text, ""),
                func.coalesce(Page.snippet, ""),
            ),
        )
        tsquery = func.websearch_to_tsquery("simple", raw)
        rank_expr = func.ts_rank_cd(vector, tsquery)
        filters.append(
            or_(
                vector.op("@@")(tsquery),
                Page.url.ilike(pattern),
                Page.title.ilike(pattern),
                Page.snippet.ilike(pattern),
            )
        )
    if risk_min is not None:
        filters.append(func.coalesce(Page.risk_score, 0) >= risk_min)
    if lang:
        filters.append(Page.lang == lang)

    if rank_expr is not None:
        stmt = select(Page).where(*filters).order_by(
            rank_expr.desc().nullslast(),
            Page.risk_score.desc().nullslast(),
            Page.fetched_at.desc().nullslast(),
        )
    else:
        stmt = select(Page).where(*filters).order_by(
            Page.risk_score.desc().nullslast(),
            Page.fetched_at.desc().nullslast(),
            Page.created_at.desc(),
        )
    count_stmt = select(func.count()).select_from(select(Page.id).where(*filters).subquery())
    total = db.scalar(count_stmt) or 0

    rows = (
        db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    )
    items = [
        {
            "url": row.url,
            "title": row.title,
            "text": row.text,
            "ocr_text": row.ocr_text,
            "lang": row.lang,
            "snippet": row.snippet,
            "risk_score": row.risk_score,
            "registrable_domain": row.registrable_domain,
            "fetched_at": row.fetched_at,
            "crawl_id": row.crawl_id,
        }
        for row in rows
    ]
    return SearchResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/monitor/pages", response_model=MonitorPageResponse)
def monitor_pages(
    q: str | None = None,
    domain: str | None = None,
    crawl_id: str | None = None,
    http_status: str | None = None,
    content_type: str | None = None,
    risk_min: int | None = Query(default=None, ge=0, le=100),
    risk_max: int | None = Query(default=None, ge=0, le=100),
    has_text: bool | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = "fetched_at",
    sort_dir: str | None = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> MonitorPageResponse:
    filters = []
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Page.url.ilike(pattern),
                Page.title.ilike(pattern),
                Page.text.ilike(pattern),
            )
        )

    domains = _parse_csv_values(domain)
    if domains:
        filters.append(or_(Page.registrable_domain.in_(domains), Page.domain.in_(domains)))

    crawl_ids = _parse_csv_ints(crawl_id)
    if crawl_ids:
        filters.append(Page.crawl_id.in_(crawl_ids))

    statuses = _parse_csv_ints(http_status)
    if statuses:
        filters.append(Page.http_status.in_(statuses))

    if content_type:
        filters.append(Page.content_type.ilike(f"%{content_type.strip()}%"))

    if risk_min is not None:
        filters.append(Page.risk_score >= risk_min)
    if risk_max is not None:
        filters.append(Page.risk_score <= risk_max)

    if has_text is True:
        filters.append(Page.text.isnot(None))
        filters.append(Page.text != "")
    if has_text is False:
        filters.append(or_(Page.text.is_(None), Page.text == ""))

    if date_from:
        try:
            parsed = _parse_iso_datetime(date_from)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_from") from None
        filters.append(Page.fetched_at >= parsed)
    if date_to:
        try:
            parsed = _parse_iso_datetime(date_to)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_to") from None
        filters.append(Page.fetched_at <= parsed)

    sort_map = {
        "fetched_at": Page.fetched_at,
        "risk_score": Page.risk_score,
        "url": Page.url,
        "domain": Page.registrable_domain,
        "crawl_id": Page.crawl_id,
        "http_status": Page.http_status,
    }
    sort_col = sort_map.get((sort_by or "").lower(), Page.fetched_at)
    sort_dir_normalized = (sort_dir or "desc").lower()
    if sort_dir_normalized not in ("asc", "desc"):
        sort_dir_normalized = "desc"
    order_expr = sort_col.asc() if sort_dir_normalized == "asc" else sort_col.desc()
    order_expr = order_expr.nullslast()

    stmt = select(Page).where(*filters).order_by(order_expr)
    count_stmt = select(func.count()).select_from(select(Page.id).where(*filters).subquery())
    total = db.scalar(count_stmt) or 0

    rows = (
        db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .all()
    )
    items = [
        MonitorPageItem(
            url=row.url,
            title=row.title,
            registrable_domain=row.registrable_domain,
            domain=row.domain,
            http_status=row.http_status,
            content_type=row.content_type,
            risk_score=row.risk_score,
            crawl_id=row.crawl_id,
            fetched_at=row.fetched_at,
        )
        for row in rows
    ]

    domains_count = (
        db.scalar(select(func.count(func.distinct(Page.registrable_domain))).where(*filters))
        or 0
    )
    crawls_count = (
        db.scalar(
            select(func.count(func.distinct(Page.crawl_id))).where(
                *filters, Page.crawl_id.isnot(None)
            )
        )
        or 0
    )
    with_text_count = (
        db.scalar(
            select(func.count()).where(*filters, Page.text.isnot(None), Page.text != "")
        )
        or 0
    )

    stats = MonitorStats(
        pages=total,
        domains=domains_count,
        crawls=crawls_count,
        with_text=with_text_count,
    )

    return MonitorPageResponse(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        stats=stats,
    )


@router.get("/monitor/options", response_model=MonitorOptions)
def monitor_options(db: Session = Depends(get_db)) -> MonitorOptions:
    domains = {
        d
        for d in db.execute(
            select(func.distinct(Page.registrable_domain)).where(Page.registrable_domain.isnot(None))
        )
        .scalars()
        .all()
        if d
    }
    ip_domains = {
        d
        for d in db.execute(select(func.distinct(Page.domain)).where(Page.domain.isnot(None)))
        .scalars()
        .all()
        if d and is_ip_address(d)
    }
    domains.update(ip_domains)
    crawl_ids = (
        db.execute(select(func.distinct(Page.crawl_id)).where(Page.crawl_id.isnot(None)))
        .scalars()
        .all()
    )
    statuses = (
        db.execute(
            select(func.distinct(Page.http_status)).where(Page.http_status.isnot(None))
        )
        .scalars()
        .all()
    )
    domains_sorted = sorted(domains)
    crawl_sorted = sorted([c for c in crawl_ids if c is not None])
    status_sorted = sorted([s for s in statuses if s is not None])
    return MonitorOptions(domains=domains_sorted, crawl_ids=crawl_sorted, http_statuses=status_sorted)


@router.get("/monitor/x-publications", response_model=XPublicationsResponse)
def monitor_x_publications(
    page_handle: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> XPublicationsResponse:
    x_domains = ("x.com", "twitter.com")
    handle_expr = func.lower(func.split_part(Page.url, "/", 4))
    handle_case = case((handle_expr == "i", "unknown"), else_=handle_expr)
    base_filters = [
        Page.registrable_domain.in_(x_domains),
        Page.url.ilike("%/status/%"),
    ]

    total_publications = (
        db.scalar(select(func.count()).select_from(Page).where(*base_filters)) or 0
    )

    page_rows = db.execute(
        select(
            handle_case.label("page"),
            func.count().label("publications"),
            func.max(Page.fetched_at).label("last_fetched_at"),
        )
        .where(*base_filters, handle_case != "")
        .group_by(handle_case)
        .order_by(func.count().desc(), handle_case.asc())
    ).all()

    pages: list[XPublicationPage] = []
    for row in page_rows:
        if row.page is None or row.page == "":
            continue
        pages.append(
            XPublicationPage(
                page=row.page,
                publications=int(row.publications or 0),
                last_fetched_at=row.last_fetched_at,
            )
        )

    selected_handle = _normalize_x_handle(page_handle)
    if selected_handle is None and pages:
        preferred = next((item.page for item in pages if item.page != "unknown"), None)
        selected_handle = preferred or pages[0].page

    item_filters = list(base_filters)
    if selected_handle:
        item_filters.append(handle_case == selected_handle)

    total_items = (
        db.scalar(select(func.count()).select_from(select(Page.id).where(*item_filters).subquery()))
        or 0
    )

    rows = (
        db.execute(
            select(Page)
            .where(*item_filters)
            .order_by(Page.fetched_at.desc().nullslast())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )

    items = [
        XPublicationItem(
            url=row.url,
            title=row.title,
            fetched_at=row.fetched_at,
            http_status=row.http_status,
            registrable_domain=row.registrable_domain,
            domain=row.domain,
        )
        for row in rows
    ]

    frontier_filters = [FrontierUrl.registrable_domain.in_(x_domains)]
    fetched = (
        db.scalar(
            select(func.count())
            .select_from(FrontierUrl)
            .where(*frontier_filters, FrontierUrl.status == "FETCHED")
        )
        or 0
    )
    blocked = (
        db.scalar(
            select(func.count())
            .select_from(FrontierUrl)
            .where(*frontier_filters, FrontierUrl.status == "BLOCKED_ROBOTS")
        )
        or 0
    )
    error = (
        db.scalar(
            select(func.count())
            .select_from(FrontierUrl)
            .where(*frontier_filters, FrontierUrl.status == "ERROR")
        )
        or 0
    )

    totals = XPublicationTotals(
        publications=total_publications,
        fetched=fetched,
        blocked=blocked,
        error=error,
    )

    return XPublicationsResponse(
        totals=totals,
        pages=pages,
        selected_page=selected_handle,
        items=items,
        page=page,
        page_size=page_size,
        total=total_items,
    )


@router.get("/search/domains", response_model=SearchResponse)
def search_domains(
    q: str | None = None,
    risk_min: int | None = Query(default=None, ge=0, le=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> SearchResponse:
    filters = []
    if q:
        pattern = f"%{q}%"
        filters.append(Domain.registrable_domain.ilike(pattern))
    if risk_min is not None:
        filters.append(Domain.risk_score_domain >= risk_min)

    stmt = select(Domain).where(*filters).order_by(
        Domain.risk_score_domain.desc().nullslast(),
        Domain.last_seen_at.desc().nullslast(),
    )
    count_stmt = select(func.count()).select_from(select(Domain.id).where(*filters).subquery())
    total = db.scalar(count_stmt) or 0
    rows = (
        db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    )
    items = [
        {
            "registrable_domain": row.registrable_domain,
            "risk_score_domain": row.risk_score_domain,
            "pages_count": row.pages_count,
            "last_seen_at": row.last_seen_at,
        }
        for row in rows
    ]
    return SearchResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/page", response_model=PageDetail)
def get_page(url: str, db: Session = Depends(get_db)) -> PageDetail:
    row = db.scalar(select(Page).where(Page.url == url))
    if row is None:
        raise HTTPException(status_code=404, detail="URL not found")
    return PageDetail(
        url=row.url,
        final_url=row.final_url,
        title=row.title,
        text=row.text,
        ocr_text=row.ocr_text,
        lang=row.lang,
        risk_score=row.risk_score,
        risk_reasons=row.risk_reasons or [],
        redirect_chain=[],
        out_links=row.out_links or [],
        crawl_id=row.crawl_id,
    )


def _latest_feedback_subquery():
    latest_feedback_ranked = (
        select(
            Feedback.url.label("url"),
            Feedback.label.label("annotation_label"),
            Feedback.comment.label("annotation_comment"),
            Feedback.verified.label("annotation_verified"),
            Feedback.created_at.label("annotation_created_at"),
            func.row_number()
            .over(
                partition_by=Feedback.url,
                order_by=(Feedback.created_at.desc().nullslast(), Feedback.id.desc()),
            )
            .label("rn"),
        ).subquery()
    )
    return (
        select(
            latest_feedback_ranked.c.url,
            latest_feedback_ranked.c.annotation_label,
            latest_feedback_ranked.c.annotation_comment,
            latest_feedback_ranked.c.annotation_verified,
            latest_feedback_ranked.c.annotation_created_at,
        )
        .where(latest_feedback_ranked.c.rn == 1)
        .subquery()
    )


def _build_page_annotation_filters(
    *,
    latest_feedback,
    q: str | None = None,
    domain: str | None = None,
    crawl_id: str | None = None,
    annotation_label: str | None = None,
    risk_min: int | None = None,
    risk_max: int | None = None,
    has_text: bool | None = None,
    has_ocr: bool | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list:
    filters = []
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Page.url.ilike(pattern),
                Page.title.ilike(pattern),
                Page.text.ilike(pattern),
                Page.ocr_text.ilike(pattern),
                latest_feedback.c.annotation_label.ilike(pattern),
                latest_feedback.c.annotation_comment.ilike(pattern),
            )
        )

    domains = _parse_csv_values(domain)
    if domains:
        filters.append(or_(Page.registrable_domain.in_(domains), Page.domain.in_(domains)))

    crawl_ids = _parse_csv_ints(crawl_id)
    if crawl_ids:
        filters.append(Page.crawl_id.in_(crawl_ids))

    labels = [normalize_annotation_value(value) for value in _parse_csv_values(annotation_label)]
    include_none = any(is_unannotated_label(value) for value in labels)
    accepted_labels = [value for value in labels if value and not is_unannotated_label(value)]
    if accepted_labels and include_none:
        filters.append(
            or_(
                latest_feedback.c.annotation_label.in_(accepted_labels),
                latest_feedback.c.annotation_label.is_(None),
            )
        )
    elif accepted_labels:
        filters.append(latest_feedback.c.annotation_label.in_(accepted_labels))
    elif include_none:
        filters.append(latest_feedback.c.annotation_label.is_(None))

    if risk_min is not None:
        filters.append(func.coalesce(Page.risk_score, 0) >= risk_min)
    if risk_max is not None:
        filters.append(func.coalesce(Page.risk_score, 0) <= risk_max)

    if has_text is True:
        filters.append(Page.text.isnot(None))
        filters.append(Page.text != "")
    if has_text is False:
        filters.append(or_(Page.text.is_(None), Page.text == ""))

    if has_ocr is True:
        filters.append(Page.ocr_text.isnot(None))
        filters.append(Page.ocr_text != "")
    if has_ocr is False:
        filters.append(or_(Page.ocr_text.is_(None), Page.ocr_text == ""))

    if date_from:
        try:
            parsed = _parse_iso_datetime(date_from)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_from") from None
        filters.append(Page.fetched_at >= parsed)
    if date_to:
        try:
            parsed = _parse_iso_datetime(date_to)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_to") from None
        filters.append(Page.fetched_at <= parsed)
    return filters


def _build_page_annotation_order(sort_by: str | None, sort_dir: str | None, latest_feedback):
    sort_map = {
        "fetched_at": Page.fetched_at,
        "annotation_created_at": latest_feedback.c.annotation_created_at,
        "annotation_label": latest_feedback.c.annotation_label,
        "annotation_verified": latest_feedback.c.annotation_verified,
        "risk_score": Page.risk_score,
        "url": Page.url,
        "domain": Page.registrable_domain,
        "crawl_id": Page.crawl_id,
        "page_id": Page.id,
    }
    sort_col = sort_map.get((sort_by or "").lower(), Page.fetched_at)
    sort_dir_normalized = (sort_dir or "desc").lower()
    if sort_dir_normalized not in ("asc", "desc"):
        sort_dir_normalized = "desc"
    order_expr = sort_col.asc() if sort_dir_normalized == "asc" else sort_col.desc()
    return order_expr.nullslast()


@router.get("/annotations/pages", response_model=PageAnnotationsResponse)
def list_page_annotations(
    q: str | None = None,
    domain: str | None = None,
    crawl_id: str | None = None,
    annotation_label: str | None = None,
    risk_min: int | None = Query(default=None, ge=0, le=100),
    risk_max: int | None = Query(default=None, ge=0, le=100),
    has_text: bool | None = None,
    has_ocr: bool | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = "fetched_at",
    sort_dir: str | None = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PageAnnotationsResponse:
    latest_feedback = _latest_feedback_subquery()
    filters = _build_page_annotation_filters(
        latest_feedback=latest_feedback,
        q=q,
        domain=domain,
        crawl_id=crawl_id,
        annotation_label=annotation_label,
        risk_min=risk_min,
        risk_max=risk_max,
        has_text=has_text,
        has_ocr=has_ocr,
        date_from=date_from,
        date_to=date_to,
    )
    order_expr = _build_page_annotation_order(sort_by, sort_dir, latest_feedback)

    stmt = (
        select(
            Page.id.label("page_id"),
            Page.url,
            Page.title,
            Page.text,
            Page.ocr_text,
            Page.registrable_domain,
            Page.domain,
            Page.crawl_id,
            Page.risk_score,
            Page.fetched_at,
            latest_feedback.c.annotation_label,
            latest_feedback.c.annotation_comment,
            latest_feedback.c.annotation_verified,
            latest_feedback.c.annotation_created_at,
        )
        .select_from(Page)
        .outerjoin(latest_feedback, latest_feedback.c.url == Page.url)
        .where(*filters)
        .order_by(order_expr)
    )
    count_stmt = select(func.count()).select_from(
        select(Page.id)
        .select_from(Page)
        .outerjoin(latest_feedback, latest_feedback.c.url == Page.url)
        .where(*filters)
        .subquery()
    )
    total = db.scalar(count_stmt) or 0
    rows = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).all()

    items = []
    for row in rows:
        items.append(
            {
                "page_id": row.page_id,
                "url": row.url,
                "title": row.title,
                "text": row.text,
                "ocr_text": row.ocr_text,
                "registrable_domain": row.registrable_domain,
                "domain": row.domain,
                "crawl_id": row.crawl_id,
                "risk_score": row.risk_score,
                "fetched_at": row.fetched_at,
                "annotation_label": row.annotation_label,
                "annotation_comment": row.annotation_comment,
                "annotation_verified": row.annotation_verified,
                "annotation_created_at": row.annotation_created_at,
            }
        )

    return PageAnnotationsResponse(items=items, page=page, page_size=page_size, total=total)


@router.get("/annotations/export")
def export_page_annotations_csv(
    q: str | None = None,
    domain: str | None = None,
    crawl_id: str | None = None,
    annotation_label: str | None = None,
    risk_min: int | None = Query(default=None, ge=0, le=100),
    risk_max: int | None = Query(default=None, ge=0, le=100),
    has_text: bool | None = None,
    has_ocr: bool | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str | None = "fetched_at",
    sort_dir: str | None = "desc",
    db: Session = Depends(get_db),
) -> Response:
    latest_feedback = _latest_feedback_subquery()
    filters = _build_page_annotation_filters(
        latest_feedback=latest_feedback,
        q=q,
        domain=domain,
        crawl_id=crawl_id,
        annotation_label=annotation_label,
        risk_min=risk_min,
        risk_max=risk_max,
        has_text=has_text,
        has_ocr=has_ocr,
        date_from=date_from,
        date_to=date_to,
    )
    order_expr = _build_page_annotation_order(sort_by, sort_dir, latest_feedback)

    stmt = (
        select(
            Page.id.label("page_id"),
            Page.url,
            Page.title,
            Page.text,
            Page.ocr_text,
            Page.fetched_at,
            latest_feedback.c.annotation_label,
            latest_feedback.c.annotation_comment,
            latest_feedback.c.annotation_verified,
            latest_feedback.c.annotation_created_at,
        )
        .select_from(Page)
        .outerjoin(latest_feedback, latest_feedback.c.url == Page.url)
        .where(*filters)
        .order_by(order_expr)
    )

    header = [
        "page_id",
        "url",
        "title",
        "text",
        "ocr_text",
        "fetched_at",
        "annotation",
        "commentaire",
        "annotation_verified",
        "annotation_created_at",
    ]

    filename = f'annotations_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.csv'
    def generate_csv():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(header)
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)

        result = db.execute(stmt.execution_options(stream_results=True))
        try:
            for row in result:
                writer.writerow(
                    [
                        _csv_cell(row.page_id),
                        _csv_cell(row.url),
                        _csv_cell(row.title),
                        _csv_cell(row.text),
                        _csv_cell(row.ocr_text),
                        _csv_cell(row.fetched_at),
                        _csv_cell(row.annotation_label),
                        _csv_cell(row.annotation_comment),
                        _csv_cell(row.annotation_verified),
                        _csv_cell(row.annotation_created_at),
                    ]
                )
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)
        finally:
            result.close()

    return StreamingResponse(
        generate_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _normalize_csv_header(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def _pick_csv_column(fieldnames: list[str], candidates: tuple[str, ...]) -> str | None:
    normalized = {_normalize_csv_header(name): name for name in fieldnames}
    for candidate in candidates:
        found = normalized.get(candidate)
        if found:
            return found
    return None


def _csv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


_PAGE_ID_RE = re.compile(r"^\s*(\d+)(?:\.0+)?\s*$")


def _parse_page_id_value(value: str) -> int | None:
    match = _PAGE_ID_RE.match(value or "")
    if not match:
        return None
    return int(match.group(1))


@router.post("/annotations/import", response_model=PageAnnotationsCsvImportOut)
def import_page_annotations_csv(
    payload: PageAnnotationsCsvImportIn,
    db: Session = Depends(get_db),
) -> PageAnnotationsCsvImportOut:
    annotation_settings = get_annotation_settings(db)
    raw = payload.csv_content.lstrip("\ufeff")
    if not raw.strip():
        raise HTTPException(status_code=400, detail="CSV content is empty")

    reader = None
    fieldnames: list[str] = []
    page_id_col: str | None = None
    label_col: str | None = None
    comment_col: str | None = None
    for delimiter in (",", ";", "\t"):
        candidate = csv.DictReader(io.StringIO(raw), delimiter=delimiter)
        candidate_fields = candidate.fieldnames or []
        if not candidate_fields:
            continue
        candidate_page_col = _pick_csv_column(candidate_fields, ("page_id", "id_page", "pageid"))
        candidate_label_col = _pick_csv_column(candidate_fields, ("annotation", "annotation_label", "label"))
        if candidate_page_col and candidate_label_col:
            reader = candidate
            fieldnames = candidate_fields
            page_id_col = candidate_page_col
            label_col = candidate_label_col
            comment_col = _pick_csv_column(candidate_fields, ("commentaire", "comment", "annotation_comment"))
            break
    if reader is None or page_id_col is None or label_col is None:
        raise HTTPException(
            status_code=400,
            detail="CSV header must include page_id and annotation",
        )

    errors: list[PageAnnotationsCsvImportError] = []
    pending_rows: list[tuple[int, str, Optional[str], int]] = []
    received = 0

    for row_number, row in enumerate(reader, start=2):
        page_id_raw = (row.get(page_id_col) or "").strip()
        label_raw = (row.get(label_col) or "").strip()
        comment_raw = (row.get(comment_col) or "").strip() if comment_col else ""
        if not page_id_raw and not label_raw and not comment_raw:
            continue
        if page_id_raw and not label_raw and not comment_raw:
            continue

        received += 1
        if not page_id_raw:
            errors.append(PageAnnotationsCsvImportError(row=row_number, message="Missing page_id"))
            continue
        page_id_value = _parse_page_id_value(page_id_raw)
        if page_id_value is None:
            errors.append(PageAnnotationsCsvImportError(row=row_number, message="Invalid page_id value"))
            continue
        normalized_label = normalize_import_annotation_label(label_raw, annotation_settings.categories)
        if normalized_label == "":
            continue
        if not label_raw.strip():
            errors.append(PageAnnotationsCsvImportError(row=row_number, message="Missing annotation"))
            continue
        if normalized_label is None:
            errors.append(
                PageAnnotationsCsvImportError(
                    row=row_number,
                    page_id=page_id_value,
                    message="Invalid annotation label",
                )
            )
            continue

        pending_rows.append((page_id_value, normalized_label, comment_raw or None, row_number))

    if not pending_rows:
        return PageAnnotationsCsvImportOut(
            status="completed",
            received=received,
            imported=0,
            failed=received,
            errors=errors[:200],
        )

    page_ids = sorted({page_id for page_id, _, _, _ in pending_rows})
    existing_pages = db.execute(select(Page.id, Page.url).where(Page.id.in_(page_ids))).all()
    page_url_by_id = {row.id: row.url for row in existing_pages}

    imported = 0
    for page_id_value, label_value, comment_value, row_number in pending_rows:
        page_url = page_url_by_id.get(page_id_value)
        if page_url is None:
            errors.append(
                PageAnnotationsCsvImportError(
                    row=row_number,
                    page_id=page_id_value,
                    message="Page not found",
                )
            )
            continue
        db.add(
            Feedback(
                url=page_url,
                label=label_value,
                comment=comment_value,
                verified=False,
            )
        )
        imported += 1

    if imported > 0:
        db.commit()

    failed = received - imported
    return PageAnnotationsCsvImportOut(
        status="completed",
        received=received,
        imported=imported,
        failed=failed,
        errors=errors[:200],
    )


@router.get("/annotations/options", response_model=PageAnnotationsOptions)
def annotations_options(db: Session = Depends(get_db)) -> PageAnnotationsOptions:
    annotation_settings = get_annotation_settings(db)
    domains = {
        d
        for d in db.execute(
            select(func.distinct(Page.registrable_domain)).where(Page.registrable_domain.isnot(None))
        )
        .scalars()
        .all()
        if d
    }
    ip_domains = {
        d
        for d in db.execute(select(func.distinct(Page.domain)).where(Page.domain.isnot(None)))
        .scalars()
        .all()
        if d and is_ip_address(d)
    }
    domains.update(ip_domains)
    crawl_ids = (
        db.execute(select(func.distinct(Page.crawl_id)).where(Page.crawl_id.isnot(None)))
        .scalars()
        .all()
    )
    labels = {
        label
        for label in db.execute(select(func.distinct(Feedback.label)).where(Feedback.label.isnot(None)))
        .scalars()
        .all()
        if label
    }
    labels.update(annotation_settings.categories)
    labels.add("none")
    ordered_labels: list[str] = []
    for value in (*annotation_settings.categories, "none"):
        if value in labels:
            ordered_labels.append(value)
            labels.remove(value)
    ordered_labels.extend(sorted(labels))

    domains_sorted = sorted(domains)
    crawl_sorted = sorted([c for c in crawl_ids if c is not None])
    return PageAnnotationsOptions(
        domains=domains_sorted,
        crawl_ids=crawl_sorted,
        annotation_labels=ordered_labels,
        annotation_categories=annotation_settings.categories,
        annotation_ai_configured=annotation_settings.configured,
        annotation_ai_model_key=annotation_settings.active_model_key,
        annotation_ai_model_label=annotation_settings.active_model_label,
    )


@router.post("/annotations/page", response_model=PageAnnotationOut)
def annotate_page(payload: PageAnnotationIn, db: Session = Depends(get_db)) -> PageAnnotationOut:
    annotation_settings = get_annotation_settings(db)
    page_url = payload.url.strip()
    page_row = db.scalar(select(Page).where(Page.url == page_url))
    if page_row is None:
        raise HTTPException(status_code=404, detail="URL not found")

    resolved_label = resolve_annotation_label(payload.label, annotation_settings.categories)
    if resolved_label is None:
        raise HTTPException(
            status_code=400,
            detail=f"Annotation label must match one of: {', '.join(annotation_settings.categories)}",
        )

    comment = payload.comment.strip() if payload.comment else None
    if comment == "":
        comment = None

    row = Feedback(url=page_url, label=resolved_label, comment=comment, verified=payload.verified)
    db.add(row)
    db.commit()
    db.refresh(row)
    return PageAnnotationOut(
        status="saved",
        url=row.url,
        label=row.label,
        comment=row.comment,
        verified=row.verified,
        created_at=row.created_at,
    )


@router.post("/annotations/suggest", response_model=PageAnnotationSuggestOut)
def suggest_page_annotation(
    payload: PageAnnotationSuggestIn,
    db: Session = Depends(get_db),
) -> PageAnnotationSuggestOut:
    page_url = payload.url.strip()
    page_row = db.scalar(select(Page).where(Page.url == page_url))
    if page_row is None:
        raise HTTPException(status_code=404, detail="URL not found")

    annotation_settings = get_annotation_settings(db)
    try:
        category, explanation = request_annotation_suggestion(page_row, settings=annotation_settings)
    except AnnotationAiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return PageAnnotationSuggestOut(
        status="suggested",
        url=page_row.url,
        category=category,
        explanation=explanation,
        model=annotation_settings.llm_model,
        model_key=annotation_settings.active_model_key,
        model_label=annotation_settings.active_model_label,
    )


@router.post("/annotations/verify", response_model=PageAnnotationVerifyOut)
def verify_annotation(payload: PageAnnotationVerifyIn, db: Session = Depends(get_db)) -> PageAnnotationVerifyOut:
    page_url = payload.url.strip()
    row = (
        db.execute(
            select(Feedback)
            .where(Feedback.url == page_url)
            .order_by(Feedback.created_at.desc().nullslast(), Feedback.id.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Annotation not found for URL")

    row.verified = payload.verified
    db.commit()
    db.refresh(row)
    return PageAnnotationVerifyOut(
        status="updated",
        url=row.url,
        verified=row.verified,
        created_at=row.created_at,
    )


@router.get("/domain/{registrable_domain}", response_model=DomainDetail)
def get_domain_detail(registrable_domain: str, db: Session = Depends(get_db)) -> DomainDetail:
    row = db.scalar(select(Domain).where(Domain.registrable_domain == registrable_domain))
    if row is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    return DomainDetail(
        registrable_domain=row.registrable_domain,
        risk_score_domain=row.risk_score_domain,
        top_reasons=row.top_reasons or [],
        pages_count=row.pages_count,
        last_seen_at=row.last_seen_at,
    )


@router.post("/feedback")
def post_feedback(payload: FeedbackIn, db: Session = Depends(get_db)) -> dict:
    row = Feedback(url=payload.url, label=payload.label, comment=payload.comment)
    db.add(row)
    db.commit()
    return {"status": "received"}


@router.get("/stats/coverage", response_model=CoverageStats)
def get_coverage(db: Session = Depends(get_db)) -> CoverageStats:
    discovered_urls = db.scalar(select(func.count()).select_from(FrontierUrl)) or 0
    indexed_urls = db.scalar(select(func.count()).select_from(Page)) or 0
    discovered_domains = (
        db.scalar(select(func.count(func.distinct(FrontierUrl.registrable_domain)))) or 0
    )
    indexed_domains = (
        db.scalar(select(func.count(func.distinct(Page.registrable_domain)))) or 0
    )

    def safe_ratio(numerator: int, denominator: int) -> float:
        return round((numerator / denominator), 4) if denominator else 0.0

    urlhaus_total = db.scalar(
        select(func.count()).select_from(FrontierUrl).where(FrontierUrl.source == "urlhaus")
    ) or 0
    urlhaus_indexed = db.scalar(
        select(func.count()).select_from(Page).where(Page.source == "urlhaus")
    ) or 0
    phish_total = db.scalar(
        select(func.count()).select_from(FrontierUrl).where(FrontierUrl.source == "phishtank")
    ) or 0
    phish_indexed = db.scalar(
        select(func.count()).select_from(Page).where(Page.source == "phishtank")
    ) or 0
    openphish_total = db.scalar(
        select(func.count()).select_from(FrontierUrl).where(FrontierUrl.source == "openphish")
    ) or 0
    openphish_indexed = db.scalar(
        select(func.count()).select_from(Page).where(Page.source == "openphish")
    ) or 0
    certsi_total = db.scalar(
        select(func.count()).select_from(FrontierUrl).where(FrontierUrl.source == "certsi")
    ) or 0
    certsi_indexed = db.scalar(
        select(func.count()).select_from(Page).where(Page.source == "certsi")
    ) or 0

    urlhaus_urls = set(
        db.scalars(
            select(FrontierUrl.url).where(FrontierUrl.source == "urlhaus")
        ).all()
    )
    phish_urls = set(
        db.scalars(
            select(FrontierUrl.url).where(FrontierUrl.source == "phishtank")
        ).all()
    )
    overlap = len(urlhaus_urls.intersection(phish_urls))
    estimated_universe = 0
    if urlhaus_total and phish_total and overlap:
        estimated_universe = int((urlhaus_total * phish_total) / overlap)

    return CoverageStats(
        coverage_internal={
            "coverage_urls": safe_ratio(indexed_urls, discovered_urls),
            "coverage_domains": safe_ratio(indexed_domains, discovered_domains),
            "indexed_urls": indexed_urls,
            "discovered_urls": discovered_urls,
            "indexed_domains": indexed_domains,
            "discovered_domains": discovered_domains,
        },
        coverage_reference={
            "coverage_urlhaus": safe_ratio(urlhaus_indexed, urlhaus_total),
            "coverage_phishtank": safe_ratio(phish_indexed, phish_total),
            "coverage_openphish": safe_ratio(openphish_indexed, openphish_total),
            "coverage_certsi": safe_ratio(certsi_indexed, certsi_total),
            "urlhaus_total": urlhaus_total,
            "phishtank_total": phish_total,
            "openphish_total": openphish_total,
            "certsi_total": certsi_total,
        },
        coverage_estimated={
            "estimated_universe": estimated_universe,
            "coverage_estimated": safe_ratio(indexed_urls, estimated_universe),
            "overlap": overlap,
            "warning": "estimate_unstable" if overlap < 5 else "ok",
        },
    )


@router.post("/admin/crawl/start")
def admin_crawl_start(db: Session = Depends(get_db)) -> dict:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, control_status="RUN")
        db.add(state)
    else:
        state.control_status = "RUN"
    db.commit()
    return {"status": "started"}


@router.post("/admin/crawl/pause")
def admin_crawl_pause(db: Session = Depends(get_db)) -> dict:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, control_status="PAUSE")
        db.add(state)
    else:
        state.control_status = "PAUSE"
    db.commit()
    return {"status": "paused"}


@router.post("/admin/crawl/stop")
def admin_crawl_stop(db: Session = Depends(get_db)) -> dict:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, control_status="STOP")
        db.add(state)
    else:
        state.control_status = "STOP"
    db.commit()
    return {"status": "stopped"}


@router.post("/admin/crawl/bootstrap")
def admin_crawl_bootstrap(db: Session = Depends(get_db)) -> dict:
    requested_at = datetime.utcnow()
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1)
        db.add(state)
    state.bootstrap_requested_at = requested_at
    state.control_status = "RUN"
    db.commit()
    return {"status": "bootstrap_requested", "requested_at": requested_at.isoformat()}


@router.post("/admin/crawl/reset")
def admin_crawl_reset(db: Session = Depends(get_db)) -> dict:
    db.execute(
        text(
            """
            TRUNCATE TABLE frontier_urls, pages, crawler_logs, crawl_runs, bootstrap_runs
            RESTART IDENTITY
            """
        )
    )
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1)
        db.add(state)
    state.status = "IDLE"
    state.last_message = "reset_requested"
    state.bootstrap_requested_at = datetime.utcnow()
    state.control_status = "RUN"
    db.commit()
    return {"status": "reset"}


@router.get("/crawl/bootstrap/latest")
def crawl_bootstrap_latest(
    since: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if since is None:
        query = select(BootstrapRun).order_by(BootstrapRun.created_at.desc()).limit(1)
    else:
        query = (
            select(BootstrapRun)
            .where(BootstrapRun.created_at >= since)
            .order_by(BootstrapRun.created_at.desc())
            .limit(1)
        )
    run = db.scalar(query)
    if run is None:
        return {"found": False}
    return {
        "found": True,
        "run": {
            "id": run.id,
            "created_at": run.created_at,
            "crawl_id": run.crawl_id,
            "inserted_count": run.inserted_count,
            "urls": run.urls or [],
        },
    }


@router.post("/admin/crawl/set_concurrency")
def admin_crawl_concurrency(value: int = Query(1, ge=1, le=200)) -> dict:
    return {"status": "updated", "concurrency": value}


@router.get("/crawl/mode")
def crawl_mode(db: Session = Depends(get_db)) -> dict:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    mode = _normalize_crawl_mode(state.crawl_mode if state else None)
    return {"mode": mode}


@router.get("/crawl/social_submode", response_model=CrawlSocialSubmode)
def crawl_social_submode(db: Session = Depends(get_db)) -> CrawlSocialSubmode:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    mode = _normalize_social_submode(state.social_submode if state else None)
    return CrawlSocialSubmode(mode=mode)


@router.get("/crawl/seed_platforms", response_model=CrawlSeedPlatforms)
def crawl_seed_platforms(db: Session = Depends(get_db)) -> CrawlSeedPlatforms:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    platforms = _normalize_seed_platforms(state.seed_platforms if state else None)
    if not platforms:
        platforms = list(SOCIAL_PLATFORMS)
    return CrawlSeedPlatforms(platforms=platforms, available=list(SOCIAL_PLATFORMS))


@router.get("/crawl/compliance", response_model=CrawlComplianceMode)
def crawl_compliance(db: Session = Depends(get_db)) -> CrawlComplianceMode:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    mode = _normalize_compliance_mode(state.compliance_mode if state else None)
    return CrawlComplianceMode(mode=mode)


@router.post("/admin/crawl/mode")
def admin_crawl_mode(value: str = Query("all"), db: Session = Depends(get_db)) -> dict:
    mode = _normalize_crawl_mode(value)
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, crawl_mode=mode, bootstrap_requested_at=datetime.utcnow())
        db.add(state)
    else:
        previous = state.crawl_mode
        state.crawl_mode = mode
        if previous != mode:
            state.bootstrap_requested_at = datetime.utcnow()
    db.commit()
    return {"status": "updated", "mode": mode}


@router.post("/admin/crawl/social_submode", response_model=CrawlSocialSubmode)
def admin_crawl_social_submode(
    value: str = Query("default"),
    db: Session = Depends(get_db),
) -> CrawlSocialSubmode:
    mode = _normalize_social_submode(value)
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, social_submode=mode, bootstrap_requested_at=datetime.utcnow())
        db.add(state)
    else:
        previous = state.social_submode
        state.social_submode = mode
        if previous != mode:
            state.bootstrap_requested_at = datetime.utcnow()
    db.commit()
    return CrawlSocialSubmode(mode=mode)


@router.get("/crawl/lead_submode")
def crawl_lead_submode(db: Session = Depends(get_db)) -> dict:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    mode = _normalize_lead_submode(state.social_submode if state else None)
    return {"mode": mode}


@router.post("/admin/crawl/lead_submode")
def admin_crawl_lead_submode(
    value: str = Query("b2b"),
    db: Session = Depends(get_db),
) -> dict:
    mode = _normalize_lead_submode(value)
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, social_submode=mode)
        db.add(state)
    else:
        state.social_submode = mode
    db.commit()
    return {"mode": mode}


@router.post("/admin/crawl/seed_platforms", response_model=CrawlSeedPlatforms)
def admin_crawl_seed_platforms(
    payload: CrawlSeedPlatformsUpdate = Body(default_factory=CrawlSeedPlatformsUpdate),
    db: Session = Depends(get_db),
) -> CrawlSeedPlatforms:
    platforms = _normalize_seed_platforms(payload.platforms)
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    next_value = platforms or None
    if state is None:
        state = CrawlerState(
            id=1,
            seed_platforms=next_value,
            bootstrap_requested_at=datetime.utcnow(),
        )
        db.add(state)
    else:
        previous = _normalize_seed_platforms(state.seed_platforms)
        state.seed_platforms = next_value
        if previous != platforms:
            state.bootstrap_requested_at = datetime.utcnow()
    db.commit()
    effective = platforms or list(SOCIAL_PLATFORMS)
    return CrawlSeedPlatforms(platforms=effective, available=list(SOCIAL_PLATFORMS))


@router.post("/admin/crawl/compliance", response_model=CrawlComplianceMode)
def admin_crawl_compliance(
    value: str = Query("compliance_first"),
    db: Session = Depends(get_db),
) -> CrawlComplianceMode:
    mode = _normalize_compliance_mode(value)
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, compliance_mode=mode, bootstrap_requested_at=datetime.utcnow())
        db.add(state)
    else:
        previous = state.compliance_mode
        state.compliance_mode = mode
        if previous != mode:
            state.bootstrap_requested_at = datetime.utcnow()
    db.commit()
    return CrawlComplianceMode(mode=mode)


@router.get("/settings/annotation-ai", response_model=AnnotationAiSettingsOut)
def get_annotation_ai_settings(db: Session = Depends(get_db)) -> AnnotationAiSettingsOut:
    settings = get_annotation_settings(db)
    return _annotation_ai_settings_out(settings)


@router.post("/settings/annotation-ai", response_model=AnnotationAiSettingsOut)
def update_annotation_ai_settings(
    payload: AnnotationAiSettingsIn,
    db: Session = Depends(get_db),
) -> AnnotationAiSettingsOut:
    try:
        settings = save_annotation_settings(
            db,
            categories=payload.categories,
            active_model_key=payload.active_model_key,
            profiles={
                key: {
                    "base_url": profile.base_url,
                    "model_name": profile.model_name,
                    "timeout_seconds": profile.timeout_seconds,
                }
                for key, profile in payload.profiles.items()
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _annotation_ai_settings_out(settings)


@router.get("/settings/x-auth")
def x_auth_status(db: Session = Depends(get_db)) -> dict:
    return {
        "storage_state": has_secret(db, X_STORAGE_STATE_KEY),
        "cookie_header": has_secret(db, X_COOKIE_HEADER_KEY),
    }


@router.post("/settings/x-auth")
def x_auth_update(
    payload: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
) -> dict:
    storage_state_json = payload.get("storage_state_json") if isinstance(payload, dict) else None
    cookie_header = payload.get("cookie_header") if isinstance(payload, dict) else None
    updated = False
    if storage_state_json is not None:
        if storage_state_json.strip():
            set_secret(db, X_STORAGE_STATE_KEY, storage_state_json)
            updated = True
        else:
            updated = clear_secret(db, X_STORAGE_STATE_KEY) or updated
    if cookie_header is not None:
        if cookie_header.strip():
            set_secret(db, X_COOKIE_HEADER_KEY, cookie_header)
            updated = True
        else:
            updated = clear_secret(db, X_COOKIE_HEADER_KEY) or updated
    if updated:
        _reset_social_auth_health(db, "x")
        db.commit()
    return {
        "storage_state": has_secret(db, X_STORAGE_STATE_KEY),
        "cookie_header": has_secret(db, X_COOKIE_HEADER_KEY),
    }


@router.get("/internal/x-auth")
def x_auth_internal(db: Session = Depends(get_db)) -> dict:
    return {
        "storage_state_json": get_secret(db, X_STORAGE_STATE_KEY),
        "cookie_header": get_secret(db, X_COOKIE_HEADER_KEY),
    }


@router.get("/settings/social-auth")
def social_auth_status(db: Session = Depends(get_db)) -> dict:
    payload: dict[str, dict[str, bool]] = {}
    for platform, (storage_key, cookie_key) in SOCIAL_AUTH_KEYS.items():
        payload[platform] = {
            "storage_state": has_secret(db, storage_key),
            "cookie_header": has_secret(db, cookie_key),
        }
    return payload


@router.post("/settings/social-auth")
def social_auth_update(
    payload: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
) -> dict:
    platform = payload.get("platform") if isinstance(payload, dict) else None
    keys = _social_auth_keys(platform)
    if keys is None:
        raise HTTPException(status_code=400, detail="Unsupported platform")
    storage_key, cookie_key = keys
    storage_state_json = payload.get("storage_state_json") if isinstance(payload, dict) else None
    cookie_header = payload.get("cookie_header") if isinstance(payload, dict) else None
    updated = False
    if storage_state_json is not None:
        if storage_state_json.strip():
            set_secret(db, storage_key, storage_state_json)
            updated = True
        else:
            updated = clear_secret(db, storage_key) or updated
    if cookie_header is not None:
        if cookie_header.strip():
            set_secret(db, cookie_key, cookie_header)
            updated = True
        else:
            updated = clear_secret(db, cookie_key) or updated
    if updated:
        _reset_social_auth_health(db, platform)
        db.commit()
    return {
        "platform": platform,
        "storage_state": has_secret(db, storage_key),
        "cookie_header": has_secret(db, cookie_key),
    }


@router.get("/internal/social-auth")
def social_auth_internal(db: Session = Depends(get_db)) -> dict:
    payload: dict[str, dict[str, str | None]] = {}
    for platform, (storage_key, cookie_key) in SOCIAL_AUTH_KEYS.items():
        payload[platform] = {
            "storage_state_json": get_secret(db, storage_key),
            "cookie_header": get_secret(db, cookie_key),
        }
    return payload


@router.get("/settings/social-auth/status")
def social_auth_status_view(db: Session = Depends(get_db)) -> dict:
    rows = db.execute(select(SocialAuthStatus)).scalars().all()
    by_platform = {row.platform: row for row in rows}
    payload: dict[str, dict[str, object | None]] = {}
    for platform in SOCIAL_AUTH_KEYS.keys():
        row = by_platform.get(platform)
        if row is None:
            payload[platform] = {
                "status": "unknown",
                "message": None,
                "last_checked_at": None,
                "last_ok_at": None,
            }
        else:
            payload[platform] = {
                "status": row.status,
                "message": row.message,
                "last_checked_at": row.last_checked_at,
                "last_ok_at": row.last_ok_at,
            }
    return payload


@router.post("/admin/social-auth/test")
def social_auth_test(
    platform: str = Query(...),
    db: Session = Depends(get_db),
) -> dict:
    normalized = _normalize_social_platform(platform)
    if normalized not in SOCIAL_AUTH_KEYS:
        raise HTTPException(status_code=400, detail="Unsupported platform")
    probe_url = _build_auth_probe_url(db, normalized)
    if not probe_url:
        raise HTTPException(status_code=400, detail="No probe url")
    row = _queue_frontier_url(db, probe_url, f"auth_test:{normalized}", priority=99)
    _reset_social_auth_health(db, normalized, message="test_queued")
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    if state is None:
        state = CrawlerState(id=1, control_status="RUN")
        db.add(state)
    else:
        state.control_status = "RUN"
    db.commit()
    return {"status": "queued", "platform": normalized, "url": row.url}


@router.post("/internal/social-auth/status")
def social_auth_status_update(
    payload: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
) -> dict:
    platform = payload.get("platform") if isinstance(payload, dict) else None
    status = payload.get("status") if isinstance(payload, dict) else None
    message = payload.get("message") if isinstance(payload, dict) else None
    if platform not in SOCIAL_AUTH_KEYS:
        raise HTTPException(status_code=400, detail="Unsupported platform")
    if status not in ("valid", "invalid", "unknown", "error"):
        status = "unknown"
    now = datetime.utcnow()
    row = db.scalar(select(SocialAuthStatus).where(SocialAuthStatus.platform == platform))
    if row is None:
        row = SocialAuthStatus(platform=platform, status=status)
        db.add(row)
    row.status = status
    row.message = message
    row.last_checked_at = now
    if status == "valid":
        row.last_ok_at = now
    db.commit()
    return {"platform": platform, "status": status, "last_checked_at": now.isoformat()}


@router.get("/internal/seed-keywords", response_model=list[SeedKeywordInternal])
def seed_keywords_internal(db: Session = Depends(get_db)) -> list[SeedKeywordInternal]:
    rows = db.execute(
        select(SeedKeyword).where(SeedKeyword.enabled.is_(True)).order_by(SeedKeyword.created_at.desc())
    ).scalars().all()
    return [
        SeedKeywordInternal(kind=row.kind, value=row.value, weight=row.weight)
        for row in rows
    ]


@router.get("/internal/seed-aliases", response_model=list[SeedAliasInternal])
def seed_aliases_internal(
    include_candidates: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[SeedAliasInternal]:
    query = select(SeedAlias)
    if include_candidates:
        query = query.where(or_(SeedAlias.enabled.is_(True), SeedAlias.is_candidate.is_(True)))
    else:
        query = query.where(SeedAlias.enabled.is_(True), SeedAlias.is_candidate.is_(False))
    rows = db.execute(query.order_by(SeedAlias.created_at.desc())).scalars().all()
    return [
        SeedAliasInternal(
            kind=row.kind,
            value=row.value,
            canonical=row.canonical,
            weight=row.weight,
            is_candidate=row.is_candidate,
        )
        for row in rows
    ]


@router.get("/internal/social-seed-based-urls", response_model=list[SeedBasedUrl])
def social_seed_based_urls_internal(
    limit_per_platform: int = Query(default=40, ge=1, le=200),
    include_aliases: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[SeedBasedUrl]:
    rows = db.execute(
        select(SeedKeyword).where(SeedKeyword.enabled.is_(True)).order_by(SeedKeyword.created_at.desc())
    ).scalars().all()
    persons: list[SeedTerm] = []
    orgs: list[SeedTerm] = []
    keys: list[SeedTerm] = []
    for row in rows:
        if row.kind == "person":
            persons.append(SeedTerm(value=row.value, weight=row.weight or 1))
        elif row.kind == "orga":
            orgs.append(SeedTerm(value=row.value, weight=row.weight or 1))
        elif row.kind == "key":
            keys.append(SeedTerm(value=row.value, weight=row.weight or 1))
    if include_aliases:
        alias_rows = db.execute(
            select(SeedAlias).where(
                SeedAlias.enabled.is_(True),
                SeedAlias.is_candidate.is_(False),
                SeedAlias.kind.in_(("person", "orga")),
            )
        ).scalars().all()
        for row in alias_rows:
            if row.kind == "person":
                persons.append(SeedTerm(value=row.value, weight=row.weight or 1))
            elif row.kind == "orga":
                orgs.append(SeedTerm(value=row.value, weight=row.weight or 1))
    urls = build_seed_based_urls(
        platforms=SOCIAL_PLATFORMS,
        persons=persons,
        orgs=orgs,
        keys=keys,
        max_queries_per_platform=limit_per_platform,
    )
    return [SeedBasedUrl(**item) for item in urls]


def _platform_for_domain(domain: str | None) -> str | None:
    if not domain:
        return None
    value = domain.lower().strip()
    mapping = {
        "x": ("x.com", "twitter.com"),
        "tiktok": ("tiktok.com",),
        "reddit": ("reddit.com", "old.reddit.com"),
        "instagram": ("instagram.com",),
        "facebook": ("facebook.com", "fb.com"),
        "linkedin": ("linkedin.com",),
        "youtube": ("youtube.com", "youtu.be"),
    }
    for platform, suffixes in mapping.items():
        for suffix in suffixes:
            if value == suffix or value.endswith(f".{suffix}"):
                return platform
    return None


@router.get("/alerts")
def alerts(db: Session = Depends(get_db)) -> dict:
    run_id = db.scalar(select(func.max(CrawlRun.id)))
    generated_at = datetime.utcnow()
    if run_id is None:
        return {"run_id": None, "generated_at": generated_at, "alerts": [], "platforms": {}}

    page_rows = db.execute(
        text(
            """
            SELECT domain, COUNT(*) AS count
            FROM pages
            WHERE crawl_id = :run_id
            GROUP BY domain
            """
        ),
        {"run_id": run_id},
    ).all()
    fetched_rows = db.execute(
        text(
            """
            SELECT domain, COUNT(*) AS count
            FROM frontier_urls
            WHERE crawl_id = :run_id AND status = 'FETCHED'
            GROUP BY domain
            """
        ),
        {"run_id": run_id},
    ).all()

    platform_stats: dict[str, dict[str, float]] = {}

    def bump(platform: str, key: str, count: int) -> None:
        stats = platform_stats.setdefault(platform, {"publications": 0.0, "fetched": 0.0, "yield": 0.0})
        stats[key] += float(count)

    for domain, count in page_rows:
        platform = _platform_for_domain(domain)
        if platform:
            bump(platform, "publications", int(count))
    for domain, count in fetched_rows:
        platform = _platform_for_domain(domain)
        if platform:
            bump(platform, "fetched", int(count))

    for stats in platform_stats.values():
        fetched = stats["fetched"]
        stats["yield"] = (stats["publications"] / fetched) if fetched > 0 else 0.0

    alerts_list: list[dict] = []
    for platform in ("x", "tiktok", "reddit"):
        stats = platform_stats.get(platform, {"publications": 0.0, "fetched": 0.0, "yield": 0.0})
        fetched = stats["fetched"]
        pubs = stats["publications"]
        if fetched > 0 and pubs == 0:
            alerts_list.append(
                {
                    "id": f"{platform}_no_publications",
                    "severity": "high",
                    "platform": platform,
                    "title": f"No publications detected for {platform.upper()}",
                    "detail": "The latest crawl fetched pages from this platform but extracted zero publications. "
                    "This usually means the reverse API changed, the platform blocked access, or the parser needs updates.",
                    "metrics": stats,
                }
            )
        elif fetched > 0 and stats["yield"] < 0.02:
            alerts_list.append(
                {
                    "id": f"{platform}_low_yield",
                    "severity": "medium",
                    "platform": platform,
                    "title": f"Low publication yield for {platform.upper()}",
                    "detail": "Publication yield is below 2% for the latest crawl. "
                    "This can indicate partial API changes or throttling.",
                    "metrics": stats,
                }
            )

    alerts_list.append(
        {
            "id": "reverse_api_risk",
            "severity": "info",
            "title": "Reverse API is brittle by nature",
            "detail": "Platforms frequently change internal APIs. Expect occasional breakage; monitor the alerts above.",
        }
    )

    return {
        "run_id": run_id,
        "generated_at": generated_at,
        "alerts": alerts_list,
        "platforms": platform_stats,
    }


@router.get("/crawl/status", response_model=CrawlStatus)
def crawl_status(db: Session = Depends(get_db)) -> CrawlStatus:
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    now = func.now()
    if state is None:
        running = False
        status = "IDLE"
    else:
        status = state.status
        if state.last_heartbeat is None:
            running = False
        else:
            # consider running if heartbeat within 30 seconds
            delta = (
                db.execute(
                    select(
                        func.extract("epoch", now) - func.extract("epoch", state.last_heartbeat)
                    )
                ).scalar()
                or 0
            )
            running = status == "RUNNING" and delta < 30

    run_id = state.current_run_id if state else None

    def _frontier_count(*extra_filters):
        q = select(func.count()).select_from(FrontierUrl)
        if run_id is not None:
            q = q.where(FrontierUrl.crawl_id == run_id)
        for f in extra_filters:
            q = q.where(f)
        return db.scalar(q) or 0

    total = _frontier_count()
    fetched = _frontier_count(FrontierUrl.status == "FETCHED")
    blocked = _frontier_count(FrontierUrl.status == "BLOCKED_ROBOTS")
    error = _frontier_count(FrontierUrl.status == "ERROR")
    skipped = _frontier_count(FrontierUrl.status == "SKIPPED_MODE")
    new = _frontier_count(FrontierUrl.status == "NEW")

    pages_q = select(func.count()).select_from(Page)
    if run_id is not None:
        pages_q = pages_q.where(Page.crawl_id == run_id)
    pages = db.scalar(pages_q) or 0

    completed = fetched + blocked + error + skipped
    progress = round((completed / total), 4) if total else 0.0

    return CrawlStatus(
        running=bool(running),
        status=status,
        started_at=state.started_at if state else None,
        last_url=state.last_url if state else None,
        last_domain=state.last_domain if state else None,
        last_status=state.last_status if state else None,
        last_http_status=state.last_http_status if state else None,
        last_message=state.last_message if state else None,
        last_heartbeat=state.last_heartbeat if state else None,
        current_run_id=state.current_run_id if state else None,
        counts={
            "discovered": total,
            "completed": completed,
            "new": new,
            "fetched": fetched,
            "blocked": blocked,
            "error": error,
            "skipped": skipped,
            "pages": pages,
        },
        progress=progress,
    )


@router.get("/crawl/logs", response_model=list[CrawlLogEntry])
def crawl_logs(limit: int = Query(default=25, ge=1, le=200), db: Session = Depends(get_db)) -> list[CrawlLogEntry]:
    rows = (
        db.execute(
            select(CrawlerLog)
            .order_by(CrawlerLog.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        CrawlLogEntry(
            created_at=row.created_at,
            url=row.url,
            domain=row.domain,
            status=row.status,
            message=row.message,
            crawl_id=row.crawl_id,
        )
        for row in rows
    ]


@router.get("/admin/social-seeds", response_model=list[SocialSeedOut])
def list_social_seeds(db: Session = Depends(get_db)) -> list[SocialSeedOut]:
    rows = db.execute(select(SocialSeed).order_by(SocialSeed.created_at.desc())).scalars().all()
    return [
        SocialSeedOut(
            id=row.id,
            url=row.url,
            platform=row.platform,
            priority=row.priority,
            enabled=row.enabled,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/social-seeds", response_model=SocialSeedOut)
def create_social_seed(payload: SocialSeedIn, db: Session = Depends(get_db)) -> SocialSeedOut:
    existing = db.scalar(select(SocialSeed).where(SocialSeed.url == payload.url))
    if existing:
        raise HTTPException(status_code=409, detail="Seed already exists")
    row = SocialSeed(
        url=payload.url.strip(),
        platform=payload.platform.strip().lower() if payload.platform else None,
        priority=payload.priority,
        enabled=payload.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SocialSeedOut(
        id=row.id,
        url=row.url,
        platform=row.platform,
        priority=row.priority,
        enabled=row.enabled,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.put("/admin/social-seeds/{seed_id}", response_model=SocialSeedOut)
def update_social_seed(
    seed_id: int,
    payload: SocialSeedIn,
    db: Session = Depends(get_db),
) -> SocialSeedOut:
    row = db.scalar(select(SocialSeed).where(SocialSeed.id == seed_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Seed not found")
    if payload.url.strip() != row.url:
        duplicate = db.scalar(select(SocialSeed).where(SocialSeed.url == payload.url.strip()))
        if duplicate:
            raise HTTPException(status_code=409, detail="Seed already exists")
    row.url = payload.url.strip()
    row.platform = payload.platform.strip().lower() if payload.platform else None
    row.priority = payload.priority
    row.enabled = payload.enabled
    db.commit()
    db.refresh(row)
    return SocialSeedOut(
        id=row.id,
        url=row.url,
        platform=row.platform,
        priority=row.priority,
        enabled=row.enabled,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/social-seeds/{seed_id}")
def delete_social_seed(seed_id: int, db: Session = Depends(get_db)) -> dict:
    row = db.scalar(select(SocialSeed).where(SocialSeed.id == seed_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Seed not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/admin/seed-keywords", response_model=list[SeedKeywordOut])
def list_seed_keywords(db: Session = Depends(get_db)) -> list[SeedKeywordOut]:
    rows = db.execute(select(SeedKeyword).order_by(SeedKeyword.created_at.desc())).scalars().all()
    return [
        SeedKeywordOut(
            id=row.id,
            kind=row.kind,
            value=row.value,
            enabled=row.enabled,
            weight=row.weight,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/seed-keywords", response_model=SeedKeywordOut)
def create_seed_keyword(payload: SeedKeywordIn, db: Session = Depends(get_db)) -> SeedKeywordOut:
    kind = _normalize_seed_kind(payload.kind)
    if not kind:
        raise HTTPException(status_code=400, detail="Invalid seed keyword kind")
    value = payload.value.strip()
    if not value:
        raise HTTPException(status_code=400, detail="Seed keyword value is required")
    existing = db.scalar(
        select(SeedKeyword).where(
            SeedKeyword.kind == kind,
            func.lower(SeedKeyword.value) == value.lower(),
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Seed keyword already exists")
    row = SeedKeyword(
        kind=kind,
        value=value,
        enabled=payload.enabled,
        weight=payload.weight,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SeedKeywordOut(
        id=row.id,
        kind=row.kind,
        value=row.value,
        enabled=row.enabled,
        weight=row.weight,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.put("/admin/seed-keywords/{keyword_id}", response_model=SeedKeywordOut)
def update_seed_keyword(
    keyword_id: int,
    payload: SeedKeywordIn,
    db: Session = Depends(get_db),
) -> SeedKeywordOut:
    row = db.scalar(select(SeedKeyword).where(SeedKeyword.id == keyword_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Seed keyword not found")
    kind = _normalize_seed_kind(payload.kind)
    if not kind:
        raise HTTPException(status_code=400, detail="Invalid seed keyword kind")
    value = payload.value.strip()
    if not value:
        raise HTTPException(status_code=400, detail="Seed keyword value is required")
    if kind != row.kind or value.lower() != row.value.lower():
        duplicate = db.scalar(
            select(SeedKeyword).where(
                SeedKeyword.kind == kind,
                func.lower(SeedKeyword.value) == value.lower(),
            )
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="Seed keyword already exists")
    row.kind = kind
    row.value = value
    row.enabled = payload.enabled
    row.weight = payload.weight
    db.commit()
    db.refresh(row)
    return SeedKeywordOut(
        id=row.id,
        kind=row.kind,
        value=row.value,
        enabled=row.enabled,
        weight=row.weight,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/seed-keywords/{keyword_id}")
def delete_seed_keyword(keyword_id: int, db: Session = Depends(get_db)) -> dict:
    row = db.scalar(select(SeedKeyword).where(SeedKeyword.id == keyword_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Seed keyword not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/admin/seed-aliases", response_model=list[SeedAliasOut])
def list_seed_aliases(
    kind: Optional[str] = Query(default=None),
    candidates: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
) -> list[SeedAliasOut]:
    query = select(SeedAlias)
    if kind:
        normalized = _normalize_seed_kind(kind)
        if not normalized:
            raise HTTPException(status_code=400, detail="Invalid alias kind")
        query = query.where(SeedAlias.kind == normalized)
    if candidates is not None:
        query = query.where(SeedAlias.is_candidate.is_(bool(candidates)))
    rows = db.execute(query.order_by(SeedAlias.created_at.desc())).scalars().all()
    return [
        SeedAliasOut(
            id=row.id,
            kind=row.kind,
            value=row.value,
            canonical=row.canonical,
            enabled=row.enabled,
            weight=row.weight,
            is_candidate=row.is_candidate,
            source=row.source,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/seed-aliases", response_model=SeedAliasOut)
def create_seed_alias(payload: SeedAliasIn, db: Session = Depends(get_db)) -> SeedAliasOut:
    kind = _normalize_seed_kind(payload.kind)
    if kind not in ("person", "orga"):
        raise HTTPException(status_code=400, detail="Alias kind must be person or orga")
    value = payload.value.strip()
    if not value:
        raise HTTPException(status_code=400, detail="Alias value is required")
    value_norm = _seed_value_norm(value)
    existing = db.scalar(
        select(SeedAlias).where(
            SeedAlias.kind == kind,
            SeedAlias.value_norm == value_norm,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Alias already exists")
    canonical = payload.canonical.strip() if payload.canonical else None
    row = SeedAlias(
        kind=kind,
        value=value,
        value_norm=value_norm,
        canonical=canonical,
        enabled=payload.enabled,
        weight=payload.weight,
        is_candidate=payload.is_candidate,
        source=payload.source or ("auto" if payload.is_candidate else "manual"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SeedAliasOut(
        id=row.id,
        kind=row.kind,
        value=row.value,
        canonical=row.canonical,
        enabled=row.enabled,
        weight=row.weight,
        is_candidate=row.is_candidate,
        source=row.source,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.put("/admin/seed-aliases/{alias_id}", response_model=SeedAliasOut)
def update_seed_alias(
    alias_id: int,
    payload: SeedAliasIn,
    db: Session = Depends(get_db),
) -> SeedAliasOut:
    row = db.scalar(select(SeedAlias).where(SeedAlias.id == alias_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Alias not found")
    kind = _normalize_seed_kind(payload.kind)
    if kind not in ("person", "orga"):
        raise HTTPException(status_code=400, detail="Alias kind must be person or orga")
    value = payload.value.strip()
    if not value:
        raise HTTPException(status_code=400, detail="Alias value is required")
    value_norm = _seed_value_norm(value)
    if kind != row.kind or value_norm != row.value_norm:
        duplicate = db.scalar(
            select(SeedAlias).where(
                SeedAlias.kind == kind,
                SeedAlias.value_norm == value_norm,
            )
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="Alias already exists")
    row.kind = kind
    row.value = value
    row.value_norm = value_norm
    row.canonical = payload.canonical.strip() if payload.canonical else None
    row.enabled = payload.enabled
    row.weight = payload.weight
    row.is_candidate = payload.is_candidate
    row.source = payload.source or row.source
    db.commit()
    db.refresh(row)
    return SeedAliasOut(
        id=row.id,
        kind=row.kind,
        value=row.value,
        canonical=row.canonical,
        enabled=row.enabled,
        weight=row.weight,
        is_candidate=row.is_candidate,
        source=row.source,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/seed-aliases/{alias_id}")
def delete_seed_alias(alias_id: int, db: Session = Depends(get_db)) -> dict:
    row = db.scalar(select(SeedAlias).where(SeedAlias.id == alias_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Alias not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/settings/urlhaus", response_model=SecretStatus)
def get_urlhaus_status(db: Session = Depends(get_db)) -> SecretStatus:
    return SecretStatus(configured=has_secret(db, "urlhaus_auth_key"))


@router.post("/settings/urlhaus", response_model=SecretStatus)
def set_urlhaus_key(payload: UrlhausKeyIn, db: Session = Depends(get_db)) -> SecretStatus:
    try:
        set_secret(db, "urlhaus_auth_key", payload.auth_key.strip())
        db.commit()
    except CryptoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SecretStatus(configured=True)


@router.get("/settings/serpapi", response_model=SecretStatus)
def get_serpapi_status(db: Session = Depends(get_db)) -> SecretStatus:
    return SecretStatus(configured=has_secret(db, "SERPAPI_KEY"))


@router.post("/settings/serpapi", response_model=SecretStatus)
def set_serpapi_key(payload: SerpapiKeyIn, db: Session = Depends(get_db)) -> SecretStatus:
    try:
        set_secret(db, "SERPAPI_KEY", payload.api_key.strip())
        db.commit()
    except CryptoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SecretStatus(configured=True)


# ---------------------------------------------------------------------------
# Extraction settings
# ---------------------------------------------------------------------------

def _get_or_create_extraction_settings(db: Session) -> ExtractionSettings:
    row = db.scalar(select(ExtractionSettings).limit(1))
    if row is None:
        row = ExtractionSettings()
        db.add(row)
        db.flush()
    return row


@router.get("/settings/extraction")
def get_extraction_settings(db: Session = Depends(get_db)) -> dict:
    row = _get_or_create_extraction_settings(db)
    return {
        "extract_date": row.extract_date,
        "extract_author": row.extract_author,
        "extract_comments": row.extract_comments,
        "max_comments_per_page": row.max_comments_per_page,
    }


@router.post("/settings/extraction")
def update_extraction_settings(
    payload: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
) -> dict:
    row = _get_or_create_extraction_settings(db)
    if "extract_date" in payload:
        row.extract_date = bool(payload["extract_date"])
    if "extract_author" in payload:
        row.extract_author = bool(payload["extract_author"])
    if "extract_comments" in payload:
        row.extract_comments = bool(payload["extract_comments"])
    if "max_comments_per_page" in payload:
        val = int(payload["max_comments_per_page"])
        row.max_comments_per_page = max(1, min(200, val))
    db.commit()
    return {
        "extract_date": row.extract_date,
        "extract_author": row.extract_author,
        "extract_comments": row.extract_comments,
        "max_comments_per_page": row.max_comments_per_page,
    }


@router.get("/internal/extraction-settings")
def get_extraction_settings_internal(db: Session = Depends(get_db)) -> dict:
    row = _get_or_create_extraction_settings(db)
    db.commit()
    return {
        "extract_date": row.extract_date,
        "extract_author": row.extract_author,
        "extract_comments": row.extract_comments,
        "max_comments_per_page": row.max_comments_per_page,
    }


# ---------------------------------------------------------------------------
# Comments endpoints
# ---------------------------------------------------------------------------

@router.get("/pages/{url_hash}/comments")
def get_page_comments(
    url_hash: str,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    rows = db.scalars(
        select(PageComment)
        .where(PageComment.page_url_hash == url_hash)
        .order_by(PageComment.score.desc().nullslast(), PageComment.published_at.asc())
        .offset(offset)
        .limit(limit)
    ).all()
    total = db.scalar(
        select(func.count()).select_from(PageComment).where(PageComment.page_url_hash == url_hash)
    ) or 0
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "comments": [
            {
                "id": r.id,
                "comment_id": r.comment_id,
                "parent_comment_id": r.parent_comment_id,
                "author": r.author,
                "text": r.text,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "score": r.score,
                "platform": r.platform,
            }
            for r in rows
        ],
    }


@router.post("/internal/page-comments")
def upsert_page_comments(
    payload: dict = Body(default_factory=dict),
    db: Session = Depends(get_db),
) -> dict:
    """Bulk-upsert comments from the crawler worker."""
    comments = payload.get("comments") or []
    inserted = 0
    for c in comments:
        if not isinstance(c, dict):
            continue
        page_url_hash = str(c.get("page_url_hash") or "").strip()
        comment_id = str(c.get("comment_id") or "").strip()
        if not page_url_hash or not comment_id:
            continue
        existing = db.scalar(
            select(PageComment).where(
                PageComment.page_url_hash == page_url_hash,
                PageComment.comment_id == comment_id,
            )
        )
        if existing:
            continue
        pub_at = None
        if c.get("published_at"):
            try:
                pub_at = datetime.fromisoformat(str(c["published_at"]).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass
        row = PageComment(
            page_url_hash=page_url_hash,
            page_url=str(c.get("page_url") or ""),
            platform=c.get("platform"),
            comment_id=comment_id,
            parent_comment_id=c.get("parent_comment_id"),
            author=c.get("author"),
            text=c.get("text"),
            published_at=pub_at,
            score=c.get("score"),
            crawl_id=c.get("crawl_id"),
        )
        db.add(row)
        inserted += 1
    db.commit()
    return {"inserted": inserted}
