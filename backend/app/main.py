from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import inspect, text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import audit, documents, integrations, vehicles
from app.seed import seed_initial_data
from app.services.enm_sync import auto_sync_if_configured
from app.services.notifications import process_due_notifications
from app.services.siteops_sync import sync_from_siteops

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _scheduled_expiry_job() -> None:
    db = SessionLocal()
    try:
        result = process_due_notifications(db=db, simulate_smtp_on_unreachable=False)
        logger.info("Scheduled expiry check completed: %s", result)
    except Exception:
        logger.exception("Error during scheduled expiry notification check")
    finally:
        db.close()


def _auto_sync_enm_pro_job() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        if settings.siteops_service_key.strip() and settings.siteops_auto_sync_on_startup:
            result = sync_from_siteops(
                db=db,
                site_filter=settings.siteops_site_filter,
                replace_other_sites=True,
            )
            logger.info("Direct SiteOps auto-sync: %s", result.message)
        else:
            result = auto_sync_if_configured(db=db)
            if result is not None:
                logger.info("enm_pro auto-sync: %s", result.message)
    except Exception as exc:
        logger.warning("SiteOps / enm_pro auto-sync skipped/failed: %s", exc)
    finally:
        db.close()


def _ensure_schema_columns() -> None:
    """Idempotently add new columns to existing tables across SQLite/Postgres."""
    inspector = inspect(engine)
    statements = []
    if inspector.has_table("vehicles"):
        existing_v = {col["name"] for col in inspector.get_columns("vehicles")}
        if "site_code" not in existing_v:
            statements.append("ALTER TABLE vehicles ADD COLUMN site_code VARCHAR(50)")
        if "make_model" not in existing_v:
            statements.append("ALTER TABLE vehicles ADD COLUMN make_model VARCHAR(150)")
        if "external_id" not in existing_v:
            statements.append("ALTER TABLE vehicles ADD COLUMN external_id VARCHAR(100)")
        if "source" not in existing_v:
            statements.append(
                "ALTER TABLE vehicles ADD COLUMN source VARCHAR(50) NOT NULL DEFAULT 'local'"
            )
    if inspector.has_table("statutory_documents"):
        existing_sd = {
            col["name"] for col in inspector.get_columns("statutory_documents")
        }
        if "external_doc_url" not in existing_sd:
            statements.append(
                "ALTER TABLE statutory_documents ADD COLUMN external_doc_url VARCHAR(1000)"
            )
        if engine.dialect.name == "postgresql":
            statements.append(
                "ALTER TABLE statutory_documents ALTER COLUMN government_fee TYPE NUMERIC(16, 2)"
            )
    if statements:
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.upload_path  # ensure upload directory exists
    Base.metadata.create_all(bind=engine)
    _ensure_schema_columns()

    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()

    _auto_sync_enm_pro_job()

    scheduler = None
    if settings.scheduler_enabled:
        scheduler = BackgroundScheduler()
        scheduler.add_job(
            _scheduled_expiry_job,
            "interval",
            minutes=settings.scheduler_interval_minutes,
            id="expiry_notification_job",
            replace_existing=True,
        )
        scheduler.add_job(
            _auto_sync_enm_pro_job,
            "interval",
            minutes=settings.enm_pro_auto_sync_interval_minutes,
            id="enm_pro_mbmt_sync_job",
            replace_existing=True,
        )
        scheduler.start()
        logger.info(
            "APScheduler started (interval=%s min)",
            settings.scheduler_interval_minutes,
        )

    yield

    if scheduler is not None:
        scheduler.shutdown(wait=False)


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(vehicles.router, prefix=settings.api_prefix)
app.include_router(documents.router, prefix=settings.api_prefix)
app.include_router(audit.router, prefix=settings.api_prefix)
app.include_router(integrations.router, prefix=settings.api_prefix)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}
