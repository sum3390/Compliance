import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Bell,
  CarFront,
  CheckCircle2,
  Circle,
  Clock,
  FileCheck2,
  Fuel,
  History,
  LayoutDashboard,
  LogIn,
  LogOut,
  MapPin,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
  Truck,
  UserCheck,
} from "lucide-react";
import { complianceApi } from "./api/client";
import { AddVehicleModal } from "./components/AddVehicleModal";
import { ChangeHistoryPanel } from "./components/ChangeHistoryPanel";
import { DashboardView } from "./components/DashboardView";
import { DocumentSectionCard } from "./components/DocumentSectionCard";
import { EnmSyncModal } from "./components/EnmSyncModal";
import { InsuranceCard } from "./components/InsuranceCard";
import { LoginPage } from "./components/LoginPage";
import { NotificationsPanel } from "./components/NotificationsPanel";
import type {
  ActorIdentity,
  AuthSession,
  ChangeHistoryItem,
  DashboardOverview,
  DocumentType,
  EnmIntegrationStatus,
  EnmLoginPayload,
  EnmSyncPayload,
  EnmTokenLoginPayload,
  SiteInfo,
  SsoConfig,
  SsoExchangePayload,
  ExpiryNotificationItem,
  StatutoryDocument,
  StatutoryDocumentUpsert,
  UserRole,
  Vehicle,
  VehicleComplianceOverview,
  VehicleCreatePayload,
} from "./types/compliance";

type ActivePage = "dashboard" | "vehicles";
type ActiveTab = "compliance" | "history" | "notifications";

const PORTAL_ROLES: { role: UserRole; defaultUser: string }[] = [
  { role: "Admin", defaultUser: "System Admin" },
  { role: "Depot / Site User", defaultUser: "Depot Operator" },
  { role: "Project Manager", defaultUser: "Project Manager" },
  { role: "Management", defaultUser: "Fleet Management" },
];

const SESSION_STORAGE_KEY = "compliance_auth_session";

function loadStoredSession(): AuthSession | null {
  try {
    const raw = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as AuthSession;
  } catch {
    return null;
  }
}

export default function App() {
  const [authSession, setAuthSession] = useState<AuthSession | null>(() =>
    loadStoredSession()
  );
  const [actor, setActor] = useState<ActorIdentity>(() => {
    const s = loadStoredSession();
    return s
      ? { role: s.portal_role, username: s.user_name }
      : { role: "Admin", username: "System Admin" };
  });
  const [selectedSite, setSelectedSite] = useState<string>(() => {
    const s = loadStoredSession();
    return s?.site_filter || "ALL";
  });
  const [sites, setSites] = useState<SiteInfo[]>([]);
  const [switchingSite, setSwitchingSite] = useState(false);
  const [activePage, setActivePage] = useState<ActivePage>("dashboard");
  const [dashboardOverview, setDashboardOverview] =
    useState<DashboardOverview | null>(null);
  const [enmStatus, setEnmStatus] = useState<EnmIntegrationStatus | null>(null);
  const [ssoConfig, setSsoConfig] = useState<SsoConfig | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [search, setSearch] = useState("");
  const [selectedVehicleId, setSelectedVehicleId] = useState<number | null>(
    null
  );
  const [overview, setOverview] = useState<VehicleComplianceOverview | null>(
    null
  );
  const [selectedDocType, setSelectedDocType] = useState<
    DocumentType | "INSURANCE"
  >("VEHICLE_REGISTRATION");
  const [history, setHistory] = useState<ChangeHistoryItem[]>([]);
  const [notifications, setNotifications] = useState<ExpiryNotificationItem[]>(
    []
  );
  const [activeTab, setActiveTab] = useState<ActiveTab>("compliance");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showAddVehicle, setShowAddVehicle] = useState(false);
  const [showEnmSync, setShowEnmSync] = useState(false);

  const canEdit = actor.role === "Admin" || actor.role === "Depot / Site User";
  const isAdmin = actor.role === "Admin";

  const loadGlobalData = useCallback(async () => {
    try {
      const [dashData, vehList, enmInfo, ssoInfo, siteList] = await Promise.all([
        complianceApi.getDashboardOverview(actor, selectedSite),
        complianceApi.listVehicles(actor, search, selectedSite),
        complianceApi.getEnmStatus(actor),
        complianceApi.getSsoConfig(actor),
        complianceApi.listSites(actor),
      ]);
      setDashboardOverview(dashData);
      setVehicles(vehList);
      setEnmStatus(enmInfo);
      setSsoConfig(ssoInfo);
      setSites(siteList);
      setSelectedVehicleId((prev) => {
        if (prev && vehList.some((v) => v.id === prev)) return prev;
        return vehList.length > 0 ? vehList[0].id : null;
      });
      setErrorMsg(null);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load portal data."
      );
    } finally {
      setLoading(false);
    }
  }, [actor, search, selectedSite]);

  const loadVehicleDetails = useCallback(
    async (vehicleId: number) => {
      try {
        const [comp, hist, notifs] = await Promise.all([
          complianceApi.getVehicleCompliance(actor, vehicleId),
          complianceApi.getVehicleHistory(actor, vehicleId),
          complianceApi.listNotifications(actor, vehicleId),
        ]);
        setOverview(comp);
        setHistory(hist);
        setNotifications(notifs);
      } catch (err) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Failed to load vehicle compliance."
        );
      }
    },
    [actor]
  );

  useEffect(() => {
    loadGlobalData();
  }, [loadGlobalData]);

  useEffect(() => {
    if (selectedVehicleId !== null) {
      loadVehicleDetails(selectedVehicleId);
    } else {
      setOverview(null);
      setHistory([]);
      setNotifications([]);
    }
  }, [selectedVehicleId, loadVehicleDetails]);

  const applicableDocs =
    overview?.documents.filter((d) => d.is_applicable) ?? [];

  useEffect(() => {
    if (!overview) return;
    if (selectedDocType === "INSURANCE") return;
    const exists = applicableDocs.some(
      (d) => d.document_type === selectedDocType
    );
    if (!exists && applicableDocs.length > 0) {
      setSelectedDocType(applicableDocs[0].document_type);
    }
  }, [overview, applicableDocs, selectedDocType]);

  const handleSaveDocument = async (
    doc: StatutoryDocument,
    payload: StatutoryDocumentUpsert,
    pendingFile: File | null,
    goToNext = false
  ) => {
    if (selectedVehicleId === null) return;
    await complianceApi.upsertDocument(
      actor,
      selectedVehicleId,
      doc.document_type,
      payload
    );
    if (pendingFile) {
      await complianceApi.uploadDocumentFile(
        actor,
        selectedVehicleId,
        doc.document_type,
        pendingFile
      );
    }
    await Promise.all([
      loadVehicleDetails(selectedVehicleId),
      loadGlobalData(),
    ]);

    if (goToNext) {
      const idx = applicableDocs.findIndex(
        (d) => d.document_type === doc.document_type
      );
      if (idx >= 0 && idx + 1 < applicableDocs.length) {
        setSelectedDocType(applicableDocs[idx + 1].document_type);
      } else {
        setSelectedDocType("INSURANCE");
      }
    }
  };

  const handleCreateVehicle = async (payload: VehicleCreatePayload) => {
    const created = await complianceApi.createVehicle(actor, payload);
    await loadGlobalData();
    setSelectedVehicleId(created.id);
    setSelectedDocType("VEHICLE_REGISTRATION");
    setActiveTab("compliance");
    setActivePage("vehicles");
  };

  const handleOpenVehicleFromDashboard = (vehicleId: number) => {
    setSelectedVehicleId(vehicleId);
    setSelectedDocType("VEHICLE_REGISTRATION");
    setActiveTab("compliance");
    setActivePage("vehicles");
  };

  const handleSyncEnmPro = async (payload: EnmSyncPayload) => {
    const res = await complianceApi.syncEnmPro(actor, payload);
    await loadGlobalData();
    return res;
  };

  const handleLoginEnmPro = async (payload: EnmLoginPayload) => {
    const res = await complianceApi.loginEnmPro(actor, payload);
    const nextSession: AuthSession = {
      mode: "enm_pro",
      user_id: res.user_id,
      user_name: res.user_name || res.user_id,
      portal_role: res.portal_role || "Depot / Site User",
      site_filter: payload.site_filter || "TMBPL",
      site_access: res.site_access || [],
      available_sites: res.available_sites || [],
      sync_warning: res.sync_warning,
    };
    localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(nextSession));
    setAuthSession(nextSession);
    setActor({
      role: nextSession.portal_role,
      username: nextSession.user_name,
    });
    setActivePage("dashboard");
    await loadGlobalData();
    if (!res.sync_result && res.sync_warning) {
      throw new Error(res.sync_warning);
    }
    return (
      res.sync_result || {
        enm_pro_api_url: payload.enm_pro_api_url || "",
        site_filter: nextSession.site_filter,
        matched_sites: [],
        vehicles_fetched: 0,
        created_vehicles: 0,
        updated_vehicles: 0,
        removed_non_mbmt: 0,
        skipped_non_mbmt: 0,
        synced_at: new Date().toISOString(),
        message: res.sync_warning || "Signed in.",
      }
    );
  };

  const handleFirstPageLogin = async (payload: EnmLoginPayload) => {
    const res = await complianceApi.loginEnmPro(actor, payload);
    const nextSession: AuthSession = {
      mode: "enm_pro",
      user_id: res.user_id,
      user_name: res.user_name || res.user_id,
      portal_role: res.portal_role || "Depot / Site User",
      site_filter: payload.site_filter || "TMBPL",
      site_access: res.site_access || [],
      available_sites: res.available_sites || [],
      sync_warning: res.sync_warning,
    };
    localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(nextSession));
    setAuthSession(nextSession);
    setActor({
      role: nextSession.portal_role,
      username: nextSession.user_name,
    });
    setSelectedSite(nextSession.site_filter);
    setActivePage("dashboard");
  };

  const handleFirstPageTokenLogin = async (payload: EnmTokenLoginPayload) => {
    const res = await complianceApi.tokenLoginEnmPro(actor, payload);
    const nextSession: AuthSession = {
      mode: "enm_pro",
      user_id: res.user_id,
      user_name: res.user_name || res.user_id,
      portal_role: res.portal_role || "Depot / Site User",
      site_filter: payload.site_filter || "TMBPL",
      site_access: res.site_access || [],
      available_sites: res.available_sites || [],
      sync_warning: res.sync_warning,
    };
    localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(nextSession));
    setAuthSession(nextSession);
    setActor({
      role: nextSession.portal_role,
      username: nextSession.user_name,
    });
    setSelectedSite(nextSession.site_filter);
    setActivePage("dashboard");
  };

  const handleSsoExchange = useCallback(
    async (payload: SsoExchangePayload) => {
      const res = await complianceApi.ssoExchange(actor, payload);
      const nextSession: AuthSession = {
        mode: "enm_pro",
        user_id: res.user_id,
        user_name: res.user_name || res.user_id,
        portal_role: res.portal_role || "Depot / Site User",
        site_filter: payload.site_filter || "TMBPL",
        site_access: res.site_access || [],
        available_sites: res.available_sites || [],
        sync_warning: res.sync_warning,
      };
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(nextSession));
      setAuthSession(nextSession);
      setActor({
        role: nextSession.portal_role,
        username: nextSession.user_name,
      });
      setActivePage("dashboard");
      if (payload.site_filter) {
        setSelectedSite(payload.site_filter);
      }
    },
    [actor]
  );

  const handleContinueOffline = (siteCode: string) => {
    const chosenSite = siteCode || enmStatus?.site_filter || "TMBPL";
    const localSession: AuthSession = {
      mode: "local",
      user_id: "local-admin",
      user_name: "System Admin",
      portal_role: "Admin",
      site_filter: chosenSite,
      site_access: [],
      available_sites: [],
      sync_warning: null,
    };
    localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(localSession));
    setAuthSession(localSession);
    setSelectedSite(chosenSite);
    setActor({ role: "Admin", username: "System Admin" });
    setActivePage("dashboard");
    if (chosenSite && chosenSite !== "TMBPL") {
      complianceApi
        .syncEnmPro(
          { role: "Admin", username: "System Admin" },
          { site_filter: chosenSite, replace_non_mbmt: false }
        )
        .then(() => loadGlobalData())
        .catch(() => {});
    }
  };

  const handleSiteDropdownChange = async (newSite: string) => {
    setSelectedSite(newSite);
    setSwitchingSite(true);
    try {
      await complianceApi.syncEnmPro(actor, {
        site_filter: newSite,
        replace_non_mbmt: false,
      });
    } catch {
      // still switch local filter even if sync failed
    } finally {
      setSwitchingSite(false);
    }
  };

  const handleSignOut = async () => {
    try {
      await complianceApi.logoutEnmPro(actor);
    } catch {
      // ignore logout error
    }
    localStorage.removeItem(SESSION_STORAGE_KEY);
    setAuthSession(null);
  };

  const handleAutoSyncNow = async () => {
    await complianceApi.syncEnmPro(actor, {
      site_filter: selectedSite || enmStatus?.site_filter || "TMBPL",
      replace_non_mbmt: false,
    });
    await loadGlobalData();
  };

  const handleRunScheduler = async () => {
    const res = await complianceApi.runScheduler(actor);
    const refreshTasks: Promise<unknown>[] = [loadGlobalData()];
    if (selectedVehicleId !== null) {
      refreshTasks.push(loadVehicleDetails(selectedVehicleId));
    }
    await Promise.all(refreshTasks);
    return res;
  };

  const handleRoleChange = (newRole: UserRole) => {
    const found = PORTAL_ROLES.find((r) => r.role === newRole);
    setActor({
      role: newRole,
      username: found ? found.defaultUser : newRole,
    });
  };

  const activeDocIndex = applicableDocs.findIndex(
    (d) => d.document_type === selectedDocType
  );
  const activeDoc = activeDocIndex >= 0 ? applicableDocs[activeDocIndex] : null;

  if (!authSession) {
    return (
      <LoginPage
        defaultSiteFilter={selectedSite || enmStatus?.site_filter || "TMBPL"}
        sites={sites}
        ssoConfig={ssoConfig}
        onLoginEnmPro={handleFirstPageLogin}
        onTokenLoginEnmPro={handleFirstPageTokenLogin}
        onSsoExchange={handleSsoExchange}
        onContinueOffline={handleContinueOffline}
      />
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <ShieldCheck size={20} />
          </div>
          <div>
            <h1>ITMS Compliance</h1>
            <p>Vehicle Statutory Compliance Portal</p>
          </div>
        </div>

        <nav className="top-nav">
          <button
            type="button"
            className={`top-nav-btn ${
              activePage === "dashboard" ? "active" : ""
            }`}
            onClick={() => setActivePage("dashboard")}
          >
            <LayoutDashboard size={15} />
            Dashboard
          </button>
          <button
            type="button"
            className={`top-nav-btn ${
              activePage === "vehicles" ? "active" : ""
            }`}
            onClick={() => setActivePage("vehicles")}
          >
            <Truck size={15} />
            Vehicles &amp; Documents
          </button>
        </nav>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div className="role-switcher" title="Active SiteOps Site">
            <MapPin size={15} />
            <select
              aria-label="Site Filter"
              value={selectedSite}
              disabled={switchingSite}
              onChange={(e) => handleSiteDropdownChange(e.target.value)}
            >
              <option value="ALL">All Sites ({sites.length})</option>
              {sites.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
          {canEdit && (
            <button
              type="button"
              className="btn btn-sm btn-secondary"
              onClick={() => setShowEnmSync(true)}
            >
              <LogIn size={14} />
              {enmStatus?.connected_user
                ? `enm_pro: ${enmStatus.connected_user}`
                : "enm_pro Sign In"}
            </button>
          )}
          <div className="role-switcher">
            <UserCheck size={15} />
            <select
              aria-label="Portal Role"
              value={actor.role}
              onChange={(e) => handleRoleChange(e.target.value as UserRole)}
            >
              {PORTAL_ROLES.map((item) => (
                <option key={item.role} value={item.role}>
                  {item.role}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-secondary"
            title="Sign Out"
            onClick={handleSignOut}
          >
            <LogOut size={14} />
            Sign Out
          </button>
        </div>
      </header>

      {authSession.sync_warning && (
        <div
          className="inline-alert inline-alert-error"
          style={{ margin: "14px 24px 0" }}
        >
          <span>{authSession.sync_warning}</span>
        </div>
      )}

      {errorMsg && (
        <div className="global-error">
          <span>{errorMsg}</span>
        </div>
      )}

      {activePage === "dashboard" ? (
        <DashboardView
          overview={dashboardOverview}
          enmStatus={enmStatus}
          canEdit={canEdit}
          isAdmin={isAdmin}
          onOpenVehicle={handleOpenVehicleFromDashboard}
          onAddVehicle={() => setShowAddVehicle(true)}
          onOpenEnmSync={() => setShowEnmSync(true)}
          onAutoSyncNow={handleAutoSyncNow}
          onRunScheduler={handleRunScheduler}
        />
      ) : (
        <div className="workspace-grid">
          <aside className="sidebar">
            <div className="sidebar-header">
              <h2>Vehicles ({vehicles.length})</h2>
              {canEdit && (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => setShowAddVehicle(true)}
                >
                  <Plus size={14} /> New
                </button>
              )}
            </div>

            <div className="search-box">
              <Search size={14} />
              <input
                type="text"
                placeholder="Search vehicle..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>

            <div className="vehicle-list">
              {loading && vehicles.length === 0 ? (
                <div className="empty-state">Loading...</div>
              ) : vehicles.length === 0 ? (
                <div className="empty-state">No vehicles found.</div>
              ) : (
                vehicles.map((v) => (
                  <button
                    key={v.id}
                    type="button"
                    className={`vehicle-item ${
                      selectedVehicleId === v.id ? "active" : ""
                    }`}
                    onClick={() => {
                      setSelectedVehicleId(v.id);
                      setSelectedDocType("VEHICLE_REGISTRATION");
                    }}
                  >
                    <div className="vehicle-item-top">
                      <span className="vehicle-num">{v.vehicle_number}</span>
                      <span className="fuel-tag">{v.fuel_type}</span>
                    </div>
                    <div className="vehicle-item-sub">
                      <span>{v.vehicle_type}</span>
                      <span>•</span>
                      <span>{v.depot_site}</span>
                    </div>
                  </button>
                ))
              )}
            </div>
          </aside>

          <main className="main-content">
            {overview ? (
              <>
                <div className="simple-card vehicle-top-card">
                  <div className="vehicle-banner-left">
                    <div className="vehicle-title-row">
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => setActivePage("dashboard")}
                      >
                        <ArrowLeft size={13} /> Dashboard
                      </button>
                      <h2>{overview.vehicle.vehicle_number}</h2>
                      {!canEdit && (
                        <span className="readonly-banner-pill">
                          Read-Only
                        </span>
                      )}
                    </div>
                    <div className="vehicle-meta-pills">
                      <span>
                        <CarFront size={14} /> {overview.vehicle.vehicle_type}
                      </span>
                      <span>
                        <Fuel size={14} /> {overview.vehicle.fuel_type}
                      </span>
                      <span>
                        <MapPin size={14} /> {overview.vehicle.depot_site}
                      </span>
                    </div>
                  </div>

                  <div className="vehicle-summary-pills">
                    <span className="badge badge-valid">
                      {overview.summary.valid} Valid
                    </span>
                    {overview.summary.expiring_soon > 0 && (
                      <span className="badge badge-warning">
                        {overview.summary.expiring_soon} Expiring
                      </span>
                    )}
                    {overview.summary.expired > 0 && (
                      <span className="badge badge-danger">
                        {overview.summary.expired} Expired
                      </span>
                    )}
                    {overview.summary.pending > 0 && (
                      <span className="badge badge-pending">
                        {overview.summary.pending} Pending
                      </span>
                    )}
                  </div>
                </div>

                <nav className="tabs">
                  <button
                    type="button"
                    className={`tab-btn ${
                      activeTab === "compliance" ? "active" : ""
                    }`}
                    onClick={() => setActiveTab("compliance")}
                  >
                    <FileCheck2 size={15} />
                    Documents Checklist
                  </button>
                  <button
                    type="button"
                    className={`tab-btn ${
                      activeTab === "history" ? "active" : ""
                    }`}
                    onClick={() => setActiveTab("history")}
                  >
                    <History size={15} />
                    History ({history.length})
                  </button>
                  <button
                    type="button"
                    className={`tab-btn ${
                      activeTab === "notifications" ? "active" : ""
                    }`}
                    onClick={() => setActiveTab("notifications")}
                  >
                    <Bell size={15} />
                    Alerts ({notifications.length})
                  </button>
                </nav>

                {activeTab === "compliance" && (
                  <div className="guided-layout">
                    <div className="checklist-panel">
                      <div className="checklist-heading">
                        <span>Step-by-Step Documents</span>
                        <span className="muted-text">
                          {overview.summary.valid}/{overview.summary.applicable} done
                        </span>
                      </div>

                      {applicableDocs.map((doc, idx) => {
                        const isSelected =
                          selectedDocType === doc.document_type;
                        return (
                          <button
                            key={doc.document_type}
                            type="button"
                            className={`checklist-item ${
                              isSelected ? "selected" : ""
                            }`}
                            onClick={() =>
                              setSelectedDocType(doc.document_type)
                            }
                          >
                            <div className="checklist-left">
                              <span className="step-num">{idx + 1}</span>
                              <div>
                                <div className="checklist-title">
                                  {doc.document_label}
                                </div>
                                <div className="checklist-sub">
                                  {doc.is_mandatory ? "Required" : "Optional"}
                                </div>
                              </div>
                            </div>
                            <span className="checklist-status-icon">
                              {doc.status === "Valid" ? (
                                <CheckCircle2
                                  size={16}
                                  className="icon-valid"
                                />
                              ) : doc.status === "Expiring Soon" ? (
                                <Clock size={16} className="icon-warn" />
                              ) : doc.status === "Expired" ? (
                                <ShieldAlert
                                  size={16}
                                  className="icon-danger"
                                />
                              ) : (
                                <Circle size={15} className="muted-text" />
                              )}
                            </span>
                          </button>
                        );
                      })}

                      <button
                        type="button"
                        className={`checklist-item ${
                          selectedDocType === "INSURANCE" ? "selected" : ""
                        }`}
                        onClick={() => setSelectedDocType("INSURANCE")}
                      >
                        <div className="checklist-left">
                          <span className="step-num">
                            {applicableDocs.length + 1}
                          </span>
                          <div>
                            <div className="checklist-title">
                              Insurance (Master)
                            </div>
                            <div className="checklist-sub">Read-only</div>
                          </div>
                        </div>
                        <span className="badge badge-muted">
                          {overview.insurance.status}
                        </span>
                      </button>
                    </div>

                    <div className="guided-form-area">
                      {selectedDocType === "INSURANCE" ? (
                        <InsuranceCard insurance={overview.insurance} />
                      ) : activeDoc ? (
                        <DocumentSectionCard
                          key={`${overview.vehicle.id}-${activeDoc.document_type}`}
                          document={activeDoc}
                          canEdit={canEdit}
                          hasNext={true}
                          onSave={handleSaveDocument}
                        />
                      ) : null}
                    </div>
                  </div>
                )}

                {activeTab === "history" && (
                  <ChangeHistoryPanel history={history} />
                )}

                {activeTab === "notifications" && (
                  <NotificationsPanel
                    notifications={notifications}
                    isAdmin={isAdmin}
                    onRunScheduler={handleRunScheduler}
                  />
                )}
              </>
            ) : (
              <div className="simple-card empty-state">
                Select or add a vehicle to manage statutory documents.
              </div>
            )}
          </main>
        </div>
      )}

      <AddVehicleModal
        open={showAddVehicle}
        onClose={() => setShowAddVehicle(false)}
        onCreate={handleCreateVehicle}
      />

      <EnmSyncModal
        open={showEnmSync}
        statusInfo={enmStatus}
        onClose={() => setShowEnmSync(false)}
        onLogin={handleLoginEnmPro}
        onSyncWithToken={handleSyncEnmPro}
      />
    </div>
  );
}
