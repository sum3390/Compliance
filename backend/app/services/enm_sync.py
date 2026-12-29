from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Site, Vehicle
from app.schemas import (
    EnmLoginRequest,
    EnmLoginResponse,
    EnmSyncRequest,
    EnmSyncResult,
    EnmTokenLoginRequest,
    SiteOut,
)

_LAST_SYNC_STATE: Dict[str, Optional[str]] = {
    "status": None,
    "message": None,
    "connected_user": None,
    "token": None,
}


def get_last_sync_state() -> Dict[str, Optional[str]]:
    return {
        "status": _LAST_SYNC_STATE.get("status"),
        "message": _LAST_SYNC_STATE.get("message"),
        "connected_user": _LAST_SYNC_STATE.get("connected_user"),
        "has_session_token": bool(_LAST_SYNC_STATE.get("token")),
    }


def _matches_site_filter(site_obj: Dict[str, Any], site_filter: str) -> bool:
    needle = site_filter.strip().lower()
    if not needle:
        return True
    candidates = [
        str(site_obj.get("code") or ""),
        str(site_obj.get("site_code") or ""),
        str(site_obj.get("name") or ""),
        str(site_obj.get("site_name") or ""),
        str(site_obj.get("short_name") or ""),
    ]
    return any(needle in c.lower() for c in candidates if c)


def _normalize_vehicle_type(raw_type: Optional[str]) -> str:
    val = (raw_type or "").strip()
    low = val.lower()
    if not val:
        return "Passenger Bus"
    if "trailer" in low:
        return "Trailer"
    if "bus" in low:
        return "Passenger Bus"
    if "truck" in low:
        return "Heavy Truck"
    if "tipper" in low:
        return "Tipper"
    if "van" in low:
        return "Utility Van"
    return val.title()


def _infer_fuel_type(v: Dict[str, Any]) -> str:
    raw_fuel = str(v.get("fuel_type") or v.get("fuel") or "").strip()
    if raw_fuel:
        low = raw_fuel.lower()
        if "diesel" in low:
            return "Diesel"
        if "electric" in low or low == "ev":
            return "Electric"
        if "cng" in low:
            return "CNG"
        if "petrol" in low:
            return "Petrol"
        return raw_fuel.title()

    battery = v.get("battery_capacity_kwh")
    if battery is not None:
        try:
            if float(battery) > 0:
                return "Electric"
        except (TypeError, ValueError):
            pass

    return "Diesel"


def _parse_date(val: Any) -> Optional[date]:
    if not val:
        return None
    if isinstance(val, date):
        return val
    text = str(val).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _login_enm_pro(
    client: httpx.Client,
    base_url: str,
    user_id: str,
    password: str,
) -> Tuple[str, Dict[str, Any]]:
    resp = client.post(
        f"{base_url}/auth/login",
        json={"user_id": user_id, "password": password},
    )
    if resp.status_code != 200:
        detail = resp.text
        try:
            detail = resp.json().get("error", {}).get("message") or resp.json().get("detail") or detail
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"enm_pro login failed ({resp.status_code}): {detail}",
        )
    data = resp.json()
    token = data.get("access_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="enm_pro login response did not contain access_token.",
        )
    user_obj = data.get("user") if isinstance(data.get("user"), dict) else {}
    return str(token), user_obj


def _fetch_enm_sites(
    client: httpx.Client,
    base_url: str,
    headers: Dict[str, str],
) -> List[Dict[str, Any]]:
    sites_by_key: Dict[str, Dict[str, Any]] = {}
    ok_responses = 0
    unauthorized_count = 0

    for path in ("/sites", "/siteops/sites?for_linking=true", "/siteops/sites"):
        try:
            resp = client.get(f"{base_url}{path}", headers=headers)
            if resp.status_code in (401, 403):
                unauthorized_count += 1
                continue
            if resp.status_code == 200:
                ok_responses += 1
                payload = resp.json()
                if isinstance(payload, list):
                    items = payload
                elif isinstance(payload, dict):
                    items = (
                        payload.get("items")
                        or payload.get("sites")
                        or payload.get("results")
                        or payload.get("data")
                        or []
                    )
                else:
                    items = []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    key = str(
                        item.get("code")
                        or item.get("site_code")
                        or item.get("siteops_site_id")
                        or item.get("id")
                        or item.get("name")
                        or ""
                    ).upper()
                    if not key:
                        continue
                    existing = sites_by_key.get(key, {})
                    merged = {**existing, **item}
                    sites_by_key[key] = merged
        except httpx.HTTPError:
            continue

    if ok_responses == 0 and unauthorized_count > 0:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "enm_pro rejected the token (401 Unauthorized). "
                "Please sign in with a valid enm_pro User ID & Password, "
                "or paste a valid JWT access_token (not SITEOPS_JWT_SECRET)."
            ),
        )

    return list(sites_by_key.values())


def _fetch_vehicles_for_mbmt_site(
    client: httpx.Client,
    base_url: str,
    headers: Dict[str, str],
    site_obj: Dict[str, Any],
    site_filter: str,
) -> Tuple[List[Dict[str, Any]], int]:
    """Fetch vehicles from both /sites/{code}/vehicles and /siteops/vehicles for a matched MBMT site."""
    merged_by_reg: Dict[str, Dict[str, Any]] = {}
    skipped_non_mbmt = 0

    code = str(site_obj.get("code") or site_obj.get("site_code") or "").strip()
    siteops_id = site_obj.get("siteops_site_id") or site_obj.get("id")

    # 1) Fetch rich E&M site vehicles if site code exists
    if code:
        try:
            resp = client.get(
                f"{base_url}/sites/{code}/vehicles",
                params={"include_inactive": "false"},
                headers=headers,
            )
            if resp.status_code == 200:
                data = resp.json()
                items = data.get("items", []) if isinstance(data, dict) else data
                for item in items:
                    reg = str(item.get("registration_no") or "").strip().upper()
                    if reg:
                        merged_by_reg[reg] = {**item, "_site_code": code}
        except httpx.HTTPError:
            pass

    # 2) Fetch SiteOps vehicle master list (ask SiteOps live via refresh=true, fallback to cached)
    if siteops_id:
        for refresh_flag in ("true", "false"):
            try:
                resp = client.get(
                    f"{base_url}/siteops/vehicles",
                    params={
                        "site_id": str(siteops_id),
                        "page": 1,
                        "page_size": 500,
                        "refresh": refresh_flag,
                    },
                    headers=headers,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                items = (
                    data
                    if isinstance(data, list)
                    else data.get("items")
                    or data.get("vehicles")
                    or data.get("results")
                    or []
                )
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    reg = str(
                        item.get("registration_no")
                        or item.get("vehicle_no")
                        or item.get("vehicle_number")
                        or ""
                    ).strip().upper()
                    if not reg:
                        continue
                    item_site = str(
                        item.get("site_code")
                        or item.get("site_name")
                        or item.get("depot")
                        or ""
                    ).strip()
                    if item_site and site_filter.lower() not in item_site.lower():
                        skipped_non_mbmt += 1
                        continue
                    existing = merged_by_reg.get(reg, {})
                    merged_by_reg[reg] = {**item, **existing, "_site_code": code or item_site}
                break
            except httpx.HTTPError:
                continue

    return list(merged_by_reg.values()), skipped_non_mbmt


def sync_from_enm_pro(
    db: Session,
    req: EnmSyncRequest,
    http_client: Optional[httpx.Client] = None,
) -> EnmSyncResult:
    settings = get_settings()
    base_url = (req.enm_pro_api_url or settings.enm_pro_api_url).rstrip("/")
    site_filter = (req.site_filter or settings.enm_pro_site_filter or "TMBPL").strip()
    token = (
        req.bearer_token
        or settings.enm_pro_token
        or _LAST_SYNC_STATE.get("token")
        or ""
    ).strip()
    user_id = (req.user_id or settings.enm_pro_user_id or "").strip()
    password = (req.password or settings.enm_pro_password or "").strip()

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    logged_in_user: Dict[str, Any] = {}

    try:
        if req.user_id and req.password:
            token, logged_in_user = _login_enm_pro(
                client, base_url, req.user_id.strip(), req.password
            )
            _LAST_SYNC_STATE["token"] = token
            _LAST_SYNC_STATE["connected_user"] = (
                logged_in_user.get("name")
                or logged_in_user.get("user_id")
                or req.user_id.strip()
            )
        elif not token:
            if not user_id or not password:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Please sign in with your enm_pro User ID & Password to connect SiteOps and fetch vehicles.",
                )
            token, logged_in_user = _login_enm_pro(client, base_url, user_id, password)
            _LAST_SYNC_STATE["token"] = token
            _LAST_SYNC_STATE["connected_user"] = (
                logged_in_user.get("name")
                or logged_in_user.get("user_id")
                or user_id
            )

        headers = {"Authorization": f"Bearer {token}"}
        all_sites = _fetch_enm_sites(client, base_url, headers)
        mbmt_sites_raw = [
            s for s in all_sites if _matches_site_filter(s, site_filter)
        ]

        if not mbmt_sites_raw:
            available = ", ".join(
                sorted(
                    {
                        str(s.get("code") or s.get("site_code") or s.get("name") or "")
                        for s in all_sites
                        if s.get("code") or s.get("site_code") or s.get("name")
                    }
                )
            )
            hint = f" Available sites in enm_pro: {available}" if available else ""
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No site matching '{site_filter}' was found in enm_pro / SiteOps.{hint}",
            )

        now = datetime.now(timezone.utc)
        synced_sites: List[Site] = []
        created_count = 0
        updated_count = 0
        total_fetched = 0
        skipped_non_mbmt = max(0, len(all_sites) - len(mbmt_sites_raw))
        synced_mbmt_codes: List[str] = []

        for site_obj in mbmt_sites_raw:
            code = str(
                site_obj.get("code")
                or site_obj.get("site_code")
                or site_filter.upper()
            ).strip().upper()
            name = str(site_obj.get("name") or site_obj.get("site_name") or code).strip()
            siteops_id = (
                str(site_obj.get("siteops_site_id") or site_obj.get("id"))
                if (site_obj.get("siteops_site_id") or site_obj.get("id"))
                else None
            )
            synced_mbmt_codes.append(code)

            site_row = db.query(Site).filter(Site.code == code).first()
            if site_row is None:
                site_row = Site(
                    code=code,
                    name=name,
                    siteops_site_id=siteops_id,
                    address=site_obj.get("address"),
                    timezone_name=site_obj.get("timezone"),
                    is_active=bool(site_obj.get("is_active", True)),
                    source="enm_pro",
                    last_synced_at=now,
                )
                db.add(site_row)
            else:
                site_row.name = name
                site_row.siteops_site_id = siteops_id
                site_row.address = site_obj.get("address") or site_row.address
                site_row.is_active = bool(site_obj.get("is_active", True))
                site_row.last_synced_at = now
            synced_sites.append(site_row)

            vehicles_raw, site_skipped = _fetch_vehicles_for_mbmt_site(
                client, base_url, headers, site_obj, site_filter
            )
            skipped_non_mbmt += site_skipped
            total_fetched += len(vehicles_raw)

            depot_label = name if site_filter.lower() in name.lower() else f"{code} - {name}"

            for v_raw in vehicles_raw:
                reg_no = str(
                    v_raw.get("registration_no")
                    or v_raw.get("vehicle_no")
                    or v_raw.get("vehicle_number")
                    or ""
                ).strip().upper()
                if not reg_no:
                    continue

                v_type = _normalize_vehicle_type(v_raw.get("vehicle_type"))
                fuel_type = _infer_fuel_type(v_raw)
                make = str(v_raw.get("make") or "").strip()
                model = str(v_raw.get("model") or "").strip()
                make_model = " ".join(p for p in (make, model) if p) or None
                reg_date = _parse_date(v_raw.get("registration_date"))
                ins_valid = _parse_date(v_raw.get("insurance_renewal_date"))
                ext_id = str(v_raw.get("id")) if v_raw.get("id") is not None else None

                existing_v = (
                    db.query(Vehicle)
                    .filter(Vehicle.vehicle_number == reg_no)
                    .first()
                )
                if existing_v is None:
                    new_v = Vehicle(
                        vehicle_number=reg_no,
                        vehicle_type=v_type,
                        fuel_type=fuel_type,
                        depot_site=depot_label,
                        site_code=code,
                        make_model=make_model,
                        external_id=ext_id,
                        source="enm_pro",
                        registration_year=reg_date.year if reg_date else None,
                        insurance_valid_upto=ins_valid,
                        insurance_provider="Synced from enm_pro Master" if ins_valid else None,
                    )
                    db.add(new_v)
                    created_count += 1
                else:
                    existing_v.vehicle_type = v_type
                    existing_v.fuel_type = fuel_type
                    existing_v.depot_site = depot_label
                    existing_v.site_code = code
                    existing_v.make_model = make_model or existing_v.make_model
                    existing_v.external_id = ext_id or existing_v.external_id
                    existing_v.source = "enm_pro"
                    if reg_date:
                        existing_v.registration_year = reg_date.year
                    if ins_valid:
                        existing_v.insurance_valid_upto = ins_valid
                    updated_count += 1

        removed_non_mbmt = 0
        if req.replace_non_mbmt:
            other_vehicles = db.query(Vehicle).all()
            for v in other_vehicles:
                matches_mbmt = (
                    (v.site_code and site_filter.lower() in v.site_code.lower())
                    or (site_filter.lower() in v.depot_site.lower())
                )
                if not matches_mbmt:
                    db.delete(v)
                    removed_non_mbmt += 1

        db.commit()
        for s in synced_sites:
            db.refresh(s)

        res = EnmSyncResult(
            enm_pro_api_url=base_url,
            site_filter=site_filter,
            matched_sites=[SiteOut.model_validate(s) for s in synced_sites],
            vehicles_fetched=total_fetched,
            created_vehicles=created_count,
            updated_vehicles=updated_count,
            removed_non_mbmt=removed_non_mbmt,
            skipped_non_mbmt=skipped_non_mbmt,
            synced_at=now,
            message=(
                f"Synced {len(synced_sites)} {site_filter} site(s) and "
                f"{created_count + updated_count} vehicle(s) from enm_pro."
            ),
        )
        _LAST_SYNC_STATE["status"] = "connected"
        _LAST_SYNC_STATE["message"] = res.message
        return res
    except HTTPException as exc:
        _LAST_SYNC_STATE["status"] = "error"
        _LAST_SYNC_STATE["message"] = str(exc.detail)
        raise
    except httpx.ConnectError as exc:
        _LAST_SYNC_STATE["status"] = "error"
        _LAST_SYNC_STATE["message"] = f"Could not connect to enm_pro API at {base_url}: {exc}"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not connect to enm_pro API at {base_url}: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()


def auto_sync_if_configured(db: Session) -> Optional[EnmSyncResult]:
    """Automatically connect and sync MBMT site & vehicles when credentials are configured."""
    settings = get_settings()
    if not settings.enm_pro_auto_sync_on_startup:
        return None
    has_creds = bool(
        settings.enm_pro_token.strip()
        or (settings.enm_pro_user_id.strip() and settings.enm_pro_password.strip())
    )
    if not has_creds:
        _LAST_SYNC_STATE["status"] = "awaiting_credentials"
        _LAST_SYNC_STATE["message"] = (
            "Set ENM_PRO_USER_ID & ENM_PRO_PASSWORD (or ENM_PRO_TOKEN) in .env for automatic MBMT sync."
        )
        return None
    return sync_from_enm_pro(
        db=db,
        req=EnmSyncRequest(
            site_filter=settings.enm_pro_site_filter,
            replace_non_mbmt=True,
        ),
    )


def _map_enm_role_to_portal_role(raw_role: Optional[str]) -> str:
    val = (raw_role or "").strip().lower()
    if "admin" in val:
        return "Admin"
    if "project" in val or val in ("pm", "manager"):
        return "Project Manager"
    if "management" in val or "viewer" in val or "read" in val:
        return "Management"
    return "Depot / Site User"


def logout_enm_session() -> None:
    _LAST_SYNC_STATE["token"] = None
    _LAST_SYNC_STATE["connected_user"] = None
    _LAST_SYNC_STATE["status"] = "awaiting_credentials"
    _LAST_SYNC_STATE["message"] = "Signed out of enm_pro."


def fetch_enm_sso_config(http_client: Optional[httpx.Client] = None) -> Dict[str, Any]:
    settings = get_settings()
    base_url = settings.enm_pro_api_url.rstrip("/")
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=5.0)
    try:
        resp = client.get(f"{base_url}/auth/sso/config")
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        pass
    finally:
        if own_client:
            client.close()
    return {"enabled": False}


def login_with_token_and_sync_enm_pro(
    db: Session,
    req: EnmTokenLoginRequest,
    http_client: Optional[httpx.Client] = None,
) -> EnmLoginResponse:
    """Verify an enm_pro JWT access_token via /auth/me, cache session, and sync SiteOps."""
    settings = get_settings()
    base_url = (req.enm_pro_api_url or settings.enm_pro_api_url).rstrip("/")
    site_filter = (req.site_filter or settings.enm_pro_site_filter or "TMBPL").strip()
    token = req.access_token.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        resp = client.get(
            f"{base_url}/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="enm_pro rejected this access token (401 Unauthorized).",
            )
        user_obj = resp.json() if isinstance(resp.json(), dict) else {}
        user_id = str(user_obj.get("user_id") or user_obj.get("email") or "enm_user")
        user_name = str(user_obj.get("name") or user_id)
        user_role = str(user_obj.get("role") or "")
        site_access = [str(s) for s in (user_obj.get("site_access") or []) if s]

        _LAST_SYNC_STATE["token"] = token
        _LAST_SYNC_STATE["connected_user"] = user_name

        available_sites: List[str] = []
        try:
            all_sites = _fetch_enm_sites(
                client, base_url, {"Authorization": f"Bearer {token}"}
            )
            available_sites = sorted(
                {
                    str(s.get("code") or s.get("site_code") or s.get("name") or "")
                    for s in all_sites
                    if s.get("code") or s.get("site_code") or s.get("name")
                }
            )
        except HTTPException:
            pass

        sync_result: Optional[EnmSyncResult] = None
        sync_warning: Optional[str] = None
        try:
            sync_result = sync_from_enm_pro(
                db=db,
                req=EnmSyncRequest(
                    enm_pro_api_url=base_url,
                    bearer_token=token,
                    site_filter=site_filter,
                    replace_non_mbmt=req.replace_non_mbmt,
                ),
                http_client=client,
            )
        except HTTPException as exc:
            sync_warning = str(exc.detail)

        return EnmLoginResponse(
            user_id=user_id,
            user_name=user_name,
            user_role=user_role or None,
            portal_role=_map_enm_role_to_portal_role(user_role),
            site_access=site_access,
            available_sites=available_sites,
            sync_result=sync_result,
            sync_warning=sync_warning,
        )
    except httpx.ConnectError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not connect to enm_pro API at {base_url}: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()


def login_and_sync_enm_pro(
    db: Session,
    req: EnmLoginRequest,
    http_client: Optional[httpx.Client] = None,
) -> EnmLoginResponse:
    """Sign into enm_pro with the exact enm_pro User ID & Password, cache session token, and sync SiteOps."""
    settings = get_settings()
    base_url = (req.enm_pro_api_url or settings.enm_pro_api_url).rstrip("/")
    site_filter = (req.site_filter or settings.enm_pro_site_filter or "TMBPL").strip()

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        token, user_obj = _login_enm_pro(
            client, base_url, req.user_id.strip(), req.password
        )
        user_name = str(user_obj.get("name") or user_obj.get("user_id") or req.user_id.strip())
        user_role = str(user_obj.get("role") or "")
        site_access = [
            str(s) for s in (user_obj.get("site_access") or []) if s
        ]
        _LAST_SYNC_STATE["token"] = token
        _LAST_SYNC_STATE["connected_user"] = user_name

        # Fetch available sites so we can show them if site_filter isn't matched
        available_sites: List[str] = []
        try:
            all_sites = _fetch_enm_sites(
                client, base_url, {"Authorization": f"Bearer {token}"}
            )
            available_sites = sorted(
                {
                    str(s.get("code") or s.get("site_code") or s.get("name") or "")
                    for s in all_sites
                    if s.get("code") or s.get("site_code") or s.get("name")
                }
            )
        except HTTPException:
            pass

        sync_result: Optional[EnmSyncResult] = None
        sync_warning: Optional[str] = None
        try:
            sync_result = sync_from_enm_pro(
                db=db,
                req=EnmSyncRequest(
                    enm_pro_api_url=base_url,
                    bearer_token=token,
                    site_filter=site_filter,
                    replace_non_mbmt=req.replace_non_mbmt,
                ),
                http_client=client,
            )
        except HTTPException as exc:
            sync_warning = str(exc.detail)

        return EnmLoginResponse(
            user_id=str(user_obj.get("user_id") or req.user_id.strip()),
            user_name=user_name,
            user_role=user_role or None,
            portal_role=_map_enm_role_to_portal_role(user_role),
            site_access=site_access,
            available_sites=available_sites,
            sync_result=sync_result,
            sync_warning=sync_warning,
        )
    except httpx.ConnectError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not connect to enm_pro API at {base_url}: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()
