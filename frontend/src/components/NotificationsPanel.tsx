import React, { useState } from "react";
import { Bell, Play } from "lucide-react";
import type {
  ExpiryNotificationItem,
  SchedulerRunResult,
} from "../types/compliance";

interface Props {
  notifications: ExpiryNotificationItem[];
  isAdmin: boolean;
  onRunScheduler: () => Promise<SchedulerRunResult>;
}

export const NotificationsPanel: React.FC<Props> = ({
  notifications,
  isAdmin,
  onRunScheduler,
}) => {
  const [running, setRunning] = useState(false);
  const [lastResult, setLastResult] = useState<SchedulerRunResult | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handleRun = async () => {
    setRunning(true);
    setErrMsg(null);
    try {
      const res = await onRunScheduler();
      setLastResult(res);
    } catch (err) {
      setErrMsg(
        err instanceof Error ? err.message : "Failed to execute scheduler."
      );
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="panel-card">
      <div className="panel-header">
        <div>
          <div className="doc-title-row">
            <Bell size={18} className="icon-accent" />
            <h3>Expiry Notification Schedule (30 / 15 / 7 Days)</h3>
          </div>
          <p className="doc-hint">
            Automatically recalculated &amp; reset whenever a document&apos;s
            Valid Upto Date is modified (BR-08, BR-09).
          </p>
        </div>

        {isAdmin && (
          <button
            type="button"
            className="btn btn-primary"
            disabled={running}
            onClick={handleRun}
          >
            <Play size={14} />
            {running ? "Processing..." : "Run Expiry Scheduler Now"}
          </button>
        )}
      </div>

      {lastResult && (
        <div className="inline-alert inline-alert-success">
          <span>
            Scheduler run complete: {lastResult.due_count} due,{" "}
            {lastResult.sent_count} sent, {lastResult.failed_count} failed.
          </span>
        </div>
      )}

      {errMsg && (
        <div className="inline-alert inline-alert-error">
          <span>{errMsg}</span>
        </div>
      )}

      {notifications.length === 0 ? (
        <div className="empty-state">
          No expiry notification schedules found.
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Vehicle No.</th>
                <th>Document</th>
                <th>Interval</th>
                <th>Trigger Date</th>
                <th>Valid Upto</th>
                <th>Status</th>
                <th>Recipients</th>
              </tr>
            </thead>
            <tbody>
              {notifications.map((n) => (
                <tr key={n.id}>
                  <td className="mono">{n.vehicle_number}</td>
                  <td>{n.document_label}</td>
                  <td>{n.interval_days} days before</td>
                  <td className="mono">{n.scheduled_date}</td>
                  <td className="mono">{n.valid_upto_date}</td>
                  <td>
                    <span
                      className={`badge ${
                        n.status === "SENT"
                          ? "badge-valid"
                          : n.status === "PENDING"
                            ? "badge-warning"
                            : n.status === "CANCELLED"
                              ? "badge-muted"
                              : "badge-danger"
                      }`}
                    >
                      {n.status}
                    </span>
                  </td>
                  <td className="diff-cell">{n.recipient_emails}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
