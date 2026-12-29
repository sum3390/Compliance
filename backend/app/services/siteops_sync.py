from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    DocumentType,
    ExpiryNotification,
    Site,
    StatutoryDocument,
    Vehicle,
)
from app.schemas import EnmLoginResponse, EnmSyncResult, SiteOut
from app.services.notifications import rebuild_notifications_for_document

_SITEOPS_STATE: Dict[str, Any] = {
    "status": None,
    "message": None,
    "connected_user": None,
    "token": None,
}

MAX_PAGE_SIZE = 100
MAX_PAGES = 50


def get_siteops_state() -> Dict[str, Any]:
    return {
        "status": _SITEOPS_STATE.get("status"),
        "message": _SITEOPS_STATE.get("message"),
        "connected_user": _SITEOPS_STATE.get("connected_user"),
        "has_session_token": bool(_SITEOPS_STATE.get("token")),
    }


def clear_siteops_session() -> None:
    _SITEOPS_STATE["token"] = None
    _SITEOPS_STATE["connected_user"] = None


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_siteops_hs256_jwt(token: str, secret: str) -> Dict[str, Any]:
    """Verify an HS256 JWT issued by siteops-platform using SITEOPS_JWT_SECRET."""
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid JWT format.",
        )
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unsupported JWT algorithm.",
            )
        expected_sig = hmac.new(
            secret.encode("utf-8"),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="JWT signature verification failed.",
            )
        claims = json.loads(_b64url_decode(payload_b64))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not decode JWT payload.",
        ) from exc

    exp = claims.get("exp")
    if isinstance(exp, (int, float)) and time.time() > float(exp):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="JWT token has expired.",
        )
    return claims


def _map_role_to_portal(raw_roles: Any) -> str:
    if isinstance(raw_roles, list):
        joined = " ".join(str(r) for r in raw_roles).lower()
    else:
        joined = str(raw_roles or "").lower()
    if "admin" in joined or "super" in joined:
        return "Admin"
    if "project" in joined or "manager" in joined:
        return "Project Manager"
    if "viewer" in joined or "management" in joined:
        return "Management"
    return "Depot / Site User"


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


def _normalize_fuel(raw_fuel: Any) -> str:
    text = str(raw_fuel or "").strip()
    low = text.lower()
    if "electric" in low or low == "ev":
        return "Electric"
    if "diesel" in low:
        return "Diesel"
    if "cng" in low:
        return "CNG"
    if "petrol" in low:
        return "Petrol"
    return text.title() if text else "Diesel"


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


def _parse_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        if abs(num) >= 1e14:
            return None
        return num
    except (TypeError, ValueError):
        return None


def _clean_text(val: Any, max_len: int = 100) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s[:max_len] if s else None


def _parse_bool(val: Any) -> Optional[bool]:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return val
    low = str(val).strip().lower()
    if low in ("true", "yes", "1"):
        return True
    if low in ("false", "no", "0"):
        return False
    return None


def _siteops_get_all_pages(
    client: httpx.Client,
    base_url: str,
    service_key: str,
    path: str,
    extra_params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    page = 1
    headers = {"X-Service-Key": service_key}

    while page <= MAX_PAGES:
        params = {"page_size": MAX_PAGE_SIZE, "page": page, **(extra_params or {})}
        resp = client.get(f"{base_url}{path}", params=params, headers=headers)
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"SiteOps {path} returned {resp.status_code}: {resp.text[:200]}",
            )
        body = resp.json()
        if isinstance(body, list):
            return [r for r in body if isinstance(r, dict)]
        if not isinstance(body, dict):
            break
        chunk = body.get("data")
        if isinstance(chunk, list):
            rows.extend(r for r in chunk if isinstance(r, dict))
        elif isinstance(chunk, dict) and isinstance(chunk.get("items"), list):
            rows.extend(r for r in chunk["items"] if isinstance(r, dict))
        pagination = body.get("pagination")
        if not pagination or not pagination.get("has_next"):
            break
        page += 1
    return rows


def _site_matches(site_obj: Dict[str, Any], site_filter: str) -> bool:
    needle = site_filter.strip().lower()
    if not needle:
        return True
    candidates = [
        str(site_obj.get("name") or ""),
        str(site_obj.get("code") or ""),
        str(site_obj.get("cms_code") or ""),
    ]
    return any(needle in c.lower() for c in candidates if c)


def _sync_vehicle_statutory_docs(
    db: Session,
    vehicle: Vehicle,
    v_raw: Dict[str, Any],
) -> None:
    """Populate initial statutory compliance fields from SiteOps vehicle master if available."""
    doc_specs: List[Tuple[DocumentType, Dict[str, Any]]] = [
        (
            DocumentType.VEHICLE_REGISTRATION,
            {
                "document_number": v_raw.get("registration_no") or v_raw.get("vehicle_no"),
                "issue_date": _parse_date(
                    v_raw.get("registration_issue_date") or v_raw.get("date_of_reg")
                ),
                "government_fee": _parse_float(v_raw.get("registration_fee")),
                "receipt_number": v_raw.get("registration_receipt_no"),
                "external_doc_url": v_raw.get("rc_copy"),
            },
        ),
        (
            DocumentType.FITNESS_CERTIFICATE,
            {
                "document_number": v_raw.get("fitness_cert_no"),
                "issue_date": _parse_date(v_raw.get("fitness_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("fitness_expiry_date")),
                "government_fee": _parse_float(v_raw.get("fitness_fee")),
                "receipt_number": v_raw.get("fitness_receipt_no"),
                "external_doc_url": v_raw.get("fitness_doc"),
            },
        ),
        (
            DocumentType.ROAD_TAX,
            {
                "document_number": v_raw.get("road_tax_no"),
                "issue_date": _parse_date(v_raw.get("road_tax_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("road_tax_expiry_date")),
                "government_fee": _parse_float(v_raw.get("road_tax_fee")),
                "receipt_number": v_raw.get("road_tax_receipt_no"),
                "external_doc_url": v_raw.get("road_tax_receipt_doc"),
            },
        ),
        (
            DocumentType.STATE_PERMIT,
            {
                "document_number": v_raw.get("state_permit_no"),
                "issue_date": _parse_date(v_raw.get("state_permit_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("state_permit_expiry_date")),
                "government_fee": _parse_float(v_raw.get("state_permit_fee")),
                "receipt_number": v_raw.get("state_permit_receipt_no"),
                "external_doc_url": v_raw.get("state_permit_receipt_doc"),
            },
        ),
        (
            DocumentType.NATIONAL_PERMIT,
            {
                "document_number": v_raw.get("national_permit_no"),
                "issue_date": _parse_date(v_raw.get("national_permit_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("national_permit_expiry_date")),
                "government_fee": _parse_float(v_raw.get("national_permit_fee")),
                "receipt_number": v_raw.get("national_permit_receipt_no"),
                "external_doc_url": v_raw.get("national_permit_receipt_doc"),
            },
        ),
        (
            DocumentType.PUC,
            {
                "document_number": v_raw.get("puc_no"),
                "issue_date": _parse_date(v_raw.get("puc_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("puc_expiry_date")),
                "government_fee": _parse_float(v_raw.get("puc_fee")),
                "receipt_number": v_raw.get("puc_receipt_no"),
                "external_doc_url": v_raw.get("puc_receipt_doc"),
            },
        ),
        (
            DocumentType.VLDT_CERTIFICATION,
            {
                "document_number": v_raw.get("vldt_no"),
                "issue_date": _parse_date(v_raw.get("vldt_issue_date")),
                "valid_upto_date": _parse_date(v_raw.get("vldt_expiry_date")),
                "government_fee": _parse_float(v_raw.get("vldt_fee")),
                "receipt_number": v_raw.get("vldt_receipt_no"),
                "external_doc_url": v_raw.get("vldt_receipt_doc"),
                "is_registered_on_vahan": _parse_bool(v_raw.get("vldt_reg_vahan")),
            },
        ),
        (
            DocumentType.TROLLEY_REGISTRATION,
            {
                "document_number": v_raw.get("trolley_reg_no"),
                "issue_date": _parse_date(v_raw.get("trolley_reg_issue_date")),
                "government_fee": _parse_float(v_raw.get("trolley_reg_fee")),
                "receipt_number": v_raw.get("trolley_reg_receipt_no"),
                "external_doc_url": v_raw.get("trolley_reg_receipt_doc"),
                "is_registered_on_vahan": _parse_bool(v_raw.get("trolley_reg_vahan")),
                "rfid_number": v_raw.get("rfid_no"),
            },
        ),
    ]

    for doc_type, fields in doc_specs:
        # Respect BR-03 & BR-04
        if doc_type == DocumentType.PUC and vehicle.fuel_type.lower() != "diesel":
            continue
        if (
            doc_type == DocumentType.TROLLEY_REGISTRATION
            and "trailer" not in vehicle.vehicle_type.lower()
        ):
            continue

        has_any = any(v is not None and v != "" for v in fields.values())
        if not has_any:
            continue

        doc = (
            db.query(StatutoryDocument)
            .filter(
                StatutoryDocument.vehicle_id == vehicle.id,
                StatutoryDocument.document_type == doc_type.value,
            )
            .first()
        )
        is_new_doc = doc is None
        prev_valid_upto = doc.valid_upto_date if doc is not None else None
        if doc is None:
            doc = StatutoryDocument(
                vehicle_id=vehicle.id,
                document_type=doc_type.value,
                created_by="SiteOps Sync",
                updated_by="SiteOps Sync",
            )
            db.add(doc)
        elif doc.updated_by != "SiteOps Sync":
            # Do not overwrite locally edited document values, only attach external URL if missing
            if not doc.external_doc_url and fields.get("external_doc_url"):
                doc.external_doc_url = fields["external_doc_url"]
            continue

        for key, val in fields.items():
            if val is not None and val != "":
                if key in ("document_number", "receipt_number", "rfid_number"):
                    val = _clean_text(val, 100)
                elif key == "external_doc_url":
                    val = _clean_text(val, 1000)
                if val is not None:
                    setattr(doc, key, val)
        db.flush()

        date_changed = is_new_doc or (doc.valid_upto_date != prev_valid_upto)
        if doc.valid_upto_date is not None:
            needs_notif = date_changed or (
                db.query(ExpiryNotification)
                .filter(
                    ExpiryNotification.statutory_document_id == doc.id,
                    ExpiryNotification.valid_upto_date == doc.valid_upto_date,
                    ExpiryNotification.status.in_(["PENDING", "SENT"]),
                )
                .first()
                is None
            )
            if needs_notif:
                rebuild_notifications_for_document(db=db, vehicle=vehicle, doc=doc)


def _upsert_site_catalog(
    db: Session,
    all_sites: List[Dict[str, Any]],
    now: datetime,
) -> List[Site]:
    """Persist every onboarded SiteOps site so the UI site dropdown lists all sites."""
    rows: List[Site] = []
    for site_obj in all_sites:
        site_uuid = str(site_obj.get("id") or "")
        site_name = str(site_obj.get("name") or site_obj.get("code") or "").strip()
        if not site_name:
            continue
        site_code_num = str(site_obj.get("code") or "").strip()
        canonical_code = site_name.upper()
        location = str(site_obj.get("location") or "").strip()

        site_row = db.query(Site).filter(Site.code == canonical_code).first()
        if site_row is None:
            site_row = Site(
                code=canonical_code,
                name=site_name,
                siteops_site_id=site_uuid or None,
                address=location or site_code_num or None,
                is_active=True,
                source="siteops",
                last_synced_at=now,
            )
            db.add(site_row)
        else:
            site_row.name = site_name
            site_row.siteops_site_id = site_uuid or site_row.siteops_site_id
            site_row.address = location or site_row.address
            site_row.source = "siteops"
            site_row.last_synced_at = now
        rows.append(site_row)
    db.flush()
    return rows


def sync_all_sites_catalog(
    db: Session,
    base_url_override: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> List[Site]:
    settings = get_settings()
    base_url = (base_url_override or settings.siteops_base_url).rstrip("/")
    service_key = settings.siteops_service_key.strip()
    if not service_key:
        return db.query(Site).order_by(Site.code.asc()).all()

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        all_sites = _siteops_get_all_pages(
            client, base_url, service_key, "/onboarding/sites/dropdown"
        )
        if not all_sites:
            all_sites = _siteops_get_all_pages(
                client, base_url, service_key, "/onboarding/sites"
            )
        _upsert_site_catalog(db, all_sites, datetime.now(timezone.utc))
        db.commit()
        return db.query(Site).order_by(Site.code.asc()).all()
    finally:
        if own_client:
            client.close()


def sync_from_siteops(
    db: Session,
    site_filter: Optional[str] = None,
    replace_other_sites: bool = True,
    base_url_override: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> EnmSyncResult:
    """Connect directly to SiteOps Platform using X-Service-Key and sync all sites catalog + matching site(s) vehicles."""
    settings = get_settings()
    base_url = (base_url_override or settings.siteops_base_url).rstrip("/")
    service_key = settings.siteops_service_key.strip()
    target_filter = (
        site_filter or settings.siteops_site_filter or settings.enm_pro_site_filter or "TMBPL"
    ).strip()

    if not service_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SITEOPS_SERVICE_KEY is not configured.",
        )

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)

    try:
        all_sites = _siteops_get_all_pages(
            client, base_url, service_key, "/onboarding/sites/dropdown"
        )
        if not all_sites:
            all_sites = _siteops_get_all_pages(
                client, base_url, service_key, "/onboarding/sites"
            )

        now = datetime.now(timezone.utc)
        _upsert_site_catalog(db, all_sites, now)

        is_all = target_filter.upper() in ("ALL", "*")
        matched_sites = (
            all_sites
            if is_all
            else [s for s in all_sites if _site_matches(s, target_filter)]
        )
        if not matched_sites:
            available = ", ".join(
                sorted(str(s.get("name") or s.get("code") or "") for s in all_sites)
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No site matching '{target_filter}' found in SiteOps. Available: {available}",
            )

        synced_sites: List[Site] = []
        created_count = 0
        updated_count = 0
        total_fetched = 0

        site_meta_by_id: Dict[str, Tuple[str, str]] = {}
        for site_obj in all_sites:
            s_id = str(site_obj.get("id") or "")
            s_name = str(site_obj.get("name") or site_obj.get("code") or "").strip()
            s_loc = str(site_obj.get("location") or "").strip()
            if s_id and s_name:
                site_meta_by_id[s_id] = (
                    s_name.upper(),
                    f"{s_name} ({s_loc})" if s_loc else s_name,
                )

        if is_all:
            synced_sites = [
                db.query(Site).filter(Site.code == str(s.get("name") or s.get("code") or "").strip().upper()).first()
                for s in all_sites
            ]
            synced_sites = [s for s in synced_sites if s is not None]
            fetch_batches: List[Tuple[Optional[str], Optional[str], List[Dict[str, Any]]]] = [
                (
                    None,
                    None,
                    _siteops_get_all_pages(client, base_url, service_key, "/master/vehicles"),
                )
            ]
        else:
            fetch_batches = []
            for site_obj in matched_sites:
                site_uuid = str(site_obj.get("id") or "")
                site_name = str(site_obj.get("name") or target_filter).strip()
                canonical_code = site_name.upper()
                location = str(site_obj.get("location") or "").strip()
                depot_label = f"{site_name} ({location})" if location else site_name
                site_row = db.query(Site).filter(Site.code == canonical_code).first()
                if site_row is not None:
                    synced_sites.append(site_row)
                v_list = _siteops_get_all_pages(
                    client,
                    base_url,
                    service_key,
                    "/master/vehicles",
                    {"site_id": site_uuid},
                )
                fetch_batches.append((canonical_code, depot_label, v_list))

        for default_code, default_depot, vehicles_raw in fetch_batches:
            total_fetched += len(vehicles_raw)

            for v_raw in vehicles_raw:
                if v_raw.get("is_active") is False:
                    continue
                reg_no = str(v_raw.get("vehicle_no") or "").strip().upper()
                if not reg_no:
                    continue

                canonical_code = default_code or "UNASSIGNED"
                depot_label = default_depot or "Unassigned Site"
                v_sites = v_raw.get("sites")
                if isinstance(v_sites, list) and v_sites and isinstance(v_sites[0], dict):
                    vs_id = str(v_sites[0].get("id") or "")
                    vs_name = str(v_sites[0].get("name") or "").strip()
                    if vs_id in site_meta_by_id:
                        canonical_code, depot_label = site_meta_by_id[vs_id]
                    elif vs_name:
                        canonical_code = vs_name.upper()
                        depot_label = vs_name

                v_type = _normalize_vehicle_type(v_raw.get("vehicle_type_name"))
                fuel_type = _normalize_fuel(v_raw.get("fuel"))
                make = str(v_raw.get("make") or "").strip()
                model = str(v_raw.get("model") or "").strip()
                make_model = " ".join(p for p in (make, model) if p) or None
                mfg_year = v_raw.get("manufacture_year")
                ext_id = str(v_raw.get("id")) if v_raw.get("id") else None

                existing_v = (
                    db.query(Vehicle).filter(Vehicle.vehicle_number == reg_no).first()
                )
                if existing_v is None:
                    vehicle_row = Vehicle(
                        vehicle_number=reg_no,
                        vehicle_type=v_type,
                        fuel_type=fuel_type,
                        depot_site=depot_label,
                        site_code=canonical_code,
                        make_model=make_model,
                        external_id=ext_id,
                        source="siteops",
                        registration_year=int(mfg_year) if mfg_year else None,
                    )
                    db.add(vehicle_row)
                    db.flush()
                    created_count += 1
                else:
                    vehicle_row = existing_v
                    vehicle_row.vehicle_type = v_type
                    vehicle_row.fuel_type = fuel_type
                    vehicle_row.depot_site = depot_label
                    vehicle_row.site_code = canonical_code
                    vehicle_row.make_model = make_model or vehicle_row.make_model
                    vehicle_row.external_id = ext_id or vehicle_row.external_id
                    vehicle_row.source = "siteops"
                    if mfg_year:
                        vehicle_row.registration_year = int(mfg_year)
                    updated_count += 1

                _sync_vehicle_statutory_docs(db, vehicle_row, v_raw)

        removed_other = 0
        if replace_other_sites:
            for v in db.query(Vehicle).all():
                if v.source != "local":
                    continue
                matches = is_all or (
                    (v.site_code and target_filter.lower() in v.site_code.lower())
                    or (target_filter.lower() in v.depot_site.lower())
                )
                if not matches or is_all:
                    db.delete(v)
                    removed_other += 1

        db.commit()
        for s in synced_sites:
            db.refresh(s)

        result = EnmSyncResult(
            enm_pro_api_url=base_url,
            site_filter=target_filter,
            matched_sites=[SiteOut.model_validate(s) for s in synced_sites],
            vehicles_fetched=total_fetched,
            created_vehicles=created_count,
            updated_vehicles=updated_count,
            removed_non_mbmt=removed_other,
            skipped_non_mbmt=max(0, len(all_sites) - len(matched_sites)),
            synced_at=now,
            message=(
                f"Direct SiteOps sync complete: {len(synced_sites)} {target_filter} site(s), "
                f"{created_count + updated_count} vehicle(s)."
            ),
        )
        _SITEOPS_STATE["status"] = "connected"
        _SITEOPS_STATE["message"] = result.message
        return result
    except HTTPException as exc:
        _SITEOPS_STATE["status"] = "error"
        _SITEOPS_STATE["message"] = str(exc.detail)
        raise
    except httpx.HTTPError as exc:
        _SITEOPS_STATE["status"] = "error"
        _SITEOPS_STATE["message"] = f"Cannot reach SiteOps at {base_url}: {exc}"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Cannot reach SiteOps at {base_url}: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()


def _resolve_siteops_username(
    client: httpx.Client,
    base_url: str,
    service_key: str,
    handle: str,
) -> Optional[str]:
    """Look up the exact case-preserved username in SiteOps (since /auth/login is case-sensitive)."""
    if not service_key or not handle.strip():
        return None
    try:
        rows = _siteops_get_all_pages(
            client, base_url, service_key, "/users/", {"search": handle.strip()}
        )
    except HTTPException:
        return None
    except httpx.HTTPError:
        return None

    needle = handle.strip().lower()
    for row in rows:
        uname = str(row.get("username") or "").strip()
        email = str(row.get("email") or "").strip().lower()
        if uname.lower() == needle or (email and email == needle):
            return uname or None
    return None


def _attempt_siteops_password_login(
    client: httpx.Client,
    base_url: str,
    username_candidate: str,
    password: str,
) -> Optional[Dict[str, Any]]:
    resp = client.post(
        f"{base_url}/auth/login",
        data={
            "grant_type": "password",
            "username": username_candidate,
            "password": password,
        },
    )
    if resp.status_code == 401:
        return None
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"SiteOps auth returned {resp.status_code}",
        )
    body = resp.json()
    if body.get("result") is not True or not isinstance(body.get("data"), dict):
        return None
    return body["data"]


def login_direct_siteops(
    db: Session,
    username: str,
    password: str,
    site_filter: Optional[str] = None,
    replace_other_sites: bool = True,
    base_url_override: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> EnmLoginResponse:
    """Authenticate directly against SiteOps /auth/login (form-encoded, case-resolved) and sync site vehicles."""
    settings = get_settings()
    base_url = (base_url_override or settings.siteops_base_url).rstrip("/")
    target_filter = (site_filter or settings.siteops_site_filter or "TMBPL").strip()
    raw_handle = username.strip()

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        candidates: List[str] = []
        canonical = _resolve_siteops_username(
            client, base_url, settings.siteops_service_key.strip(), raw_handle
        )
        for cand in (canonical, raw_handle, raw_handle.lower()):
            if cand and cand not in candidates:
                candidates.append(cand)

        data: Optional[Dict[str, Any]] = None
        matched_username = raw_handle
        for cand in candidates:
            data = _attempt_siteops_password_login(client, base_url, cand, password)
            if data is not None:
                matched_username = cand
                break

        if data is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="SiteOps login failed (401): Invalid username or password.",
            )

        access_token = str(data.get("access_token") or "")
        user_info = data.get("user") if isinstance(data.get("user"), dict) else data
        claims: Dict[str, Any] = {}
        if access_token and settings.siteops_jwt_secret:
            try:
                claims = verify_siteops_hs256_jwt(access_token, settings.siteops_jwt_secret)
            except HTTPException:
                claims = {}

        user_name = str(
            user_info.get("full_name")
            or user_info.get("name")
            or claims.get("name")
            or user_info.get("username")
            or matched_username
        )
        roles = user_info.get("roles") or claims.get("roles") or user_info.get("role") or []
        site_ids = [
            str(s)
            for s in (user_info.get("site_ids") or claims.get("site_ids") or [])
            if s
        ]

        _SITEOPS_STATE["token"] = access_token
        _SITEOPS_STATE["connected_user"] = user_name

        sync_result: Optional[EnmSyncResult] = None
        sync_warning: Optional[str] = None
        if settings.siteops_service_key:
            try:
                sync_result = sync_from_siteops(
                    db=db,
                    site_filter=target_filter,
                    replace_other_sites=replace_other_sites,
                    base_url_override=base_url,
                    http_client=client,
                )
            except HTTPException as exc:
                sync_warning = str(exc.detail)

        return EnmLoginResponse(
            user_id=str(user_info.get("username") or matched_username),
            user_name=user_name,
            user_role=", ".join(str(r) for r in roles) if isinstance(roles, list) else str(roles or ""),
            portal_role=_map_role_to_portal(roles),
            site_access=site_ids,
            available_sites=[s.code for s in sync_result.matched_sites] if sync_result else [],
            sync_result=sync_result,
            sync_warning=sync_warning,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Cannot reach SiteOps at {base_url}: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()


def token_login_direct_siteops(
    db: Session,
    access_token: str,
    site_filter: Optional[str] = None,
    replace_other_sites: bool = True,
    base_url_override: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> EnmLoginResponse:
    """Verify either a SiteOps HS256 JWT (Option A) or an enm_pro JWT via /auth/me (Option B)."""
    settings = get_settings()
    clean_token = access_token.strip()
    if clean_token.lower().startswith("bearer "):
        clean_token = clean_token[7:].strip()

    user_id = ""
    user_name = ""
    roles: Any = []
    site_ids: List[str] = []

    verified = False
    if settings.siteops_jwt_secret:
        try:
            claims = verify_siteops_hs256_jwt(clean_token, settings.siteops_jwt_secret)
            user_id = str(claims.get("username") or claims.get("sub") or "siteops_user")
            user_name = str(claims.get("name") or claims.get("email") or user_id)
            roles = claims.get("roles") or []
            site_ids = [str(s) for s in (claims.get("site_ids") or []) if s]
            verified = True
        except HTTPException:
            verified = False

    if not verified and settings.enm_pro_api_url:
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=10.0)
        try:
            resp = client.get(
                f"{settings.enm_pro_api_url.rstrip('/')}/auth/me",
                headers={"Authorization": f"Bearer {clean_token}"},
            )
            if resp.status_code == 200:
                u = resp.json()
                user_id = str(u.get("user_id") or u.get("email") or "enm_user")
                user_name = str(u.get("name") or user_id)
                roles = u.get("roles") or ([u.get("role")] if u.get("role") else [])
                site_ids = [str(s) for s in (u.get("site_access") or []) if s]
                verified = True
        except httpx.HTTPError:
            pass
        finally:
            if own_client:
                client.close()

    if not verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token (failed SiteOps JWT and enm_pro verification).",
        )

    _SITEOPS_STATE["token"] = clean_token
    _SITEOPS_STATE["connected_user"] = user_name

    sync_result: Optional[EnmSyncResult] = None
    sync_warning: Optional[str] = None
    if settings.siteops_service_key:
        try:
            sync_result = sync_from_siteops(
                db=db,
                site_filter=site_filter,
                replace_other_sites=replace_other_sites,
                base_url_override=base_url_override,
                http_client=http_client,
            )
        except HTTPException as exc:
            sync_warning = str(exc.detail)

    return EnmLoginResponse(
        user_id=user_id,
        user_name=user_name,
        user_role=", ".join(str(r) for r in roles) if isinstance(roles, list) else str(roles or ""),
        portal_role=_map_role_to_portal(roles),
        site_access=site_ids,
        available_sites=[s.code for s in sync_result.matched_sites] if sync_result else [],
        sync_result=sync_result,
        sync_warning=sync_warning,
    )


def get_ms_sso_config() -> Dict[str, Any]:
    settings = get_settings()
    enabled = bool(settings.ms_tenant_id.strip() and settings.ms_client_id.strip())
    if not enabled:
        return {"enabled": False, "scopes": ["openid", "profile", "email"]}
    tenant = settings.ms_tenant_id.strip()
    return {
        "enabled": True,
        "tenant_id": tenant,
        "client_id": settings.ms_client_id.strip(),
        "authority": f"https://login.microsoftonline.com/{tenant}",
        "scopes": ["openid", "profile", "email"],
    }


def _decode_jwt_claims_unverified(token: str) -> Dict[str, Any]:
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Microsoft id_token format.",
        )
    try:
        return json.loads(_b64url_decode(parts[1]))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not decode Microsoft id_token claims.",
        ) from exc


def sso_exchange_and_login(
    db: Session,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    site_filter: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> EnmLoginResponse:
    """Redeem Microsoft Entra ID authorization code server-side, look up user in SiteOps, and sync."""
    settings = get_settings()
    tenant = settings.ms_tenant_id.strip()
    client_id = settings.ms_client_id.strip()
    client_secret = settings.ms_client_secret.strip()
    if not tenant or not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Microsoft SSO is not configured on this server.",
        )

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
        resp = client.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
        )
        if resp.status_code >= 400:
            err_body = resp.json() if "application/json" in resp.headers.get("content-type", "") else {}
            detail = err_body.get("error_description") or err_body.get("error") or resp.text
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Microsoft rejected the sign-in: {detail}",
            )

        id_token = resp.json().get("id_token")
        if not id_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Microsoft returned no id_token.",
            )

        claims = _decode_jwt_claims_unverified(str(id_token))
        if claims.get("aud") != client_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Microsoft token audience mismatch.",
            )
        exp = claims.get("exp")
        if isinstance(exp, (int, float)) and time.time() > float(exp):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Microsoft token is expired.",
            )

        email = str(
            claims.get("email")
            or claims.get("preferred_username")
            or claims.get("upn")
            or ""
        ).strip().lower()
        if not email:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Microsoft token carries no email claim.",
            )

        user_name = str(claims.get("name") or email)
        user_id = email
        roles: Any = []
        site_ids: List[str] = []

        service_key = settings.siteops_service_key.strip()
        base_url = settings.siteops_base_url.rstrip("/")
        if service_key:
            try:
                rows = _siteops_get_all_pages(
                    client, base_url, service_key, "/users/", {"search": email}
                )
                matched = next(
                    (r for r in rows if str(r.get("email") or "").strip().lower() == email),
                    None,
                )
                if matched:
                    sub = str(matched.get("id") or "")
                    user_id = str(matched.get("username") or email)
                    user_name = str(matched.get("full_name") or matched.get("name") or user_name)
                    if sub:
                        roles_resp = client.get(
                            f"{base_url}/access-control/users/{sub}/roles",
                            headers={"X-Service-Key": service_key},
                        )
                        if roles_resp.status_code == 200:
                            r_data = (roles_resp.json().get("data") or {}).get("roles") or []
                            roles = [r.get("name") for r in r_data if isinstance(r, dict) and r.get("name")]
                        prof_resp = client.get(
                            f"{base_url}/users/{sub}",
                            headers={"X-Service-Key": service_key},
                        )
                        if prof_resp.status_code == 200:
                            p_data = prof_resp.json().get("data") or {}
                            site_ids = [str(i) for i in (p_data.get("site_ids") or []) if i]
            except Exception:
                pass

        _SITEOPS_STATE["token"] = str(id_token)
        _SITEOPS_STATE["connected_user"] = user_name

        sync_result: Optional[EnmSyncResult] = None
        sync_warning: Optional[str] = None
        if service_key:
            try:
                sync_result = sync_from_siteops(
                    db=db,
                    site_filter=site_filter,
                    replace_other_sites=True,
                    http_client=client,
                )
            except HTTPException as exc:
                sync_warning = str(exc.detail)

        return EnmLoginResponse(
            user_id=user_id,
            user_name=user_name,
            user_role=", ".join(str(r) for r in roles) if isinstance(roles, list) else str(roles or ""),
            portal_role=_map_role_to_portal(roles),
            site_access=site_ids,
            available_sites=[s.code for s in sync_result.matched_sites] if sync_result else [],
            sync_result=sync_result,
            sync_warning=sync_warning,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Microsoft SSO communication failed: {exc}",
        ) from exc
    finally:
        if own_client:
            client.close()
