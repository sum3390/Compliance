import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileWarning,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Truck,
} from "lucide-react";
import type {
  DashboardOverview,
  EnmIntegrationStatus,
  SchedulerRunResult,
} from "../types/compliance";

interface Props {
  overview: DashboardOverview | null;
  enmStatus: EnmIntegrationStatus | null;
  canEdit: boolean;
  isAdmin: boolean;
  onOpenVehicle: (vehicleId: number) => void;
  onAddVehicle: () => void;
  onOpenEnmSync: () => void;
  onAutoSyncNow: () => Promise<void>;
  onRunScheduler: () => Promise<SchedulerRunResult>;
}

export const DashboardView: React.FC<Props> = ({
  overview,
  enmStatus,
  canEdit,
  isAdmin,
  onOpenVehicle,
  onAddVehicle,
  onOpenEnmSync,
  onAutoSyncNow,
  onRunScheduler,
}) => {
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [runningScheduler, setRunningScheduler] = useState(false);
  const [syncingNow, setSyncingNow] = useState(false);
  const [schedulerMsg, setSchedulerMsg] = useState<string | null>(null);

  const filteredMatrix = useMemo(() => {
    if (!overview) return [];
    return overview.vehicle_matrix.filter((row) => {
      if (statusFilter !== "ALL" && row.overall_status !== statusFilter) {
        return false;
      }
      if (searchTerm.trim()) {
        const q = searchTerm.trim().toLowerCase();
        return (
          row.vehicle_number.toLowerCase().includes(q) ||
          row.vehicle_type.toLowerCase().includes(q) ||
          row.depot_site.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [overview, statusFilter, searchTerm]);

  const handleTriggerScheduler = async () => {
    setRunningScheduler(true);
    setSchedulerMsg(null);
    try {
      const res = await onRunScheduler();
      setSchedulerMsg(
        `Expiry check completed: ${res.due_count} due, ${res.sent_count} sent.`
      );
    } catch (err) {
      setSchedulerMsg(
        err instanceof Error ? err.message : "Failed to run expiry scheduler."
      );
    } finally {
      setRunningScheduler(false);
    }
  };

  if (!overview) {
    return (
      <div className="page-container">
        <div className="simple-card empty-state">Loading dashboard...</div>
      </div>
    );
  }

  const { summary, compliance_rate_percent, expiring_alerts } = overview;

  return (
    <div className="page-container">
      <div className="simple-header-row">
        <div>
          <h2>Compliance Dashboard</h2>
          <p className="muted-text">
            {enmStatus && enmStatus.synced_sites.length > 0
              ? `Connected to enm_pro • Site: ${enmStatus.synced_sites
                  .map((s) => `${s.code} (${s.name})`)
                  .join(", ")}`
              : `Track fleet readiness, sync ${enmStatus?.site_filter || "TMBPL"} vehicles from enm_pro, or add a vehicle.`}
          </p>
        </div>

        <div className="header-actions">
          {canEdit && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={syncingNow}
              onClick={async () => {
                if (
                  enmStatus?.has_configured_credentials &&
                  enmStatus.last_sync_status !== "error"
                ) {
                  setSyncingNow(true);
                  setSchedulerMsg(null);
                  try {
                    await onAutoSyncNow();
                    setSchedulerMsg(
                      `${enmStatus.site_filter} vehicles synced from enm_pro.`
                    );
                  } catch (err) {
                    setSchedulerMsg(
                      err instanceof Error
                        ? err.message
                        : "Auto-sync failed."
                    );
                    onOpenEnmSync();
                  } finally {
                    setSyncingNow(false);
                  }
                } else {
                  onOpenEnmSync();
                }
              }}
            >
              <RefreshCw size={14} />
              {syncingNow
                ? `Syncing ${enmStatus?.site_filter || "TMBPL"}...`
                : enmStatus?.has_configured_credentials &&
                    enmStatus.last_sync_status !== "error"
                  ? `Refresh ${enmStatus.site_filter}`
                  : `Sync enm_pro (${enmStatus?.site_filter || "TMBPL"})`}
            </button>
          )}
          {isAdmin && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={runningScheduler}
              onClick={handleTriggerScheduler}
            >
              <Play size={14} />
              {runningScheduler ? "Checking..." : "Check Expiries"}
            </button>
          )}
          {canEdit && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={onAddVehicle}
            >
              <Plus size={15} />
              Add Vehicle
            </button>
          )}
        </div>
      </div>

      {schedulerMsg && (
        <div className="inline-alert inline-alert-success">
          <span>{schedulerMsg}</span>
        </div>
      )}

      <section className="simple-kpi-row">
        <div className="simple-kpi">
          <div className="simple-kpi-icon kpi-icon-blue">
            <Truck size={18} />
          </div>
          <div>
            <span className="kpi-label">Total Vehicles</span>
            <strong className="kpi-num">{summary.total_vehicles}</strong>
          </div>
        </div>

        <div className="simple-kpi">
          <div className="simple-kpi-icon kpi-icon-green">
            <CheckCircle2 size={18} />
          </div>
          <div>
            <span className="kpi-label">Compliant ({compliance_rate_percent}%)</span>
            <strong className="kpi-num">{summary.compliant_vehicles}</strong>
          </div>
        </div>

        <div className="simple-kpi">
          <div className="simple-kpi-icon kpi-icon-amber">
            <Clock size={18} />
          </div>
          <div>
            <span className="kpi-label">Expiring (&le; 30 Days)</span>
            <strong className="kpi-num">{summary.expiring_soon_documents}</strong>
          </div>
        </div>

        <div className="simple-kpi">
          <div className="simple-kpi-icon kpi-icon-red">
            <ShieldAlert size={18} />
          </div>
          <div>
            <span className="kpi-label">Expired / Pending</span>
            <strong className="kpi-num">
              {summary.expired_documents + summary.pending_mandatory_documents}
            </strong>
          </div>
        </div>
      </section>

      {expiring_alerts.length > 0 && (
        <section className="simple-card">
          <div className="card-top-bar">
            <div className="doc-title-row">
              <AlertTriangle size={17} className="icon-warn" />
              <h3>Attention Needed ({expiring_alerts.length})</h3>
            </div>
            <span className="muted-text">Click a vehicle to update</span>
          </div>

          <div className="alert-chips-grid">
            {expiring_alerts.slice(0, 6).map((alert) => (
              <button
                key={`${alert.vehicle_id}-${alert.document_type}`}
                type="button"
                className="alert-chip-card"
                onClick={() => onOpenVehicle(alert.vehicle_id)}
              >
                <div className="alert-chip-top">
                  <span className="mono">{alert.vehicle_number}</span>
                  <span
                    className={`badge ${
                      alert.status === "Expired"
                        ? "badge-danger"
                        : "badge-warning"
                    }`}
                  >
                    {alert.days_remaining < 0
                      ? `${Math.abs(alert.days_remaining)}d overdue`
                      : `${alert.days_remaining}d left`}
                  </span>
                </div>
                <div className="alert-chip-doc">{alert.document_label}</div>
                <div className="muted-text">{alert.depot_site}</div>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="simple-card">
        <div className="card-top-bar">
          <h3>All Vehicles</h3>

          <div className="matrix-filters">
            <div className="search-inline">
              <Search size={14} />
              <input
                type="text"
                placeholder="Search vehicle or depot..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            </div>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="ALL">All Status</option>
              <option value="Compliant">Compliant</option>
              <option value="Expiring Soon">Expiring Soon</option>
              <option value="Action Required">Action Required</option>
            </select>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Vehicle</th>
                <th>Type &amp; Fuel</th>
                <th>Depot / Site</th>
                <th>Progress</th>
                <th>Next Expiry</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {filteredMatrix.length === 0 ? (
                <tr>
                  <td colSpan={7} className="empty-state">
                    <FileWarning size={18} /> No vehicles match your filter.
                  </td>
                </tr>
              ) : (
                filteredMatrix.map((row) => (
                  <tr key={row.vehicle_id}>
                    <td className="mono">
                      <strong>{row.vehicle_number}</strong>
                    </td>
                    <td>
                      {row.vehicle_type} ({row.fuel_type})
                    </td>
                    <td>{row.depot_site}</td>
                    <td>
                      <span className="muted-text">
                        {row.valid_count} / {row.applicable_count} valid
                      </span>
                    </td>
                    <td>
                      {row.next_expiry_doc ? (
                        <span>
                          {row.next_expiry_doc}{" "}
                          <span className="muted-text mono">
                            ({row.next_expiry_date})
                          </span>
                        </span>
                      ) : (
                        <span className="muted-text">—</span>
                      )}
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          row.overall_status === "Compliant"
                            ? "badge-valid"
                            : row.overall_status === "Expiring Soon"
                              ? "badge-warning"
                              : "badge-danger"
                        }`}
                      >
                        {row.overall_status}
                      </span>
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        onClick={() => onOpenVehicle(row.vehicle_id)}
                      >
                        Manage <ArrowRight size={13} />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
