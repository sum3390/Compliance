import React from "react";
import { History } from "lucide-react";
import type { ChangeHistoryItem } from "../types/compliance";

interface Props {
  history: ChangeHistoryItem[];
}

function formatSnapshot(val: Record<string, unknown> | null): string {
  if (!val) return "— (Initial Creation)";
  const parts: string[] = [];
  if (val.document_number) parts.push(`Doc#: ${val.document_number}`);
  if (val.receipt_number) parts.push(`Rcpt#: ${val.receipt_number}`);
  if (val.government_fee !== null && val.government_fee !== undefined) {
    parts.push(`Fee: ₹${val.government_fee}`);
  }
  if (val.issue_date) parts.push(`Issue: ${val.issue_date}`);
  if (val.valid_upto_date) parts.push(`Valid Upto: ${val.valid_upto_date}`);
  if (val.rfid_number) parts.push(`RFID: ${val.rfid_number}`);
  if (
    val.is_registered_on_vahan !== null &&
    val.is_registered_on_vahan !== undefined
  ) {
    parts.push(`VAHAN: ${val.is_registered_on_vahan ? "Yes" : "No"}`);
  }
  if (val.document_file_name) parts.push(`File: ${val.document_file_name}`);
  return parts.length > 0 ? parts.join(" | ") : "Empty / Cleared";
}

export const ChangeHistoryPanel: React.FC<Props> = ({ history }) => {
  return (
    <div className="panel-card">
      <div className="panel-header">
        <div className="doc-title-row">
          <History size={18} className="icon-accent" />
          <h3>Document Change History &amp; Audit Trail</h3>
        </div>
        <span className="muted-text">{history.length} immutable record(s)</span>
      </div>

      {history.length === 0 ? (
        <div className="empty-state">
          No document modifications recorded yet for this vehicle.
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Vehicle No.</th>
                <th>Document Type</th>
                <th>Action</th>
                <th>Previous Value</th>
                <th>Updated Value</th>
                <th>Modified By</th>
                <th>Date &amp; Time</th>
              </tr>
            </thead>
            <tbody>
              {history.map((item) => (
                <tr key={item.id}>
                  <td className="mono">{item.vehicle_number}</td>
                  <td>{item.document_label}</td>
                  <td>
                    <span
                      className={`badge ${
                        item.action === "Created"
                          ? "badge-valid"
                          : "badge-warning"
                      }`}
                    >
                      {item.action}
                    </span>
                  </td>
                  <td className="diff-cell">
                    {formatSnapshot(item.previous_value)}
                  </td>
                  <td className="diff-cell">
                    {formatSnapshot(item.updated_value)}
                  </td>
                  <td>{item.modified_by}</td>
                  <td className="mono">
                    {item.modified_date} {item.modified_time}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
