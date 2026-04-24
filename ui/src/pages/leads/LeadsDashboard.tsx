import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { fetchJson } from "../../lib/api";

type LeadRun = {
  id: number;
  submode: "b2b" | "b2c";
  status: string;
  niche: string;
  country?: string | null;
  target: number;
  score_min: number;
  leads_found: number;
  leads_qualified: number;
  started_at?: string | null;
  created_at: string;
};

type RunsResponse = { items: LeadRun[]; total: number; page: number; limit: number };

const STATUS_STYLE: Record<string, { bg: string; color: string }> = {
  pending: { bg: "#f1f5f9", color: "#64748b" },
  running: { bg: "#dcfce7", color: "#166534" },
  done:    { bg: "#dbeafe", color: "#1e3a8a" },
  failed:  { bg: "#fee2e2", color: "#991b1b" },
};

function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("fr-FR", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch { return iso; }
}

export function LeadsRunsList() {
  const [data, setData] = useState<RunsResponse | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const pageSize = 20;

  useEffect(() => {
    setLoading(true);
    fetchJson<RunsResponse>(`/api/leads/runs?page=${page}&limit=${pageSize}`)
      .then(setData)
      .catch(() => null)
      .finally(() => setLoading(false));
  }, [page]);

  const runs = data?.items ?? [];
  const totalPages = Math.max(1, data ? Math.ceil(data.total / pageSize) : 1);
  const running = runs.filter(r => r.status === "running").length;
  const totalLeads = runs.reduce((s, r) => s + (r.leads_found || 0), 0);
  const totalQualified = runs.reduce((s, r) => s + (r.leads_qualified || 0), 0);

  return (
    <div className="stack">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="label">Runs total</div>
          <div className="stat-value">{data?.total ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">En cours</div>
          <div className="stat-value" style={{ color: running > 0 ? "#166534" : undefined }}>{running}</div>
        </div>
        <div className="stat-card">
          <div className="label">Leads générés</div>
          <div className="stat-value">{totalLeads}</div>
        </div>
        <div className="stat-card">
          <div className="label">Leads qualifiés</div>
          <div className="stat-value" style={{ color: totalQualified > 0 ? "#1e3a8a" : undefined }}>{totalQualified}</div>
        </div>
      </div>

      <div className="table-card">
        <div className="table-meta">
          <div className="muted small">{data?.total ?? 0} runs · Page {page} / {totalPages}</div>
        </div>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Mode</th>
                <th>Niche</th>
                <th>Pays</th>
                <th>Statut</th>
                <th>Leads trouvés</th>
                <th>Qualifiés</th>
                <th>Score min</th>
                <th>Démarré le</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={9} className="muted small" style={{ padding: "16px" }}>Chargement…</td></tr>
              ) : runs.length === 0 ? (
                <tr><td colSpan={9} className="muted small" style={{ padding: "16px" }}>
                  Aucun run. Allez dans Crawler → mode Lead → Lancer Crawl Lead.
                </td></tr>
              ) : runs.map(run => {
                const ss = STATUS_STYLE[run.status] ?? { bg: "#e2e8f0", color: "#334155" };
                return (
                  <tr key={run.id}>
                    <td className="mono small">#{run.id}</td>
                    <td>
                      <span style={{
                        background: run.submode === "b2b" ? "#dbeafe" : "#fce7f3",
                        color: run.submode === "b2b" ? "#1e3a8a" : "#9d174d",
                        borderRadius: "999px", padding: "2px 10px",
                        fontSize: "12px", fontWeight: 700,
                      }}>
                        {run.submode.toUpperCase()}
                      </span>
                    </td>
                    <td>{run.niche}</td>
                    <td className="muted small">{run.country || "—"}</td>
                    <td>
                      <span style={{ background: ss.bg, color: ss.color, borderRadius: "999px", padding: "2px 10px", fontSize: "12px", fontWeight: 700 }}>
                        {run.status}
                      </span>
                    </td>
                    <td className="mono small">{run.leads_found}</td>
                    <td className="mono small" style={{ color: run.leads_qualified > 0 ? "#1e3a8a" : undefined, fontWeight: run.leads_qualified > 0 ? 700 : undefined }}>
                      {run.leads_qualified}
                    </td>
                    <td className="mono small">{run.score_min}</td>
                    <td className="mono small">{fmtDate(run.started_at)}</td>
                  </tr>
                );
              })}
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

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `tab${isActive ? " active" : ""}`;

function LeadsDashboard() {
  return (
    <section className="panel">
      <div className="result-header">
        <h1>Leads</h1>
      </div>
      <p className="muted">Boutiques et consommateurs qualifiés générés par le crawler.</p>
      <div className="tab-row">
        <NavLink className={tabClass} to="/leads" end>Runs</NavLink>
        <NavLink className={tabClass} to="/leads/b2b">B2B</NavLink>
        <NavLink className={tabClass} to="/leads/b2c">B2C</NavLink>
        <NavLink className={tabClass} to="/leads/delta">Delta</NavLink>
        <NavLink className={tabClass} to="/leads/settings">Paramètres</NavLink>
      </div>
      <Outlet />
    </section>
  );
}

export default LeadsDashboard;
