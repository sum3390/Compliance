from __future__ import annotations

import logging
import smtplib
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    DocumentType,
    ExpiryNotification,
    NotificationStatus,
    StatutoryDocument,
    Vehicle,
)
from app.services.compliance import DOCUMENT_METADATA, get_document_label

logger = logging.getLogger(__name__)

NOTIFICATION_INTERVALS: List[int] = [30, 15, 7]  # BR-08: 30, 15, and 7 days before expiry


def rebuild_notifications_for_document(
    db: Session,
    vehicle: Vehicle,
    doc: StatutoryDocument,
    today: Optional[date] = None,
) -> List[ExpiryNotification]:
    """
    Reset pending schedules and create fresh 30/15/7-day expiry notifications
    whenever a statutory document is saved or updated (BR-08, BR-09, BR-12).
    """
    ref_date = today or date.today()
    settings = get_settings()

    # Cancel any existing PENDING notifications for this document (BR-09)
    existing_pending = (
        db.query(ExpiryNotification)
        .filter(
            ExpiryNotification.statutory_document_id == doc.id,
            ExpiryNotification.status == NotificationStatus.PENDING.value,
        )
        .all()
    )
    for item in existing_pending:
        item.status = NotificationStatus.CANCELLED.value
        item.updated_at = datetime.now(timezone.utc)
    if existing_pending:
        db.flush()

    # Check if document supports and has a Valid Upto Date (BR-12)
    try:
        meta = DOCUMENT_METADATA[DocumentType(doc.document_type)]
    except ValueError:
        return []

    if not meta.has_valid_upto or doc.valid_upto_date is None:
        return []

    created: List[ExpiryNotification] = []
    doc_label = get_document_label(doc.document_type)

    for interval in NOTIFICATION_INTERVALS:
        scheduled_date = doc.valid_upto_date - timedelta(days=interval)

        # Prevent duplicate notifications for same document + valid_upto_date + interval (5.3)
        duplicate = (
            db.query(ExpiryNotification)
            .filter(
                ExpiryNotification.statutory_document_id == doc.id,
                ExpiryNotification.valid_upto_date == doc.valid_upto_date,
                ExpiryNotification.interval_days == interval,
                ExpiryNotification.status.in_(
                    [NotificationStatus.PENDING.value, NotificationStatus.SENT.value]
                ),
            )
            .first()
        )
        if duplicate:
            continue

        # If valid_upto_date is already past, skip scheduling future reminders
        if doc.valid_upto_date < ref_date:
            continue

        days_remaining = (doc.valid_upto_date - scheduled_date).days
        subject = (
            f"[Statutory Compliance Alert] {vehicle.vehicle_number} - "
            f"{doc_label} expires in {interval} days"
        )
        payload = {
            "vehicle_number": vehicle.vehicle_number,
            "vehicle_type": vehicle.vehicle_type,
            "fuel_type": vehicle.fuel_type,
            "document_name": doc_label,
            "document_number": doc.document_number,
            "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
            "valid_upto_date": doc.valid_upto_date.isoformat(),
            "remaining_validity_days": days_remaining,
            "depot_site": vehicle.depot_site,
            "receipt_number": doc.receipt_number,
            "government_fee": (
                float(doc.government_fee) if doc.government_fee is not None else None
            ),
        }

        notif = ExpiryNotification(
            statutory_document_id=doc.id,
            vehicle_id=vehicle.id,
            vehicle_number=vehicle.vehicle_number,
            document_type=doc.document_type,
            interval_days=interval,
            scheduled_date=scheduled_date,
            valid_upto_date=doc.valid_upto_date,
            status=NotificationStatus.PENDING.value,
            recipient_emails=settings.default_notification_recipients,
            subject=subject,
            payload=payload,
        )
        db.add(notif)
        created.append(notif)

    return created


def _send_email_smtp(notif: ExpiryNotification) -> None:
    settings = get_settings()
    msg = EmailMessage()
    msg["Subject"] = notif.subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = notif.recipient_emails

    p = notif.payload
    body = (
        f"ITMS / E&M Portal - Vehicle Statutory Compliance Expiry Notification\n"
        f"=====================================================================\n\n"
        f"Vehicle Number           : {p.get('vehicle_number')}\n"
        f"Vehicle Type             : {p.get('vehicle_type')}\n"
        f"Depot / Site             : {p.get('depot_site')}\n"
        f"Document Name            : {p.get('document_name')}\n"
        f"Document Number          : {p.get('document_number')}\n"
        f"Issue Date               : {p.get('issue_date')}\n"
        f"Valid Upto Date          : {p.get('valid_upto_date')}\n"
        f"Remaining Validity       : {p.get('remaining_validity_days')} days\n"
        f"Receipt Number           : {p.get('receipt_number') or '-'}\n"
        f"Government Fee           : {p.get('government_fee') or '-'}\n\n"
        f"Please initiate renewal before the expiry date.\n"
    )
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_username and settings.smtp_password:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)


def process_due_notifications(
    db: Session,
    run_date: Optional[date] = None,
    simulate_smtp_on_unreachable: bool = False,
) -> dict:
    """
    Process pending and retry-eligible failed notifications where scheduled_date <= run_date.
    """
    ref_date = run_date or date.today()
    due_notifications = (
        db.query(ExpiryNotification)
        .filter(
            ExpiryNotification.scheduled_date <= ref_date,
            ExpiryNotification.status.in_(
                [NotificationStatus.PENDING.value, NotificationStatus.FAILED.value]
            ),
            ExpiryNotification.retry_count < 3,
        )
        .order_by(ExpiryNotification.scheduled_date.asc())
        .all()
    )

    sent_count = 0
    failed_count = 0
    details: List[str] = []

    for notif in due_notifications:
        try:
            _send_email_smtp(notif)
            notif.status = NotificationStatus.SENT.value
            notif.sent_at = datetime.now(timezone.utc)
            notif.error_message = None
            sent_count += 1
            details.append(
                f"SENT: {notif.vehicle_number} | {notif.document_type} ({notif.interval_days}d)"
            )
        except Exception as exc:
            if simulate_smtp_on_unreachable:
                notif.status = NotificationStatus.SENT.value
                notif.sent_at = datetime.now(timezone.utc)
                notif.error_message = (
                    f"SMTP unreachable ({exc}); recorded in dry-run/local mode"
                )
                sent_count += 1
                details.append(
                    f"SENT (simulated): {notif.vehicle_number} | {notif.document_type} ({notif.interval_days}d)"
                )
            else:
                notif.status = NotificationStatus.FAILED.value
                notif.retry_count += 1
                notif.error_message = str(exc)
                failed_count += 1
                logger.warning(
                    "Failed to send notification %s: %s", notif.id, exc
                )
                details.append(
                    f"FAILED: {notif.vehicle_number} | {notif.document_type} ({notif.interval_days}d): {exc}"
                )

    db.commit()
    return {
        "checked_at": datetime.now(timezone.utc),
        "due_count": len(due_notifications),
        "sent_count": sent_count,
        "failed_count": failed_count,
        "details": details,
    }
