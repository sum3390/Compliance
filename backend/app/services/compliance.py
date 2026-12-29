from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

from fastapi import HTTPException, status

from app.models import DocumentType, StatutoryDocument, Vehicle
from app.schemas import (
    StatutoryDocumentOut,
    StatutoryDocumentUpsert,
    VehicleInsuranceOut,
)


@dataclass(frozen=True)
class DocumentMetadata:
    doc_type: DocumentType
    label: str
    is_mandatory: bool
    has_valid_upto: bool
    has_vahan_toggle: bool = False
    has_rfid: bool = False


DOCUMENT_METADATA: Dict[DocumentType, DocumentMetadata] = {
    DocumentType.VEHICLE_REGISTRATION: DocumentMetadata(
        doc_type=DocumentType.VEHICLE_REGISTRATION,
        label="Vehicle Registration Details",
        is_mandatory=True,
        has_valid_upto=False,  # BR-06
    ),
    DocumentType.ROAD_TAX: DocumentMetadata(
        doc_type=DocumentType.ROAD_TAX,
        label="Road Tax",
        is_mandatory=True,
        has_valid_upto=True,
    ),
    DocumentType.NATIONAL_PERMIT: DocumentMetadata(
        doc_type=DocumentType.NATIONAL_PERMIT,
        label="National Permit",
        is_mandatory=False,  # BR-02: Optional unless government_fee is entered
        has_valid_upto=True,
    ),
    DocumentType.STATE_PERMIT: DocumentMetadata(
        doc_type=DocumentType.STATE_PERMIT,
        label="State Permit",
        is_mandatory=True,
        has_valid_upto=True,
    ),
    DocumentType.FITNESS_CERTIFICATE: DocumentMetadata(
        doc_type=DocumentType.FITNESS_CERTIFICATE,
        label="Fitness Certificate",
        is_mandatory=True,
        has_valid_upto=True,
    ),
    DocumentType.PUC: DocumentMetadata(
        doc_type=DocumentType.PUC,
        label="Pollution Under Control (PUC)",
        is_mandatory=True,
        has_valid_upto=True,
    ),
    DocumentType.VLDT_CERTIFICATION: DocumentMetadata(
        doc_type=DocumentType.VLDT_CERTIFICATION,
        label="VLDT Certification",
        is_mandatory=False,
        has_valid_upto=True,
        has_vahan_toggle=True,  # BR-11
    ),
    DocumentType.TROLLEY_REGISTRATION: DocumentMetadata(
        doc_type=DocumentType.TROLLEY_REGISTRATION,
        label="Trolley Registration Details",
        is_mandatory=True,
        has_valid_upto=False,  # BR-07
        has_vahan_toggle=True,  # BR-11
        has_rfid=True,  # 3.3.9
    ),
}

ORDERED_DOC_TYPES: List[DocumentType] = [
    DocumentType.VEHICLE_REGISTRATION,
    DocumentType.ROAD_TAX,
    DocumentType.NATIONAL_PERMIT,
    DocumentType.STATE_PERMIT,
    DocumentType.FITNESS_CERTIFICATE,
    DocumentType.PUC,
    DocumentType.VLDT_CERTIFICATION,
    DocumentType.TROLLEY_REGISTRATION,
]


def get_document_label(doc_type_str: str) -> str:
    try:
        dt = DocumentType(doc_type_str)
        return DOCUMENT_METADATA[dt].label
    except ValueError:
        return doc_type_str


def is_diesel_vehicle(vehicle: Vehicle) -> bool:
    return vehicle.fuel_type.strip().lower() == "diesel"


def is_trailer_vehicle(vehicle: Vehicle) -> bool:
    return "trailer" in vehicle.vehicle_type.strip().lower()


def is_document_applicable(vehicle: Vehicle, doc_type: DocumentType) -> bool:
    """Apply SRS Section 4 conditional display rules (BR-03, BR-04)."""
    if doc_type == DocumentType.PUC:
        return is_diesel_vehicle(vehicle)
    if doc_type == DocumentType.TROLLEY_REGISTRATION:
        return is_trailer_vehicle(vehicle)
    return True


def _clean_str(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    stripped = val.strip()
    return stripped if stripped else None


def validate_document_payload(
    vehicle: Vehicle,
    doc_type: DocumentType,
    payload: StatutoryDocumentUpsert,
) -> StatutoryDocumentUpsert:
    """Validate incoming document payload against all SRS Business Rules (BR-01..BR-12)."""
    if not is_document_applicable(vehicle, doc_type):
        if doc_type == DocumentType.PUC:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="PUC is applicable only for diesel vehicles (BR-03).",
            )
        if doc_type == DocumentType.TROLLEY_REGISTRATION:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Trolley Registration is applicable only for trailer-type vehicles (BR-04).",
            )

    meta = DOCUMENT_METADATA[doc_type]
    cleaned = StatutoryDocumentUpsert(
        receipt_number=_clean_str(payload.receipt_number),
        document_number=_clean_str(payload.document_number),
        government_fee=payload.government_fee,
        issue_date=payload.issue_date,
        valid_upto_date=payload.valid_upto_date if meta.has_valid_upto else None,
        rfid_number=_clean_str(payload.rfid_number) if meta.has_rfid else None,
        is_registered_on_vahan=(
            payload.is_registered_on_vahan if meta.has_vahan_toggle else None
        ),
    )

    # BR-06 / BR-07: Explicitly reject Valid Upto Date if supplied for Reg / Trolley
    if not meta.has_valid_upto and payload.valid_upto_date is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Valid Upto Date is not applicable for {meta.label}.",
        )

    errors: List[str] = []

    # Check whether National Permit is intentionally left empty (BR-02)
    is_national_permit_empty = (
        doc_type == DocumentType.NATIONAL_PERMIT
        and cleaned.government_fee is None
        and cleaned.document_number is None
        and cleaned.issue_date is None
        and cleaned.valid_upto_date is None
        and cleaned.receipt_number is None
    )

    # For National Permit: mandatory only if Government Fee (or partial details) entered (BR-02)
    require_fields = meta.is_mandatory
    if doc_type == DocumentType.NATIONAL_PERMIT:
        if cleaned.government_fee is not None or not is_national_permit_empty:
            require_fields = True

    if doc_type == DocumentType.VLDT_CERTIFICATION:
        # VLDT can be saved with its VAHAN toggle or full doc fields; if any core field is provided, validate consistently
        has_any_core = any(
            v is not None
            for v in (
                cleaned.document_number,
                cleaned.government_fee,
                cleaned.issue_date,
                cleaned.valid_upto_date,
            )
        )
        if has_any_core:
            require_fields = True
        if cleaned.is_registered_on_vahan is None:
            errors.append(
                "Please select whether VLDT is Registered on VAHAN Portal (Yes / No)."
            )

    if require_fields:
        if not cleaned.document_number:
            errors.append("Document Number is mandatory.")
        if cleaned.government_fee is None:
            errors.append("Government Fee is mandatory.")
        if cleaned.issue_date is None:
            errors.append("Issue Date is mandatory.")
        if meta.has_valid_upto and cleaned.valid_upto_date is None:
            errors.append("Valid Upto Date is mandatory.")

    if doc_type == DocumentType.TROLLEY_REGISTRATION:
        if not cleaned.rfid_number:
            errors.append("RFID Number is mandatory for Trolley Registration.")
        if cleaned.is_registered_on_vahan is None:
            errors.append(
                "Please select whether Trolley is Registered on VAHAN Portal (Yes / No)."
            )

    if (
        cleaned.issue_date is not None
        and cleaned.valid_upto_date is not None
        and cleaned.valid_upto_date < cleaned.issue_date
    ):
        errors.append("Valid Upto Date must be greater than or equal to Issue Date.")

    if errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(errors),
        )

    return cleaned


def compute_document_status(
    meta: DocumentMetadata,
    doc: Optional[StatutoryDocument],
    today: Optional[date] = None,
) -> tuple[str, Optional[int]]:
    ref_date = today or date.today()
    if doc is None:
        return ("Pending" if meta.is_mandatory else "Optional", None)

    has_core_data = bool(
        doc.document_number
        or doc.rfid_number
        or doc.is_registered_on_vahan is not None
        or doc.external_doc_url
    )
    if not has_core_data:
        return ("Pending" if meta.is_mandatory else "Optional", None)

    if not meta.has_valid_upto or doc.valid_upto_date is None:
        return ("Valid", None)

    days_remaining = (doc.valid_upto_date - ref_date).days
    if days_remaining < 0:
        return ("Expired", days_remaining)
    if days_remaining <= 30:
        return ("Expiring Soon", days_remaining)
    return ("Valid", days_remaining)


def build_insurance_out(
    vehicle: Vehicle, today: Optional[date] = None
) -> VehicleInsuranceOut:
    ref_date = today or date.today()
    if not vehicle.insurance_policy_number:
        status_label = "Pending"
    elif vehicle.insurance_valid_upto is None:
        status_label = "Valid"
    else:
        days_left = (vehicle.insurance_valid_upto - ref_date).days
        if days_left < 0:
            status_label = "Expired"
        elif days_left <= 30:
            status_label = "Expiring Soon"
        else:
            status_label = "Valid"

    return VehicleInsuranceOut(
        policy_number=vehicle.insurance_policy_number,
        provider=vehicle.insurance_provider,
        issue_date=vehicle.insurance_issue_date,
        valid_upto=vehicle.insurance_valid_upto,
        amount=(
            float(vehicle.insurance_amount)
            if vehicle.insurance_amount is not None
            else None
        ),
        status=status_label,
    )


def serialize_statutory_document(
    vehicle: Vehicle,
    doc_type: DocumentType,
    doc: Optional[StatutoryDocument],
    api_prefix: str = "/api/v1",
    today: Optional[date] = None,
) -> StatutoryDocumentOut:
    meta = DOCUMENT_METADATA[doc_type]
    applicable = is_document_applicable(vehicle, doc_type)
    doc_status, days_remaining = (
        compute_document_status(meta, doc, today=today)
        if applicable
        else ("Not Applicable", None)
    )

    file_url = None
    if doc and doc.document_file_path:
        file_url = f"{api_prefix}/vehicles/{vehicle.id}/documents/{doc_type.value}/file"

    return StatutoryDocumentOut(
        id=doc.id if doc else None,
        vehicle_id=vehicle.id,
        document_type=doc_type,
        document_label=meta.label,
        is_applicable=applicable,
        is_mandatory=meta.is_mandatory,
        has_valid_upto=meta.has_valid_upto,
        has_vahan_toggle=meta.has_vahan_toggle,
        has_rfid=meta.has_rfid,
        status=doc_status,
        days_remaining=days_remaining,
        receipt_number=doc.receipt_number if doc else None,
        document_number=doc.document_number if doc else None,
        government_fee=(
            float(doc.government_fee)
            if doc and doc.government_fee is not None
            else None
        ),
        issue_date=doc.issue_date if doc else None,
        valid_upto_date=doc.valid_upto_date if doc else None,
        rfid_number=doc.rfid_number if doc else None,
        is_registered_on_vahan=doc.is_registered_on_vahan if doc else None,
        document_file_name=doc.document_file_name if doc else None,
        document_file_url=file_url,
        external_doc_url=doc.external_doc_url if doc else None,
        created_by=doc.created_by if doc else None,
        updated_by=doc.updated_by if doc else None,
        updated_at=doc.updated_at if doc else None,
    )
