import type {
  ActorIdentity,
  ChangeHistoryItem,
  DashboardOverview,
  DashboardSummary,
  DocumentType,
  EnmIntegrationStatus,
  EnmLoginPayload,
  EnmLoginResponse,
  EnmSyncPayload,
  EnmSyncResult,
  EnmTokenLoginPayload,
  SsoConfig,
  SsoExchangePayload,
  ExpiryNotificationItem,
  SchedulerRunResult,
  SiteInfo,
  StatutoryDocument,
  StatutoryDocumentUpsert,
  Vehicle,
  VehicleComplianceOverview,
  VehicleCreatePayload,
} from "../types/compliance";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";

async function request<T>(
  path: string,
  actor: ActorIdentity,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("X-User-Role", actor.role);
  headers.set("X-User-Name", actor.username);

  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (typeof err.detail === "string") {
        message = err.detail;
      } else if (Array.isArray(err.detail)) {
        message = err.detail
          .map((e: { msg?: string }) => e.msg || JSON.stringify(e))
          .join("; ");
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(message);
  }

  return (await res.json()) as T;
}

export const complianceApi = {
  listSites(actor: ActorIdentity, refresh = false): Promise<SiteInfo[]> {
    return request<SiteInfo[]>(
      `/sites${refresh ? "?refresh=true" : ""}`,
      actor
    );
  },

  getDashboardSummary(
    actor: ActorIdentity,
    siteCode?: string
  ): Promise<DashboardSummary> {
    const query =
      siteCode && siteCode !== "ALL"
        ? `?site_code=${encodeURIComponent(siteCode)}`
        : "";
    return request<DashboardSummary>(`/dashboard/summary${query}`, actor);
  },

  getDashboardOverview(
    actor: ActorIdentity,
    siteCode?: string
  ): Promise<DashboardOverview> {
    const query =
      siteCode && siteCode !== "ALL"
        ? `?site_code=${encodeURIComponent(siteCode)}`
        : "";
    return request<DashboardOverview>(`/dashboard/overview${query}`, actor);
  },

  listVehicles(
    actor: ActorIdentity,
    search = "",
    siteCode?: string
  ): Promise<Vehicle[]> {
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search.trim());
    if (siteCode && siteCode !== "ALL") params.set("site_code", siteCode);
    const qs = params.toString();
    return request<Vehicle[]>(`/vehicles${qs ? `?${qs}` : ""}`, actor);
  },

  createVehicle(
    actor: ActorIdentity,
    payload: VehicleCreatePayload
  ): Promise<Vehicle> {
    return request<Vehicle>("/vehicles", actor, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getVehicleCompliance(
    actor: ActorIdentity,
    vehicleId: number
  ): Promise<VehicleComplianceOverview> {
    return request<VehicleComplianceOverview>(
      `/vehicles/${vehicleId}/compliance`,
      actor
    );
  },

  upsertDocument(
    actor: ActorIdentity,
    vehicleId: number,
    docType: DocumentType,
    payload: StatutoryDocumentUpsert
  ): Promise<StatutoryDocument> {
    return request<StatutoryDocument>(
      `/vehicles/${vehicleId}/documents/${docType}`,
      actor,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    );
  },

  uploadDocumentFile(
    actor: ActorIdentity,
    vehicleId: number,
    docType: DocumentType,
    file: File
  ): Promise<StatutoryDocument> {
    const formData = new FormData();
    formData.append("file", file);
    return request<StatutoryDocument>(
      `/vehicles/${vehicleId}/documents/${docType}/upload`,
      actor,
      {
        method: "POST",
        body: formData,
      }
    );
  },

  getVehicleHistory(
    actor: ActorIdentity,
    vehicleId: number
  ): Promise<ChangeHistoryItem[]> {
    return request<ChangeHistoryItem[]>(`/vehicles/${vehicleId}/history`, actor);
  },

  listNotifications(
    actor: ActorIdentity,
    vehicleId?: number
  ): Promise<ExpiryNotificationItem[]> {
    const query = vehicleId ? `?vehicle_id=${vehicleId}` : "";
    return request<ExpiryNotificationItem[]>(`/notifications${query}`, actor);
  },

  runScheduler(actor: ActorIdentity): Promise<SchedulerRunResult> {
    return request<SchedulerRunResult>(
      "/notifications/run-scheduler?simulate_if_no_smtp=true",
      actor,
      { method: "POST" }
    );
  },

  getEnmStatus(actor: ActorIdentity): Promise<EnmIntegrationStatus> {
    return request<EnmIntegrationStatus>(
      "/integrations/enm-pro/status",
      actor
    );
  },

  syncEnmPro(
    actor: ActorIdentity,
    payload: EnmSyncPayload
  ): Promise<EnmSyncResult> {
    return request<EnmSyncResult>("/integrations/enm-pro/sync", actor, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  loginEnmPro(
    actor: ActorIdentity,
    payload: EnmLoginPayload
  ): Promise<EnmLoginResponse> {
    return request<EnmLoginResponse>("/integrations/enm-pro/login", actor, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  tokenLoginEnmPro(
    actor: ActorIdentity,
    payload: EnmTokenLoginPayload
  ): Promise<EnmLoginResponse> {
    return request<EnmLoginResponse>(
      "/integrations/enm-pro/token-login",
      actor,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  logoutEnmPro(actor: ActorIdentity): Promise<{ status: string }> {
    return request<{ status: string }>("/integrations/enm-pro/logout", actor, {
      method: "POST",
    });
  },

  getSsoConfig(actor: ActorIdentity): Promise<SsoConfig> {
    return request<SsoConfig>("/integrations/enm-pro/sso-config", actor);
  },

  ssoExchange(
    actor: ActorIdentity,
    payload: SsoExchangePayload
  ): Promise<EnmLoginResponse> {
    return request<EnmLoginResponse>(
      "/integrations/enm-pro/sso-exchange",
      actor,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },
};
