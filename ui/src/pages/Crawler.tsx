import { useEffect, useState } from "react";
import { fetchJson } from "../lib/api";

type CrawlStatus = {
  running: boolean;
  status: string;
  started_at?: string | null;
  last_url?: string | null;
  last_domain?: string | null;
  last_status?: string | null;
  last_http_status?: number | null;
  last_message?: string | null;
  last_heartbeat?: string | null;
  current_run_id?: number | null;
  counts?: {
    discovered?: number;
    completed?: number;
    new?: number;
    fetched?: number;
    blocked?: number;
    error?: number;
    skipped?: number;
    pages?: number;
  };
  progress?: number;
};

type CrawlModeResponse = {
  mode: string;
};

type SocialSubmodeResponse = {
  mode: string;
};

type LeadSubmodeResponse = {
  mode: string;
};

type LeadCrawlStartResponse = {
  run_id: number;
  submode: string;
  niche: string;
  urls_injected: number;
  status: string;
};

type SeedPlatformsResponse = {
  platforms: string[];
  available: string[];
};

type CrawlActionResponse = {
  status: string;
  requested_at?: string;
};

type BootstrapItem = {
  url: string;
  platform?: string | null;
  priority?: number | null;
  source?: string | null;
};

type BootstrapRun = {
  id: number;
  created_at: string;
  crawl_id?: number | null;
  inserted_count: number;
  urls: BootstrapItem[];
};

type BootstrapLatestResponse = {
  found: boolean;
  run?: BootstrapRun;
};

const REFRESH_INTERVAL_MS = 3000;

const SEED_PLATFORM_LABELS: Record<string, string> = {
  x: "X",
  instagram: "Instagram",
  facebook: "Facebook",
  tiktok: "TikTok",
  linkedin: "LinkedIn",
  reddit: "Reddit",
  youtube: "YouTube",
};
const SEED_PLATFORM_ORDER = Object.keys(SEED_PLATFORM_LABELS);

const CRAWL_MODE_LABELS: Record<string, string> = {
  all: "Tous domaines",
  social_only: "Social Only",
  non_social_only: "Non-Social",
  lead_generator: "Lead Generator",
};

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString("fr-FR", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatRelativeTime(iso: string): string {
  try {
    const diff = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
    if (diff < 60) return `il y a ${diff}s`;
    if (diff < 3600) return `il y a ${Math.floor(diff / 60)}min`;
    return `il y a ${Math.floor(diff / 3600)}h`;
  } catch {
    return iso;
  }
}

function statusBadgeStyle(status?: string | null): Record<string, string> {
  const base = { borderRadius: "999px", padding: "3px 10px", fontSize: "12px", fontWeight: "700" };
  if (status === "RUNNING") return { ...base, background: "#dcfce7", color: "#166534" };
  if (status === "PAUSED") return { ...base, background: "#fef3c7", color: "#92400e" };
  if (status === "IDLE") return { ...base, background: "#f1f5f9", color: "#64748b" };
  return { ...base, background: "#e2e8f0", color: "#334155" };
}

function Crawler() {
  const [crawlStatus, setCrawlStatus] = useState<CrawlStatus | null>(null);
  const [crawlMode, setCrawlMode] = useState<string>("all");
  const [modeError, setModeError] = useState<string | null>(null);
  const [modeUpdating, setModeUpdating] = useState<boolean>(false);
  const [socialSubmode, setSocialSubmode] = useState<string>("default");
  const [socialSubmodeError, setSocialSubmodeError] = useState<string | null>(null);
  const [socialSubmodeUpdating, setSocialSubmodeUpdating] = useState<boolean>(false);
  const [leadSubmode, setLeadSubmode] = useState<string>("b2b");
  const [leadSubmodeUpdating, setLeadSubmodeUpdating] = useState<boolean>(false);
  const [leadNiche, setLeadNiche] = useState<string>("");
  const [leadCountry, setLeadCountry] = useState<string>("");
  const [leadTarget, setLeadTarget] = useState<number>(300);
  const [leadScoreMin, setLeadScoreMin] = useState<number>(60);
  const [leadCrawlLoading, setLeadCrawlLoading] = useState<boolean>(false);
  const [leadCrawlResult, setLeadCrawlResult] = useState<LeadCrawlStartResponse | null>(null);
  const [leadCrawlError, setLeadCrawlError] = useState<string | null>(null);
  const [processLoading, setProcessLoading] = useState<boolean>(false);
  const [processResult, setProcessResult] = useState<{ total_created: number; leads_qualified: number } | null>(null);
  const [seedPlatforms, setSeedPlatforms] = useState<SeedPlatformsResponse | null>(null);
  const [seedPlatformSelection, setSeedPlatformSelection] = useState<string[]>([]);
  const [seedPlatformsError, setSeedPlatformsError] = useState<string | null>(null);
  const [seedPlatformsSaving, setSeedPlatformsSaving] = useState<boolean>(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<boolean>(false);
  const [bootstrapOpen, setBootstrapOpen] = useState<boolean>(false);
  const [bootstrapLoading, setBootstrapLoading] = useState<boolean>(false);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  const [bootstrapNotice, setBootstrapNotice] = useState<string | null>(null);
  const [bootstrapRun, setBootstrapRun] = useState<BootstrapRun | null>(null);
  const [bootstrapSince, setBootstrapSince] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const fetchCrawl = () => {
      fetchJson<CrawlStatus>("/api/crawl/status")
        .then((payload) => {
          if (active) {
            setCrawlStatus(payload);
          }
        })
        .catch(() => null);
      fetchJson<CrawlModeResponse>("/api/crawl/mode")
        .then((payload) => {
          if (active) {
            setCrawlMode(payload.mode);
          }
        })
        .catch(() => null);
    };
    fetchCrawl();
    const timer = window.setInterval(fetchCrawl, REFRESH_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (crawlMode !== "lead_generator") {
      return;
    }
    let active = true;
    fetchJson<LeadSubmodeResponse>("/api/crawl/lead_submode")
      .then((payload) => {
        if (active) setLeadSubmode(payload.mode);
      })
      .catch(() => null);
    return () => { active = false; };
  }, [crawlMode]);

  useEffect(() => {
    if (crawlMode !== "social_only") {
      return;
    }
    let active = true;
    fetchJson<SocialSubmodeResponse>("/api/crawl/social_submode")
      .then((payload) => {
        if (active) {
          setSocialSubmode(payload.mode);
        }
      })
      .catch((err: Error) => {
        if (active) {
          setSocialSubmodeError(err.message);
        }
      });
    fetchJson<SeedPlatformsResponse>("/api/crawl/seed_platforms")
      .then((payload) => {
        if (!active) return;
        setSeedPlatforms(payload);
        setSeedPlatformSelection(payload.platforms);
      })
      .catch((err: Error) => {
        if (active) {
          setSeedPlatformsError(err.message);
        }
      });
    return () => {
      active = false;
    };
  }, [crawlMode]);

  const updateMode = (mode: string) => {
    setModeUpdating(true);
    setModeError(null);
    fetchJson<{ status: string; mode: string }>(
      `/api/admin/crawl/mode?value=${encodeURIComponent(mode)}`,
      { method: "POST" }
    )
      .then((payload) => {
        setCrawlMode(payload.mode);
      })
      .catch((err: Error) => {
        setModeError(err.message);
      })
      .finally(() => setModeUpdating(false));
  };

  const updateSocialSubmode = (mode: "default" | "seed_based") => {
    setSocialSubmodeUpdating(true);
    setSocialSubmodeError(null);
    fetchJson<SocialSubmodeResponse>(
      `/api/admin/crawl/social_submode?value=${encodeURIComponent(mode)}`,
      { method: "POST" }
    )
      .then((payload) => {
        setSocialSubmode(payload.mode);
      })
      .catch((err: Error) => {
        setSocialSubmodeError(err.message);
      })
      .finally(() => setSocialSubmodeUpdating(false));
  };

  const toggleSeedPlatform = (platform: string) => {
    setSeedPlatformSelection((prev) =>
      prev.includes(platform)
        ? prev.filter((value) => value !== platform)
        : [...prev, platform]
    );
  };

  const saveSeedPlatforms = () => {
    if (seedPlatformSelection.length === 0) {
      setSeedPlatformsError("Select at least one platform.");
      return;
    }
    setSeedPlatformsSaving(true);
    setSeedPlatformsError(null);
    fetchJson<SeedPlatformsResponse>("/api/admin/crawl/seed_platforms", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ platforms: seedPlatformSelection }),
    })
      .then((payload) => {
        setSeedPlatforms(payload);
        setSeedPlatformSelection(payload.platforms);
      })
      .catch((err: Error) => {
        setSeedPlatformsError(err.message);
      })
      .finally(() => setSeedPlatformsSaving(false));
  };

  const updateLeadSubmode = (mode: "b2b" | "b2c") => {
    setLeadSubmodeUpdating(true);
    fetchJson<LeadSubmodeResponse>(
      `/api/admin/crawl/lead_submode?value=${encodeURIComponent(mode)}`,
      { method: "POST" }
    )
      .then((payload) => setLeadSubmode(payload.mode))
      .catch(() => null)
      .finally(() => setLeadSubmodeUpdating(false));
  };

  const triggerLeadCrawl = () => {
    if (!leadNiche.trim()) {
      setLeadCrawlError("La niche est obligatoire.");
      return;
    }
    setLeadCrawlLoading(true);
    setLeadCrawlError(null);
    setLeadCrawlResult(null);
    setProcessResult(null);
    fetchJson<LeadCrawlStartResponse>("/api/leads/crawl/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        submode: leadSubmode,
        niche: leadNiche.trim(),
        country: leadCountry.trim() || null,
        target: leadTarget,
        score_min: leadScoreMin,
      }),
    })
      .then((res) => setLeadCrawlResult(res))
      .catch((err: Error) => setLeadCrawlError(err.message))
      .finally(() => setLeadCrawlLoading(false));
  };

  const triggerProcessCrawled = () => {
    if (!leadCrawlResult) return;
    setProcessLoading(true);
    setProcessResult(null);
    fetchJson<{ total_created: number; leads_qualified: number }>(
      `/api/leads/process-crawled?run_id=${leadCrawlResult.run_id}`,
      { method: "POST" }
    )
      .then((res) => setProcessResult(res))
      .catch(() => null)
      .finally(() => setProcessLoading(false));
  };

  const triggerAction = (action: "start" | "pause" | "stop") => {
    setActionLoading(true);
    setActionMessage(null);
    setActionError(null);
    fetchJson<CrawlActionResponse>(`/api/admin/crawl/${action}`, { method: "POST" })
      .then((payload) => {
        const label = action === "start" ? "Start" : action === "pause" ? "Pause" : "Stop";
        setActionMessage(`${label} requested: ${payload.status}`);
      })
      .catch((err: Error) => {
        setActionError(err.message);
      })
      .finally(() => setActionLoading(false));
  };

  const triggerBootstrap = () => {
    const fallbackSince = new Date().toISOString();
    setBootstrapOpen(true);
    setBootstrapLoading(true);
    setBootstrapError(null);
    setBootstrapNotice(null);
    setBootstrapRun(null);
    setActionLoading(true);
    setActionMessage(null);
    setActionError(null);
    fetchJson<CrawlActionResponse>("/api/admin/crawl/bootstrap", { method: "POST" })
      .then((payload) => {
        setActionMessage(`Bootstrap requested: ${payload.status}`);
        const since = payload.requested_at ?? fallbackSince;
        setBootstrapSince(since);
        pollBootstrap(since);
      })
      .catch((err: Error) => {
        setActionError(err.message);
        setBootstrapLoading(false);
        setBootstrapError(err.message);
      })
      .finally(() => setActionLoading(false));
  };

  const pollBootstrap = (since: string) => {
    const startedAt = Date.now();
    setBootstrapLoading(true);
    setBootstrapError(null);
    setBootstrapNotice(null);
    const poll = () => {
      fetchJson<BootstrapLatestResponse>(
        `/api/crawl/bootstrap/latest?since=${encodeURIComponent(since)}`
      )
        .then((latest) => {
          if (latest.found && latest.run) {
            setBootstrapRun(latest.run);
            setBootstrapLoading(false);
            return;
          }
          if (Date.now() - startedAt > 180000) {
            setBootstrapLoading(false);
            setBootstrapNotice("Bootstrap is still running. Click refresh to try again.");
            return;
          }
          window.setTimeout(poll, 2000);
        })
        .catch((err: Error) => {
          setBootstrapLoading(false);
          setBootstrapError(err.message);
        });
    };
    poll();
  };

  const triggerReset = () => {
    const confirmed = window.confirm(
      "This will delete crawl data (frontier, pages, logs, runs) and restart from zero. Continue?"
    );
    if (!confirmed) {
      return;
    }
    setActionLoading(true);
    setActionMessage(null);
    setActionError(null);
    fetchJson<CrawlActionResponse>("/api/admin/crawl/reset", { method: "POST" })
      .then((payload) => {
        setActionMessage(`Reset requested: ${payload.status}`);
      })
      .catch((err: Error) => {
        setActionError(err.message);
      })
      .finally(() => setActionLoading(false));
  };

  const exportBootstrap = () => {
    if (!bootstrapRun) {
      return;
    }
    const payload = {
      id: bootstrapRun.id,
      created_at: bootstrapRun.created_at,
      crawl_id: bootstrapRun.crawl_id,
      inserted_count: bootstrapRun.inserted_count,
      urls: bootstrapRun.urls,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `bootstrap-${bootstrapRun.id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const bootstrapSummary = (() => {
    if (!bootstrapRun) {
      return null;
    }
    const counts: Record<string, number> = {};
    bootstrapRun.urls.forEach((item) => {
      const key = item.platform ? item.platform.toUpperCase() : "OTHER";
      counts[key] = (counts[key] || 0) + 1;
    });
    const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
    return entries.map(([key, count]) => `${key}=${count}`).join(", ");
  })();

  const isRunning = crawlStatus?.running ?? false;
  const progress = Math.round((crawlStatus?.progress ?? 0) * 100);
  const counts = crawlStatus?.counts ?? {};
  const seedPlatformsAvailable =
    seedPlatforms?.available && seedPlatforms.available.length > 0
      ? seedPlatforms.available
      : SEED_PLATFORM_ORDER;

  return (
    <section className="panel">
      <div className="result-header">
        <div>
          <h1>Crawler</h1>
          <p className="muted">Control crawl runs and watch live progress.</p>
        </div>
        <div className={`status-dot ${isRunning ? "on" : ""}`} />
      </div>

      <section className="card">
        <div className="field">
          <div className="label">Crawl Mode</div>
          <div className="button-group">
            <button
              className={`button secondary ${crawlMode === "all" ? "active" : ""}`}
              onClick={() => updateMode("all")}
              disabled={modeUpdating}
            >
              All Domains
            </button>
            <button
              className={`button secondary ${crawlMode === "social_only" ? "active" : ""}`}
              onClick={() => updateMode("social_only")}
              disabled={modeUpdating}
            >
              Social Only
            </button>
            <button
              className={`button secondary ${crawlMode === "non_social_only" ? "active" : ""}`}
              onClick={() => updateMode("non_social_only")}
              disabled={modeUpdating}
            >
              Other Domains
            </button>
            <button
              className={`button secondary ${crawlMode === "lead_generator" ? "active" : ""}`}
              onClick={() => updateMode("lead_generator")}
              disabled={modeUpdating}
            >
              Lead
            </button>
          </div>
          {modeError ? (
            <div className="muted small">Mode update failed: {modeError}</div>
          ) : (
            <div className="muted small">Current: {crawlMode}</div>
          )}
        </div>
      </section>

      {crawlMode === "social_only" ? (
        <section className="card">
          <div className="label">Social Submode</div>
          <div className="muted small">
            Default uses generic social seeds. Seed-based builds search URLs from your keywords.
          </div>
          <div className="button-group">
            <button
              className={`button secondary ${socialSubmode === "default" ? "active" : ""}`}
              onClick={() => updateSocialSubmode("default")}
              disabled={socialSubmodeUpdating}
            >
              Default
            </button>
            <button
              className={`button secondary ${socialSubmode === "seed_based" ? "active" : ""}`}
              onClick={() => updateSocialSubmode("seed_based")}
              disabled={socialSubmodeUpdating}
            >
              Seed-based
            </button>
          </div>
          {socialSubmodeError ? (
            <div className="muted small">Submode update failed: {socialSubmodeError}</div>
          ) : (
            <div className="muted small">Current: {socialSubmode}</div>
          )}

          {socialSubmode === "seed_based" ? (
            <>
              <div className="label" style={{ marginTop: "16px" }}>
                Seed Platforms
              </div>
              <div className="muted small">
                Select which social platforms are used for seed-based discovery.
              </div>
              {seedPlatforms ? (
                <>
                  <div className="checkbox-grid">
                    {seedPlatformsAvailable.map((platform) => (
                      <label key={platform} className="checkbox-item">
                        <input
                          type="checkbox"
                          checked={seedPlatformSelection.includes(platform)}
                          onChange={() => toggleSeedPlatform(platform)}
                          disabled={seedPlatformsSaving}
                        />
                        <span>{SEED_PLATFORM_LABELS[platform] ?? platform}</span>
                      </label>
                    ))}
                  </div>
                  {seedPlatformsError ? (
                    <div className="error-text">Error: {seedPlatformsError}</div>
                  ) : null}
                  <div className="button-row">
                    <button
                      className="button"
                      type="button"
                      onClick={saveSeedPlatforms}
                      disabled={seedPlatformsSaving}
                    >
                      {seedPlatformsSaving ? "Saving..." : "Apply Platforms"}
                    </button>
                  </div>
                </>
              ) : seedPlatformsError ? (
                <div className="error-text">Error: {seedPlatformsError}</div>
              ) : (
                <div className="muted small">Loading platforms...</div>
              )}
            </>
          ) : null}
        </section>
      ) : null}

      {crawlMode === "lead_generator" ? (
        <section className="card">
          <div className="label">Social Submode</div>
          <div className="muted small" style={{ marginBottom: "12px" }}>
            Sélectionnez la cible du crawl, la niche et le pays, puis lancez.
          </div>

          <div className="button-group" style={{ marginBottom: "12px" }}>
            <button
              className={`button secondary ${leadSubmode === "b2b" ? "active" : ""}`}
              onClick={() => updateLeadSubmode("b2b")}
              disabled={leadSubmodeUpdating}
            >
              B2B — Boutiques Shopify
            </button>
            <button
              className={`button secondary ${leadSubmode === "b2c" ? "active" : ""}`}
              onClick={() => updateLeadSubmode("b2c")}
              disabled={leadSubmodeUpdating}
            >
              B2C — Consommateurs
            </button>
          </div>

          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", marginBottom: "12px" }}>
            <label className="field" style={{ flex: "1 1 160px" }}>
              <span>Niche *</span>
              <input
                className="input"
                placeholder="ex : fitness, skincare"
                value={leadNiche}
                onChange={(e) => setLeadNiche(e.target.value)}
              />
            </label>
            <label className="field" style={{ flex: "1 1 120px" }}>
              <span>Pays (optionnel)</span>
              <input
                className="input"
                placeholder="ex : fr, us"
                value={leadCountry}
                onChange={(e) => setLeadCountry(e.target.value)}
              />
            </label>
            <label className="field" style={{ flex: "0 0 110px" }}>
              <span>Objectif</span>
              <input
                className="input"
                type="number"
                min={10}
                max={5000}
                value={leadTarget}
                onChange={(e) => setLeadTarget(Number(e.target.value))}
              />
            </label>
            <label className="field" style={{ flex: "0 0 110px" }}>
              <span>Score min</span>
              <input
                className="input"
                type="number"
                min={0}
                max={100}
                value={leadScoreMin}
                onChange={(e) => setLeadScoreMin(Number(e.target.value))}
              />
            </label>
          </div>

          <div className="button-row">
            <button
              className="button"
              type="button"
              onClick={triggerLeadCrawl}
              disabled={leadCrawlLoading || !leadNiche.trim()}
            >
              {leadCrawlLoading ? "Lancement…" : "Lancer Crawl Lead"}
            </button>
          </div>

          {leadCrawlError && (
            <div className="error-text" style={{ marginTop: "8px" }}>
              {leadCrawlError}
            </div>
          )}
          {leadCrawlResult && (
            <div className="muted small" style={{ marginTop: "8px" }}>
              Run #{leadCrawlResult.run_id} démarré —{" "}
              {leadCrawlResult.urls_injected} URLs injectées dans le frontier.
              Le crawler traite les boutiques en arrière-plan et génère les leads automatiquement.{" "}
              <a className="link" href={`/leads/b2b?run_id=${leadCrawlResult.run_id}`}>
                Voir les leads →
              </a>
            </div>
          )}
        </section>
      ) : null}

      <div className="card">
        <div className="label">Crawl Controls</div>
        <div className="button-row">
          <button
            className="button"
            type="button"
            onClick={() => triggerAction("start")}
            disabled={actionLoading || isRunning}
          >
            Start crawl
          </button>
          <button
            className="button secondary"
            type="button"
            onClick={() => triggerAction("pause")}
            disabled={actionLoading || !isRunning}
          >
            Pause crawl
          </button>
          <button
            className="button secondary"
            type="button"
            onClick={() => triggerAction("stop")}
            disabled={actionLoading || !isRunning}
          >
            Stop crawl
          </button>
          <button
            className="button secondary"
            type="button"
            onClick={triggerBootstrap}
            disabled={actionLoading}
          >
            Relancer Bootstrap
          </button>
          <button
            className="button danger"
            type="button"
            onClick={triggerReset}
            disabled={actionLoading}
          >
            Crawl from zero
          </button>
        </div>
        {actionError ? <div className="error-text">Action failed: {actionError}</div> : null}
        {actionMessage ? <div className="success">{actionMessage}</div> : null}
      </div>

      {bootstrapOpen ? (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal">
            <div className="modal-header">
              <div>
                <div className="label">Bootstrap Results</div>
                <div className="muted small">
                  {bootstrapRun?.created_at
                    ? `Run at ${bootstrapRun.created_at}`
                    : "Waiting for bootstrap..."}
                </div>
              </div>
              <button
                className="button secondary"
                type="button"
                onClick={() => setBootstrapOpen(false)}
              >
                Close
              </button>
            </div>
            <div className="modal-body">
              {bootstrapLoading ? (
                <div className="muted small spinner-row">
                  <span className="spinner" aria-hidden="true" />
                  Bootstrap en cours...
                </div>
              ) : null}
              {bootstrapError ? (
                <div className="error-text">Bootstrap error: {bootstrapError}</div>
              ) : null}
              {bootstrapNotice ? (
                <div className="muted small">{bootstrapNotice}</div>
              ) : null}
              {bootstrapRun ? (
                <>
                  <div className="muted small">
                    Added URLs: {bootstrapRun.inserted_count}
                  </div>
                  {bootstrapSummary ? (
                    <div className="muted small">Summary: {bootstrapSummary}</div>
                  ) : null}
                  <div className="bootstrap-list">
                    {bootstrapRun.urls.slice(0, 200).map((item, index) => (
                      <div key={`${item.url}-${index}`} className="bootstrap-item">
                        {item.platform ? `[${item.platform}] ` : ""}{item.url}
                      </div>
                    ))}
                  </div>
                  {bootstrapRun.urls.length > 200 ? (
                    <div className="muted small">
                      +{bootstrapRun.urls.length - 200} more not shown
                    </div>
                  ) : null}
                </>
              ) : null}
            </div>
            <div className="modal-actions">
              <button
                className="button secondary"
                type="button"
                onClick={() => {
                  if (bootstrapSince) {
                    pollBootstrap(bootstrapSince);
                  }
                }}
                disabled={!bootstrapSince || bootstrapLoading}
              >
                Refresh
              </button>
              <button
                className="button secondary"
                type="button"
                onClick={exportBootstrap}
                disabled={!bootstrapRun}
              >
                Export JSON
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <section className="card" style={{ maxWidth: "none" }}>
        {/* Header: statut + mode + run ID */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "12px", flexWrap: "wrap" }}>
          <div>
            <div className="label">Crawler Status</div>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginTop: "8px", alignItems: "center" }}>
              <span style={statusBadgeStyle(crawlStatus?.status)}>
                {crawlStatus?.status ?? "UNKNOWN"}
              </span>
              <span style={{ background: "#dbeafe", color: "#1e3a8a", borderRadius: "999px", padding: "3px 10px", fontSize: "12px", fontWeight: 700 }}>
                {CRAWL_MODE_LABELS[crawlMode] ?? crawlMode}
              </span>
              {crawlStatus?.current_run_id ? (
                <span style={{ background: "#f1f5f9", color: "#475569", borderRadius: "999px", padding: "3px 10px", fontSize: "12px", fontWeight: 600 }}>
                  Run #{crawlStatus.current_run_id}
                </span>
              ) : null}
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "6px" }}>
            <div className={`status-dot ${isRunning ? "on" : ""}`} />
            {crawlStatus?.started_at ? (
              <div className="muted small">Démarré le {formatDateTime(crawlStatus.started_at)}</div>
            ) : null}
          </div>
        </div>

        {/* Barre de progression */}
        <div style={{ marginTop: "20px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: "6px" }}>
            <span className="muted small">
              {(counts.completed ?? 0).toLocaleString()} / {(counts.discovered ?? 0).toLocaleString()} URLs traitées
            </span>
            <span style={{ fontWeight: 700, fontSize: "15px" }}>{progress}%</span>
          </div>
          <div className="progress" style={{ margin: 0, height: "8px" }}>
            <div className="progress-bar" style={{ width: `${progress}%` }} />
          </div>
        </div>

        {/* Grille de métriques */}
        <div className="stats-grid" style={{ marginTop: "16px" }}>
          <div className="stat-card">
            <div className="label">Découvertes</div>
            <div className="stat-value">{(counts.discovered ?? 0).toLocaleString()}</div>
          </div>
          <div className="stat-card">
            <div className="label">Récupérées</div>
            <div className="stat-value">{(counts.fetched ?? 0).toLocaleString()}</div>
          </div>
          <div className="stat-card">
            <div className="label">Pages sauvées</div>
            <div className="stat-value" style={{ color: (counts.pages ?? 0) > 0 ? "#16a34a" : undefined }}>
              {(counts.pages ?? 0).toLocaleString()}
            </div>
          </div>
          <div className="stat-card">
            <div className="label">En attente</div>
            <div className="stat-value">{(counts.new ?? 0).toLocaleString()}</div>
          </div>
          <div className="stat-card">
            <div className="label">Erreurs</div>
            <div className="stat-value" style={{ color: (counts.error ?? 0) > 0 ? "#dc2626" : undefined }}>
              {(counts.error ?? 0).toLocaleString()}
            </div>
          </div>
          <div className="stat-card">
            <div className="label">Bloquées</div>
            <div className="stat-value">{(counts.blocked ?? 0).toLocaleString()}</div>
          </div>
        </div>

        {/* Activité en cours */}
        {isRunning && crawlStatus?.last_domain ? (
          <div style={{ marginTop: "16px", padding: "12px 14px", background: "#f8fafc", borderRadius: "10px", border: "1px solid #e2e8f0" }}>
            <div className="label" style={{ marginBottom: "8px" }}>Activité en cours</div>
            <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
              <span style={{ background: "#0f172a", color: "#f8fafc", borderRadius: "6px", padding: "3px 9px", fontSize: "12px", fontWeight: 700, fontFamily: "monospace" }}>
                {crawlStatus.last_domain}
              </span>
              {crawlStatus.last_url ? (
                <a
                  href={crawlStatus.last_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="link mono small"
                  style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: "400px", display: "block" }}
                >
                  {crawlStatus.last_url.length > 72 ? crawlStatus.last_url.slice(0, 72) + "…" : crawlStatus.last_url}
                </a>
              ) : null}
              {crawlStatus.last_heartbeat ? (
                <span className="muted small" style={{ marginLeft: "auto" }}>
                  Heartbeat {formatRelativeTime(crawlStatus.last_heartbeat)}
                </span>
              ) : null}
            </div>
          </div>
        ) : null}

        {crawlStatus?.status === "IDLE" ? (
          <div className="muted small" style={{ marginTop: "12px" }}>
            Aucune URL en attente dans le frontier.
          </div>
        ) : null}
      </section>
    </section>
  );
}

export default Crawler;
