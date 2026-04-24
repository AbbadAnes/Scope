import { useEffect, useState } from "react";

type ExtractionSettings = {
  extract_date: boolean;
  extract_author: boolean;
  extract_comments: boolean;
  max_comments_per_page: number;
};

const API = "/api";

export function SettingsExtractionTab() {
  const [settings, setSettings] = useState<ExtractionSettings>({
    extract_date: true,
    extract_author: true,
    extract_comments: true,
    max_comments_per_page: 20,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API}/settings/extraction`)
      .then((r) => r.json())
      .then((data) => {
        setSettings(data);
        setLoading(false);
      })
      .catch(() => {
        setError("Failed to load extraction settings.");
        setLoading(false);
      });
  }, []);

  const handleToggle = (key: keyof ExtractionSettings) => {
    setSettings((prev) => ({ ...prev, [key]: !prev[key] }));
    setSaved(false);
  };

  const handleMaxComments = (v: string) => {
    const n = parseInt(v, 10);
    if (!isNaN(n)) setSettings((prev) => ({ ...prev, max_comments_per_page: n }));
    setSaved(false);
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const r = await fetch(`${API}/settings/extraction`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(settings),
      });
      if (!r.ok) throw new Error(await r.text());
      setSaved(true);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <p className="muted">Loading…</p>;

  return (
    <div style={{ maxWidth: 520 }}>
      <h2>Extraction Settings</h2>
      <p className="muted" style={{ marginBottom: 20 }}>
        Control what data the crawler extracts from each publication. Changes take effect on the
        next crawl cycle.
      </p>

      <div className="field-group">
        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={settings.extract_date}
            onChange={() => handleToggle("extract_date")}
          />
          <span>
            <strong>Publication date</strong>
            <span className="muted"> — extract and store the post's publication timestamp</span>
          </span>
        </label>

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={settings.extract_author}
            onChange={() => handleToggle("extract_author")}
          />
          <span>
            <strong>Author / poster name</strong>
            <span className="muted"> — extract the username or display name of the poster</span>
          </span>
        </label>

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={settings.extract_comments}
            onChange={() => handleToggle("extract_comments")}
          />
          <span>
            <strong>Comments</strong>
            <span className="muted">
              {" "}
              — fetch and store comments/replies (stored in a separate table)
            </span>
          </span>
        </label>
      </div>

      {settings.extract_comments && (
        <div style={{ marginTop: 16, paddingLeft: 24 }}>
          <label style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className="muted">Max comments per publication:</span>
            <input
              type="number"
              min={1}
              max={200}
              value={settings.max_comments_per_page}
              onChange={(e) => handleMaxComments(e.target.value)}
              style={{ width: 70 }}
            />
          </label>
        </div>
      )}

      {error && <p style={{ color: "var(--color-danger, #e55)", marginTop: 12 }}>{error}</p>}
      {saved && (
        <p style={{ color: "var(--color-success, #5a5)", marginTop: 12 }}>Settings saved.</p>
      )}

      <div style={{ marginTop: 20 }}>
        <button className="btn" onClick={handleSave} disabled={saving}>
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}
