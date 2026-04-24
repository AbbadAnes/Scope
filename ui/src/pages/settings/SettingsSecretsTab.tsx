import { FormEvent, useEffect, useState } from "react";
import { apiBase, fetchJson } from "../../lib/api";
import type { ComplianceMode, SecretStatus } from "./types";

export function SettingsSecretsTab() {
  const [authKey, setAuthKey] = useState("");
  const [status, setStatus] = useState<SecretStatus | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [serpapiKey, setSerpapiKey] = useState("");
  const [serpapiStatus, setSerpapiStatus] = useState<SecretStatus | null>(null);
  const [serpapiSaving, setSerpapiSaving] = useState(false);
  const [serpapiMessage, setSerpapiMessage] = useState<string | null>(null);
  const [serpapiError, setSerpapiError] = useState<string | null>(null);

  const [complianceMode, setComplianceMode] = useState("compliance_first");
  const [complianceError, setComplianceError] = useState<string | null>(null);
  const [complianceUpdating, setComplianceUpdating] = useState(false);

  useEffect(() => {
    fetchJson<SecretStatus>("/api/settings/urlhaus")
      .then((payload) => setStatus(payload))
      .catch((err: Error) => setError(err.message));
    fetchJson<SecretStatus>("/api/settings/serpapi")
      .then((payload) => setSerpapiStatus(payload))
      .catch(() => null);
    fetchJson<ComplianceMode>("/api/crawl/compliance")
      .then((payload) => setComplianceMode(payload.mode))
      .catch(() => null);
  }, []);

  const updateCompliance = (mode: string) => {
    setComplianceUpdating(true);
    setComplianceError(null);
    fetchJson<ComplianceMode>(`/api/admin/crawl/compliance?value=${encodeURIComponent(mode)}`, {
      method: "POST",
    })
      .then((payload) => setComplianceMode(payload.mode))
      .catch((err: Error) => setComplianceError(err.message))
      .finally(() => setComplianceUpdating(false));
  };

  const handleSerpapiSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSerpapiSaving(true);
    setSerpapiError(null);
    setSerpapiMessage(null);
    try {
      const res = await fetch(`${apiBase}/api/settings/serpapi`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: serpapiKey }),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.detail || `Request failed (${res.status})`);
      }
      const payload = (await res.json()) as SecretStatus;
      setSerpapiStatus(payload);
      setSerpapiKey("");
      setSerpapiMessage("SerpAPI key stored securely.");
    } catch (err) {
      setSerpapiError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSerpapiSaving(false);
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const res = await fetch(`${apiBase}/api/settings/urlhaus`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ auth_key: authKey }),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.detail || `Request failed (${res.status})`);
      }
      const payload = (await res.json()) as SecretStatus;
      setStatus(payload);
      setAuthKey("");
      setMessage("Key stored securely.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="card">
        <div className="label">Robots Compliance</div>
        <div className="muted small">
          Compliance-first respects robots.txt (default). Non-compliant ignores robots.txt and
          may violate platform policies.
        </div>
        <div className="button-group">
          <button
            className={`button secondary ${
              complianceMode === "compliance_first" ? "active" : ""
            }`}
            onClick={() => updateCompliance("compliance_first")}
            disabled={complianceUpdating}
          >
            Compliance-first
          </button>
          <button
            className={`button secondary ${
              complianceMode === "non_compliant" ? "active" : ""
            }`}
            onClick={() => updateCompliance("non_compliant")}
            disabled={complianceUpdating}
          >
            Non-compliant
          </button>
        </div>
        {complianceError ? (
          <div className="error-text">Error: {complianceError}</div>
        ) : (
          <div className="muted small">Current: {complianceMode}</div>
        )}
      </div>
      <p className="muted">Clés API pour la génération de leads et l'ingestion de flux.</p>
      <div className="card">
        <div className="label">Serper.dev</div>
        <div className="muted small" style={{ marginBottom: "8px" }}>
          Clé pour la découverte de leads via Google Search (serper.dev). Sans cette clé, la découverte utilise
          le scraping HTML Bing (qualité limitée).
        </div>
        <div className="muted">
          {serpapiStatus
            ? serpapiStatus.configured
              ? "Serper.dev key configured"
              : "Not configured"
            : "Loading..."}
        </div>
      </div>
      <form className="form-row" onSubmit={handleSerpapiSubmit}>
        <label className="field">
          <span>Serper.dev API Key</span>
          <input
            className="input"
            type="password"
            value={serpapiKey}
            onChange={(e) => setSerpapiKey(e.target.value)}
            placeholder="sk-..."
            required
          />
        </label>
        <button className="button" type="submit" disabled={serpapiSaving}>
          {serpapiSaving ? "Saving..." : "Save"}
        </button>
      </form>
      {serpapiMessage ? <div className="success">{serpapiMessage}</div> : null}
      {serpapiError ? <div className="error-text">Error: {serpapiError}</div> : null}
      <p className="muted" style={{ marginTop: "16px" }}>Store your URLhaus Auth-Key securely for ingestion.</p>
      <div className="card">
        <div className="label">Status</div>
        <div className="muted">
          {status
            ? status.configured
              ? "URLhaus key configured"
              : "Not configured"
            : "Loading..."}
        </div>
      </div>
      <form className="form-row" onSubmit={handleSubmit}>
        <label className="field">
          <span>URLhaus Auth-Key</span>
          <input
            className="input"
            type="password"
            value={authKey}
            onChange={(event) => setAuthKey(event.target.value)}
            placeholder="Enter your Auth-Key"
            required
          />
        </label>
        <button className="button" type="submit" disabled={saving}>
          {saving ? "Saving..." : "Save"}
        </button>
      </form>
      {message ? <div className="success">{message}</div> : null}
      {error ? <div className="error-text">Error: {error}</div> : null}
      <div className="card">
        <div className="label">How this is stored</div>
        <div className="muted">
          Keys are encrypted at rest using <span className="mono">SETTINGS_MASTER_KEY</span>.
        </div>
      </div>
    </>
  );
}

export default SettingsSecretsTab;
