from __future__ import annotations

import argparse
import os
from datetime import datetime

from sqlalchemy import select
import httpx
from sqlalchemy.orm import Session

from app.db.models import Domain, FrontierUrl, Page, SocialSeed
from app.db.init import init_db
from app.db.session import SessionLocal
from app.feeds.phishtank import fetch_online_valid
from app.feeds.openphish import fetch_feed as fetch_openphish
from app.feeds.certsi import fetch_feed as fetch_certsi
from app.feeds.urlhaus import fetch_recent
from app.feeds.social import (
    DEFAULT_SOCIAL_KEYWORDS,
    SOCIAL_PLATFORMS,
    SocialSeed as SocialSeedItem,
    build_social_seeds,
    guess_platform,
    parse_csv,
    parse_platform_priorities,
)
from app.settings.secrets import get_secret
from app.utils.url import canonicalize_url, get_domain, get_registrable_domain, url_hash


def upsert_frontier(
    db: Session,
    url: str,
    source: str,
    priority: int,
    discovered_at: datetime | None = None,
) -> FrontierUrl:
    canon = canonicalize_url(url)
    hashed = url_hash(canon)
    cache = db.info.setdefault("frontier_cache", {})
    row = cache.get(hashed)
    if row is None:
        row = db.scalar(select(FrontierUrl).where(FrontierUrl.url_hash == hashed))
        if row is not None:
            cache[hashed] = row
    domain = get_domain(canon)
    registrable = get_registrable_domain(domain)
    if row:
        if source not in (row.sources or []):
            row.sources = (row.sources or []) + [source]
        row.last_seen_at = datetime.utcnow()
        return row

    row = FrontierUrl(
        url=canon,
        url_hash=hashed,
        domain=domain,
        registrable_domain=registrable,
        source=source,
        sources=[source],
        priority=priority,
        depth=0,
        discovered_at=discovered_at or datetime.utcnow(),
        status="NEW",
    )
    db.add(row)
    cache[hashed] = row
    return row


def upsert_page(
    db: Session,
    url: str,
    source: str,
    risk_score: int,
    risk_reasons: list[str],
    title: str | None = None,
    snippet: str | None = None,
) -> tuple[Page, bool]:
    canon = canonicalize_url(url)
    hashed = url_hash(canon)
    cache = db.info.setdefault("page_cache", {})
    row = cache.get(hashed)
    if row is None:
        row = db.scalar(select(Page).where(Page.url_hash == hashed))
        if row is not None:
            cache[hashed] = row
    domain = get_domain(canon)
    registrable = get_registrable_domain(domain)

    created = False
    if row is None:
        row = Page(
            url=canon,
            url_hash=hashed,
            final_url=canon,
            domain=domain,
            registrable_domain=registrable,
            title=title,
            snippet=snippet,
            risk_score=risk_score,
            risk_reasons=risk_reasons,
            source=source,
            sources=[source],
        )
        db.add(row)
        cache[hashed] = row
        created = True
    else:
        if source and source not in (row.sources or []):
            row.sources = (row.sources or []) + [source]
        if row.risk_score is None:
            row.risk_score = risk_score
        if row.risk_reasons is None or not row.risk_reasons:
            row.risk_reasons = risk_reasons
        if not row.title and title:
            row.title = title
        if not row.snippet and snippet:
            row.snippet = snippet
        if row.source is None:
            row.source = source
    return row, created


def touch_domain(db: Session, registrable_domain: str, risk_score: int, created_page: bool) -> None:
    if not registrable_domain:
        return
    cache = db.info.setdefault("domain_cache", {})
    row = cache.get(registrable_domain)
    if row is None:
        row = db.scalar(select(Domain).where(Domain.registrable_domain == registrable_domain))
        if row is not None:
            cache[registrable_domain] = row
    now = datetime.utcnow()
    if row is None:
        row = Domain(
            registrable_domain=registrable_domain,
            first_seen_at=now,
            last_seen_at=now,
            risk_score_domain=risk_score,
            pages_count=1 if created_page else 0,
            unique_urls_count=1 if created_page else 0,
        )
        db.add(row)
        cache[registrable_domain] = row
        return

    row.last_seen_at = now
    if created_page:
        row.pages_count += 1
        row.unique_urls_count += 1
    if row.risk_score_domain is None:
        row.risk_score_domain = risk_score
    else:
        row.risk_score_domain = max(row.risk_score_domain, risk_score)


def ingest_urlhaus(
    db: Session, limit: int, user_agent: str | None = None, auth_key: str | None = None
) -> int:
    rows = fetch_recent(limit=limit, user_agent=user_agent, auth_key=auth_key)
    ingested = 0
    for item in rows:
        url = item.get("url")
        if not url:
            continue
        threat = item.get("threat") or "unknown"
        tags = item.get("tags") or ""
        status = item.get("url_status") or "unknown"
        snippet = f"URLhaus feed: {threat}. Status: {status}. Tags: {tags}".strip()
        risk_score = 85
        risk_reasons = ["Seeded from URLhaus feed", f"Threat: {threat}"]

        frontier = upsert_frontier(db, url, "urlhaus", priority=90)
        page, created = upsert_page(
            db,
            url,
            "urlhaus",
            risk_score=risk_score,
            risk_reasons=risk_reasons,
            title=None,
            snippet=snippet,
        )
        touch_domain(db, page.registrable_domain or frontier.registrable_domain, risk_score, created)
        ingested += 1
    return ingested


def ingest_phishtank(db: Session, limit: int, api_key: str, user_agent: str) -> int:
    rows = fetch_online_valid(api_key=api_key, user_agent=user_agent, limit=limit)
    ingested = 0
    for item in rows:
        url = item.get("url")
        if not url:
            continue
        phish_id = item.get("phish_id")
        snippet = f"PhishTank verified phishing. phish_id={phish_id}"
        risk_score = 90
        risk_reasons = ["Seeded from PhishTank feed", "Verified phishing report"]

        frontier = upsert_frontier(db, url, "phishtank", priority=95)
        page, created = upsert_page(
            db,
            url,
            "phishtank",
            risk_score=risk_score,
            risk_reasons=risk_reasons,
            title=None,
            snippet=snippet,
        )
        touch_domain(db, page.registrable_domain or frontier.registrable_domain, risk_score, created)
        ingested += 1
    return ingested


def ingest_social(
    db: Session,
    *,
    platforms: list[str],
    keywords: list[str],
    include_defaults: bool,
    seed_file: str | None,
    limit: int,
    priorities: dict[str, int],
) -> int:
    seeds = build_social_seeds(
        platforms=platforms,
        keywords=keywords,
        include_defaults=include_defaults,
        seed_file=seed_file,
    )
    priority_overrides: dict[str, int] = {}
    db_seeds = db.execute(select(SocialSeed).where(SocialSeed.enabled.is_(True))).scalars().all()
    for row in db_seeds:
        if not row.url:
            continue
        platform = row.platform or guess_platform(row.url) or ""
        if platform and platform not in platforms:
            continue
        seeds.append(SocialSeedItem(url=row.url, platform=platform))
        if row.priority is not None:
            priority_overrides[row.url] = row.priority

    deduped: list[SocialSeedItem] = []
    seen: set[str] = set()
    for seed in seeds:
        if seed.url in seen:
            continue
        seen.add(seed.url)
        deduped.append(seed)
    seeds = deduped
    if limit > 0:
        seeds = seeds[:limit]
    ingested = 0
    for seed in seeds:
        priority = priority_overrides.get(seed.url, priorities.get(seed.platform, 60))
        source = f"social:{seed.platform}"
        upsert_frontier(db, seed.url, source, priority=priority)
        ingested += 1
    return ingested


def ingest_openphish(db: Session, limit: int, user_agent: str) -> int:
    rows = fetch_openphish(limit=limit if limit > 0 else None, user_agent=user_agent)
    ingested = 0
    for url in rows:
        snippet = "OpenPhish community feed"
        risk_score = 90
        risk_reasons = ["Seeded from OpenPhish feed", "Phishing indicator"]

        frontier = upsert_frontier(db, url, "openphish", priority=95)
        page, created = upsert_page(
            db,
            url,
            "openphish",
            risk_score=risk_score,
            risk_reasons=risk_reasons,
            title=None,
            snippet=snippet,
        )
        touch_domain(db, page.registrable_domain or frontier.registrable_domain, risk_score, created)
        ingested += 1
    return ingested


def ingest_certsi(db: Session, limit: int, list_name: str, user_agent: str) -> int:
    rows = fetch_certsi(list_name=list_name, limit=limit if limit > 0 else None, user_agent=user_agent)
    ingested = 0
    for url in rows:
        snippet = f"CERT.si phishing list ({list_name})"
        risk_score = 90
        risk_reasons = ["Seeded from CERT.si feed", "Phishing indicator"]

        frontier = upsert_frontier(db, url, "certsi", priority=95)
        page, created = upsert_page(
            db,
            url,
            "certsi",
            risk_score=risk_score,
            risk_reasons=risk_reasons,
            title=None,
            snippet=snippet,
        )
        touch_domain(db, page.registrable_domain or frontier.registrable_domain, risk_score, created)
        ingested += 1
    return ingested


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest feeds into ScamScope")
    parser.add_argument(
        "--source",
        choices=["urlhaus", "openphish", "certsi", "phishtank", "social", "all"],
        default="urlhaus",
    )
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--certsi-list", choices=["all", "last"], default="all")
    parser.add_argument("--user-agent", dest="user_agent", default=os.getenv("FEED_USER_AGENT"))
    parser.add_argument(
        "--social-platforms",
        default=",".join(SOCIAL_PLATFORMS),
        help="Comma-separated platforms for social seeding",
    )
    parser.add_argument(
        "--social-keywords",
        default=",".join(DEFAULT_SOCIAL_KEYWORDS),
        help="Comma-separated keywords for social search seeds",
    )
    parser.add_argument("--social-seeds-file", default=None, help="Optional file of seed URLs")
    parser.add_argument(
        "--social-no-defaults",
        action="store_true",
        help="Disable built-in social seeds (only use seeds file)",
    )
    parser.add_argument(
        "--social-priorities",
        default="",
        help="Override platform priorities like x=85,instagram=82",
    )
    args = parser.parse_args()

    user_agent = args.user_agent or "ScamScopeBot/0.1 (+contact)"
    urlhaus_key = os.getenv("URLHAUS_AUTH_KEY", "")
    api_key = os.getenv("PHISHTANK_API_KEY", "")
    phish_user_agent = os.getenv("PHISHTANK_USER_AGENT", user_agent)

    init_db()
    db = SessionLocal()
    if not urlhaus_key:
        stored_key = get_secret(db, "urlhaus_auth_key")
        urlhaus_key = stored_key or ""
    try:
        total = 0
        if args.source in ("urlhaus", "all"):
            if not urlhaus_key:
                print(
                    "URLHAUS_AUTH_KEY is not set (or stored). Use the Settings page or set the env var to enable ingestion."
                )
            else:
                try:
                    total += ingest_urlhaus(
                        db, args.limit, user_agent=user_agent, auth_key=urlhaus_key
                    )
                except httpx.HTTPStatusError as exc:
                    if exc.response is not None and exc.response.status_code == 401:
                        print(
                            "URLhaus returned 401. Check that URLHAUS_AUTH_KEY is valid."
                        )
                    else:
                        raise
        if args.source in ("openphish", "all"):
            total += ingest_openphish(db, args.limit, user_agent=user_agent)
        if args.source in ("certsi", "all"):
            total += ingest_certsi(db, args.limit, args.certsi_list, user_agent=user_agent)
        if args.source in ("phishtank", "all"):
            if not api_key:
                print("PHISHTANK_API_KEY is not set; skipping PhishTank ingestion.")
            else:
                total += ingest_phishtank(db, args.limit, api_key=api_key, user_agent=phish_user_agent)
        if args.source == "social":
            platforms = parse_csv(args.social_platforms, SOCIAL_PLATFORMS)
            keywords = parse_csv(args.social_keywords, DEFAULT_SOCIAL_KEYWORDS)
            priorities = parse_platform_priorities(args.social_priorities)
            total += ingest_social(
                db,
                platforms=platforms,
                keywords=keywords,
                include_defaults=not args.social_no_defaults,
                seed_file=args.social_seeds_file,
                limit=args.limit,
                priorities=priorities,
            )
        db.commit()
        print(f"Ingested {total} URLs.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
