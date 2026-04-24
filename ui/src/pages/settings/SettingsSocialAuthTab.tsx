import { ChangeEvent, useEffect, useState } from "react";
import { apiBase, fetchJson } from "../../lib/api";
import {
  buildSocialAuthCommand,
  formatLastCheck,
  getHealthLabel,
  getHealthTone,
  getSessionSourceLabel,
  hasConfiguredSession,
  SECONDARY_SOCIAL_AUTH_PLATFORMS,
  SOCIAL_AUTH_PLATFORM_CONFIGS,
} from "./constants";
import type { SocialAuthHealthMap, SocialAuthStatusMap } from "./types";

export function SettingsSocialAuthTab() {
  const [openSocialAuthPlatform, setOpenSocialAuthPlatform] = useState<string | null>("x");
  const [socialAuthRefreshing, setSocialAuthRefreshing] = useState(false);
  const [socialAuthHelpPlatform, setSocialAuthHelpPlatform] = useState<string | null>(null);
  const [socialAuthCopyMessage, setSocialAuthCopyMessage] = useState<Record<string, string | null>>({});
  const [socialAuthStatus, setSocialAuthStatus] = useState<SocialAuthStatusMap | null>(null);
  const [socialAuthHealth, setSocialAuthHealth] = useState<SocialAuthHealthMap | null>(null);
  const [socialAuthForms, setSocialAuthForms] = useState<
    Record<string, { storageJson: string; cookieHeader: string }>
  >(
    Object.fromEntries(
      SECONDARY_SOCIAL_AUTH_PLATFORMS.map((platform) => [
        platform.id,
        { storageJson: "", cookieHeader: "" },
      ])
    )
  );
  const [socialAuthSaving, setSocialAuthSaving] = useState<Record<string, boolean>>({});
  const [socialAuthTesting, setSocialAuthTesting] = useState<Record<string, boolean>>({});
  const [socialAuthTestMessage, setSocialAuthTestMessage] = useState<Record<string, string | null>>({});
  const [socialAuthTestError, setSocialAuthTestError] = useState<Record<string, string | null>>({});
  const [socialAuthError, setSocialAuthError] = useState<string | null>(null);
  const [socialAuthMessage, setSocialAuthMessage] = useState<string | null>(null);

  const refreshSocialAuthHealth = () =>
    fetchJson<SocialAuthHealthMap>("/api/settings/social-auth/status")
      .then((payload) => setSocialAuthHealth(payload))
      .catch(() => null);

  const loadSocialAuthStatus = () =>
    fetchJson<SocialAuthStatusMap>("/api/settings/social-auth")
      .then((payload) => setSocialAuthStatus(payload))
      .catch((err: Error) => setSocialAuthError(err.message));

  const loadSocialAuthData = () => {
    setSocialAuthRefreshing(true);
    setSocialAuthError(null);
    Promise.allSettled([loadSocialAuthStatus(), refreshSocialAuthHealth()]).finally(
      () => setSocialAuthRefreshing(false)
    );
  };

  useEffect(() => {
    loadSocialAuthData();
  }, []);

  const handleSocialAuthTest = (platformId: string) => {
    setSocialAuthTesting((prev) => ({ ...prev, [platformId]: true }));
    setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: null }));
    setSocialAuthTestError((prev) => ({ ...prev, [platformId]: null }));

    const previousLastChecked = socialAuthHealth?.[platformId]?.last_checked_at ?? null;

    fetchJson<{ status: string; url?: string }>(
      `/api/admin/social-auth/test?platform=${encodeURIComponent(platformId)}`,
      { method: "POST" }
    )
      .then(() => {
        setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: "Test en cours…" }));

        let attempts = 0;
        const maxAttempts = 30;

        const poll = () => {
          attempts++;
          fetchJson<SocialAuthHealthMap>("/api/settings/social-auth/status")
            .then((health) => {
              setSocialAuthHealth(health);
              const entry = health?.[platformId];
              const newLastChecked = entry?.last_checked_at ?? null;
              const hasNewResult =
                newLastChecked !== null && newLastChecked !== previousLastChecked;

              if (hasNewResult) {
                const status = entry?.status;
                if (status === "valid") {
                  setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: "Token valide." }));
                } else if (status === "invalid") {
                  setSocialAuthTestError((prev) => ({ ...prev, [platformId]: "Token invalide." }));
                  setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: null }));
                } else if (status === "error") {
                  setSocialAuthTestError((prev) => ({
                    ...prev,
                    [platformId]: entry?.message ?? "Erreur lors du test.",
                  }));
                  setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: null }));
                } else {
                  setSocialAuthTestMessage((prev) => ({ ...prev, [platformId]: "Résultat inconnu." }));
                }
                setSocialAuthTesting((prev) => ({ ...prev, [platformId]: false }));
              } else if (attempts < maxAttempts) {
                window.setTimeout(poll, 2000);
              } else {
                setSocialAuthTestMessage((prev) => ({
                  ...prev,
                  [platformId]: "Timeout — aucun résultat reçu.",
                }));
                setSocialAuthTesting((prev) => ({ ...prev, [platformId]: false }));
              }
            })
            .catch(() => {
              if (attempts < maxAttempts) {
                window.setTimeout(poll, 4000);
              } else {
                setSocialAuthTesting((prev) => ({ ...prev, [platformId]: false }));
              }
            });
        };

        window.setTimeout(poll, 2000);
      })
      .catch((err: Error) => {
        setSocialAuthTestError((prev) => ({ ...prev, [platformId]: err.message }));
        setSocialAuthTesting((prev) => ({ ...prev, [platformId]: false }));
      });
  };

  const updateSocialAuthForm = (
    platform: string,
    field: "storageJson" | "cookieHeader",
    value: string
  ) => {
    setSocialAuthForms((prev) => ({
      ...prev,
      [platform]: {
        ...prev[platform],
        [field]: value,
      },
    }));
  };

  const handleSocialAuthSave = async (platform: string) => {
    setSocialAuthSaving((prev) => ({ ...prev, [platform]: true }));
    setSocialAuthError(null);
    setSocialAuthMessage(null);
    try {
      const form = socialAuthForms[platform] || { storageJson: "", cookieHeader: "" };
      const res = await fetch(`${apiBase}/api/settings/social-auth`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platform,
          storage_state_json: form.storageJson || null,
          cookie_header: form.cookieHeader || null,
        }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      const payload = (await res.json()) as {
        platform: string;
        storage_state: boolean;
        cookie_header: boolean;
      };
      setSocialAuthStatus((prev) => ({
        ...(prev || {}),
        [platform]: {
          storage_state: payload.storage_state,
          cookie_header: payload.cookie_header,
        },
      }));
      setSocialAuthMessage(`${platform} session saved.`);
      updateSocialAuthForm(platform, "storageJson", "");
      updateSocialAuthForm(platform, "cookieHeader", "");
      setOpenSocialAuthPlatform(null);
      refreshSocialAuthHealth();
    } catch (err) {
      setSocialAuthError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSocialAuthSaving((prev) => ({ ...prev, [platform]: false }));
    }
  };

  const handleSocialAuthClear = async (platform: string, target: "storage" | "cookie") => {
    setSocialAuthSaving((prev) => ({ ...prev, [platform]: true }));
    setSocialAuthError(null);
    setSocialAuthMessage(null);
    try {
      const payload =
        target === "storage"
          ? { platform, storage_state_json: "" }
          : { platform, cookie_header: "" };
      const res = await fetch(`${apiBase}/api/settings/social-auth`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      const status = (await res.json()) as {
        platform: string;
        storage_state: boolean;
        cookie_header: boolean;
      };
      setSocialAuthStatus((prev) => ({
        ...(prev || {}),
        [platform]: {
          storage_state: status.storage_state,
          cookie_header: status.cookie_header,
        },
      }));
      setSocialAuthMessage(`${platform} session cleared.`);
      refreshSocialAuthHealth();
    } catch (err) {
      setSocialAuthError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSocialAuthSaving((prev) => ({ ...prev, [platform]: false }));
    }
  };

  const handleSocialAuthFile = async (
    platform: string,
    event: ChangeEvent<HTMLInputElement>
  ) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      updateSocialAuthForm(platform, "storageJson", text);
    } catch {
      setSocialAuthError("Failed to read file.");
    }
  };

  const copySocialAuthCommand = async (platformId: string) => {
    const command = buildSocialAuthCommand(platformId);
    try {
      await navigator.clipboard.writeText(command);
      setSocialAuthCopyMessage((prev) => ({ ...prev, [platformId]: "Command copied." }));
      window.setTimeout(
        () => setSocialAuthCopyMessage((prev) => ({ ...prev, [platformId]: null })),
        2000
      );
    } catch {
      setSocialAuthCopyMessage((prev) => ({
        ...prev,
        [platformId]: "Copy failed. Please copy manually.",
      }));
      window.setTimeout(
        () => setSocialAuthCopyMessage((prev) => ({ ...prev, [platformId]: null })),
        2000
      );
    }
  };

  const openSocialAuthLogin = (platformId: string) => {
    const loginUrl =
      SOCIAL_AUTH_PLATFORM_CONFIGS[platformId]?.loginUrl ?? SOCIAL_AUTH_PLATFORM_CONFIGS.x.loginUrl;
    window.open(loginUrl, "_blank", "noopener,noreferrer");
  };

  const configuredSocialAuthCount = SECONDARY_SOCIAL_AUTH_PLATFORMS.filter((platform) =>
    hasConfiguredSession(socialAuthStatus?.[platform.id])
  ).length;
  const validSocialAuthCount = SECONDARY_SOCIAL_AUTH_PLATFORMS.filter(
    (platform) => socialAuthHealth?.[platform.id]?.status === "valid"
  ).length;
  const authAttentionCount = SECONDARY_SOCIAL_AUTH_PLATFORMS.filter(
    (platform) =>
      hasConfiguredSession(socialAuthStatus?.[platform.id]) &&
      (socialAuthHealth?.[platform.id]?.status === "invalid" ||
        socialAuthHealth?.[platform.id]?.status === "error")
  ).length;

  return (
    <>
      <div className="settings-hero">
        <div className="card settings-card settings-card-accent">
          <div className="settings-card-header">
            <div>
              <div className="label">Social Auth Overview</div>
              <h2 className="settings-title">Authenticated browser sessions</h2>
            </div>
            <button
              className="button secondary"
              type="button"
              onClick={loadSocialAuthData}
              disabled={socialAuthRefreshing}
            >
              {socialAuthRefreshing ? "Refreshing..." : "Refresh status"}
            </button>
          </div>
          <p className="muted">
            Centralise session cookies and storage states here so the crawler can open richer
            social search results with fewer manual checks.
          </p>
          <div className="settings-metrics-grid">
            <div className="settings-metric-card">
              <div className="label">Configured</div>
              <div className="stat-value">{configuredSocialAuthCount}/6</div>
              <div className="muted small">Platforms with a saved session</div>
            </div>
            <div className="settings-metric-card">
              <div className="label">Validated</div>
              <div className="stat-value">{validSocialAuthCount}</div>
              <div className="muted small">Sessions recently confirmed by a test</div>
            </div>
            <div className="settings-metric-card">
              <div className="label">Attention</div>
              <div className="stat-value">{authAttentionCount}</div>
              <div className="muted small">Configured sessions not currently valid</div>
            </div>
          </div>
        </div>

        <div className="card settings-card settings-side-card">
          <div className="label">Workflow</div>
          <div className="settings-mini-list">
            <div className="settings-mini-item">1. Save a browser session for a platform.</div>
            <div className="settings-mini-item">
              2. Run a quick test to validate the token before crawling.
            </div>
            <div className="settings-mini-item">
              3. Refresh statuses after updating cookies or storage JSON.
            </div>
          </div>
          {socialAuthMessage ? <div className="success">{socialAuthMessage}</div> : null}
          {socialAuthError ? <div className="error-text">Error: {socialAuthError}</div> : null}
        </div>
      </div>

      {socialAuthHelpPlatform ? (
        <div className="modal-backdrop" onClick={() => setSocialAuthHelpPlatform(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-header">
              <h3>
                Generate a{" "}
                {SOCIAL_AUTH_PLATFORM_CONFIGS[socialAuthHelpPlatform]?.label ??
                  SOCIAL_AUTH_PLATFORM_CONFIGS.x.label}{" "}
                session
              </h3>
              <button
                className="button secondary"
                onClick={() => setSocialAuthHelpPlatform(null)}
              >
                Close
              </button>
            </div>
            <div className="modal-body">
              <div className="muted small">1. Run this command locally.</div>
              <div className="mono small">
                {buildSocialAuthCommand(socialAuthHelpPlatform ?? "x")}
              </div>
              <div className="muted small">
                2. Log into{" "}
                {SOCIAL_AUTH_PLATFORM_CONFIGS[socialAuthHelpPlatform]?.label ??
                  SOCIAL_AUTH_PLATFORM_CONFIGS.x.label}{" "}
                in the opened browser, then confirm in the terminal.
              </div>
              <div className="muted small">
                3. Upload the generated{" "}
                <span className="mono">
                  {SOCIAL_AUTH_PLATFORM_CONFIGS[socialAuthHelpPlatform]?.outputPath ??
                    SOCIAL_AUTH_PLATFORM_CONFIGS.x.outputPath}
                </span>{" "}
                file in the editor above.
              </div>
            </div>
            <div className="modal-actions">
              <button
                className="button"
                onClick={() => copySocialAuthCommand(socialAuthHelpPlatform ?? "x")}
              >
                Copy command
              </button>
              <button
                className="button secondary"
                onClick={() => setSocialAuthHelpPlatform(null)}
              >
                OK
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <div className="card settings-card">
        <div className="settings-card-header">
          <div>
            <div className="label">Social Platforms</div>
            <h2 className="settings-title">Reusable social sessions</h2>
          </div>
          <div className="muted small">
            Expand only the platform you need to configure or validate.
          </div>
        </div>
      </div>

      <div className="platform-auth-grid">
        {SECONDARY_SOCIAL_AUTH_PLATFORMS.map((platform) => {
          const status = socialAuthStatus?.[platform.id];
          const health = socialAuthHealth?.[platform.id];
          const form = socialAuthForms[platform.id] || { storageJson: "", cookieHeader: "" };
          const saving = socialAuthSaving[platform.id] || false;
          const configured = hasConfiguredSession(status);
          const expanded = openSocialAuthPlatform === platform.id;
          const lastChecked = formatLastCheck(health?.last_checked_at);

          return (
            <div
              className={`platform-auth-card${expanded ? " expanded" : ""}`}
              key={platform.id}
            >
              <div className="platform-auth-header">
                <div className="platform-auth-title-block">
                  <div className="platform-auth-title">{platform.label}</div>
                  <div className="platform-auth-meta">
                    {getSessionSourceLabel(status)}
                    {lastChecked ? ` · Checked ${lastChecked}` : ""}
                  </div>
                </div>
                <div className="platform-auth-header-right">
                  <div className="auth-pills">
                    <span className={`status-pill ${configured ? "ok" : "neutral"}`}>
                      {configured ? "Configured" : "Missing"}
                    </span>
                    <span className={`status-pill ${getHealthTone(health?.status)}`}>
                      Token {getHealthLabel(health?.status)}
                    </span>
                  </div>
                  <div className="entity-actions">
                    <button
                      className="button secondary compact"
                      type="button"
                      onClick={() =>
                        setOpenSocialAuthPlatform((prev) =>
                          prev === platform.id ? null : platform.id
                        )
                      }
                    >
                      {expanded ? "Hide" : "Configure"}
                    </button>
                    <button
                      className="button secondary compact"
                      type="button"
                      disabled={saving || socialAuthTesting[platform.id]}
                      onClick={() => handleSocialAuthTest(platform.id)}
                    >
                      {socialAuthTesting[platform.id] ? "Testing..." : "Test"}
                    </button>
                  </div>
                </div>
              </div>

              {expanded ? (
                <form
                  className="auth-editor-grid"
                  onSubmit={(event) => {
                    event.preventDefault();
                    handleSocialAuthSave(platform.id);
                  }}
                >
                  <div className="button-group">
                    <button
                      className="button secondary"
                      type="button"
                      onClick={() => setSocialAuthHelpPlatform(platform.id)}
                    >
                      Generate state
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      onClick={() => openSocialAuthLogin(platform.id)}
                    >
                      Open login
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      onClick={() => copySocialAuthCommand(platform.id)}
                    >
                      Copy command
                    </button>
                  </div>
                  <div className="settings-inline-note">
                    <span className="mono small">{buildSocialAuthCommand(platform.id)}</span>
                  </div>
                  {socialAuthCopyMessage[platform.id] ? (
                    <div className="muted small">{socialAuthCopyMessage[platform.id]}</div>
                  ) : null}
                  <label className="field">
                    <span>Storage state JSON</span>
                    <textarea
                      className="input"
                      rows={7}
                      value={form.storageJson}
                      onChange={(event) =>
                        updateSocialAuthForm(platform.id, "storageJson", event.target.value)
                      }
                      placeholder='{"cookies":[...],"origins":[...]}'
                    />
                  </label>
                  <label className="field">
                    <span>Cookie header</span>
                    <textarea
                      className="input"
                      rows={7}
                      value={form.cookieHeader}
                      onChange={(event) =>
                        updateSocialAuthForm(platform.id, "cookieHeader", event.target.value)
                      }
                      placeholder={platform.cookieHint ?? "cookie1=...; cookie2=..."}
                    />
                    {platform.cookieHint ? (
                      <div className="muted small">⚠ Coller tous les champs requis, sinon la session sera rejetée.</div>
                    ) : null}
                  </label>
                  <label className="field auth-upload-field">
                    <span>Upload storage_state.json</span>
                    <input
                      className="input"
                      type="file"
                      accept=".json"
                      onChange={(event) => handleSocialAuthFile(platform.id, event)}
                    />
                    <div className="muted small">Useful when exporting from Playwright.</div>
                  </label>
                  <div className="form-actions-inline">
                    <button className="button" type="submit" disabled={saving}>
                      {saving ? "Saving..." : "Save session"}
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      disabled={saving}
                      onClick={() => handleSocialAuthClear(platform.id, "storage")}
                    >
                      Clear storage
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      disabled={saving}
                      onClick={() => handleSocialAuthClear(platform.id, "cookie")}
                    >
                      Clear cookie
                    </button>
                  </div>
                </form>
              ) : null}

              {socialAuthTestMessage[platform.id] ? (
                <div className="muted small">{socialAuthTestMessage[platform.id]}</div>
              ) : null}
              {socialAuthTestError[platform.id] ? (
                <div className="error-text">Error: {socialAuthTestError[platform.id]}</div>
              ) : null}
            </div>
          );
        })}
      </div>
    </>
  );
}

export default SettingsSocialAuthTab;
