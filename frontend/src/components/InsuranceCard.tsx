import React from "react";
import { Lock, ShieldCheck } from "lucide-react";
import type { VehicleInsurance } from "../types/compliance";

interface Props {
  insurance: VehicleInsurance;
}

export const InsuranceCard: React.FC<Props> = ({ insurance }) => {
  return (
    <div className="doc-card doc-card-readonly">
      <div className="doc-card-header">
        <div>
          <div className="doc-title-row">
            <ShieldCheck size={18} className="icon-accent" />
            <h3>Insurance Information (Vehicle Master)</h3>
            <span className="req-pill req-pill-optional">
              <Lock size={11} /> Read-Only
            </span>
          </div>
          <p className="doc-hint">
            Fetched directly from existing Vehicle Master insurance records
            (SRS BR-05).
          </p>
        </div>

        <span
          className={`badge ${
            insurance.status === "Valid"
              ? "badge-valid"
              : insurance.status === "Expiring Soon"
                ? "badge-warning"
                : "badge-danger"
          }`}
        >
          {insurance.status}
        </span>
      </div>

      <div className="readonly-grid">
        <div className="kv-item">
          <span className="kv-label">Policy Number</span>
          <span className="kv-value">{insurance.policy_number || "—"}</span>
        </div>
        <div className="kv-item">
          <span className="kv-label">Insurance Provider</span>
          <span className="kv-value">{insurance.provider || "—"}</span>
        </div>
        <div className="kv-item">
          <span className="kv-label">Issue Date</span>
          <span className="kv-value">{insurance.issue_date || "—"}</span>
        </div>
        <div className="kv-item">
          <span className="kv-label">Valid Upto Date</span>
          <span className="kv-value">{insurance.valid_upto || "—"}</span>
        </div>
        <div className="kv-item">
          <span className="kv-label">Premium Amount</span>
          <span className="kv-value">
            {insurance.amount !== null ? `₹ ${insurance.amount.toLocaleString()}` : "—"}
          </span>
        </div>
      </div>
    </div>
  );
};
