from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import DocumentChangeHistory, StatutoryDocument, Vehicle


def snapshot_document(doc: Optional[StatutoryDocument]) -> Optional[Dict[str, Any]]:
    if doc is None:
        return None
    return {
        "receipt_number": doc.receipt_number,
        "document_number": doc.document_number,
        "government_fee": (
            float(doc.government_fee) if doc.government_fee is not None else None
        ),
        "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
        "valid_upto_date": (
            doc.valid_upto_date.isoformat() if doc.valid_upto_date else None
        ),
        "rfid_number": doc.rfid_number,
        "is_registered_on_vahan": doc.is_registered_on_vahan,
        "document_file_name": doc.document_file_name,
    }


def record_change_history(
    db: Session,
    vehicle: Vehicle,
    document_type: str,
    action: str,
    previous_value: Optional[Dict[str, Any]],
    updated_value: Dict[str, Any],
    modified_by: str,
) -> DocumentChangeHistory:
    """Append an immutable change history record (SRS Section 6 / BR-10)."""
    now = datetime.now()
    entry = DocumentChangeHistory(
        vehicle_id=vehicle.id,
        vehicle_number=vehicle.vehicle_number,
        document_type=document_type,
        action=action,
        previous_value=previous_value,
        updated_value=updated_value,
        modified_by=modified_by,
        modified_date=now.date(),
        modified_time=now.time().replace(microsecond=0),
    )
    db.add(entry)
    return entry
