import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  FileUp,
  Save,
  ShieldAlert,
} from "lucide-react";
import type {
  StatutoryDocument,
  StatutoryDocumentUpsert,
} from "../types/compliance";

interface Props {
  document: StatutoryDocument;
  canEdit: boolean;
  hasNext?: boolean;
  onSave: (
    doc: StatutoryDocument,
    payload: StatutoryDocumentUpsert,
    pendingFile: File | null,
    goToNext?: boolean
  ) => Promise<void>;
}

function getStatusBadgeClass(status: string): string {
  switch (status) {
    case "Valid":
      return "badge badge-valid";
    case "Expiring Soon":
      return "badge badge-warning";
    case "Expired":
      return "badge badge-danger";
    case "Pending":
      return "badge badge-pending";
    default:
      return "badge badge-muted";
  }
}

export const DocumentSectionCard: React.FC<Props> = ({
  document,
  canEdit,
  hasNext = false,
  onSave,
}) => {
  const [receiptNumber, setReceiptNumber] = useState(
    document.receipt_number ?? ""
  );
  const [documentNumber, setDocumentNumber] = useState(
    document.document_number ?? ""
  );
  const [governmentFee, setGovernmentFee] = useState(
    document.government_fee !== null && document.government_fee !== undefined
      ? String(document.government_fee)
      : ""
  );
  const [issueDate, setIssueDate] = useState(document.issue_date ?? "");
  const [validUptoDate, setValidUptoDate] = useState(
    document.valid_upto_date ?? ""
  );
  const [rfidNumber, setRfidNumber] = useState(document.rfid_number ?? "");
  const [vahanRegistered, setVahanRegistered] = useState<string>(
    document.is_registered_on_vahan === true
      ? "yes"
      : document.is_registered_on_vahan === false
        ? "no"
        : ""
  );
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    setReceiptNumber(document.receipt_number ?? "");
    setDocumentNumber(document.document_number ?? "");
    setGovernmentFee(
      document.government_fee !== null && document.government_fee !== undefined
        ? String(document.government_fee)
        : ""
    );
    setIssueDate(document.issue_date ?? "");
    setValidUptoDate(document.valid_upto_date ?? "");
    setRfidNumber(document.rfid_number ?? "");
    setVahanRegistered(
      document.is_registered_on_vahan === true
        ? "yes"
        : document.is_registered_on_vahan === false
          ? "no"
          : ""
    );
    setPendingFile(null);
    setErrorMsg(null);
    setSuccessMsg(null);
  }, [document]);

  const isNationalPermitTriggered =
    document.document_type === "NATIONAL_PERMIT" &&
    governmentFee.trim() !== "";

  const isEffectivelyMandatory =
    document.is_mandatory || isNationalPermitTriggered;

  const submitForm = async (goToNext: boolean) => {
    setErrorMsg(null);
    setSuccessMsg(null);

    const parsedFee =
      governmentFee.trim() === "" ? null : Number(governmentFee.trim());
    if (parsedFee !== null && (Number.isNaN(parsedFee) || parsedFee < 0)) {
      setErrorMsg("Government Fee must be a valid non-negative number.");
      return;
    }

    if (
      document.has_valid_upto &&
      issueDate &&
      validUptoDate &&
      validUptoDate < issueDate
    ) {
      setErrorMsg("Valid Upto Date must be greater than or equal to Issue Date.");
      return;
    }

    const payload: StatutoryDocumentUpsert = {
      receipt_number: receiptNumber.trim() || null,
      document_number: documentNumber.trim() || null,
      government_fee: parsedFee,
      issue_date: issueDate || null,
      valid_upto_date: document.has_valid_upto ? validUptoDate || null : null,
      rfid_number: document.has_rfid ? rfidNumber.trim() || null : null,
      is_registered_on_vahan: document.has_vahan_toggle
        ? vahanRegistered === "yes"
          ? true
          : vahanRegistered === "no"
            ? false
            : null
        : null,
    };

    setSaving(true);
    try {
      await onSave(document, payload, pendingFile, goToNext);
      setPendingFile(null);
      setSuccessMsg("Saved successfully.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save document.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="simple-card"
      onSubmit={(e) => {
        e.preventDefault();
        submitForm(false);
      }}
    >
      <div className="doc-card-header">
        <div>
          <div className="doc-title-row">
            <h3>{document.document_label}</h3>
            {isEffectivelyMandatory ? (
              <span className="req-pill req-pill-mandatory">Required</span>
            ) : (
              <span className="req-pill req-pill-optional">Optional</span>
            )}
          </div>
          {document.document_type === "NATIONAL_PERMIT" && (
            <p className="doc-hint">
              Leave blank if not applicable. Entering Government Fee makes all
              permit fields required.
            </p>
          )}
          {!document.has_valid_upto && (
            <p className="doc-hint">
              No expiry date required for this document.
            </p>
          )}
        </div>

        <div className="doc-status-block">
          <span className={getStatusBadgeClass(document.status)}>
            {document.status === "Valid" && <CheckCircle2 size={14} />}
            {document.status === "Expiring Soon" && <Clock size={14} />}
            {document.status === "Expired" && <ShieldAlert size={14} />}
            {document.status}
          </span>
          {document.days_remaining !== null && (
            <span className="days-left">
              {document.days_remaining >= 0
                ? `${document.days_remaining} days left`
                : `${Math.abs(document.days_remaining)} days overdue`}
            </span>
          )}
        </div>
      </div>

      <div className="form-grid-2">
        <label className="field">
          <span>
            Document Number {isEffectivelyMandatory && <em>*</em>}
          </span>
          <input
            type="text"
            value={documentNumber}
            disabled={!canEdit || saving}
            onChange={(e) => setDocumentNumber(e.target.value)}
            placeholder="Enter document number"
          />
        </label>

        <label className="field">
          <span>Receipt Number</span>
          <input
            type="text"
            value={receiptNumber}
            disabled={!canEdit || saving}
            onChange={(e) => setReceiptNumber(e.target.value)}
            placeholder="Optional receipt number"
          />
        </label>

        <label className="field">
          <span>
            Government Fee (₹) {isEffectivelyMandatory && <em>*</em>}
          </span>
          <input
            type="number"
            step="0.01"
            min="0"
            value={governmentFee}
            disabled={!canEdit || saving}
            onChange={(e) => setGovernmentFee(e.target.value)}
            placeholder="0.00"
          />
        </label>

        <label className="field">
          <span>
            Issue Date {isEffectivelyMandatory && <em>*</em>}
          </span>
          <input
            type="date"
            value={issueDate}
            disabled={!canEdit || saving}
            onChange={(e) => setIssueDate(e.target.value)}
          />
        </label>

        {document.has_valid_upto && (
          <label className="field">
            <span>
              Valid Upto Date {isEffectivelyMandatory && <em>*</em>}
            </span>
            <input
              type="date"
              value={validUptoDate}
              disabled={!canEdit || saving}
              onChange={(e) => setValidUptoDate(e.target.value)}
            />
          </label>
        )}

        {document.has_rfid && (
          <label className="field">
            <span>
              RFID Number <em>*</em>
            </span>
            <input
              type="text"
              value={rfidNumber}
              disabled={!canEdit || saving}
              onChange={(e) => setRfidNumber(e.target.value)}
              placeholder="e.g. RFID-IND-99881122"
            />
          </label>
        )}

        {document.has_vahan_toggle && (
          <div className="field">
            <span>
              Registered on VAHAN Portal? <em>*</em>
            </span>
            <div className="toggle-group">
              <button
                type="button"
                disabled={!canEdit || saving}
                className={`toggle-btn ${vahanRegistered === "yes" ? "active-yes" : ""}`}
                onClick={() => setVahanRegistered("yes")}
              >
                Yes
              </button>
              <button
                type="button"
                disabled={!canEdit || saving}
                className={`toggle-btn ${vahanRegistered === "no" ? "active-no" : ""}`}
                onClick={() => setVahanRegistered("no")}
              >
                No
              </button>
            </div>
          </div>
        )}

        <div className="field">
          <span>Attachment (PDF / Image)</span>
          <div className="upload-controls">
            {canEdit && (
              <label className="file-picker-btn">
                <FileUp size={15} />
                <span>{pendingFile ? pendingFile.name : "Upload File"}</span>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png,.webp"
                  disabled={saving}
                  onChange={(e) =>
                    setPendingFile(e.target.files?.[0] ?? null)
                  }
                />
              </label>
            )}
            {document.document_file_url && (
              <a
                className="download-link"
                href={document.document_file_url}
                target="_blank"
                rel="noreferrer"
              >
                <Download size={14} />
                {document.document_file_name || "Download"}
              </a>
            )}
            {document.external_doc_url && (
              <a
                className="download-link"
                href={document.external_doc_url}
                target="_blank"
                rel="noreferrer"
              >
                <Download size={14} />
                SiteOps PDF
              </a>
            )}
            {!canEdit &&
              !document.document_file_url &&
              !document.external_doc_url && (
                <span className="muted-text">No attachment</span>
              )}
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="inline-alert inline-alert-error">
          <AlertCircle size={15} />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div className="inline-alert inline-alert-success">
          <CheckCircle2 size={15} />
          <span>{successMsg}</span>
        </div>
      )}

      <div className="doc-card-footer">
        <span className="audit-meta">
          {document.updated_by
            ? `Updated by ${document.updated_by}`
            : "Not saved yet"}
        </span>

        {canEdit && (
          <div className="header-actions">
            <button
              type="submit"
              className="btn btn-secondary"
              disabled={saving}
            >
              <Save size={14} />
              {saving ? "Saving..." : "Save"}
            </button>
            {hasNext && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={saving}
                onClick={() => submitForm(true)}
              >
                Save &amp; Next <ArrowRight size={14} />
              </button>
            )}
          </div>
        )}
      </div>
    </form>
  );
};
