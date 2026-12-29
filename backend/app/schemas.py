from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models import DocumentType


class VehicleBase(BaseModel):
    vehicle_number: str = Field(..., min_length=3, max_length=50)
    vehicle_type: str = Field(..., min_length=2, max_length=50)
    fuel_type: str = Field(..., min_length=2, max_length=30)
    depot_site: str = Field(..., min_length=2, max_length=120)
    site_code: Optional[str] = None
    make_model: Optional[str] = None
    source: Optional[str] = "local"
    registration_year: Optional[int] = None
    insurance_policy_number: Optional[str] = None
    insurance_provider: Optional[str] = None
    insurance_issue_date: Optional[date] = None
    insurance_valid_upto: Optional[date] = None
    insurance_amount: Optional[float] = None


class VehicleCreate(VehicleBase):
    pass


class VehicleInsuranceOut(BaseModel):
    policy_number: Optional[str] = None
    provider: Optional[str] = None
    issue_date: Optional[date] = None
    valid_upto: Optional[date] = None
    amount: Optional[float] = None
    status: str


class VehicleOut(VehicleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class StatutoryDocumentUpsert(BaseModel):
    receipt_number: Optional[str] = Field(default=None, max_length=100)
    document_number: Optional[str] = Field(default=None, max_length=100)
    government_fee: Optional[float] = Field(default=None, ge=0)
    issue_date: Optional[date] = None
    valid_upto_date: Optional[date] = None
    rfid_number: Optional[str] = Field(default=None, max_length=100)
    is_registered_on_vahan: Optional[bool] = None


class StatutoryDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Optional[int] = None
    vehicle_id: int
    document_type: DocumentType
    document_label: str
    is_applicable: bool
    is_mandatory: bool
    has_valid_upto: bool
    has_vahan_toggle: bool
    has_rfid: bool
    status: str  # Valid, Expiring Soon, Expired, Pending, Optional / Not Entered
    days_remaining: Optional[int] = None

    receipt_number: Optional[str] = None
    document_number: Optional[str] = None
    government_fee: Optional[float] = None
    issue_date: Optional[date] = None
    valid_upto_date: Optional[date] = None
    rfid_number: Optional[str] = None
    is_registered_on_vahan: Optional[bool] = None
    document_file_name: Optional[str] = None
    document_file_url: Optional[str] = None
    external_doc_url: Optional[str] = None
    created_by: Optional[str] = None
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class VehicleComplianceOverview(BaseModel):
    vehicle: VehicleOut
    insurance: VehicleInsuranceOut
    documents: List[StatutoryDocumentOut]
    summary: Dict[str, int]


class ChangeHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: int
    vehicle_number: str
    document_type: str
    document_label: str
    action: str
    previous_value: Optional[Dict[str, Any]] = None
    updated_value: Dict[str, Any]
    modified_by: str
    modified_date: date
    modified_time: time
    created_at: datetime


class ExpiryNotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    statutory_document_id: int
    vehicle_id: int
    vehicle_number: str
    document_type: str
    document_label: str
    interval_days: int
    scheduled_date: date
    valid_upto_date: date
    status: str
    recipient_emails: str
    subject: str
    payload: Dict[str, Any]
    sent_at: Optional[datetime] = None
    error_message: Optional[str] = None
    retry_count: int
    created_at: datetime


class SchedulerRunResult(BaseModel):
    checked_at: datetime
    due_count: int
    sent_count: int
    failed_count: int
    details: List[str]


class DashboardSummary(BaseModel):
    total_vehicles: int
    compliant_vehicles: int
    expiring_soon_documents: int
    expired_documents: int
    pending_mandatory_documents: int
    pending_notifications: int
    sent_notifications: int


class VehicleComplianceMatrixRow(BaseModel):
    vehicle_id: int
    vehicle_number: str
    vehicle_type: str
    fuel_type: str
    depot_site: str
    applicable_count: int
    valid_count: int
    expiring_soon_count: int
    expired_count: int
    pending_count: int
    overall_status: str  # Compliant | Expiring Soon | Action Required
    insurance_status: str
    insurance_valid_upto: Optional[date] = None
    next_expiry_doc: Optional[str] = None
    next_expiry_date: Optional[date] = None
    next_expiry_days: Optional[int] = None


class ExpiringAlertItem(BaseModel):
    vehicle_id: int
    vehicle_number: str
    vehicle_type: str
    depot_site: str
    document_type: str
    document_label: str
    document_number: Optional[str] = None
    valid_upto_date: date
    days_remaining: int
    status: str


class DepotBreakdownItem(BaseModel):
    depot_site: str
    total_vehicles: int
    compliant_vehicles: int
    attention_needed: int


class DocumentTypeBreakdownItem(BaseModel):
    document_type: str
    document_label: str
    valid_count: int
    expiring_soon_count: int
    expired_count: int
    pending_count: int


class DashboardOverview(BaseModel):
    summary: DashboardSummary
    compliance_rate_percent: float
    vehicle_matrix: List[VehicleComplianceMatrixRow]
    expiring_alerts: List[ExpiringAlertItem]
    depot_breakdown: List[DepotBreakdownItem]
    document_type_breakdown: List[DocumentTypeBreakdownItem]


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    siteops_site_id: Optional[str] = None
    address: Optional[str] = None
    is_active: bool
    source: str
    last_synced_at: Optional[datetime] = None


class EnmSyncRequest(BaseModel):
    enm_pro_api_url: Optional[str] = None
    user_id: Optional[str] = None
    password: Optional[str] = None
    bearer_token: Optional[str] = None
    site_filter: Optional[str] = None
    replace_non_mbmt: bool = True


class EnmSyncResult(BaseModel):
    enm_pro_api_url: str
    site_filter: str
    matched_sites: List[SiteOut]
    vehicles_fetched: int
    created_vehicles: int
    updated_vehicles: int
    removed_non_mbmt: int
    skipped_non_mbmt: int
    synced_at: datetime
    message: str


class EnmLoginRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)
    enm_pro_api_url: Optional[str] = None
    site_filter: Optional[str] = None
    replace_non_mbmt: bool = True


class EnmTokenLoginRequest(BaseModel):
    access_token: str = Field(..., min_length=10)
    enm_pro_api_url: Optional[str] = None
    site_filter: Optional[str] = None
    replace_non_mbmt: bool = True


class SsoExchangeRequest(BaseModel):
    code: str = Field(..., min_length=1)
    redirect_uri: str = Field(..., min_length=5)
    code_verifier: str = Field(..., min_length=10)
    site_filter: Optional[str] = None


class SsoConfigOut(BaseModel):
    enabled: bool
    tenant_id: Optional[str] = None
    client_id: Optional[str] = None
    authority: Optional[str] = None
    scopes: List[str] = ["openid", "profile", "email"]


class EnmLoginResponse(BaseModel):
    user_id: str
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    portal_role: str = "Depot / Site User"
    site_access: List[str] = []
    available_sites: List[str] = []
    sync_result: Optional[EnmSyncResult] = None
    sync_warning: Optional[str] = None


class EnmIntegrationStatus(BaseModel):
    enm_pro_api_url: str
    site_filter: str
    auto_sync_enabled: bool
    has_configured_credentials: bool
    connected_user: Optional[str] = None
    last_sync_status: Optional[str] = None
    last_sync_message: Optional[str] = None
    synced_sites: List[SiteOut]
    mbmt_vehicle_count: int
    total_vehicle_count: int
