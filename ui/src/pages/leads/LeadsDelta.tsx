import { useEffect, useState } from "react";
import { apiBase, fetchJson } from "../../lib/api";

type DeltaItem = {
  id: number;
  run_id?: number | null;
  submode: string;
  lead_id_b2b?: number | null;
  lead_id_b2c?: number | null;
  change_type: string;
  previous_value?: string | null;
  new_value?: string | null;
  recommended_action?: string | null;
  detected_at: string;
};

type ListResponse = { items: DeltaItem[]; total: number };

const B2B_BADGE_COLORS: Record<string, string> = {
  new_lead: "#2196f3",
  store_closed: "#f44336",
  ads_launched: "#4caf50",
  tool_adopted: "#9c27b0",
  tool_dropped: "#ff9800",
  email_invalid: "#f44336",
  products_added: "#4caf50",
};

const B2C_BADGE_COLORS: Record<string, string> = {
  new_lead: "#2196f3",
  profile_removed: "#f44336",
  engagement_spike: "#4caf50",
  group_joined: "#9c27b0",
  competitor_mention: "#ff9800",
  email_invalid: "#f44336",
  audience_milestone: "#4caf50",
};

export default function LeadsDelta() {
  const [tab, setTab] = useState<"b2b" | "b2c">("b2b");
  const [runId, setRunId] = useState("");
  const [changeType, setChangeType] = useState("");
  const [since, setSince] = useState("");
  const [page, setPage] = useState(1);

  const [results, setResults] = useState<ListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function buildQuery(p = page) {
    const q = new URLSearchParams();
    q.set("submode", tab);
    if (runId) q.set("run_id", runId);
    if (changeType) q.set("change_type", changeType);
    if (since) q.set("since", since);
    q.set("page", String(p));
    q.set("limit", "50");
    return q.toString();
  }

  function load(p = page) {
    setLoading(true);
    setError(null);
    fetchJson<ListResponse>(`/api/leads/delta?${buildQuery(p)}`)
      .then((r) => { setResults(r); setPage(p); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }

  useEffect(() => { load(1); }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps

  const badgeColors = tab === "b2b" ? B2B_BADGE_COLORS : B2C_BADGE_COLORS;
  const exportUrl = `${apiBase}/api/leads/delta/export?${buildQuery()}`;

  return (
    <section className="panel">
      <div style={{ display: "flex", alignItems: "center", gap: "1rem", marginBottom: "1rem" }}>
        <h1 style={{ margin: 0 }}>Delta Engine</h1>
        <div className="tab-row" style={{ margin: 0 }}>
          <button className={`tab ${tab === "b2b" ? "active" : ""}`} onClick={() => setTab("b2b")}>B2B</button>
          <button className={`tab ${tab === "b2c" ? "active" : ""}`} onClick={() => setTab("b2c")}>B2C</button>
        </div>
        <a className="button" href={exportUrl} download>Export CSV</a>
      </div>

      <div className="card" style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <input className="input" placeholder="Run ID" style={{ width: 90 }} value={runId} onChange={(e) => setRunId(e.target.value)} />
        <input className="input" placeholder="Type de changement" style={{ width: 180 }} value={changeType} onChange={(e) => setChangeType(e.target.value)} />
        <input className="input" type="date" value={since} onChange={(e) => setSince(e.target.value)} title="Depuis" />
        <button className="button" onClick={() => load(1)}>Filtrer</button>
      </div>

      {loading && <div className="muted">Chargement…</div>}
      {error && <div className="error-text">{error}</div>}

      {results && (
        <>
          <div className="muted small" style={{ marginBottom: "0.5rem" }}>{results.total} changements</div>
          <div className="card">
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
              <thead>
                <tr>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Lead</th>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Type</th>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Avant</th>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Après</th>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Action recommandée</th>
                  <th style={{ textAlign: "left", padding: "4px 8px" }}>Date</th>
                </tr>
              </thead>
              <tbody>
                {results.items.map((d) => (
                  <tr key={d.id} style={{ borderTop: "1px solid #eee" }}>
                    <td style={{ padding: "4px 8px" }} className="muted small">
                      {tab === "b2b" && d.lead_id_b2b ? `B2B #${d.lead_id_b2b}` : ""}
                      {tab === "b2c" && d.lead_id_b2c ? `B2C #${d.lead_id_b2c}` : ""}
                    </td>
                    <td style={{ padding: "4px 8px" }}>
                      <span style={{ padding: "1px 8px", borderRadius: 10, background: badgeColors[d.change_type] ?? "#9e9e9e", color: "#fff", fontSize: "0.78rem" }}>
                        {d.change_type}
                      </span>
                    </td>
                    <td style={{ padding: "4px 8px" }} className="muted">{d.previous_value ?? "—"}</td>
                    <td style={{ padding: "4px 8px" }}>{d.new_value ?? "—"}</td>
                    <td style={{ padding: "4px 8px" }} className="muted small">{d.recommended_action ?? "—"}</td>
                    <td style={{ padding: "4px 8px" }} className="muted small">{new Date(d.detected_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ display: "flex", gap: "0.5rem", marginTop: "1rem" }}>
            <button className="button" disabled={page <= 1} onClick={() => load(page - 1)}>← Précédent</button>
            <span className="muted" style={{ alignSelf: "center" }}>Page {page}</span>
            <button className="button" disabled={results.items.length < 50} onClick={() => load(page + 1)}>Suivant →</button>
          </div>
        </>
      )}
    </section>
  );
}
