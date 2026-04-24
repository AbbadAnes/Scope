"""Routes FastAPI — mode Lead Generator (/api/leads/*)."""
from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
import zipfile
from datetime import datetime
from typing import Any, Optional

import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models import (
    CrawlerState,
    FrontierUrl,
    LeadAngle,
    LeadB2B,
    LeadB2C,
    LeadDelta,
    LeadGeneratorSettings,
    LeadGroup,
    LeadRun,
    Page,
)
from app.utils.url import canonicalize_url, get_domain as _get_domain, get_registrable_domain, url_hash
from app.settings.secrets import get_secret

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class RunCreate(BaseModel):
    submode: str  # "b2b" | "b2c"
    niche: str
    country: Optional[str] = None
    target: int = 300
    score_min: int = 60
    segment: str = "all"


class LeadSettingsUpdate(BaseModel):
    score_min: Optional[int] = None
    delay_min: Optional[float] = None
    delay_max: Optional[float] = None
    rgpd_mode: Optional[str] = None
    sources_b2b: Optional[list[str]] = None
    sources_b2c: Optional[list[str]] = None


def _row_to_dict(obj: Any) -> dict:
    """Serialise un modèle SQLAlchemy en dict."""
    result = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        if isinstance(val, datetime):
            val = val.isoformat()
        result[col.name] = val
    return result


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


@router.post("/runs", status_code=201)
def create_run(body: RunCreate, db: Session = Depends(get_db)) -> dict:
    if body.submode not in ("b2b", "b2c"):
        raise HTTPException(status_code=422, detail="submode must be 'b2b' or 'b2c'")
    run = LeadRun(
        submode=body.submode,
        niche=body.niche,
        country=body.country,
        target=body.target,
        score_min=body.score_min,
        segment=body.segment,
        status="pending",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return _row_to_dict(run)


@router.get("/runs")
def list_runs(
    submode: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    q = select(LeadRun)
    if submode:
        q = q.where(LeadRun.submode == submode)
    if status:
        q = q.where(LeadRun.status == status)
    total = db.execute(select(LeadRun).where(*(
        [LeadRun.submode == submode] if submode else []
    ) + (
        [LeadRun.status == status] if status else []
    ))).scalars().all()
    q = q.order_by(LeadRun.created_at.desc()).offset((page - 1) * limit).limit(limit)
    rows = db.execute(q).scalars().all()
    return {"items": [_row_to_dict(r) for r in rows], "total": len(total), "page": page, "limit": limit}


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)) -> dict:
    run = db.get(LeadRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return _row_to_dict(run)


@router.delete("/runs/{run_id}")
def delete_run(run_id: int, db: Session = Depends(get_db)) -> Response:
    run = db.get(LeadRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    # cascade delete associated data manually (no FK cascade at ORM level)
    for model in (LeadDelta, LeadGroup, LeadB2B, LeadB2C):
        db.execute(__import__("sqlalchemy").delete(model).where(model.run_id == run_id))
    db.delete(run)
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Leads B2B
# ---------------------------------------------------------------------------


def _b2b_query(
    run_id: Optional[int],
    niche: Optional[str],
    score_min: Optional[int],
    has_ads: Optional[bool],
    email_status: Optional[str],
):
    q = select(LeadB2B)
    if run_id is not None:
        q = q.where(LeadB2B.run_id == run_id)
    if niche:
        q = q.where(LeadB2B.niche == niche)
    if score_min is not None:
        q = q.where(LeadB2B.score >= score_min)
    if has_ads is not None:
        q = q.where(LeadB2B.has_ads == has_ads)
    if email_status:
        q = q.where(LeadB2B.email_status == email_status)
    return q


@router.get("/b2b")
def list_b2b(
    run_id: Optional[int] = Query(None),
    niche: Optional[str] = Query(None),
    score_min: Optional[int] = Query(None),
    has_ads: Optional[bool] = Query(None),
    email_status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict:
    q = _b2b_query(run_id, niche, score_min, has_ads, email_status)
    all_rows = db.execute(q).scalars().all()
    total = len(all_rows)
    q = q.order_by(LeadB2B.score.desc()).offset((page - 1) * limit).limit(limit)
    rows = db.execute(q).scalars().all()
    return {"items": [_row_to_dict(r) for r in rows], "total": total, "page": page, "limit": limit}


@router.get("/b2b/export")
def export_b2b(
    run_id: Optional[int] = Query(None),
    niche: Optional[str] = Query(None),
    score_min: Optional[int] = Query(None),
    has_ads: Optional[bool] = Query(None),
    email_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    q = _b2b_query(run_id, niche, score_min, has_ads, email_status).order_by(LeadB2B.score.desc())
    rows = db.execute(q).scalars().all()
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=[c.name for c in LeadB2B.__table__.columns])
        writer.writeheader()
        for r in rows:
            writer.writerow(_row_to_dict(r))
    buf.seek(0)
    return StreamingResponse(iter([buf.read()]), media_type="text/csv",
                              headers={"Content-Disposition": "attachment; filename=leads_b2b.csv"})


@router.get("/b2b/{lead_id}")
def get_b2b(lead_id: int, db: Session = Depends(get_db)) -> dict:
    lead = db.get(LeadB2B, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    delta_rows = db.execute(select(LeadDelta).where(LeadDelta.lead_id_b2b == lead_id)).scalars().all()
    result = _row_to_dict(lead)
    result["delta_history"] = [_row_to_dict(d) for d in delta_rows]
    return result


@router.delete("/b2b/{lead_id}")
def delete_b2b(lead_id: int, db: Session = Depends(get_db)) -> Response:
    lead = db.get(LeadB2B, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    db.delete(lead)
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Leads B2C
# ---------------------------------------------------------------------------


def _b2c_query(
    run_id: Optional[int],
    niche: Optional[str],
    platform: Optional[str],
    score_min: Optional[int],
    rgpd_basis: Optional[str],
    email_status: Optional[str],
):
    q = select(LeadB2C)
    if run_id is not None:
        q = q.where(LeadB2C.run_id == run_id)
    if niche:
        q = q.where(LeadB2C.niche == niche)
    if platform:
        q = q.where(LeadB2C.platform == platform)
    if score_min is not None:
        q = q.where(LeadB2C.score >= score_min)
    if rgpd_basis:
        q = q.where(LeadB2C.rgpd_basis == rgpd_basis)
    if email_status:
        q = q.where(LeadB2C.email_status == email_status)
    return q


@router.get("/b2c")
def list_b2c(
    run_id: Optional[int] = Query(None),
    niche: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    score_min: Optional[int] = Query(None),
    rgpd_basis: Optional[str] = Query(None),
    email_status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict:
    q = _b2c_query(run_id, niche, platform, score_min, rgpd_basis, email_status)
    all_rows = db.execute(q).scalars().all()
    total = len(all_rows)
    q = q.order_by(LeadB2C.score.desc()).offset((page - 1) * limit).limit(limit)
    rows = db.execute(q).scalars().all()
    return {"items": [_row_to_dict(r) for r in rows], "total": total, "page": page, "limit": limit}


@router.get("/b2c/export")
def export_b2c(
    run_id: Optional[int] = Query(None),
    niche: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    score_min: Optional[int] = Query(None),
    rgpd_basis: Optional[str] = Query(None),
    email_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    q = _b2c_query(run_id, niche, platform, score_min, rgpd_basis, email_status).order_by(LeadB2C.score.desc())
    rows = db.execute(q).scalars().all()
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=[c.name for c in LeadB2C.__table__.columns])
        writer.writeheader()
        for r in rows:
            writer.writerow(_row_to_dict(r))
    buf.seek(0)
    return StreamingResponse(iter([buf.read()]), media_type="text/csv",
                              headers={"Content-Disposition": "attachment; filename=leads_b2c.csv"})


@router.get("/b2c/{lead_id}")
def get_b2c(lead_id: int, db: Session = Depends(get_db)) -> dict:
    lead = db.get(LeadB2C, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    delta_rows = db.execute(select(LeadDelta).where(LeadDelta.lead_id_b2c == lead_id)).scalars().all()
    result = _row_to_dict(lead)
    result["delta_history"] = [_row_to_dict(d) for d in delta_rows]
    return result


@router.delete("/b2c/{lead_id}")
def delete_b2c(lead_id: int, db: Session = Depends(get_db)) -> Response:
    lead = db.get(LeadB2C, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    db.delete(lead)
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Delta
# ---------------------------------------------------------------------------


@router.get("/delta")
def list_delta(
    run_id: Optional[int] = Query(None),
    submode: Optional[str] = Query(None),
    change_type: Optional[str] = Query(None),
    since: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict:
    q = select(LeadDelta)
    if run_id is not None:
        q = q.where(LeadDelta.run_id == run_id)
    if submode:
        q = q.where(LeadDelta.submode == submode)
    if change_type:
        q = q.where(LeadDelta.change_type == change_type)
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
            q = q.where(LeadDelta.detected_at >= since_dt)
        except ValueError:
            pass
    all_rows = db.execute(q).scalars().all()
    total = len(all_rows)
    q = q.order_by(LeadDelta.detected_at.desc()).offset((page - 1) * limit).limit(limit)
    rows = db.execute(q).scalars().all()
    return {"items": [_row_to_dict(r) for r in rows], "total": total, "page": page, "limit": limit}


@router.get("/delta/export")
def export_delta(
    run_id: Optional[int] = Query(None),
    submode: Optional[str] = Query(None),
    change_type: Optional[str] = Query(None),
    since: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    q = select(LeadDelta)
    if run_id is not None:
        q = q.where(LeadDelta.run_id == run_id)
    if submode:
        q = q.where(LeadDelta.submode == submode)
    if change_type:
        q = q.where(LeadDelta.change_type == change_type)
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
            q = q.where(LeadDelta.detected_at >= since_dt)
        except ValueError:
            pass
    rows = db.execute(q.order_by(LeadDelta.detected_at.desc())).scalars().all()
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=[c.name for c in LeadDelta.__table__.columns])
        writer.writeheader()
        for r in rows:
            writer.writerow(_row_to_dict(r))
    buf.seek(0)
    return StreamingResponse(iter([buf.read()]), media_type="text/csv",
                              headers={"Content-Disposition": "attachment; filename=leads_delta.csv"})


# ---------------------------------------------------------------------------
# Groups & Angles
# ---------------------------------------------------------------------------


@router.get("/groups")
def list_groups(
    run_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    q = select(LeadGroup)
    if run_id is not None:
        q = q.where(LeadGroup.run_id == run_id)
    rows = db.execute(q.order_by(LeadGroup.created_at.desc())).scalars().all()
    return {"items": [_row_to_dict(r) for r in rows]}


@router.get("/groups/{group_id}")
def get_group(group_id: int, db: Session = Depends(get_db)) -> dict:
    group = db.get(LeadGroup, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    angle = db.execute(select(LeadAngle).where(LeadAngle.group_id == group_id)).scalar_one_or_none()
    result = _row_to_dict(group)
    result["angle"] = _row_to_dict(angle) if angle else None
    return result


@router.post("/groups/{group_id}/angle", status_code=201)
def regenerate_angle(group_id: int, db: Session = Depends(get_db)) -> dict:
    group = db.get(LeadGroup, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    # Attempt to call Claude API if ANTHROPIC_KEY is set
    from app.settings.secrets import get_secret
    api_key = get_secret(db, "ANTHROPIC_KEY")

    raw_response: dict = {}
    context = opening_angle = visible_problem = email_subject = best_timing = None

    if api_key:
        try:
            import anthropic  # type: ignore
            client = anthropic.Anthropic(api_key=api_key)
            system_prompt = (
                "Tu es expert en prospection B2B pour agences marketing, "
                "fournisseurs e-commerce et éditeurs SaaS. "
                "Un angle = problème technique détectable + preuve visible + ouverture naturelle. "
                "Pas de généralités. Concis et actionnable."
                if group.submode == "b2b"
                else
                "Tu es expert en acquisition B2C et marketing de contenu. "
                "Un angle = désir ou douleur identifiable + preuve comportementale "
                "+ message qui résonne personnellement sans être intrusif. "
                "Pas de jargon B2B. Parle comme quelqu'un qui a remarqué quelque chose de pertinent."
            )
            user_msg = (
                f"Groupe : {group.label or group.group_key}\n"
                f"Signal principal : {group.main_signal or '-'}\n"
                f"Signaux secondaires : {json.dumps(group.secondary_signals or [])}\n"
                f"Nombre de leads : {group.lead_count or 0}\n"
                f"Score moyen : {group.avg_score or 0}\n\n"
                "Génère un angle d'approche au format JSON strict :\n"
                '{"context":"...","visible_problem":"...","opening_angle":"...","email_subject":"...","best_timing":"..."}'
            )
            message = client.messages.create(
                model="claude-opus-4-6",
                max_tokens=512,
                system=system_prompt,
                messages=[{"role": "user", "content": user_msg}],
            )
            text = message.content[0].text.strip()
            parsed = json.loads(text)
            context = parsed.get("context")
            visible_problem = parsed.get("visible_problem")
            opening_angle = parsed.get("opening_angle")
            email_subject = parsed.get("email_subject")
            best_timing = parsed.get("best_timing")
            raw_response = parsed
        except Exception as exc:
            raw_response = {"error": str(exc)}

    # Delete existing angle for this group then create new one
    existing = db.execute(select(LeadAngle).where(LeadAngle.group_id == group_id)).scalar_one_or_none()
    if existing:
        db.delete(existing)
        db.flush()

    angle = LeadAngle(
        group_id=group_id,
        context=context,
        visible_problem=visible_problem,
        opening_angle=opening_angle,
        email_subject=email_subject,
        best_timing=best_timing,
        raw_response=raw_response,
    )
    db.add(angle)
    db.commit()
    db.refresh(angle)
    return _row_to_dict(angle)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def _get_or_create_settings(db: Session) -> LeadGeneratorSettings:
    settings = db.execute(select(LeadGeneratorSettings)).scalar_one_or_none()
    if not settings:
        settings = LeadGeneratorSettings(
            score_min=60,
            delay_min=2.0,
            delay_max=5.0,
            rgpd_mode="strict",
            sources_b2b=["bing", "reddit", "appstore", "builtwith"],
            sources_b2c=["reddit", "pinterest", "amazon"],
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)) -> dict:
    return _row_to_dict(_get_or_create_settings(db))


@router.put("/settings")
def update_settings(body: LeadSettingsUpdate, db: Session = Depends(get_db)) -> dict:
    settings = _get_or_create_settings(db)
    if body.score_min is not None:
        settings.score_min = body.score_min
    if body.delay_min is not None:
        settings.delay_min = body.delay_min
    if body.delay_max is not None:
        settings.delay_max = body.delay_max
    if body.rgpd_mode is not None:
        if body.rgpd_mode not in ("strict", "permissive"):
            raise HTTPException(status_code=422, detail="rgpd_mode must be 'strict' or 'permissive'")
        settings.rgpd_mode = body.rgpd_mode
    if body.sources_b2b is not None:
        settings.sources_b2b = body.sources_b2b
    if body.sources_b2c is not None:
        settings.sources_b2c = body.sources_b2c
    db.commit()
    db.refresh(settings)
    return _row_to_dict(settings)


# ---------------------------------------------------------------------------
# Export package (ZIP)
# ---------------------------------------------------------------------------


@router.post("/runs/{run_id}/export-package", status_code=202)
def trigger_export_package(run_id: int, db: Session = Depends(get_db)) -> dict:
    run = db.get(LeadRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"run_id": run_id, "status": "ready"}


@router.get("/runs/{run_id}/export-package")
def download_export_package(run_id: int, db: Session = Depends(get_db)) -> StreamingResponse:
    run = db.get(LeadRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # leads_new.csv
        new_leads_buf = io.StringIO()
        if run.submode == "b2b":
            rows = db.execute(select(LeadB2B).where(LeadB2B.run_id == run_id, LeadB2B.delta_flag == "new")).scalars().all()
            if rows:
                w = csv.DictWriter(new_leads_buf, fieldnames=[c.name for c in LeadB2B.__table__.columns])
                w.writeheader()
                for r in rows:
                    w.writerow(_row_to_dict(r))
        else:
            rows = db.execute(select(LeadB2C).where(LeadB2C.run_id == run_id, LeadB2C.delta_flag == "new")).scalars().all()
            if rows:
                w = csv.DictWriter(new_leads_buf, fieldnames=[c.name for c in LeadB2C.__table__.columns])
                w.writeheader()
                for r in rows:
                    w.writerow(_row_to_dict(r))
        zf.writestr("leads_new.csv", new_leads_buf.getvalue())

        # leads_delta.csv
        delta_buf = io.StringIO()
        delta_rows = db.execute(select(LeadDelta).where(LeadDelta.run_id == run_id)).scalars().all()
        if delta_rows:
            w = csv.DictWriter(delta_buf, fieldnames=[c.name for c in LeadDelta.__table__.columns])
            w.writeheader()
            for r in delta_rows:
                w.writerow(_row_to_dict(r))
        zf.writestr("leads_delta.csv", delta_buf.getvalue())

        # per-group CSVs + angles.txt
        groups = db.execute(select(LeadGroup).where(LeadGroup.run_id == run_id)).scalars().all()
        angles_lines: list[str] = []
        for i, group in enumerate(groups, start=1):
            angle = db.execute(select(LeadAngle).where(LeadAngle.group_id == group.id)).scalar_one_or_none()
            if angle:
                angles_lines.append(
                    f"=== Groupe {i}: {group.label or group.group_key} ===\n"
                    f"Contexte: {angle.context or '-'}\n"
                    f"Problème visible: {angle.visible_problem or '-'}\n"
                    f"Angle d'ouverture: {angle.opening_angle or '-'}\n"
                    f"Objet email: {angle.email_subject or '-'}\n"
                    f"Meilleur moment: {angle.best_timing or '-'}\n"
                )
        zf.writestr("angles.txt", "\n".join(angles_lines))

        # rapport.txt
        rapport = (
            f"Rapport Lead Generator\n"
            f"Run #{run.id} — {run.submode.upper()} — {run.niche}\n"
            f"Statut: {run.status}\n"
            f"Leads trouvés: {run.leads_found} | Qualifiés: {run.leads_qualified}\n"
            f"Créé le: {run.created_at}\n"
        )
        zf.writestr("rapport.txt", rapport)

    buf.seek(0)
    filename = f"leads_run_{run_id}_{run.submode}_{run.niche}.zip"
    return StreamingResponse(
        iter([buf.read()]),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ---------------------------------------------------------------------------
# Crawl integration — démarrage et post-traitement
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.IGNORECASE
)
_SHOPIFY_INDICATORS = {
    "myshopify.com", "cdn.shopify.com", "shopify.css", "Shopify.theme",
    "/collections/", "/products/", "/cart",
}


def _serpapi_discover(niche: str, country: Optional[str], serpapi_key: str, submode: str) -> list[str]:
    """Appelle Serper.dev Google Search et extrait les URLs organiques."""
    country_code = country.lower()[:2] if country else "us"
    lang = "fr" if country_code == "fr" else "en"

    if submode == "b2b":
        queries = [
            f"site:myshopify.com {niche}",
            f"shopify store {niche}",
        ]
    else:  # b2c — sources variées pour maximiser les emails
        queries = [
            # ── Profils agrégateurs (email souvent visible) ──
            f"site:linktr.ee {niche}",
            f"site:beacons.ai {niche}",
            f"site:bio.site {niche}",
            f"site:about.me {niche} fitness",
            # ── Coaches & personal trainers (contact pages) ──
            f"coach {niche} \"contactez-moi\" email" if lang == "fr" else f"{niche} coach \"contact me\" email",
            f"personal trainer {niche} \"contact\" email",
            f"coach sportif {niche} site:.fr" if lang == "fr" else f"fitness coach {niche} contact page",
            # ── Blogs perso fitness (pages about/contact) ──
            f"blog {niche} fitness \"contact\" email site:wordpress.com",
            f"{niche} fitness blogger \"contact\" -site:reddit.com -site:amazon.com",
            f"site:wixsite.com {niche} fitness coach",
            # ── Annuaires de coachs ──
            f"annuaire coach {niche}" if lang == "fr" else f"directory {niche} fitness coach email",
            # ── Reddit intent signals ──
            f"site:reddit.com/r/ {niche} \"buy\" OR \"purchase\" OR \"recommend\"",
        ]

    urls: list[str] = []
    with httpx.Client(timeout=20.0) as client:
        for q in queries:
            try:
                resp = client.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": serpapi_key, "Content-Type": "application/json"},
                    json={"q": q, "gl": country_code, "hl": lang, "num": 10},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    for result in data.get("organic", []):
                        link = result.get("link")
                        if link:
                            urls.append(link)
            except Exception:
                pass
    return urls


def _generate_discovery_urls(submode: str, niche: str, country: Optional[str], serpapi_key: Optional[str] = None) -> list[str]:
    """Génère les URLs de découverte selon le submode et la niche."""
    if serpapi_key:
        urls = _serpapi_discover(niche, country, serpapi_key, submode)
        if urls:
            return urls

    # Fallback: Bing/Reddit HTML scraping (qualité limitée)
    n = urllib.parse.quote_plus(niche)
    c = f"+{urllib.parse.quote_plus(country)}" if country else ""

    if submode == "b2b":
        return [
            f"https://www.bing.com/search?q=site%3Amyshopify.com+{n}{c}",
            f"https://www.bing.com/search?q=site%3Amyshopify.com+{n}{c}&first=11",
            f"https://www.bing.com/search?q=site%3Amyshopify.com+{n}{c}&first=21",
            f"https://www.bing.com/search?q=boutique+shopify+{n}{c}",
            f"https://www.reddit.com/r/shopify/search/?q={n}&restrict_sr=1",
            f"https://www.reddit.com/search/?q=shopify+{n}+store",
        ]
    else:  # b2c
        return [
            f"https://www.reddit.com/search/?q={n}+buy",
            f"https://www.reddit.com/search/?q={n}+recommend",
            f"https://www.reddit.com/search/?q={n}+avis",
            f"https://linktr.ee/{n}",
            f"https://www.bing.com/search?q=coach+{n}+email+contact",
            f"https://www.bing.com/search?q=site%3Alinktr.ee+{n}",
            f"https://www.bing.com/search?q=blog+{n}+fitness+contact+email",
        ]


def _upsert_frontier(
    db: Session, url: str, source: str, priority: int, crawl_id: int | None = None
) -> FrontierUrl:
    """Insère ou réactive une URL dans frontier_urls."""
    try:
        canon = canonicalize_url(url)
    except Exception:
        canon = url
    hashed = url_hash(canon)
    row = db.scalar(select(FrontierUrl).where(FrontierUrl.url_hash == hashed))
    domain = _get_domain(canon)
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
            crawl_id=crawl_id,
        )
        db.add(row)
    else:
        if source not in (row.sources or []):
            row.sources = (row.sources or []) + [source]
        row.last_seen_at = now
        row.priority = max(row.priority or 0, priority)
        row.status = "NEW"
        row.last_fetch_at = None
        row.http_status = None
        row.error = None
        row.final_url = None
        if crawl_id is not None:
            row.crawl_id = crawl_id
    return row


class CrawlStartBody(BaseModel):
    submode: str  # "b2b" | "b2c"
    niche: str
    country: Optional[str] = None
    target: int = 300
    score_min: int = 60
    segment: str = "all"


@router.post("/crawl/start", status_code=201)
def start_lead_crawl(body: CrawlStartBody, db: Session = Depends(get_db)) -> dict:
    """Crée un LeadRun, injecte les URLs de découverte et démarre le crawler."""
    if body.submode not in ("b2b", "b2c"):
        raise HTTPException(status_code=422, detail="submode must be 'b2b' or 'b2c'")
    if not body.niche.strip():
        raise HTTPException(status_code=422, detail="niche is required")

    # 1. Créer le LeadRun
    run = LeadRun(
        submode=body.submode,
        niche=body.niche.strip(),
        country=body.country,
        target=body.target,
        score_min=body.score_min,
        segment=body.segment,
        status="running",
        started_at=datetime.utcnow(),
    )
    db.add(run)
    db.flush()  # pour avoir run.id

    # 2. Récupérer le crawl_id actif depuis crawler_state
    state = db.scalar(select(CrawlerState).where(CrawlerState.id == 1))
    active_crawl_id = state.current_run_id if state else None

    # 3. Générer et injecter les URLs de découverte
    serpapi_key = get_secret(db, "SERPAPI_KEY")
    urls = _generate_discovery_urls(body.submode, body.niche, body.country, serpapi_key)
    source = "lead_generator"
    injected = 0
    seen_hashes: set[str] = set()
    for url in urls:
        try:
            canon = canonicalize_url(url)
        except Exception:
            canon = url
        h = url_hash(canon)
        if h in seen_hashes:
            continue
        seen_hashes.add(h)
        try:
            _upsert_frontier(db, canon, source=source, priority=90, crawl_id=active_crawl_id)
            db.flush()
            injected += 1
        except Exception:
            db.rollback()
            pass

    # 4. Mettre à jour crawler_state
    if state is None:
        state = CrawlerState(
            id=1,
            crawl_mode="lead_generator",
            social_submode=body.submode,
            control_status="RUN",
        )
        db.add(state)
    else:
        state.crawl_mode = "lead_generator"
        state.social_submode = body.submode
        state.control_status = "RUN"

    db.commit()
    return {
        "run_id": run.id,
        "submode": body.submode,
        "niche": body.niche,
        "urls_injected": injected,
        "status": "started",
    }


def _score_b2b(page: Page) -> tuple[int, list[str]]:
    """Score de base pour un lead B2B."""
    score = 0
    reasons: list[str] = []
    text = (page.text or "") + " " + (page.raw_html or "")

    # Shopify confirmé
    if any(ind in text for ind in _SHOPIFY_INDICATORS) or "myshopify.com" in (page.url or ""):
        score += 15
        reasons.append("shopify_confirmed")

    # Email présent
    emails = _EMAIL_RE.findall(text)
    if emails:
        score += 15
        reasons.append("email_found")

    # Signal paiement
    for payment in ("stripe", "paypal", "klarna", "mollie"):
        if payment in text.lower():
            score += 10
            reasons.append(f"payment_{payment}")
            break

    # Présence sociale
    for social in ("instagram.com", "facebook.com", "tiktok.com"):
        if social in text:
            score += 5
            reasons.append("social_presence")
            break

    return min(score, 100), reasons


def _score_b2c(page: Page) -> tuple[int, list[str]]:
    """Score de base pour un lead B2C."""
    score = 0
    reasons: list[str] = []

    # Profil public actif
    if page.fetched_at:
        score += 20
        reasons.append("profile_active")

    # Email présent
    text = page.text or ""
    emails = _EMAIL_RE.findall(text)
    if emails:
        score += 15
        reasons.append("email_found")

    # Présence sur plusieurs plateformes
    platforms_found = sum(
        1 for p in ("instagram.com", "tiktok.com", "pinterest.com", "reddit.com")
        if p in text
    )
    if platforms_found >= 2:
        score += 10
        reasons.append("multi_platform")

    return min(score, 100), reasons


@router.post("/process-crawled")
def process_crawled(
    run_id: int = Query(...),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> dict:
    """
    Lit les pages avec source='lead_generator' non encore converties en leads
    et crée les enregistrements LeadB2B / LeadB2C correspondants.
    """
    run = db.get(LeadRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # Pages crawlées avec source lead_generator, pas encore associées à un lead
    pages = db.execute(
        select(Page)
        .where(Page.source == "lead_generator")
        .order_by(Page.fetched_at.desc())
        .limit(limit)
    ).scalars().all()

    created_b2b = 0
    created_b2c = 0

    for page in pages:
        domain = page.registrable_domain or page.domain or ""
        url = page.url or ""

        if run.submode == "b2b":
            # Éviter les doublons sur ce run
            exists = db.scalar(
                select(LeadB2B).where(LeadB2B.run_id == run_id, LeadB2B.domain == domain)
            )
            if exists or not domain:
                continue

            # Extraire email
            text = (page.text or "") + " " + (page.raw_html or "")
            emails = _EMAIL_RE.findall(text)
            email = emails[0] if emails else None

            # Détecter tech stack basique
            tech_stack = []
            for tool in ("klaviyo", "mailchimp", "loox", "judge.me", "privy", "recharge", "bold", "gorgias"):
                if tool in text.lower():
                    tech_stack.append(tool)

            # Détecter ads
            has_ads = any(kw in text.lower() for kw in ("fbevents", "facebook pixel", "google ads", "gtag", "adwords"))

            score, _ = _score_b2b(page)

            lead = LeadB2B(
                run_id=run_id,
                domain=domain,
                shop_name=page.title,
                email=email,
                email_status="unknown" if email else None,
                has_ads=has_ads,
                tech_stack=tech_stack or None,
                score=score,
                delta_flag="new",
                last_seen_at=page.fetched_at,
            )
            db.add(lead)
            created_b2b += 1

        else:  # b2c
            # Extraire le handle social depuis l'URL
            social_handle = url.rstrip("/").split("/")[-1] or domain
            if not social_handle:
                continue

            platform = "unknown"
            for p in ("reddit", "instagram", "tiktok", "pinterest", "amazon"):
                if p in url:
                    platform = p
                    break

            # Éviter doublons
            exists = db.scalar(
                select(LeadB2C).where(
                    LeadB2C.run_id == run_id,
                    LeadB2C.social_handle == social_handle,
                )
            )
            if exists:
                continue

            text = page.text or ""
            emails = _EMAIL_RE.findall(text)
            email = emails[0] if emails else None

            score, _ = _score_b2c(page)

            lead = LeadB2C(
                run_id=run_id,
                social_handle=social_handle,
                platform=platform,
                profile_url=url,
                email=email,
                email_status="unknown" if email else None,
                rgpd_basis="public_profile",
                score=score,
                delta_flag="new",
                last_seen_at=page.fetched_at,
            )
            db.add(lead)
            created_b2c += 1

    # Mettre à jour les compteurs du run
    total_created = created_b2b + created_b2c
    run.leads_found = (run.leads_found or 0) + total_created
    settings = _get_or_create_settings(db)
    qualified = db.scalar(
        select(__import__("sqlalchemy").func.count()).select_from(
            LeadB2B if run.submode == "b2b" else LeadB2C
        ).where(
            (LeadB2B.run_id == run_id if run.submode == "b2b" else LeadB2C.run_id == run_id),
            (LeadB2B.score >= settings.score_min if run.submode == "b2b" else LeadB2C.score >= settings.score_min),
        )
    ) or 0
    run.leads_qualified = qualified

    db.commit()
    return {
        "run_id": run_id,
        "created_b2b": created_b2b,
        "created_b2c": created_b2c,
        "total_created": total_created,
        "leads_qualified": qualified,
    }


# ---------------------------------------------------------------------------
# Endpoint interne — appelé directement par le crawler worker
# ---------------------------------------------------------------------------

class _FromCrawlBody(BaseModel):
    run_id: int
    url: str
    domain: str
    title: str = ""
    text: str = ""
    raw_html: str = ""


@router.post("/internal/from-crawl", status_code=200)
def leads_from_crawl(body: _FromCrawlBody, db: Session = Depends(get_db)) -> dict:
    """
    Appelé par le crawler worker pour chaque page crawlée en mode lead_generator.
    Crée directement un LeadB2B ou LeadB2C sans passer par la table pages.
    """
    # run.id is the crawler's run_id (from crawler_state), not the LeadRun id.
    # Look up the most recent running LeadRun instead.
    run = db.scalar(
        select(LeadRun).where(LeadRun.status == "running").order_by(LeadRun.started_at.desc())
    )
    if not run:
        return {"status": "run_not_found"}

    combined = body.text + " " + body.raw_html
    domain = body.domain or _get_domain(body.url)
    emails = _EMAIL_RE.findall(combined)
    email = emails[0] if emails else None

    if run.submode == "b2b":
        exists = db.scalar(
            select(LeadB2B).where(LeadB2B.run_id == run.id, LeadB2B.domain == domain)
        )
        if exists or not domain:
            return {"status": "skipped"}

        tech_stack = [
            tool for tool in ("klaviyo", "mailchimp", "loox", "judge.me", "privy", "recharge", "bold", "gorgias")
            if tool in combined.lower()
        ]
        has_ads = any(kw in combined.lower() for kw in ("fbevents", "facebook pixel", "google ads", "gtag", "adwords"))
        is_shopify = any(ind in combined for ind in _SHOPIFY_INDICATORS) or "myshopify.com" in body.url

        score = 0
        if is_shopify:      score += 15
        if email:           score += 15
        if has_ads:         score += 10
        if tech_stack:      score += 5
        for kw in ("stripe", "paypal", "klarna", "mollie"):
            if kw in combined.lower():
                score += 10
                break
        for kw in ("instagram.com", "facebook.com", "tiktok.com"):
            if kw in combined:
                score += 5
                break
        score = min(score, 100)

        lead = LeadB2B(
            run_id=run.id,
            domain=domain,
            shop_name=body.title or None,
            email=email,
            email_status="unknown" if email else None,
            has_ads=has_ads,
            tech_stack=tech_stack or None,
            niche=run.niche,
            score=score,
            delta_flag="new",
            last_seen_at=datetime.utcnow(),
        )
        db.add(lead)

    else:  # b2c
        platform = "unknown"
        for p in ("reddit", "instagram", "tiktok", "pinterest", "amazon"):
            if p in body.url:
                platform = p
                break

        # ── Profil Reddit /user/XXX : enrichir le lead existant avec email ──
        _is_reddit_profile = platform == "reddit" and (
            "/user/" in body.url or "/u/" in body.url
        ) and "/comments/" not in body.url
        if _is_reddit_profile:
            _handle_m = re.search(r"/(?:user|u)/([A-Za-z0-9_\-]{3,30})", body.url)
            if _handle_m:
                _uname = f"u/{_handle_m.group(1)}"
                # Chercher email dans la bio + liens externes
                _emails = _EMAIL_RE.findall(combined)
                _email_found = _emails[0] if _emails else None
                # Chercher site web perso dans la bio Reddit
                _site_m = re.search(r'href="(https?://(?!(?:www\.)?reddit\.com)[^"]{5,80})"', body.raw_html)
                _personal_site = _site_m.group(1) if _site_m else None
                # Mettre à jour le lead existant si trouvé
                _existing = db.scalar(
                    select(LeadB2C).where(LeadB2C.run_id == run.id, LeadB2C.social_handle == _uname)
                )
                if _existing:
                    if _email_found and not _existing.email:
                        _existing.email = _email_found
                        _existing.email_status = "unknown"
                        _existing.score = min((_existing.score or 0) + 15, 100)
                    if _personal_site and not _existing.profile_url.startswith("http"):
                        _existing.profile_url = _personal_site
                    db.commit()
                    return {"status": "enriched"}
            return {"status": "skipped"}

        # Extraire le vrai handle selon la plateforme
        social_handle = ""
        if platform == "reddit":
            _BOT_NAMES = {"AutoModerator", "[deleted]", "null", "reddit", ""}
            _author: str = ""
            # Priorité 1 : tag injecté par le worker (extrait du HTML complet)
            _tag_m = re.search(r'\[reddit_author:([A-Za-z0-9_\-]{3,30})\]', body.text)
            if _tag_m and _tag_m.group(1) not in _BOT_NAMES:
                _author = _tag_m.group(1)
            else:
                for _pat in (
                    r'author="([A-Za-z0-9_\-]{3,30})"',
                    r'href="/user/([A-Za-z0-9_\-]{3,30})/"',
                    r'"author"\s*:\s*"([A-Za-z0-9_\-]{3,50})"',
                    r'/u/([A-Za-z0-9_\-]{3,30})',
                ):
                    _m = re.search(_pat, body.raw_html)
                    if _m and _m.group(1) not in _BOT_NAMES:
                        _author = _m.group(1)
                        break
            social_handle = f"u/{_author}" if _author else body.url.rstrip("/").split("/")[-1]
        elif platform == "amazon":
            url_path = body.url.rstrip("/")
            if "/shop/" in url_path:
                social_handle = url_path.split("/shop/")[-1].split("?")[0]
            elif "/gp/profile/" in url_path or "/profile/" in url_path:
                social_handle = url_path.split("/")[-1].split("?")[0]
            else:
                return {"status": "skipped"}
        else:
            # Site perso (coach, blog, Linktree...) — utiliser le domaine comme handle
            social_handle = _get_domain(body.url) or body.url.rstrip("/").split("/")[-1]
            platform = "website"

        if not social_handle or len(social_handle) < 3:
            return {"status": "skipped"}

        exists = db.scalar(
            select(LeadB2C).where(LeadB2C.run_id == run.id, LeadB2C.social_handle == social_handle)
        )
        if exists:
            # Enrichir avec email si trouvé sur cette page
            if email and not exists.email:
                exists.email = email
                exists.email_status = "unknown"
                exists.score = min((exists.score or 0) + 15, 100)
                db.commit()
            return {"status": "skipped"}

        combined_lower = combined.lower()
        niche_lower = run.niche.lower()
        score = 0
        score += 20  # profil public actif (accessible)
        if email:
            score += 15
        if niche_lower in combined_lower or niche_lower in body.title.lower():
            score += 15  # contenu niche détecté
        if any(kw in combined_lower for kw in ("recommend", "love", "best", "review", "bought", "purchase", "favorite", "avis", "acheter")):
            score += 10  # signal d'achat / recommandation
        if any(kw in combined_lower for kw in ("follower", "subscriber", "karma", "upvote", "award")):
            score += 10  # signal d'engagement
        if platform in ("reddit", "amazon"):
            score += 10  # plateforme accessible sans auth
        score = min(score, 100)

        lead = LeadB2C(
            run_id=run.id,
            social_handle=social_handle,
            platform=platform,
            profile_url=body.url,
            email=email,
            email_status="unknown" if email else None,
            rgpd_basis="public_profile",
            niche=run.niche,
            score=score,
            delta_flag="new",
            last_seen_at=datetime.utcnow(),
        )
        db.add(lead)

    run.leads_found = (run.leads_found or 0) + 1
    db.commit()
    return {"status": "created"}
