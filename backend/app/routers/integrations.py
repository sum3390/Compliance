from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import ActorContext, get_current_actor, require_edit_permission
from app.models import Site, Vehicle
from app.schemas import (
    EnmIntegrationStatus,
    EnmLoginRequest,
    EnmLoginResponse,
    EnmSyncRequest,
    EnmSyncResult,
    EnmTokenLoginRequest,
    SiteOut,
    SsoConfigOut,
    SsoExchangeRequest,
)
from app.services.enm_sync import (
    fetch_enm_sso_config,
    get_last_sync_state,
    login_and_sync_enm_pro,
    login_with_token_and_sync_enm_pro,
    logout_enm_session,
    sync_from_enm_pro,
)
from app.services.siteops_sync import (
    clear_siteops_session,
    get_ms_sso_config,
    get_siteops_state,
    login_direct_siteops,
    sso_exchange_and_login,
    sync_all_sites_catalog,
    sync_from_siteops,
    token_login_direct_siteops,
)

router = APIRouter(tags=["SiteOps & enm_pro Integration"])


@router.get("/sites", response_model=List[SiteOut])
def list_sites(
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> List[Site]:
    settings = get_settings()
    existing = db.query(Site).order_by(Site.code.asc()).all()
    if (refresh or len(existing) <= 1) and settings.siteops_service_key.strip():
        try:
            return sync_all_sites_catalog(db=db)
        except Exception:
            pass
    return existing


@router.get("/integrations/enm-pro/status", response_model=EnmIntegrationStatus)
def get_enm_integration_status(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> EnmIntegrationStatus:
    settings = get_settings()
    sites = db.query(Site).order_by(Site.code.asc()).all()
    all_vehicles = db.query(Vehicle).all()

    use_direct_siteops = bool(settings.siteops_service_key.strip())
    target_filter = (
        settings.siteops_site_filter if use_direct_siteops else settings.enm_pro_site_filter
    )
    filt = target_filter.lower()
    matched_count = sum(
        1
        for v in all_vehicles
        if (v.site_code and filt in v.site_code.lower())
        or (filt in v.depot_site.lower())
    )

    state = get_siteops_state() if use_direct_siteops else get_last_sync_state()
    has_creds = bool(
        settings.siteops_service_key.strip()
        or settings.enm_pro_token.strip()
        or state.get("has_session_token")
        or (settings.enm_pro_user_id.strip() and settings.enm_pro_password.strip())
    )

    return EnmIntegrationStatus(
        enm_pro_api_url=(
            settings.siteops_base_url if use_direct_siteops else settings.enm_pro_api_url
        ),
        site_filter=target_filter,
        auto_sync_enabled=(
            settings.siteops_auto_sync_on_startup
            if use_direct_siteops
            else settings.enm_pro_auto_sync_on_startup
        ),
        has_configured_credentials=has_creds,
        connected_user=state.get("connected_user"),
        last_sync_status=state.get("status"),
        last_sync_message=state.get("message"),
        synced_sites=[SiteOut.model_validate(s) for s in sites],
        mbmt_vehicle_count=matched_count,
        total_vehicle_count=len(all_vehicles),
    )


@router.post("/integrations/enm-pro/login", response_model=EnmLoginResponse)
def login_enm_pro_and_sync(
    payload: EnmLoginRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> EnmLoginResponse:
    settings = get_settings()
    if settings.siteops_service_key.strip() or (
        payload.enm_pro_api_url and "siteops" in payload.enm_pro_api_url.lower()
    ):
        return login_direct_siteops(
            db=db,
            username=payload.user_id,
            password=payload.password,
            site_filter=payload.site_filter,
            replace_other_sites=payload.replace_non_mbmt,
            base_url_override=payload.enm_pro_api_url,
        )
    return login_and_sync_enm_pro(db=db, req=payload)


@router.post("/integrations/enm-pro/token-login", response_model=EnmLoginResponse)
def token_login_enm_pro_and_sync(
    payload: EnmTokenLoginRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> EnmLoginResponse:
    settings = get_settings()
    if settings.siteops_jwt_secret.strip():
        return token_login_direct_siteops(
            db=db,
            access_token=payload.access_token,
            site_filter=payload.site_filter,
            replace_other_sites=payload.replace_non_mbmt,
            base_url_override=payload.enm_pro_api_url,
        )
    return login_with_token_and_sync_enm_pro(db=db, req=payload)


@router.post("/integrations/enm-pro/logout")
def logout_enm_pro():
    clear_siteops_session()
    logout_enm_session()
    return {"status": "signed_out"}


@router.get("/integrations/enm-pro/sso-config", response_model=SsoConfigOut)
def get_enm_sso_config():
    ms_cfg = get_ms_sso_config()
    if ms_cfg.get("enabled"):
        return ms_cfg
    return fetch_enm_sso_config()


@router.post("/integrations/enm-pro/sso-exchange", response_model=EnmLoginResponse)
def sso_exchange_enm(
    payload: SsoExchangeRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> EnmLoginResponse:
    return sso_exchange_and_login(
        db=db,
        code=payload.code,
        redirect_uri=payload.redirect_uri,
        code_verifier=payload.code_verifier,
        site_filter=payload.site_filter,
    )


@router.post("/integrations/enm-pro/sync", response_model=EnmSyncResult)
def trigger_enm_pro_sync(
    payload: EnmSyncRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> EnmSyncResult:
    require_edit_permission(actor)
    settings = get_settings()
    if settings.siteops_service_key.strip() and not (
        payload.user_id and payload.password
    ):
        return sync_from_siteops(
            db=db,
            site_filter=payload.site_filter,
            replace_other_sites=payload.replace_non_mbmt,
            base_url_override=payload.enm_pro_api_url,
        )
    return sync_from_enm_pro(db=db, req=payload)
