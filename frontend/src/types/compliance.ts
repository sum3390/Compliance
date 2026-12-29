export type UserRole =
  | "Admin"
  | "Depot / Site User"
  | "Project Manager"
  | "Management";

export type DocumentType =
  | "VEHICLE_REGISTRATION"
  | "ROAD_TAX"
  | "NATIONAL_PERMIT"
  | "STATE_PERMIT"
  | "FITNESS_CERTIFICATE"
  | "PUC"
  | "VLDT_CERTIFICATION"
  | "TROLLEY_REGISTRATION";

export interface ActorIdentity {
  username: string;
  role: UserRole;
}

export interface Vehicle {
  id: number;
  vehicle_number: string;
  vehicle_type: string;
  fuel_type: string;
  depot_site: string;
  registration_year: number | null;
  insurance_policy_number: string | null;
  insurance_provider: string | null;
  insurance_issue_date: string | null;
  insurance_valid_upto: string | null;
  insurance_amount: number | null;
  created_at: string;
  updated_at: string;
}

export interface VehicleCreatePayload {
  vehicle_number: string;
  vehicle_type: string;
  fuel_type: string;
  depot_site: string;
  registration_year?: number | null;
  insurance_policy_number?: string | null;
  insurance_provider?: string | null;
  insurance_issue_date?: string | null;
  insurance_valid_upto?: string | null;
  insurance_amount?: number | null;
}

export interface VehicleInsurance {
  policy_number: string | null;
  provider: string | null;
  issue_date: string | null;
  valid_upto: string | null;
  amount: number | null;
  status: string;
}

export interface StatutoryDocument {
  id: number | null;
  vehicle_id: number;
  document_type: DocumentType;
  document_label: string;
  is_applicable: boolean;
  is_mandatory: boolean;
  has_valid_upto: boolean;
  has_vahan_toggle: boolean;
  has_rfid: boolean;
  status: string;
  days_remaining: number | null;
  receipt_number: string | null;
  document_number: string | null;
  government_fee: number | null;
  issue_date: string | null;
  valid_upto_date: string | null;
  rfid_number: string | null;
  is_registered_on_vahan: boolean | null;
  document_file_name: string | null;
  document_file_url: string | null;
  external_doc_url: string | null;
  created_by: string | null;
  updated_by: string | null;
  updated_at: string | null;
}

export interface StatutoryDocumentUpsert {
  receipt_number: string | null;
  document_number: string | null;
  government_fee: number | null;
  issue_date: string | null;
  valid_upto_date: string | null;
  rfid_number: string | null;
  is_registered_on_vahan: boolean | null;
}

export interface VehicleComplianceOverview {
  vehicle: Vehicle;
  insurance: VehicleInsurance;
  documents: StatutoryDocument[];
  summary: {
    applicable: number;
    valid: number;
    expiring_soon: number;
    expired: number;
    pending: number;
  };
}

export interface ChangeHistoryItem {
  id: number;
  vehicle_id: number;
  vehicle_number: string;
  document_type: string;
  document_label: string;
  action: "Created" | "Updated";
  previous_value: Record<string, unknown> | null;
  updated_value: Record<string, unknown>;
  modified_by: string;
  modified_date: string;
  modified_time: string;
  created_at: string;
}

export interface ExpiryNotificationItem {
  id: number;
  statutory_document_id: number;
  vehicle_id: number;
  vehicle_number: string;
  document_type: string;
  document_label: string;
  interval_days: number;
  scheduled_date: string;
  valid_upto_date: string;
  status: "PENDING" | "SENT" | "CANCELLED" | "FAILED";
  recipient_emails: string;
  subject: string;
  payload: Record<string, unknown>;
  sent_at: string | null;
  error_message: string | null;
  retry_count: number;
  created_at: string;
}

export interface DashboardSummary {
  total_vehicles: number;
  compliant_vehicles: number;
  expiring_soon_documents: number;
  expired_documents: number;
  pending_mandatory_documents: number;
  pending_notifications: number;
  sent_notifications: number;
}

export interface VehicleComplianceMatrixRow {
  vehicle_id: number;
  vehicle_number: string;
  vehicle_type: string;
  fuel_type: string;
  depot_site: string;
  applicable_count: number;
  valid_count: number;
  expiring_soon_count: number;
  expired_count: number;
  pending_count: number;
  overall_status: "Compliant" | "Expiring Soon" | "Action Required";
  insurance_status: string;
  insurance_valid_upto: string | null;
  next_expiry_doc: string | null;
  next_expiry_date: string | null;
  next_expiry_days: number | null;
}

export interface ExpiringAlertItem {
  vehicle_id: number;
  vehicle_number: string;
  vehicle_type: string;
  depot_site: string;
  document_type: string;
  document_label: string;
  document_number: string | null;
  valid_upto_date: string;
  days_remaining: number;
  status: string;
}

export interface DepotBreakdownItem {
  depot_site: string;
  total_vehicles: number;
  compliant_vehicles: number;
  attention_needed: number;
}

export interface DocumentTypeBreakdownItem {
  document_type: string;
  document_label: string;
  valid_count: number;
  expiring_soon_count: number;
  expired_count: number;
  pending_count: number;
}

export interface DashboardOverview {
  summary: DashboardSummary;
  compliance_rate_percent: number;
  vehicle_matrix: VehicleComplianceMatrixRow[];
  expiring_alerts: ExpiringAlertItem[];
  depot_breakdown: DepotBreakdownItem[];
  document_type_breakdown: DocumentTypeBreakdownItem[];
}

export interface SchedulerRunResult {
  checked_at: string;
  due_count: number;
  sent_count: number;
  failed_count: number;
  details: string[];
}

export interface SiteInfo {
  id: number;
  code: string;
  name: string;
  siteops_site_id: string | null;
  address: string | null;
  is_active: boolean;
  source: string;
  last_synced_at: string | null;
}

export interface EnmIntegrationStatus {
  enm_pro_api_url: string;
  site_filter: string;
  auto_sync_enabled: boolean;
  has_configured_credentials: boolean;
  connected_user: string | null;
  last_sync_status: string | null;
  last_sync_message: string | null;
  synced_sites: SiteInfo[];
  mbmt_vehicle_count: number;
  total_vehicle_count: number;
}

export interface EnmLoginPayload {
  user_id: string;
  password: string;
  enm_pro_api_url?: string;
  site_filter?: string;
  replace_non_mbmt: boolean;
}

export interface EnmTokenLoginPayload {
  access_token: string;
  enm_pro_api_url?: string;
  site_filter?: string;
  replace_non_mbmt: boolean;
}

export interface EnmLoginResponse {
  user_id: string;
  user_name: string | null;
  user_role: string | null;
  portal_role: UserRole;
  site_access: string[];
  available_sites: string[];
  sync_result: EnmSyncResult | null;
  sync_warning: string | null;
}

export interface SsoConfig {
  enabled: boolean;
  tenant_id?: string | null;
  client_id?: string | null;
  authority?: string | null;
  scopes: string[];
}

export interface SsoExchangePayload {
  code: string;
  redirect_uri: string;
  code_verifier: string;
  site_filter?: string;
}

export interface AuthSession {
  mode: "enm_pro" | "local";
  user_id: string;
  user_name: string;
  portal_role: UserRole;
  site_filter: string;
  site_access: string[];
  available_sites: string[];
  sync_warning: string | null;
}

export interface EnmSyncPayload {
  enm_pro_api_url?: string;
  user_id?: string;
  password?: string;
  bearer_token?: string;
  site_filter: string;
  replace_non_mbmt: boolean;
}

export interface EnmSyncResult {
  enm_pro_api_url: string;
  site_filter: string;
  matched_sites: SiteInfo[];
  vehicles_fetched: number;
  created_vehicles: number;
  updated_vehicles: number;
  removed_non_mbmt: number;
  skipped_non_mbmt: number;
  synced_at: string;
  message: string;
}
