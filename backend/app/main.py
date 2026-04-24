from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.api.leads_routes import router as leads_router
from app.core.config import settings
from app.core.security import ApiTokenConfig, ApiTokenMiddleware
from app.db.init import init_db

app = FastAPI(title="ScamScope API", version="0.1.0")

origins = ["http://localhost:3000"]
if settings.ui_origins:
    origins = [origin.strip() for origin in settings.ui_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    ApiTokenMiddleware,
    config=ApiTokenConfig(
        admin_token=settings.admin_api_token,
        internal_token=settings.internal_api_token,
    ),
)

app.include_router(api_router, prefix="/api")
app.include_router(leads_router, prefix="/api/leads")


@app.on_event("startup")
def on_startup() -> None:
    if settings.skip_db_init:
        return
    init_db()


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}
