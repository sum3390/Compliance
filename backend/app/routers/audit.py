from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import ActorContext, get_current_actor, require_admin_permission
from app.models import DocumentChangeHistory, ExpiryNotification
from app.schemas import ChangeHistoryOut, ExpiryNotificationOut, SchedulerRunResult
from app.services.compliance import get_document_label
from app.services.notifications import process_due_notifications

router = APIRouter(tags=["Audit History & Notifications"])


def _serialize_history(entry: DocumentChangeHistory) -> ChangeHistoryOut:
    return ChangeHistoryOut(
        id=entry.id,
        vehicle_id=entry.vehicle_id,
        vehicle_number=entry.vehicle_number,
        document_type=entry.document_type,
        document_label=get_document_label(entry.document_type),
        action=entry.action,
        previous_value=entry.previous_value,
        updated_value=entry.updated_value,
        modified_by=entry.modified_by,
        modified_date=entry.modified_date,
        modified_time=entry.modified_time,
        created_at=entry.created_at,
    )


def _serialize_notification(notif: ExpiryNotification) -> ExpiryNotificationOut:
    return ExpiryNotificationOut(
        id=notif.id,
        statutory_document_id=notif.statutory_document_id,
        vehicle_id=notif.vehicle_id,
        vehicle_number=notif.vehicle_number,
        document_type=notif.document_type,
        document_label=get_document_label(notif.document_type),
        interval_days=notif.interval_days,
        scheduled_date=notif.scheduled_date,
        valid_upto_date=notif.valid_upto_date,
        status=notif.status,
        recipient_emails=notif.recipient_emails,
        subject=notif.subject,
        payload=notif.payload,
        sent_at=notif.sent_at,
        error_message=notif.error_message,
        retry_count=notif.retry_count,
        created_at=notif.created_at,
    )


@router.get("/vehicles/{vehicle_id}/history", response_model=List[ChangeHistoryOut])
def get_vehicle_change_history(
    vehicle_id: int,
    document_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> List[ChangeHistoryOut]:
    query = db.query(DocumentChangeHistory).filter(
        DocumentChangeHistory.vehicle_id == vehicle_id
    )
    if document_type:
        query = query.filter(DocumentChangeHistory.document_type == document_type)
    rows = query.order_by(DocumentChangeHistory.id.desc()).all()
    return [_serialize_history(row) for row in rows]


@router.get("/history", response_model=List[ChangeHistoryOut])
def list_all_change_history(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> List[ChangeHistoryOut]:
    rows = (
        db.query(DocumentChangeHistory)
        .order_by(DocumentChangeHistory.id.desc())
        .limit(limit)
        .all()
    )
    return [_serialize_history(row) for row in rows]


@router.get("/notifications", response_model=List[ExpiryNotificationOut])
def list_notifications(
    vehicle_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> List[ExpiryNotificationOut]:
    query = db.query(ExpiryNotification)
    if vehicle_id is not None:
        query = query.filter(ExpiryNotification.vehicle_id == vehicle_id)
    if status_filter:
        query = query.filter(ExpiryNotification.status == status_filter)
    rows = query.order_by(
        ExpiryNotification.scheduled_date.asc(), ExpiryNotification.id.desc()
    ).all()
    return [_serialize_notification(row) for row in rows]


@router.post("/notifications/run-scheduler", response_model=SchedulerRunResult)
def trigger_notification_scheduler(
    simulate_if_no_smtp: bool = Query(default=True),
    as_of_date: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> SchedulerRunResult:
    require_admin_permission(actor)
    result = process_due_notifications(
        db=db,
        run_date=as_of_date,
        simulate_smtp_on_unreachable=simulate_if_no_smtp,
    )
    return SchedulerRunResult(**result)
