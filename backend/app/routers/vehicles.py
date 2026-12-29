from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import ActorContext, get_current_actor, require_edit_permission
from app.models import (
    DocumentType,
    ExpiryNotification,
    NotificationStatus,
    StatutoryDocument,
    Vehicle,
)
from app.schemas import (
    DashboardOverview,
    DashboardSummary,
    DepotBreakdownItem,
    DocumentTypeBreakdownItem,
    ExpiringAlertItem,
    VehicleComplianceMatrixRow,
    VehicleComplianceOverview,
    VehicleCreate,
    VehicleOut,
)
from app.services.compliance import (
    DOCUMENT_METADATA,
    ORDERED_DOC_TYPES,
    build_insurance_out,
    serialize_statutory_document,
)

router = APIRouter(tags=["Vehicles & Compliance"])


def _compute_dashboard_overview(
    db: Session, site_code: Optional[str] = None
) -> DashboardOverview:
    query = db.query(Vehicle)
    if site_code and site_code.strip().upper() not in ("ALL", "*"):
        sc = site_code.strip()
        query = query.filter(
            (Vehicle.site_code.ilike(sc)) | (Vehicle.depot_site.ilike(f"%{sc}%"))
        )
    vehicles = query.order_by(Vehicle.vehicle_number.asc()).all()
    settings = get_settings()

    compliant_vehicles = 0
    expiring_soon = 0
    expired = 0
    pending_mandatory = 0

    vehicle_matrix: List[VehicleComplianceMatrixRow] = []
    expiring_alerts: List[ExpiringAlertItem] = []
    depot_map: Dict[str, Dict[str, int]] = {}
    doc_type_stats: Dict[DocumentType, Dict[str, int]] = {
        dt: {"valid": 0, "expiring_soon": 0, "expired": 0, "pending": 0}
        for dt in ORDERED_DOC_TYPES
    }

    for vehicle in vehicles:
        doc_map = {
            DocumentType(d.document_type): d for d in vehicle.statutory_documents
        }
        insurance = build_insurance_out(vehicle)

        v_applicable = 0
        v_valid = 0
        v_expiring = 0
        v_expired = 0
        v_pending = 0
        next_expiry_doc: Optional[str] = None
        next_expiry_date = None
        next_expiry_days: Optional[int] = None

        for doc_type in ORDERED_DOC_TYPES:
            serialized = serialize_statutory_document(
                vehicle, doc_type, doc_map.get(doc_type), api_prefix=settings.api_prefix
            )
            if not serialized.is_applicable:
                continue

            v_applicable += 1
            if serialized.status == "Valid":
                v_valid += 1
                doc_type_stats[doc_type]["valid"] += 1
            elif serialized.status == "Expiring Soon":
                v_expiring += 1
                expiring_soon += 1
                doc_type_stats[doc_type]["expiring_soon"] += 1
            elif serialized.status == "Expired":
                v_expired += 1
                expired += 1
                doc_type_stats[doc_type]["expired"] += 1
            elif serialized.status == "Pending" and serialized.is_mandatory:
                v_pending += 1
                pending_mandatory += 1
                doc_type_stats[doc_type]["pending"] += 1

            if serialized.valid_upto_date is not None and serialized.days_remaining is not None:
                if (
                    next_expiry_days is None
                    or serialized.days_remaining < next_expiry_days
                ):
                    next_expiry_days = serialized.days_remaining
                    next_expiry_date = serialized.valid_upto_date
                    next_expiry_doc = serialized.document_label

                if serialized.status in ("Expiring Soon", "Expired"):
                    expiring_alerts.append(
                        ExpiringAlertItem(
                            vehicle_id=vehicle.id,
                            vehicle_number=vehicle.vehicle_number,
                            vehicle_type=vehicle.vehicle_type,
                            depot_site=vehicle.depot_site,
                            document_type=serialized.document_type.value,
                            document_label=serialized.document_label,
                            document_number=serialized.document_number,
                            valid_upto_date=serialized.valid_upto_date,
                            days_remaining=serialized.days_remaining,
                            status=serialized.status,
                        )
                    )

        if v_expired > 0 or v_pending > 0:
            overall_status = "Action Required"
        elif v_expiring > 0 or insurance.status in ("Expired", "Expiring Soon"):
            overall_status = "Expiring Soon"
        else:
            overall_status = "Compliant"

        if v_expired == 0 and v_pending == 0 and v_expiring == 0:
            compliant_vehicles += 1
            is_vehicle_compliant = True
        else:
            is_vehicle_compliant = False

        depot_entry = depot_map.setdefault(
            vehicle.depot_site,
            {"total": 0, "compliant": 0, "attention": 0},
        )
        depot_entry["total"] += 1
        if is_vehicle_compliant:
            depot_entry["compliant"] += 1
        else:
            depot_entry["attention"] += 1

        vehicle_matrix.append(
            VehicleComplianceMatrixRow(
                vehicle_id=vehicle.id,
                vehicle_number=vehicle.vehicle_number,
                vehicle_type=vehicle.vehicle_type,
                fuel_type=vehicle.fuel_type,
                depot_site=vehicle.depot_site,
                applicable_count=v_applicable,
                valid_count=v_valid,
                expiring_soon_count=v_expiring,
                expired_count=v_expired,
                pending_count=v_pending,
                overall_status=overall_status,
                insurance_status=insurance.status,
                insurance_valid_upto=insurance.valid_upto,
                next_expiry_doc=next_expiry_doc,
                next_expiry_date=next_expiry_date,
                next_expiry_days=next_expiry_days,
            )
        )

    pending_notifs = (
        db.query(ExpiryNotification)
        .filter(ExpiryNotification.status == NotificationStatus.PENDING.value)
        .count()
    )
    sent_notifs = (
        db.query(ExpiryNotification)
        .filter(ExpiryNotification.status == NotificationStatus.SENT.value)
        .count()
    )

    summary = DashboardSummary(
        total_vehicles=len(vehicles),
        compliant_vehicles=compliant_vehicles,
        expiring_soon_documents=expiring_soon,
        expired_documents=expired,
        pending_mandatory_documents=pending_mandatory,
        pending_notifications=pending_notifs,
        sent_notifications=sent_notifs,
    )

    compliance_rate = (
        round((compliant_vehicles / len(vehicles)) * 100.0, 1) if vehicles else 0.0
    )

    expiring_alerts.sort(key=lambda a: a.days_remaining)

    depot_breakdown = [
        DepotBreakdownItem(
            depot_site=depot_name,
            total_vehicles=counts["total"],
            compliant_vehicles=counts["compliant"],
            attention_needed=counts["attention"],
        )
        for depot_name, counts in sorted(depot_map.items())
    ]

    document_type_breakdown = [
        DocumentTypeBreakdownItem(
            document_type=dt.value,
            document_label=DOCUMENT_METADATA[dt].label,
            valid_count=doc_type_stats[dt]["valid"],
            expiring_soon_count=doc_type_stats[dt]["expiring_soon"],
            expired_count=doc_type_stats[dt]["expired"],
            pending_count=doc_type_stats[dt]["pending"],
        )
        for dt in ORDERED_DOC_TYPES
    ]

    return DashboardOverview(
        summary=summary,
        compliance_rate_percent=compliance_rate,
        vehicle_matrix=vehicle_matrix,
        expiring_alerts=expiring_alerts,
        depot_breakdown=depot_breakdown,
        document_type_breakdown=document_type_breakdown,
    )


@router.get("/dashboard/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    site_code: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> DashboardSummary:
    return _compute_dashboard_overview(db, site_code=site_code).summary


@router.get("/dashboard/overview", response_model=DashboardOverview)
def get_dashboard_overview(
    site_code: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> DashboardOverview:
    return _compute_dashboard_overview(db, site_code=site_code)


@router.get("/vehicles", response_model=List[VehicleOut])
def list_vehicles(
    search: Optional[str] = Query(default=None),
    site_code: Optional[str] = Query(default=None),
    vehicle_type: Optional[str] = Query(default=None),
    fuel_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> List[Vehicle]:
    query = db.query(Vehicle)
    if site_code and site_code.strip().upper() not in ("ALL", "*"):
        sc = site_code.strip()
        query = query.filter(
            (Vehicle.site_code.ilike(sc)) | (Vehicle.depot_site.ilike(f"%{sc}%"))
        )
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            (Vehicle.vehicle_number.ilike(term)) | (Vehicle.depot_site.ilike(term))
        )
    if vehicle_type:
        query = query.filter(Vehicle.vehicle_type.ilike(vehicle_type))
    if fuel_type:
        query = query.filter(Vehicle.fuel_type.ilike(fuel_type))
    return query.order_by(Vehicle.vehicle_number.asc()).all()


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    payload: VehicleCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> Vehicle:
    require_edit_permission(actor)
    existing = (
        db.query(Vehicle)
        .filter(Vehicle.vehicle_number == payload.vehicle_number.strip().upper())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vehicle {payload.vehicle_number} already exists in Vehicle Master.",
        )

    data = payload.model_dump()
    data["vehicle_number"] = data["vehicle_number"].strip().upper()
    vehicle = Vehicle(**data)
    db.add(vehicle)
    db.commit()
    db.refresh(vehicle)
    return vehicle


@router.get("/vehicles/{vehicle_id}", response_model=VehicleOut)
def get_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> Vehicle:
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    return vehicle


@router.get("/vehicles/{vehicle_id}/compliance", response_model=VehicleComplianceOverview)
def get_vehicle_compliance(
    vehicle_id: int,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> VehicleComplianceOverview:
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")

    settings = get_settings()
    doc_map: Dict[DocumentType, StatutoryDocument] = {
        DocumentType(d.document_type): d for d in vehicle.statutory_documents
    }

    serialized_docs = []
    summary: Dict[str, int] = {
        "applicable": 0,
        "valid": 0,
        "expiring_soon": 0,
        "expired": 0,
        "pending": 0,
    }

    for doc_type in ORDERED_DOC_TYPES:
        item = serialize_statutory_document(
            vehicle, doc_type, doc_map.get(doc_type), api_prefix=settings.api_prefix
        )
        serialized_docs.append(item)
        if item.is_applicable:
            summary["applicable"] += 1
            if item.status == "Valid":
                summary["valid"] += 1
            elif item.status == "Expiring Soon":
                summary["expiring_soon"] += 1
            elif item.status == "Expired":
                summary["expired"] += 1
            elif item.status == "Pending":
                summary["pending"] += 1

    return VehicleComplianceOverview(
        vehicle=VehicleOut.model_validate(vehicle),
        insurance=build_insurance_out(vehicle),
        documents=serialized_docs,
        summary=summary,
    )
