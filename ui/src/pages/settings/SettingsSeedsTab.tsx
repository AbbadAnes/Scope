import { FormEvent, useEffect, useState } from "react";
import { apiBase, fetchJson } from "../../lib/api";
import { seedKindLabel } from "./constants";
import type { AliasView, SeedAlias, SeedKeyword, SeedView, SocialSeed, SocialSubmode } from "./types";

export function SettingsSeedsTab() {
  const [seedView, setSeedView] = useState<SeedView>("keywords");
  const [aliasView, setAliasView] = useState<AliasView>("approved");
  const [seeds, setSeeds] = useState<SocialSeed[]>([]);
  const [seedError, setSeedError] = useState<string | null>(null);
  const [seedSaving, setSeedSaving] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [socialSubmode, setSocialSubmode] = useState("default");
  const [socialSubmodeError, setSocialSubmodeError] = useState<string | null>(null);
  const [socialSubmodeUpdating, setSocialSubmodeUpdating] = useState(false);
  const [seedKeywords, setSeedKeywords] = useState<SeedKeyword[]>([]);
  const [seedKeywordError, setSeedKeywordError] = useState<string | null>(null);
  const [seedKeywordSaving, setSeedKeywordSaving] = useState(false);
  const [seedKeywordEditingId, setSeedKeywordEditingId] = useState<number | null>(null);
  const [seedAliases, setSeedAliases] = useState<SeedAlias[]>([]);
  const [seedAliasError, setSeedAliasError] = useState<string | null>(null);
  const [seedAliasSaving, setSeedAliasSaving] = useState(false);
  const [seedAliasEditingId, setSeedAliasEditingId] = useState<number | null>(null);
  const [seedForm, setSeedForm] = useState({
    url: "",
    platform: "",
    priority: "",
    enabled: true,
  });
  const [seedKeywordForm, setSeedKeywordForm] = useState({
    kind: "person",
    value: "",
    weight: "",
    enabled: true,
  });
  const [seedKeywordEditForm, setSeedKeywordEditForm] = useState({
    kind: "person",
    value: "",
    weight: "",
    enabled: true,
  });
  const [seedAliasForm, setSeedAliasForm] = useState({
    kind: "person",
    value: "",
    canonical: "",
    weight: "",
    enabled: true,
  });
  const [seedAliasEditForm, setSeedAliasEditForm] = useState({
    kind: "person",
    value: "",
    canonical: "",
    weight: "",
    enabled: true,
    is_candidate: false,
    source: "",
  });
  const [editForm, setEditForm] = useState({
    url: "",
    platform: "",
    priority: "",
    enabled: true,
  });

  const loadSeeds = () => {
    fetchJson<SocialSeed[]>("/api/admin/social-seeds")
      .then((payload) => setSeeds(payload))
      .catch((err: Error) => setSeedError(err.message));
  };

  const loadSeedKeywords = () => {
    fetchJson<SeedKeyword[]>("/api/admin/seed-keywords")
      .then((payload) => setSeedKeywords(payload))
      .catch((err: Error) => setSeedKeywordError(err.message));
  };

  const loadSeedAliases = () => {
    fetchJson<SeedAlias[]>("/api/admin/seed-aliases")
      .then((payload) => setSeedAliases(payload))
      .catch((err: Error) => setSeedAliasError(err.message));
  };

  const loadSocialSubmode = () => {
    fetchJson<SocialSubmode>("/api/crawl/social_submode")
      .then((payload) => setSocialSubmode(payload.mode))
      .catch((err: Error) => setSocialSubmodeError(err.message));
  };

  useEffect(() => {
    loadSeeds();
    loadSeedKeywords();
    loadSeedAliases();
    loadSocialSubmode();
  }, []);

  const updateSocialSubmode = (mode: string) => {
    setSocialSubmodeUpdating(true);
    setSocialSubmodeError(null);
    fetchJson<SocialSubmode>(`/api/admin/crawl/social_submode?value=${encodeURIComponent(mode)}`, {
      method: "POST",
    })
      .then((payload) => setSocialSubmode(payload.mode))
      .catch((err: Error) => setSocialSubmodeError(err.message))
      .finally(() => setSocialSubmodeUpdating(false));
  };

  const handleSeedCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSeedSaving(true);
    setSeedError(null);
    try {
      const payload = {
        url: seedForm.url.trim(),
        platform: seedForm.platform.trim() || null,
        priority: seedForm.priority ? Number(seedForm.priority) : null,
        enabled: seedForm.enabled,
      };
      const res = await fetch(`${apiBase}/api/admin/social-seeds`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setSeedForm({ url: "", platform: "", priority: "", enabled: true });
      loadSeeds();
    } catch (err) {
      setSeedError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedSaving(false);
    }
  };

  const handleSeedUpdate = async (id: number) => {
    setSeedSaving(true);
    setSeedError(null);
    try {
      const payload = {
        url: editForm.url.trim(),
        platform: editForm.platform.trim() || null,
        priority: editForm.priority ? Number(editForm.priority) : null,
        enabled: editForm.enabled,
      };
      const res = await fetch(`${apiBase}/api/admin/social-seeds/${id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setEditingId(null);
      loadSeeds();
    } catch (err) {
      setSeedError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedSaving(false);
    }
  };

  const handleSeedDelete = async (id: number) => {
    setSeedSaving(true);
    setSeedError(null);
    try {
      const res = await fetch(`${apiBase}/api/admin/social-seeds/${id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      loadSeeds();
    } catch (err) {
      setSeedError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedSaving(false);
    }
  };

  const handleSeedKeywordCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSeedKeywordSaving(true);
    setSeedKeywordError(null);
    try {
      const payload = {
        kind: seedKeywordForm.kind,
        value: seedKeywordForm.value.trim(),
        weight: seedKeywordForm.weight ? Number(seedKeywordForm.weight) : null,
        enabled: seedKeywordForm.enabled,
      };
      const res = await fetch(`${apiBase}/api/admin/seed-keywords`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setSeedKeywordForm({ kind: "person", value: "", weight: "", enabled: true });
      loadSeedKeywords();
    } catch (err) {
      setSeedKeywordError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedKeywordSaving(false);
    }
  };

  const handleSeedKeywordUpdate = async (id: number) => {
    setSeedKeywordSaving(true);
    setSeedKeywordError(null);
    try {
      const payload = {
        kind: seedKeywordEditForm.kind,
        value: seedKeywordEditForm.value.trim(),
        weight: seedKeywordEditForm.weight ? Number(seedKeywordEditForm.weight) : null,
        enabled: seedKeywordEditForm.enabled,
      };
      const res = await fetch(`${apiBase}/api/admin/seed-keywords/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setSeedKeywordEditingId(null);
      loadSeedKeywords();
    } catch (err) {
      setSeedKeywordError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedKeywordSaving(false);
    }
  };

  const handleSeedKeywordDelete = async (id: number) => {
    setSeedKeywordSaving(true);
    setSeedKeywordError(null);
    try {
      const res = await fetch(`${apiBase}/api/admin/seed-keywords/${id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      loadSeedKeywords();
    } catch (err) {
      setSeedKeywordError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedKeywordSaving(false);
    }
  };

  const handleSeedAliasCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSeedAliasSaving(true);
    setSeedAliasError(null);
    try {
      const payload = {
        kind: seedAliasForm.kind,
        value: seedAliasForm.value.trim(),
        canonical: seedAliasForm.canonical.trim() || null,
        weight: seedAliasForm.weight ? Number(seedAliasForm.weight) : null,
        enabled: seedAliasForm.enabled,
        is_candidate: false,
        source: "manual",
      };
      const res = await fetch(`${apiBase}/api/admin/seed-aliases`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setSeedAliasForm({
        kind: "person",
        value: "",
        canonical: "",
        weight: "",
        enabled: true,
      });
      loadSeedAliases();
    } catch (err) {
      setSeedAliasError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedAliasSaving(false);
    }
  };

  const handleSeedAliasUpdate = async (id: number) => {
    setSeedAliasSaving(true);
    setSeedAliasError(null);
    try {
      const payload = {
        kind: seedAliasEditForm.kind,
        value: seedAliasEditForm.value.trim(),
        canonical: seedAliasEditForm.canonical.trim() || null,
        weight: seedAliasEditForm.weight ? Number(seedAliasEditForm.weight) : null,
        enabled: seedAliasEditForm.enabled,
        is_candidate: seedAliasEditForm.is_candidate,
        source: seedAliasEditForm.source || null,
      };
      const res = await fetch(`${apiBase}/api/admin/seed-aliases/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      setSeedAliasEditingId(null);
      loadSeedAliases();
    } catch (err) {
      setSeedAliasError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedAliasSaving(false);
    }
  };

  const handleSeedAliasDelete = async (id: number) => {
    setSeedAliasSaving(true);
    setSeedAliasError(null);
    try {
      const res = await fetch(`${apiBase}/api/admin/seed-aliases/${id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      loadSeedAliases();
    } catch (err) {
      setSeedAliasError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedAliasSaving(false);
    }
  };

  const handleSeedAliasApprove = async (alias: SeedAlias) => {
    setSeedAliasSaving(true);
    setSeedAliasError(null);
    try {
      const payload = {
        kind: alias.kind,
        value: alias.value,
        canonical: alias.canonical ?? null,
        weight: alias.weight ?? null,
        enabled: true,
        is_candidate: false,
        source: alias.source || "approved",
      };
      const res = await fetch(`${apiBase}/api/admin/seed-aliases/${alias.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Request failed (${res.status})`);
      }
      loadSeedAliases();
    } catch (err) {
      setSeedAliasError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setSeedAliasSaving(false);
    }
  };

  const candidateAliases = seedAliases.filter((alias) => alias.is_candidate);
  const approvedAliases = seedAliases.filter((alias) => !alias.is_candidate);
  const enabledKeywordCount = seedKeywords.filter((keyword) => keyword.enabled).length;
  const enabledAliasCount = approvedAliases.filter((alias) => alias.enabled).length;
  const enabledSeedCount = seeds.filter((seed) => seed.enabled).length;

  return (
    <>
      <div className="settings-hero">
        <div className="card settings-card settings-card-accent">
          <div className="settings-card-header">
            <div>
              <div className="label">Social Seed Strategy</div>
              <h2 className="settings-title">Discovery inputs</h2>
            </div>
            <div className="button-group">
              <button
                className={`button secondary ${socialSubmode === "default" ? "active" : ""}`}
                type="button"
                onClick={() => updateSocialSubmode("default")}
                disabled={socialSubmodeUpdating}
              >
                Default
              </button>
              <button
                className={`button secondary ${socialSubmode === "seed_based" ? "active" : ""}`}
                type="button"
                onClick={() => updateSocialSubmode("seed_based")}
                disabled={socialSubmodeUpdating}
              >
                Seed-based
              </button>
            </div>
          </div>
          <p className="muted">
            Default keeps broad social discovery. Seed-based narrows collection around your
            keywords, aliases and curated URLs.
          </p>
          {socialSubmodeError ? (
            <div className="error-text">Error: {socialSubmodeError}</div>
          ) : (
            <div className="muted small">Current mode: {socialSubmode}</div>
          )}
          <div className="settings-metrics-grid">
            <div className="settings-metric-card">
              <div className="label">Keywords</div>
              <div className="stat-value">{seedKeywords.length}</div>
              <div className="muted small">{enabledKeywordCount} enabled</div>
            </div>
            <div className="settings-metric-card">
              <div className="label">Approved aliases</div>
              <div className="stat-value">{approvedAliases.length}</div>
              <div className="muted small">{enabledAliasCount} enabled</div>
            </div>
            <div className="settings-metric-card">
              <div className="label">Candidates</div>
              <div className="stat-value">{candidateAliases.length}</div>
              <div className="muted small">Need review or rejection</div>
            </div>
            <div className="settings-metric-card">
              <div className="label">Custom URLs</div>
              <div className="stat-value">{seeds.length}</div>
              <div className="muted small">{enabledSeedCount} enabled</div>
            </div>
          </div>
        </div>

        <div className="card settings-card settings-side-card">
          <div className="label">How it behaves</div>
          <div className="settings-mini-list">
            <div className="settings-mini-item">
              Keywords define what the crawler should search and match.
            </div>
            <div className="settings-mini-item">
              Aliases improve recall on noisy names and brand impersonation variants.
            </div>
            <div className="settings-mini-item">
              Custom URLs give you precise starting points when discovery must be deterministic.
            </div>
          </div>
        </div>
      </div>

      <div className="section-switcher">
        <button
          className={`section-switch${seedView === "keywords" ? " active" : ""}`}
          type="button"
          onClick={() => setSeedView("keywords")}
        >
          <span>Keywords</span>
          <span className="section-switch-count">{seedKeywords.length}</span>
        </button>
        <button
          className={`section-switch${seedView === "aliases" ? " active" : ""}`}
          type="button"
          onClick={() => setSeedView("aliases")}
        >
          <span>Aliases</span>
          <span className="section-switch-count">{seedAliases.length}</span>
        </button>
        <button
          className={`section-switch${seedView === "urls" ? " active" : ""}`}
          type="button"
          onClick={() => setSeedView("urls")}
        >
          <span>Custom URLs</span>
          <span className="section-switch-count">{seeds.length}</span>
        </button>
      </div>

      {seedView === "keywords" ? (
        <>
          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Seed Keywords</div>
                <h2 className="settings-title">Search vocabulary</h2>
              </div>
              <div className="muted small">Used most heavily in seed-based mode.</div>
            </div>
            <form className="compact-form" onSubmit={handleSeedKeywordCreate}>
              <label className="field">
                <span>Type</span>
                <select
                  className="input"
                  value={seedKeywordForm.kind}
                  onChange={(event) =>
                    setSeedKeywordForm({ ...seedKeywordForm, kind: event.target.value })
                  }
                >
                  <option value="person">NOM_PERSONNE</option>
                  <option value="orga">NOM_ORGA</option>
                  <option value="key">KEY</option>
                </select>
              </label>
              <label className="field">
                <span>Value</span>
                <input
                  className="input"
                  value={seedKeywordForm.value}
                  onChange={(event) =>
                    setSeedKeywordForm({ ...seedKeywordForm, value: event.target.value })
                  }
                  placeholder="Jeff Bezos, Amazon, giveaway..."
                  required
                />
              </label>
              <label className="field">
                <span>Weight</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={seedKeywordForm.weight}
                  onChange={(event) =>
                    setSeedKeywordForm({ ...seedKeywordForm, weight: event.target.value })
                  }
                  placeholder="10"
                />
              </label>
              <label className="field">
                <span>Status</span>
                <select
                  className="input"
                  value={seedKeywordForm.enabled ? "yes" : "no"}
                  onChange={(event) =>
                    setSeedKeywordForm({
                      ...seedKeywordForm,
                      enabled: event.target.value === "yes",
                    })
                  }
                >
                  <option value="yes">Enabled</option>
                  <option value="no">Disabled</option>
                </select>
              </label>
              <div className="form-actions-inline">
                <button className="button" type="submit" disabled={seedKeywordSaving}>
                  {seedKeywordSaving ? "Saving..." : "Add keyword"}
                </button>
              </div>
            </form>
            {seedKeywordError ? <div className="error-text">Error: {seedKeywordError}</div> : null}
          </div>

          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Current Keywords</div>
                <h2 className="settings-title">Managed entries</h2>
              </div>
              <div className="muted small">{seedKeywords.length} total rows</div>
            </div>
            {seedKeywords.length === 0 ? (
              <div className="settings-empty">No seed keywords yet.</div>
            ) : (
              <div className="entity-list">
                {seedKeywords.map((keyword) => (
                  <div key={keyword.id} className="entity-row">
                    {seedKeywordEditingId === keyword.id ? (
                      <div className="settings-inline-editor">
                        <label className="field">
                          <span>Type</span>
                          <select
                            className="input"
                            value={seedKeywordEditForm.kind}
                            onChange={(event) =>
                              setSeedKeywordEditForm({
                                ...seedKeywordEditForm,
                                kind: event.target.value,
                              })
                            }
                          >
                            <option value="person">NOM_PERSONNE</option>
                            <option value="orga">NOM_ORGA</option>
                            <option value="key">KEY</option>
                          </select>
                        </label>
                        <label className="field">
                          <span>Value</span>
                          <input
                            className="input"
                            value={seedKeywordEditForm.value}
                            onChange={(event) =>
                              setSeedKeywordEditForm({
                                ...seedKeywordEditForm,
                                value: event.target.value,
                              })
                            }
                          />
                        </label>
                        <label className="field">
                          <span>Weight</span>
                          <input
                            className="input"
                            type="number"
                            min={1}
                            max={100}
                            value={seedKeywordEditForm.weight}
                            onChange={(event) =>
                              setSeedKeywordEditForm({
                                ...seedKeywordEditForm,
                                weight: event.target.value,
                              })
                            }
                          />
                        </label>
                        <label className="field">
                          <span>Status</span>
                          <select
                            className="input"
                            value={seedKeywordEditForm.enabled ? "yes" : "no"}
                            onChange={(event) =>
                              setSeedKeywordEditForm({
                                ...seedKeywordEditForm,
                                enabled: event.target.value === "yes",
                              })
                            }
                          >
                            <option value="yes">Enabled</option>
                            <option value="no">Disabled</option>
                          </select>
                        </label>
                        <div className="form-actions-inline">
                          <button
                            className="button"
                            type="button"
                            disabled={seedKeywordSaving}
                            onClick={() => handleSeedKeywordUpdate(keyword.id)}
                          >
                            Save
                          </button>
                          <button
                            className="button secondary"
                            type="button"
                            onClick={() => setSeedKeywordEditingId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="entity-main">
                          <div className="entity-title-row">
                            <div className="entity-title">{keyword.value}</div>
                            <div className="auth-pills">
                              <span className="badge">{seedKindLabel(keyword.kind)}</span>
                              <span className={`status-pill ${keyword.enabled ? "ok" : "neutral"}`}>
                                {keyword.enabled ? "Enabled" : "Disabled"}
                              </span>
                            </div>
                          </div>
                          <div className="entity-meta">Weight: {keyword.weight ?? "default"}</div>
                        </div>
                        <div className="entity-actions">
                          <button
                            className="button secondary compact"
                            type="button"
                            onClick={() => {
                              setSeedKeywordEditingId(keyword.id);
                              setSeedKeywordEditForm({
                                kind: keyword.kind,
                                value: keyword.value,
                                weight: keyword.weight ? String(keyword.weight) : "",
                                enabled: keyword.enabled,
                              });
                            }}
                          >
                            Edit
                          </button>
                          <button
                            className="button secondary compact"
                            type="button"
                            disabled={seedKeywordSaving}
                            onClick={() => handleSeedKeywordDelete(keyword.id)}
                          >
                            Delete
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}

      {seedView === "aliases" ? (
        <>
          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Manual Alias</div>
                <h2 className="settings-title">Recall boosters</h2>
              </div>
              <div className="muted small">Add human-reviewed variations for people and brands.</div>
            </div>
            <form className="compact-form" onSubmit={handleSeedAliasCreate}>
              <label className="field">
                <span>Type</span>
                <select
                  className="input"
                  value={seedAliasForm.kind}
                  onChange={(event) =>
                    setSeedAliasForm({ ...seedAliasForm, kind: event.target.value })
                  }
                >
                  <option value="person">NOM_PERSONNE</option>
                  <option value="orga">NOM_ORGA</option>
                </select>
              </label>
              <label className="field">
                <span>Alias</span>
                <input
                  className="input"
                  value={seedAliasForm.value}
                  onChange={(event) =>
                    setSeedAliasForm({ ...seedAliasForm, value: event.target.value })
                  }
                  placeholder="Bezo$, J Bezos..."
                  required
                />
              </label>
              <label className="field">
                <span>Canonical</span>
                <input
                  className="input"
                  value={seedAliasForm.canonical}
                  onChange={(event) =>
                    setSeedAliasForm({ ...seedAliasForm, canonical: event.target.value })
                  }
                  placeholder="Jeff Bezos"
                />
              </label>
              <label className="field">
                <span>Weight</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={seedAliasForm.weight}
                  onChange={(event) =>
                    setSeedAliasForm({ ...seedAliasForm, weight: event.target.value })
                  }
                  placeholder="8"
                />
              </label>
              <label className="field">
                <span>Status</span>
                <select
                  className="input"
                  value={seedAliasForm.enabled ? "yes" : "no"}
                  onChange={(event) =>
                    setSeedAliasForm({
                      ...seedAliasForm,
                      enabled: event.target.value === "yes",
                    })
                  }
                >
                  <option value="yes">Enabled</option>
                  <option value="no">Disabled</option>
                </select>
              </label>
              <div className="form-actions-inline">
                <button className="button" type="submit" disabled={seedAliasSaving}>
                  {seedAliasSaving ? "Saving..." : "Add alias"}
                </button>
              </div>
            </form>
            {seedAliasError ? <div className="error-text">Error: {seedAliasError}</div> : null}
          </div>

          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Alias Review</div>
                <h2 className="settings-title">Approved and candidate aliases</h2>
              </div>
              <div className="subsection-switcher">
                <button
                  className={`subsection-switch${aliasView === "approved" ? " active" : ""}`}
                  type="button"
                  onClick={() => setAliasView("approved")}
                >
                  Approved
                  <span className="section-switch-count">{approvedAliases.length}</span>
                </button>
                <button
                  className={`subsection-switch${aliasView === "candidates" ? " active" : ""}`}
                  type="button"
                  onClick={() => setAliasView("candidates")}
                >
                  Candidates
                  <span className="section-switch-count">{candidateAliases.length}</span>
                </button>
              </div>
            </div>

            {aliasView === "approved" ? (
              approvedAliases.length === 0 ? (
                <div className="settings-empty">No approved aliases yet.</div>
              ) : (
                <div className="entity-list">
                  {approvedAliases.map((alias) => (
                    <div key={alias.id} className="entity-row">
                      {seedAliasEditingId === alias.id ? (
                        <div className="settings-inline-editor">
                          <label className="field">
                            <span>Type</span>
                            <select
                              className="input"
                              value={seedAliasEditForm.kind}
                              onChange={(event) =>
                                setSeedAliasEditForm({
                                  ...seedAliasEditForm,
                                  kind: event.target.value,
                                })
                              }
                            >
                              <option value="person">NOM_PERSONNE</option>
                              <option value="orga">NOM_ORGA</option>
                            </select>
                          </label>
                          <label className="field">
                            <span>Alias</span>
                            <input
                              className="input"
                              value={seedAliasEditForm.value}
                              onChange={(event) =>
                                setSeedAliasEditForm({
                                  ...seedAliasEditForm,
                                  value: event.target.value,
                                })
                              }
                            />
                          </label>
                          <label className="field">
                            <span>Canonical</span>
                            <input
                              className="input"
                              value={seedAliasEditForm.canonical}
                              onChange={(event) =>
                                setSeedAliasEditForm({
                                  ...seedAliasEditForm,
                                  canonical: event.target.value,
                                })
                              }
                            />
                          </label>
                          <label className="field">
                            <span>Weight</span>
                            <input
                              className="input"
                              type="number"
                              min={1}
                              max={100}
                              value={seedAliasEditForm.weight}
                              onChange={(event) =>
                                setSeedAliasEditForm({
                                  ...seedAliasEditForm,
                                  weight: event.target.value,
                                })
                              }
                            />
                          </label>
                          <label className="field">
                            <span>Status</span>
                            <select
                              className="input"
                              value={seedAliasEditForm.enabled ? "yes" : "no"}
                              onChange={(event) =>
                                setSeedAliasEditForm({
                                  ...seedAliasEditForm,
                                  enabled: event.target.value === "yes",
                                })
                              }
                            >
                              <option value="yes">Enabled</option>
                              <option value="no">Disabled</option>
                            </select>
                          </label>
                          <div className="form-actions-inline">
                            <button
                              className="button"
                              type="button"
                              disabled={seedAliasSaving}
                              onClick={() => handleSeedAliasUpdate(alias.id)}
                            >
                              Save
                            </button>
                            <button
                              className="button secondary"
                              type="button"
                              onClick={() => setSeedAliasEditingId(null)}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <div className="entity-main">
                            <div className="entity-title-row">
                              <div className="entity-title">{alias.value}</div>
                              <div className="auth-pills">
                                <span className="badge">{seedKindLabel(alias.kind)}</span>
                                <span className={`status-pill ${alias.enabled ? "ok" : "neutral"}`}>
                                  {alias.enabled ? "Enabled" : "Disabled"}
                                </span>
                              </div>
                            </div>
                            <div className="entity-meta">
                              Canonical: {alias.canonical ?? "—"} · Weight: {alias.weight ?? "default"}
                            </div>
                          </div>
                          <div className="entity-actions">
                            <button
                              className="button secondary compact"
                              type="button"
                              onClick={() => {
                                setSeedAliasEditingId(alias.id);
                                setSeedAliasEditForm({
                                  kind: alias.kind,
                                  value: alias.value,
                                  canonical: alias.canonical ?? "",
                                  weight: alias.weight ? String(alias.weight) : "",
                                  enabled: alias.enabled,
                                  is_candidate: alias.is_candidate,
                                  source: alias.source ?? "",
                                });
                              }}
                            >
                              Edit
                            </button>
                            <button
                              className="button secondary compact"
                              type="button"
                              disabled={seedAliasSaving}
                              onClick={() => handleSeedAliasDelete(alias.id)}
                            >
                              Delete
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              )
            ) : candidateAliases.length === 0 ? (
              <div className="settings-empty">No candidate aliases yet.</div>
            ) : (
              <div className="entity-list">
                {candidateAliases.map((alias) => (
                  <div key={alias.id} className="entity-row">
                    <div className="entity-main">
                      <div className="entity-title-row">
                        <div className="entity-title">{alias.value}</div>
                        <div className="auth-pills">
                          <span className="badge">{seedKindLabel(alias.kind)}</span>
                          <span className="status-pill neutral">Candidate</span>
                        </div>
                      </div>
                      <div className="entity-meta">
                        Canonical: {alias.canonical ?? "—"} · Weight: {alias.weight ?? "default"}
                      </div>
                    </div>
                    <div className="entity-actions">
                      <button
                        className="button compact"
                        type="button"
                        disabled={seedAliasSaving}
                        onClick={() => handleSeedAliasApprove(alias)}
                      >
                        Approve
                      </button>
                      <button
                        className="button secondary compact"
                        type="button"
                        disabled={seedAliasSaving}
                        onClick={() => handleSeedAliasDelete(alias.id)}
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}

      {seedView === "urls" ? (
        <>
          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Custom Seed URLs</div>
                <h2 className="settings-title">Curated entry points</h2>
              </div>
              <div className="muted small">Use these when discovery must start from exact profiles or pages.</div>
            </div>
            <form className="compact-form" onSubmit={handleSeedCreate}>
              <label className="field">
                <span>URL</span>
                <input
                  className="input"
                  value={seedForm.url}
                  onChange={(event) => setSeedForm({ ...seedForm, url: event.target.value })}
                  placeholder="https://example.com/profile"
                  required
                />
              </label>
              <label className="field">
                <span>Platform</span>
                <input
                  className="input"
                  value={seedForm.platform}
                  onChange={(event) => setSeedForm({ ...seedForm, platform: event.target.value })}
                  placeholder="x, instagram, tiktok..."
                />
              </label>
              <label className="field">
                <span>Priority</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={seedForm.priority}
                  onChange={(event) => setSeedForm({ ...seedForm, priority: event.target.value })}
                  placeholder="80"
                />
              </label>
              <label className="field">
                <span>Status</span>
                <select
                  className="input"
                  value={seedForm.enabled ? "yes" : "no"}
                  onChange={(event) =>
                    setSeedForm({ ...seedForm, enabled: event.target.value === "yes" })
                  }
                >
                  <option value="yes">Enabled</option>
                  <option value="no">Disabled</option>
                </select>
              </label>
              <div className="form-actions-inline">
                <button className="button" type="submit" disabled={seedSaving}>
                  {seedSaving ? "Saving..." : "Add seed"}
                </button>
              </div>
            </form>
            {seedError ? <div className="error-text">Error: {seedError}</div> : null}
          </div>

          <div className="card settings-card">
            <div className="settings-card-header">
              <div>
                <div className="label">Current URLs</div>
                <h2 className="settings-title">Tracked seed list</h2>
              </div>
              <div className="muted small">{seeds.length} total rows</div>
            </div>
            {seeds.length === 0 ? (
              <div className="settings-empty">No custom seeds yet.</div>
            ) : (
              <div className="entity-list">
                {seeds.map((seed) => (
                  <div key={seed.id} className="entity-row">
                    {editingId === seed.id ? (
                      <div className="settings-inline-editor">
                        <label className="field">
                          <span>URL</span>
                          <input
                            className="input"
                            value={editForm.url}
                            onChange={(event) =>
                              setEditForm({ ...editForm, url: event.target.value })
                            }
                          />
                        </label>
                        <label className="field">
                          <span>Platform</span>
                          <input
                            className="input"
                            value={editForm.platform}
                            onChange={(event) =>
                              setEditForm({ ...editForm, platform: event.target.value })
                            }
                          />
                        </label>
                        <label className="field">
                          <span>Priority</span>
                          <input
                            className="input"
                            type="number"
                            min={1}
                            max={100}
                            value={editForm.priority}
                            onChange={(event) =>
                              setEditForm({ ...editForm, priority: event.target.value })
                            }
                          />
                        </label>
                        <label className="field">
                          <span>Status</span>
                          <select
                            className="input"
                            value={editForm.enabled ? "yes" : "no"}
                            onChange={(event) =>
                              setEditForm({
                                ...editForm,
                                enabled: event.target.value === "yes",
                              })
                            }
                          >
                            <option value="yes">Enabled</option>
                            <option value="no">Disabled</option>
                          </select>
                        </label>
                        <div className="form-actions-inline">
                          <button
                            className="button"
                            type="button"
                            disabled={seedSaving}
                            onClick={() => handleSeedUpdate(seed.id)}
                          >
                            Save
                          </button>
                          <button
                            className="button secondary"
                            type="button"
                            onClick={() => setEditingId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="entity-main">
                          <div className="entity-title-row">
                            <div className="entity-title entity-title-url">{seed.url}</div>
                            <div className="auth-pills">
                              <span className="badge">{seed.platform || "auto"}</span>
                              <span className={`status-pill ${seed.enabled ? "ok" : "neutral"}`}>
                                {seed.enabled ? "Enabled" : "Disabled"}
                              </span>
                            </div>
                          </div>
                          <div className="entity-meta">Priority: {seed.priority ?? "default"}</div>
                        </div>
                        <div className="entity-actions">
                          <button
                            className="button secondary compact"
                            type="button"
                            onClick={() => {
                              setEditingId(seed.id);
                              setEditForm({
                                url: seed.url,
                                platform: seed.platform ?? "",
                                priority: seed.priority ? String(seed.priority) : "",
                                enabled: seed.enabled,
                              });
                            }}
                          >
                            Edit
                          </button>
                          <button
                            className="button secondary compact"
                            type="button"
                            disabled={seedSaving}
                            onClick={() => handleSeedDelete(seed.id)}
                          >
                            Delete
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}
    </>
  );
}

export default SettingsSeedsTab;
