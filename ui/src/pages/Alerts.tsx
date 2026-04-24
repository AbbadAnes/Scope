import { useEffect, useState } from "react";
import { fetchJson } from "../lib/api";

type PlatformStats = {
  publications: number;
  fetched: number;
  yield: number;
};

type AlertItem = {
  id: string;
  severity: "high" | "medium" | "info";
  title: string;
  detail: string;
  platform?: string;
  metrics?: PlatformStats;
};

type AlertsResponse = {
  run_id: number | null;
  generated_at: string;
  alerts: AlertItem[];
  platforms: Record<string, PlatformStats>;
};

const SEVERITY_LABEL: Record<AlertItem["severity"], string> = {
  high: "High",
  medium: "Medium",
  info: "Info",
};

const SEVERITY_CLASS: Record<AlertItem["severity"], string> = {
  high: "badge alert-high",
  medium: "badge alert-medium",
  info: "badge alert-info",
};

const formatPercent = (value: number) => `${(value * 100).toFixed(1)}%`;

function Alerts() {
  const [data, setData] = useState<AlertsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = () => {
      fetchJson<AlertsResponse>("/api/alerts")
        .then((payload) => {
          if (active) {
            setData(payload);
            setError(null);
          }
        })
        .catch((err: Error) => {
          if (active) {
            setError(err.message);
          }
        });
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const platformEntries = data ? Object.entries(data.platforms) : [];

  return (
    <div className="stack">
      <div className="card">
        <h2>Alertes Reverse API</h2>
        <p className="muted">
          Cette page surveille si les plateformes changent leurs APIs internes. Si la
          récolte de publications tombe à zéro ou très bas, une alerte apparaît.
        </p>
        {data ? (
          <div className="small muted">
            Run: {data.run_id ?? "—"} · Généré à: {new Date(data.generated_at).toLocaleString()}
          </div>
        ) : null}
      </div>

      {error ? <div className="error-text">{error}</div> : null}

      <div className="card">
        <h3>Résumé par plateforme</h3>
        {platformEntries.length === 0 ? (
          <p className="muted">Aucune statistique disponible.</p>
        ) : (
          <div className="alert-grid">
            {platformEntries.map(([platform, stats]) => (
              <div key={platform} className="alert-card">
                <div className="alert-card-header">
                  <strong>{platform.toUpperCase()}</strong>
                  <span className="badge">{formatPercent(stats.yield)}</span>
                </div>
                <div className="muted small">Publications: {stats.publications}</div>
                <div className="muted small">Pages fetchées: {stats.fetched}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <h3>Alertes</h3>
        {data && data.alerts.length === 0 ? (
          <p className="muted">Aucune alerte pour le moment.</p>
        ) : (
          <div className="alert-list">
            {data?.alerts.map((alert) => (
              <div key={alert.id} className="alert-card alert-row">
                <div className="alert-card-header">
                  <strong>{alert.title}</strong>
                  <span className={SEVERITY_CLASS[alert.severity]}>
                    {SEVERITY_LABEL[alert.severity]}
                  </span>
                </div>
                <div className="muted">{alert.detail}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default Alerts;
