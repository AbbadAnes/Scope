import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../../lib/api";

type Settings = {
  id: number;
  score_min: number;
  delay_min: number;
  delay_max: number;
  rgpd_mode: string;
  sources_b2b: string[];
  sources_b2c: string[];
};

type SocialStatus = {
  platform: string;
  status: string;
};

const B2B_SOURCES = ["bing", "reddit", "appstore", "builtwith", "serpapi"];
const B2C_SOURCES_BASE = ["reddit", "pinterest", "amazon"];
const B2C_SOURCES_AUTH = ["instagram", "tiktok"];

export default function LeadsSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [socialStatuses, setSocialStatuses] = useState<SocialStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetchJson<Settings>("/api/leads/settings"),
      fetchJson<{ items: SocialStatus[] }>("/api/social-auth/status").catch(() => ({ items: [] })),
    ]).then(([s, sa]) => {
      setSettings(s);
      setSocialStatuses(sa.items ?? []);
    }).catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  async function save() {
    if (!settings) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await fetchJson<Settings>("/api/leads/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          score_min: settings.score_min,
          delay_min: settings.delay_min,
          delay_max: settings.delay_max,
          rgpd_mode: settings.rgpd_mode,
          sources_b2b: settings.sources_b2b,
          sources_b2c: settings.sources_b2c,
        }),
      });
      setSettings(updated);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de sauvegarde");
    } finally {
      setSaving(false);
    }
  }

  function toggleSource(type: "b2b" | "b2c", src: string) {
    if (!settings) return;
    const key = type === "b2b" ? "sources_b2b" : "sources_b2c";
    const current = settings[key];
    const next = current.includes(src) ? current.filter((s) => s !== src) : [...current, src];
    setSettings({ ...settings, [key]: next });
  }

  function getSocialStatus(platform: string): string {
    return socialStatuses.find((s) => s.platform === platform)?.status ?? "unknown";
  }

  if (loading) return <section className="panel"><div className="muted">Chargement…</div></section>;
  if (!settings) return <section className="panel"><div className="error-text">{error}</div></section>;

  return (
    <section className="panel">
      <h1>Settings — Lead Generator</h1>
      <p className="muted">Configuration dédiée au mode Lead Generator. <Link className="link" to="/settings">Paramètres globaux →</Link></p>

      {/* Général */}
      <div className="card" style={{ marginBottom: "1rem" }}>
        <div className="label">Général</div>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", maxWidth: 400 }}>
          <label className="field">
            <span>Score minimum de qualification ({settings.score_min})</span>
            <input
              type="range" min={0} max={100} step={5}
              value={settings.score_min}
              onChange={(e) => setSettings({ ...settings, score_min: Number(e.target.value) })}
              style={{ width: "100%" }}
            />
          </label>
          <div style={{ display: "flex", gap: "0.75rem" }}>
            <label className="field" style={{ flex: 1 }}>
              <span>Délai min (s)</span>
              <input
                className="input" type="number" min={0.5} max={60} step={0.5}
                value={settings.delay_min}
                onChange={(e) => setSettings({ ...settings, delay_min: Number(e.target.value) })}
              />
            </label>
            <label className="field" style={{ flex: 1 }}>
              <span>Délai max (s)</span>
              <input
                className="input" type="number" min={0.5} max={60} step={0.5}
                value={settings.delay_max}
                onChange={(e) => setSettings({ ...settings, delay_max: Number(e.target.value) })}
              />
            </label>
          </div>
        </div>
      </div>

      {/* Sources B2B */}
      <div className="card" style={{ marginBottom: "1rem" }}>
        <div className="label">Sources B2B</div>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
          {B2B_SOURCES.map((src) => (
            <label key={src} style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={settings.sources_b2b.includes(src)}
                onChange={() => toggleSource("b2b", src)}
              />
              <span>{src}</span>
              <span className="muted small">Pas d'auth requis</span>
              <span style={{ marginLeft: "auto", color: "#4caf50", fontSize: "0.8rem" }}>Actif</span>
            </label>
          ))}
        </div>
      </div>

      {/* Sources B2C */}
      <div className="card" style={{ marginBottom: "1rem" }}>
        <div className="label">Sources B2C</div>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
          {B2C_SOURCES_BASE.map((src) => (
            <label key={src} style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={settings.sources_b2c.includes(src)}
                onChange={() => toggleSource("b2c", src)}
              />
              <span>{src}</span>
              <span className="muted small">Pas d'auth requis</span>
              <span style={{ marginLeft: "auto", color: "#4caf50", fontSize: "0.8rem" }}>Actif</span>
            </label>
          ))}
          {B2C_SOURCES_AUTH.map((src) => {
            const status = getSocialStatus(src);
            const ok = status === "ok";
            return (
              <label key={src} style={{ display: "flex", alignItems: "center", gap: 8, cursor: ok ? "pointer" : "default" }}>
                <input
                  type="checkbox"
                  checked={settings.sources_b2c.includes(src)}
                  disabled={!ok}
                  onChange={() => ok && toggleSource("b2c", src)}
                />
                <span>{src}</span>
                <span className="muted small">Auth API requise</span>
                {ok ? (
                  <span style={{ marginLeft: "auto", color: "#4caf50", fontSize: "0.8rem" }}>Actif</span>
                ) : (
                  <>
                    <span style={{ marginLeft: "auto", color: "#f44336", fontSize: "0.8rem" }}>Manquant</span>
                    <Link className="link" to="/settings" style={{ fontSize: "0.8rem" }}>Configurer →</Link>
                  </>
                )}
              </label>
            );
          })}
        </div>
      </div>

      {/* RGPD */}
      <div className="card" style={{ marginBottom: "1rem" }}>
        <div className="label">Conformité RGPD (B2C)</div>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          <label style={{ display: "flex", alignItems: "flex-start", gap: 8, cursor: "pointer" }}>
            <input
              type="radio" name="rgpd" value="strict"
              checked={settings.rgpd_mode === "strict"}
              onChange={() => setSettings({ ...settings, rgpd_mode: "strict" })}
            />
            <div>
              <strong>Strict</strong>
              <div className="muted small">Exclut tout lead sans opt-in traçable</div>
            </div>
          </label>
          <label style={{ display: "flex", alignItems: "flex-start", gap: 8, cursor: "pointer" }}>
            <input
              type="radio" name="rgpd" value="permissive"
              checked={settings.rgpd_mode === "permissive"}
              onChange={() => setSettings({ ...settings, rgpd_mode: "permissive" })}
            />
            <div>
              <strong>Permissif</strong>
              <div className="muted small">Inclut les profils publics (public_profile)</div>
            </div>
          </label>
        </div>
      </div>

      {error && <div className="error-text" style={{ marginBottom: "1rem" }}>{error}</div>}

      <button className="button" onClick={save} disabled={saving}>
        {saving ? "Sauvegarde…" : saved ? "Sauvegardé !" : "Sauvegarder"}
      </button>
    </section>
  );
}
