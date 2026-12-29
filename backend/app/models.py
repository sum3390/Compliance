from __future__ import annotations

from datetime import date, datetime, time, timezone
from enum import Enum
from typing import Any, Dict, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class DocumentType(str, Enum):
    VEHICLE_REGISTRATION = "VEHICLE_REGISTRATION"
    ROAD_TAX = "ROAD_TAX"
    NATIONAL_PERMIT = "NATIONAL_PERMIT"
    STATE_PERMIT = "STATE_PERMIT"
    FITNESS_CERTIFICATE = "FITNESS_CERTIFICATE"
    PUC = "PUC"
    VLDT_CERTIFICATION = "VLDT_CERTIFICATION"
    TROLLEY_REGISTRATION = "TROLLEY_REGISTRATION"


class UserRole(str, Enum):
    ADMIN = "Admin"
    DEPOT_USER = "Depot / Site User"
    PROJECT_MANAGER = "Project Manager"
    MANAGEMENT = "Management"


class NotificationStatus(str, Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Site(Base):
    """Synced Site / Depot Master from enm_pro SiteOps (filtered to MBMT)."""

    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    siteops_site_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    timezone_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="enm_pro")
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Vehicle(Base):
    """Represents Vehicle Master records integrated from ITMS / E&M Portal."""

    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    vehicle_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    vehicle_type: Mapped[str] = mapped_column(String(50), nullable=False)
    fuel_type: Mapped[str] = mapped_column(String(30), nullable=False)
    depot_site: Mapped[str] = mapped_column(String(120), nullable=False)
    site_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    make_model: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="local")
    registration_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Existing Vehicle Master Insurance Details (Read-Only in Compliance Module, BR-05)
    insurance_policy_number: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )
    insurance_provider: Mapped[Optional[str]] = mapped_column(
        String(150), nullable=True
    )
    insurance_issue_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    insurance_valid_upto: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    insurance_amount: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 2), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    statutory_documents: Mapped[list["StatutoryDocument"]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan"
    )
    change_history: Mapped[list["DocumentChangeHistory"]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan"
    )


class StatutoryDocument(Base):
    """Vehicle-wise statutory compliance document record."""

    __tablename__ = "statutory_documents"
    __table_args__ = (
        UniqueConstraint("vehicle_id", "document_type", name="uq_vehicle_doc_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    vehicle_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    receipt_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    document_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    government_fee: Mapped[Optional[float]] = mapped_column(
        Numeric(16, 2), nullable=True
    )
    issue_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    valid_upto_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    # Document-specific fields (3.3.8 VLDT & 3.3.9 Trolley Registration)
    rfid_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_registered_on_vahan: Mapped[Optional[bool]] = mapped_column(
        Boolean, nullable=True
    )

    # Uploaded document file metadata
    document_file_name: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    document_file_path: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True
    )
    external_doc_url: Mapped[Optional[str]] = mapped_column(
        String(1000), nullable=True
    )

    created_by: Mapped[str] = mapped_column(String(100), nullable=False, default="System")
    updated_by: Mapped[str] = mapped_column(String(100), nullable=False, default="System")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    vehicle: Mapped["Vehicle"] = relationship(back_populates="statutory_documents")
    notifications: Mapped[list["ExpiryNotification"]] = relationship(
        back_populates="statutory_document", cascade="all, delete-orphan"
    )


class DocumentChangeHistory(Base):
    """Immutable audit trail of statutory document modifications (SRS Section 6)."""

    __tablename__ = "document_change_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    vehicle_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vehicle_number: Mapped[str] = mapped_column(String(50), nullable=False)
    document_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False)  # Created / Updated
    previous_value: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    updated_value: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    modified_by: Mapped[str] = mapped_column(String(100), nullable=False)
    modified_date: Mapped[date] = mapped_column(Date, nullable=False)
    modified_time: Mapped[time] = mapped_column(Time, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    vehicle: Mapped["Vehicle"] = relationship(back_populates="change_history")


class ExpiryNotification(Base):
    """Scheduled & executed expiry notifications (30, 15, 7 days before expiry)."""

    __tablename__ = "expiry_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    statutory_document_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("statutory_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vehicle_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vehicle_number: Mapped[str] = mapped_column(String(50), nullable=False)
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False)  # 30, 15, 7
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    valid_upto_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=NotificationStatus.PENDING.value, index=True
    )
    recipient_emails: Mapped[str] = mapped_column(String(500), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    statutory_document: Mapped["StatutoryDocument"] = relationship(
        back_populates="notifications"
    )
