import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiBase, fetchJson } from "../../lib/api";

type LeadB2B = {
  id: number;
  run_id?: number | null;
  domain: string;
  shop_name?: string | null;
  email?: string | null;
  email_status?: string | null;
  score?: number | null;
  products_count?: number | null;
  has_ads?: boolean | null;
  tech_stack?: string[] | null;
  niche?: string | null;
  delta_flag?: string | null;
  created_at: string;
};

type ListResponse = { items: LeadB2B[]; total: number; page: number; limit: number };

const EMAIL_STYLE: Record<string, { bg: string; color: string }> = {
  valid:   { bg: "#dcfce7", color: "#166534" },
  risky:   { bg: "#fef3c7", color: "#92400e" },
  unknown: { bg: "#f1f5f9", color: "#64748b" },
  invalid: { bg: "#fee2e2", color: "#991b1b" },
};

const DELTA_STYLE: Record<string, { bg: string; color: string }> = {
  new:     { bg: "#dbeafe", color: "#1e3a8a" },
  changed: { bg: "#fef3c7", color: "#92400e" },
  closed:  { bg: "#fee2e2", color: "#991b1b" },
};

function fmtDate(iso: string): string {
  try {
    return new Date(iso).toLocaleString("fr-FR", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch { return iso; }
}

function ScoreBar({ score }: { score?: number | null }) {
  const s = score ?? 0;
  const color = s >= 80 ? "#16a34a" : s >= 60 ? "#2563eb" : s >= 40 ? "#d97706" : "#dc2626";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
      <div style={{ width: "52px", height: "5px", background: "#e2e8f0", borderRadius: "999px", overflow: "hidden" }}>
        <div style={{ width: `${Math.min(100, s)}%`, height: "100%", background: color }} />
      </div>
      <span className="mono small" style={{ color, fontWeight: 700 }}>{s}</span>
    </div>
  );
}

export default function LeadsB2BList() {
  const [searchParams] = useSearchParams();

  const [runId, setRunId]           = useState(searchParams.get("run_id") ?? "");
  const [niche, setNiche]           = useState("");
  const [scoreMin, setScoreMin]     = useState("");
  const [hasAds, setHasAds]         = useState("any");
  const [emailStatus, setEmailStatus] = useState("any");

  const [applied, setApplied] = useState({
    runId: searchParams.get("run_id") ?? "",
    niche: "", scoreMin: "", hasAds: "any", emailStatus: "any",
  });

  const [page, setPage]       = useState(1);
  const [data, setData]       = useState<ListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState<string | null>(null);
  const pageSize = 50;

  const buildQuery = (p: number) => {
    const q = new URLSearchParams();
    if (applied.runId)                  q.set("run_id", applied.runId);
    if (applied.niche)                  q.set("niche", applied.niche);
    if (applied.scoreMin)               q.set("score_min", applied.scoreMin);
    if (applied.hasAds !== "any")       q.set("has_ads", applied.hasAds);
    if (applied.emailStatus !== "any")  q.set("email_status", applied.emailStatus);
    q.set("page", String(p));
    q.set("limit", String(pageSize));
    return q.toString();
  };

  useEffect(() => {
    setLoading(true);
    setError(null);
    fetchJson<ListResponse>(`/api/leads/b2b?${buildQuery(page)}`)
      .then(setData)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applied, page]);

  const handleApply = (e: FormEvent) => {
    e.preventDefault();
    setPage(1);
    setApplied({ runId, niche, scoreMin, hasAds, emailStatus });
  };

  const handleReset = () => {
    setRunId(""); setNiche(""); setScoreMin(""); setHasAds("any"); setEmailStatus("any");
    setPage(1);
    setApplied({ runId: "", niche: "", scoreMin: "", hasAds: "any", emailStatus: "any" });
  };

  const items = data?.items ?? [];
  const totalPages = Math.max(1, data ? Math.ceil(data.total / pageSize) : 1);
  const exportUrl = `${apiBase}/api/leads/b2b/export?${buildQuery(1)}`;

  return (
    <div className="stack">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="label">Total B2B</div>
          <div className="stat-value">{data?.total ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Avec pub</div>
          <div className="stat-value">{items.filter(i => i.has_ads).length}</div>
        </div>
        <div className="stat-card">
          <div className="label">Email valide</div>
          <div className="stat-value" style={{ color: "#166534" }}>
            {items.filter(i => i.email_status === "valid").length}
          </div>
        </div>
        <div className="stat-card">
          <div className="label">Score ≥ 60</div>
          <div className="stat-value" style={{ color: "#1e3a8a" }}>
            {items.filter(i => (i.score ?? 0) >= 60).length}
          </div>
        </div>
      </div>

      <form className="filter-grid" onSubmit={handleApply}>
        <label className="field">
          <span>Run ID</span>
          <input className="input" placeholder="ex : 3" value={runId} onChange={e => setRunId(e.target.value)} />
        </label>
        <label className="field">
          <span>Niche</span>
          <input className="input" placeholder="fitness, skincare…" value={niche} onChange={e => setNiche(e.target.value)} />
        </label>
        <label className="field">
          <span>Score min</span>
          <input className="input" type="number" min={0} max={100} placeholder="60" value={scoreMin} onChange={e => setScoreMin(e.target.value)} />
        </label>
        <label className="field">
          <span>Pub détectée</span>
          <select className="input" value={hasAds} onChange={e => setHasAds(e.target.value)}>
            <option value="any">Tout</option>
            <option value="true">Oui</option>
            <option value="false">Non</option>
          </select>
        </label>
        <label className="field">
          <span>Statut email</span>
          <select className="input" value={emailStatus} onChange={e => setEmailStatus(e.target.value)}>
            <option value="any">Tout</option>
            <option value="valid">Valide</option>
            <option value="risky">Risqué</option>
            <option value="unknown">Inconnu</option>
            <option value="invalid">Invalide</option>
          </select>
        </label>
        <div className="button-row">
          <button className="button" type="submit" disabled={loading}>
            {loading ? "Chargement…" : "Appliquer"}
          </button>
          <button className="button secondary" type="button" onClick={handleReset}>Réinitialiser</button>
          <a className="button secondary" href={exportUrl} download>Export CSV</a>
        </div>
      </form>

      {error ? <div className="error-text">Erreur : {error}</div> : null}

      <div className="table-card">
        <div className="table-meta">
          <div className="muted small">
            {data?.total ?? 0} leads · Page {page} / {totalPages}
          </div>
        </div>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Domaine</th>
                <th>Boutique</th>
                <th>Email</th>
                <th>Score</th>
                <th>Produits</th>
                <th>Pub</th>
                <th>Niche</th>
                <th>Delta</th>
                <th>Run</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={10} className="muted small" style={{ padding: "16px" }}>Chargement…</td></tr>
              ) : items.length === 0 ? (
                <tr><td colSpan={10} className="muted small" style={{ padding: "16px" }}>
                  Aucun lead B2B. Lancez un crawl depuis la page Crawler puis cliquez "Convertir en leads".
                </td></tr>
              ) : items.map(item => (
                <tr key={item.id}>
                  <td className="mono small">{fmtDate(item.created_at)}</td>
                  <td>
                    <div className="table-url">
                      <a className="link" href={`https://${item.domain}`} target="_blank" rel="noreferrer">{item.domain}</a>
                      <Link className="link small" to={`/leads/b2b/${item.id}`}>Voir →</Link>
                    </div>
                  </td>
                  <td className="small">{item.shop_name || "—"}</td>
                  <td>
                    {item.email ? (
                      <div style={{ display: "grid", gap: "2px" }}>
                        <span className="mono small">{item.email}</span>
                        {item.email_status ? (() => {
                          const s = EMAIL_STYLE[item.email_status] ?? { bg: "#e2e8f0", color: "#334155" };
                          return <span style={{ background: s.bg, color: s.color, borderRadius: "999px", padding: "1px 7px", fontSize: "11px", fontWeight: 700 }}>{item.email_status}</span>;
                        })() : null}
                      </div>
                    ) : <span className="muted small">—</span>}
                  </td>
                  <td><ScoreBar score={item.score} /></td>
                  <td className="mono small">{item.products_count ?? "—"}</td>
                  <td>
                    <span style={{
                      background: item.has_ads ? "#dcfce7" : "#f1f5f9",
                      color: item.has_ads ? "#166534" : "#64748b",
                      borderRadius: "999px", padding: "2px 8px", fontSize: "11px", fontWeight: 700,
                    }}>
                      {item.has_ads ? "Pub ✓" : "Sans pub"}
                    </span>
                  </td>
                  <td className="small">{item.niche || "—"}</td>
                  <td>
                    {item.delta_flag ? (() => {
                      const s = DELTA_STYLE[item.delta_flag] ?? { bg: "#e2e8f0", color: "#334155" };
                      return <span style={{ background: s.bg, color: s.color, borderRadius: "999px", padding: "2px 8px", fontSize: "11px", fontWeight: 700 }}>{item.delta_flag}</span>;
                    })() : null}
                  </td>
                  <td className="mono small">#{item.run_id ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <button className="button secondary" type="button" onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page <= 1}>Préc</button>
          <button className="button secondary" type="button" onClick={() => setPage(p => Math.min(totalPages, p + 1))} disabled={page >= totalPages}>Suiv</button>
        </div>
      </div>
    </div>
  );
}
