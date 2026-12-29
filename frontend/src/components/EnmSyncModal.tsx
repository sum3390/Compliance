import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, LogIn, X } from "lucide-react";
import type {
  EnmIntegrationStatus,
  EnmLoginPayload,
  EnmSyncPayload,
  EnmSyncResult,
} from "../types/compliance";

interface Props {
  open: boolean;
  statusInfo: EnmIntegrationStatus | null;
  onClose: () => void;
  onLogin: (payload: EnmLoginPayload) => Promise<EnmSyncResult>;
  onSyncWithToken: (payload: EnmSyncPayload) => Promise<EnmSyncResult>;
}

export const EnmSyncModal: React.FC<Props> = ({
  open,
  statusInfo,
  onClose,
  onLogin,
  onSyncWithToken,
}) => {
  const [apiUrl, setApiUrl] = useState(
    statusInfo?.enm_pro_api_url || "http://host.docker.internal:8123/api/v1"
  );
  const [siteFilter, setSiteFilter] = useState(
    statusInfo?.site_filter || "TMBPL"
  );
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [bearerToken, setBearerToken] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [replaceNonSite, setReplaceNonSite] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<EnmSyncResult | null>(null);

  useEffect(() => {
    if (statusInfo?.enm_pro_api_url) {
      setApiUrl(statusInfo.enm_pro_api_url);
    }
    if (statusInfo?.site_filter) {
      setSiteFilter(statusInfo.site_filter);
    }
    setError(null);
    setResult(null);
  }, [open, statusInfo]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setResult(null);

    if (!bearerToken.trim() && (!userId.trim() || !password)) {
      setError("Please enter your enm_pro User ID and Password.");
      return;
    }

    setSyncing(true);
    try {
      let res: EnmSyncResult;
      if (userId.trim() && password) {
        res = await onLogin({
          user_id: userId.trim(),
          password,
          enm_pro_api_url: apiUrl.trim(),
          site_filter: siteFilter.trim() || "TMBPL",
          replace_non_mbmt: replaceNonSite,
        });
      } else {
        res = await onSyncWithToken({
          enm_pro_api_url: apiUrl.trim(),
          bearer_token: bearerToken.trim(),
          site_filter: siteFilter.trim() || "TMBPL",
          replace_non_mbmt: replaceNonSite,
        });
      }
      setResult(res);
      setPassword("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to sign in to enm_pro."
      );
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card modal-simple">
        <div className="modal-header">
          <div>
            <h3>Sign in with enm_pro &amp; Sync SiteOps</h3>
            <p className="doc-hint">
              Use your <code>enm_pro</code> User ID &amp; Password to connect
              SiteOps and fetch <strong>{siteFilter}</strong> site &amp; vehicle
              master.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-grid-2">
            <label className="field">
              <span>
                enm_pro User ID <em>*</em>
              </span>
              <input
                type="text"
                autoComplete="username"
                placeholder="Enter your enm_pro User ID"
                value={userId}
                onChange={(e) => setUserId(e.target.value)}
              />
            </label>

            <label className="field">
              <span>
                Password <em>*</em>
              </span>
              <input
                type="password"
                autoComplete="current-password"
                placeholder="Enter your enm_pro password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>

            <label className="field">
              <span>Site Code Filter</span>
              <input
                type="text"
                value={siteFilter}
                onChange={(e) => setSiteFilter(e.target.value)}
                placeholder="TMBPL"
              />
            </label>

            <div className="field" style={{ justifyContent: "flex-end" }}>
              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  fontSize: 13,
                  cursor: "pointer",
                  paddingBottom: 8,
                }}
              >
                <input
                  type="checkbox"
                  checked={replaceNonSite}
                  onChange={(e) => setReplaceNonSite(e.target.checked)}
                />
                <span>Keep only {siteFilter} vehicles</span>
              </label>
            </div>
          </div>

          <button
            type="button"
            className="collapse-toggle"
            onClick={() => setShowAdvanced((v) => !v)}
          >
            <span>Advanced Connection Settings (API URL / JWT Token)</span>
            {showAdvanced ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>

          {showAdvanced && (
            <div className="form-grid-2" style={{ marginTop: 10 }}>
              <label className="field">
                <span>enm_pro API Base URL</span>
                <input
                  type="text"
                  value={apiUrl}
                  onChange={(e) => setApiUrl(e.target.value)}
                />
              </label>

              <label className="field">
                <span>JWT Access Token (Optional)</span>
                <input
                  type="password"
                  placeholder="Optional JWT access_token (eyJ...)"
                  value={bearerToken}
                  onChange={(e) => setBearerToken(e.target.value)}
                />
              </label>
            </div>
          )}

          {error && (
            <div className="inline-alert inline-alert-error">
              <span>{error}</span>
            </div>
          )}

          {result && (
            <div className="inline-alert inline-alert-success">
              <span>
                {result.message} (Created: {result.created_vehicles}, Updated:{" "}
                {result.updated_vehicles}, Skipped other sites:{" "}
                {result.skipped_non_mbmt})
              </span>
            </div>
          )}

          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Close
            </button>
            <button type="submit" className="btn btn-primary" disabled={syncing}>
              <LogIn size={14} />
              {syncing
                ? `Signing in & Syncing ${siteFilter}...`
                : `Sign in & Sync ${siteFilter} →`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
