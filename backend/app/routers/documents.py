from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import ActorContext, get_current_actor, require_edit_permission
from app.models import DocumentType, StatutoryDocument, Vehicle
from app.schemas import StatutoryDocumentOut, StatutoryDocumentUpsert
from app.services.audit import record_change_history, snapshot_document
from app.services.compliance import (
    is_document_applicable,
    serialize_statutory_document,
    validate_document_payload,
)
from app.services.notifications import rebuild_notifications_for_document

router = APIRouter(tags=["Statutory Documents"])


def _get_vehicle_or_404(db: Session, vehicle_id: int) -> Vehicle:
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    return vehicle


@router.put(
    "/vehicles/{vehicle_id}/documents/{doc_type}",
    response_model=StatutoryDocumentOut,
)
def upsert_statutory_document(
    vehicle_id: int,
    doc_type: DocumentType,
    payload: StatutoryDocumentUpsert,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> StatutoryDocumentOut:
    require_edit_permission(actor)
    vehicle = _get_vehicle_or_404(db, vehicle_id)
    cleaned = validate_document_payload(vehicle, doc_type, payload)

    doc = (
        db.query(StatutoryDocument)
        .filter(
            StatutoryDocument.vehicle_id == vehicle.id,
            StatutoryDocument.document_type == doc_type.value,
        )
        .first()
    )

    previous_snapshot = snapshot_document(doc)
    action = "Updated" if doc else "Created"

    if doc is None:
        doc = StatutoryDocument(
            vehicle_id=vehicle.id,
            document_type=doc_type.value,
            created_by=actor.username,
            updated_by=actor.username,
        )
        db.add(doc)

    doc.receipt_number = cleaned.receipt_number
    doc.document_number = cleaned.document_number
    doc.government_fee = cleaned.government_fee
    doc.issue_date = cleaned.issue_date
    doc.valid_upto_date = cleaned.valid_upto_date
    doc.rfid_number = cleaned.rfid_number
    doc.is_registered_on_vahan = cleaned.is_registered_on_vahan
    doc.updated_by = actor.username

    db.flush()

    updated_snapshot = snapshot_document(doc)
    record_change_history(
        db=db,
        vehicle=vehicle,
        document_type=doc_type.value,
        action=action,
        previous_value=previous_snapshot,
        updated_value=updated_snapshot or {},
        modified_by=f"{actor.username} ({actor.role.value})",
    )

    rebuild_notifications_for_document(db=db, vehicle=vehicle, doc=doc)

    db.commit()
    db.refresh(doc)

    settings = get_settings()
    return serialize_statutory_document(
        vehicle, doc_type, doc, api_prefix=settings.api_prefix
    )


@router.post(
    "/vehicles/{vehicle_id}/documents/{doc_type}/upload",
    response_model=StatutoryDocumentOut,
)
async def upload_statutory_document_file(
    vehicle_id: int,
    doc_type: DocumentType,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> StatutoryDocumentOut:
    require_edit_permission(actor)
    vehicle = _get_vehicle_or_404(db, vehicle_id)

    if not is_document_applicable(vehicle, doc_type):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{doc_type.value} is not applicable for this vehicle.",
        )

    doc = (
        db.query(StatutoryDocument)
        .filter(
            StatutoryDocument.vehicle_id == vehicle.id,
            StatutoryDocument.document_type == doc_type.value,
        )
        .first()
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please save document details before uploading the file.",
        )

    settings = get_settings()
    original_name = Path(file.filename or "document").name
    ext = Path(original_name).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Allowed: {', '.join(settings.allowed_extensions)}",
        )

    content = await file.read()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    vehicle_dir = settings.upload_path / f"vehicle_{vehicle.id}"
    vehicle_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{doc_type.value}_{uuid.uuid4().hex[:8]}{ext}"
    target_path = vehicle_dir / stored_name
    target_path.write_bytes(content)

    previous_snapshot = snapshot_document(doc)
    doc.document_file_name = original_name
    doc.document_file_path = str(target_path)
    doc.updated_by = actor.username
    db.flush()

    record_change_history(
        db=db,
        vehicle=vehicle,
        document_type=doc_type.value,
        action="Updated",
        previous_value=previous_snapshot,
        updated_value=snapshot_document(doc) or {},
        modified_by=f"{actor.username} ({actor.role.value})",
    )

    db.commit()
    db.refresh(doc)

    return serialize_statutory_document(
        vehicle, doc_type, doc, api_prefix=settings.api_prefix
    )


@router.get("/vehicles/{vehicle_id}/documents/{doc_type}/file")
def download_statutory_document_file(
    vehicle_id: int,
    doc_type: DocumentType,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
):
    doc = (
        db.query(StatutoryDocument)
        .filter(
            StatutoryDocument.vehicle_id == vehicle_id,
            StatutoryDocument.document_type == doc_type.value,
        )
        .first()
    )
    if not doc or not doc.document_file_path:
        raise HTTPException(status_code=404, detail="Uploaded document not found.")

    path = Path(doc.document_file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored document file is missing.")

    return FileResponse(
        path=path,
        filename=doc.document_file_name or path.name,
        media_type="application/octet-stream",
    )
