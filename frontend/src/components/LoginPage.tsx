import React, { useEffect, useState } from "react";
import { AlertCircle } from "lucide-react";
import type {
  EnmLoginPayload,
  EnmTokenLoginPayload,
  SiteInfo,
  SsoConfig,
  SsoExchangePayload,
} from "../types/compliance";

interface Props {
  defaultSiteFilter?: string;
  sites: SiteInfo[];
  ssoConfig: SsoConfig | null;
  onLoginEnmPro: (payload: EnmLoginPayload) => Promise<void>;
  onTokenLoginEnmPro: (payload: EnmTokenLoginPayload) => Promise<void>;
  onSsoExchange: (payload: SsoExchangePayload) => Promise<void>;
  onContinueOffline: (siteCode: string) => void;
}

const PKCE_VERIFIER_KEY = "compliance_ms_pkce_verifier";

function base64UrlEncode(bytes: Uint8Array): string {
  let str = "";
  for (let i = 0; i < bytes.length; i += 1) {
    str += String.fromCharCode(bytes[i]);
  }
  return btoa(str).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function generatePkcePair(): Promise<{
  verifier: string;
  challenge: string;
}> {
  const random = new Uint8Array(32);
  crypto.getRandomValues(random);
  const verifier = base64UrlEncode(random);
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(verifier)
  );
  const challenge = base64UrlEncode(new Uint8Array(digest));
  return { verifier, challenge };
}

export const LoginPage: React.FC<Props> = ({
  defaultSiteFilter = "TMBPL",
  sites,
  ssoConfig,
  onLoginEnmPro,
  onTokenLoginEnmPro,
  onSsoExchange,
  onContinueOffline,
}) => {
  const [selectedSite, setSelectedSite] = useState(defaultSiteFilter);
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [showTokenBox, setShowTokenBox] = useState(false);
  const [accessToken, setAccessToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Handle Microsoft Entra ID redirect callback (?code=...)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const errParam = params.get("error_description") || params.get("error");
    if (errParam) {
      setError(errParam);
      window.history.replaceState({}, document.title, window.location.pathname);
      return;
    }
    if (!code) return;

    const verifier = sessionStorage.getItem(PKCE_VERIFIER_KEY) || "";
    sessionStorage.removeItem(PKCE_VERIFIER_KEY);
    const redirectUri = `${window.location.origin}/`;
    window.history.replaceState({}, document.title, window.location.pathname);

    if (!verifier) {
      setError("Microsoft sign-in session expired. Please try again.");
      return;
    }

    setSubmitting(true);
    onSsoExchange({
      code,
      redirect_uri: redirectUri,
      code_verifier: verifier,
      site_filter: selectedSite,
    })
      .catch((err) => {
        setError(
          err instanceof Error ? err.message : "Microsoft sign-in failed."
        );
      })
      .finally(() => setSubmitting(false));
  }, [selectedSite, onSsoExchange]);

  const handleMicrosoftClick = async () => {
    setError(null);
    if (!ssoConfig?.enabled || !ssoConfig.tenant_id || !ssoConfig.client_id) {
      setError("Microsoft SSO is not configured on this server.");
      return;
    }
    try {
      const { verifier, challenge } = await generatePkcePair();
      sessionStorage.setItem(PKCE_VERIFIER_KEY, verifier);
      const redirectUri = `${window.location.origin}/`;
      const authUrl = new URL(
        `https://login.microsoftonline.com/${ssoConfig.tenant_id}/oauth2/v2.0/authorize`
      );
      authUrl.searchParams.set("client_id", ssoConfig.client_id);
      authUrl.searchParams.set("response_type", "code");
      authUrl.searchParams.set("redirect_uri", redirectUri);
      authUrl.searchParams.set("response_mode", "query");
      authUrl.searchParams.set("scope", "openid profile email");
      authUrl.searchParams.set("code_challenge", challenge);
      authUrl.searchParams.set("code_challenge_method", "S256");
      window.location.href = authUrl.toString();
    } catch {
      setError("Could not start Microsoft sign-in.");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (showTokenBox) {
        if (!accessToken.trim()) {
          setError("Please paste a valid JWT access token.");
          setSubmitting(false);
          return;
        }
        await onTokenLoginEnmPro({
          access_token: accessToken.trim(),
          site_filter: selectedSite,
          replace_non_mbmt: false,
        });
      } else {
        if (!userId.trim() || !password) {
          setError("Please enter your User ID and Password.");
          setSubmitting(false);
          return;
        }
        await onLoginEnmPro({
          user_id: userId.trim(),
          password,
          site_filter: selectedSite,
          replace_non_mbmt: false,
        });
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Invalid User ID or password."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="tv-login-backdrop">
      <div className="tv-login-card">
        <div className="tv-logo-block">
          <div className="tv-wordmark-row">
            <span className="tv-wordmark">TRANSVOLT</span>
            <svg
              width="28"
              height="20"
              viewBox="0 0 28 20"
              fill="none"
              aria-hidden="true"
            >
              <path d="M2 2L10 10L2 18H8L16 10L8 2H2Z" fill="#2563EB" />
              <path d="M12 2L20 10L12 18H18L26 10L18 2H12Z" fill="#5CB85C" />
            </svg>
          </div>
          <div className="tv-sub-brand">STATUTORY COMPLIANCE</div>
          <div className="tv-sub-caption">
            Vehicle compliance register ·{" "}
            {selectedSite === "ALL" ? "All sites" : selectedSite}
          </div>
        </div>

        <button
          type="button"
          className="tv-ms-btn"
          disabled={submitting}
          onClick={handleMicrosoftClick}
        >
          <svg
            width="18"
            height="18"
            viewBox="0 0 21 21"
            fill="none"
            aria-hidden="true"
          >
            <rect x="1" y="1" width="9" height="9" fill="#F25022" />
            <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
            <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
            <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
          </svg>
          <span>Sign in with Microsoft</span>
        </button>

        <div className="tv-divider">
          <span>
            OR SIGN IN
            <br />
            WITH USER ID
          </span>
        </div>

        <form onSubmit={handleSubmit} className="tv-form">
          {!showTokenBox ? (
            <>
              <input
                type="text"
                className="tv-input"
                autoFocus
                autoComplete="username"
                placeholder="User ID (e.g. TV4021)"
                value={userId}
                disabled={submitting}
                onChange={(e) => setUserId(e.target.value)}
              />

              <input
                type="password"
                className="tv-input"
                autoComplete="current-password"
                placeholder="Password"
                value={password}
                disabled={submitting}
                onChange={(e) => setPassword(e.target.value)}
              />
            </>
          ) : (
            <input
              type="password"
              className="tv-input"
              placeholder="Paste JWT access_token"
              value={accessToken}
              disabled={submitting}
              onChange={(e) => setAccessToken(e.target.value)}
            />
          )}

          <select
            aria-label="Select Site"
            className="tv-input"
            value={selectedSite}
            disabled={submitting}
            onChange={(e) => setSelectedSite(e.target.value)}
          >
            <option value="ALL">All Sites ({sites.length})</option>
            {sites.length === 0 ? (
              <option value="TMBPL">TMBPL</option>
            ) : (
              sites.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                  {s.address ? ` — ${s.address}` : ""}
                </option>
              ))
            )}
          </select>

          {error && (
            <div className="inline-alert inline-alert-error" style={{ marginTop: 2 }}>
              <AlertCircle size={15} />
              <span>{error}</span>
            </div>
          )}

          <button type="submit" className="tv-submit-btn" disabled={submitting}>
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="tv-helper-note">
          Ground staff without a Transvolt mail ID use the User ID issued by the
          site manager.
        </p>

        <div className="tv-footer-links">
          <button
            type="button"
            className="tv-link-btn"
            onClick={() => {
              setShowTokenBox((v) => !v);
              setError(null);
            }}
          >
            {showTokenBox ? "Use User ID & Password" : "Use Session Token"}
          </button>
          <span>•</span>
          <button
            type="button"
            className="tv-link-btn"
            onClick={() => onContinueOffline(selectedSite)}
          >
            Open {selectedSite === "ALL" ? "All Sites" : selectedSite} Workspace
          </button>
        </div>
      </div>
    </div>
  );
};
