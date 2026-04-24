import { useEffect, useState } from "react";
import { apiBase, fetchJson } from "../../lib/api";

type Angle = {
  id: number;
  group_id: number;
  context?: string | null;
  visible_problem?: string | null;
  opening_angle?: string | null;
  email_subject?: string | null;
  best_timing?: string | null;
  generated_at: string;
};

type Group = {
  id: number;
  run_id?: number | null;
  submode: string;
  group_key: string;
  label?: string | null;
  main_signal?: string | null;
  secondary_signals?: string[] | null;
  lead_count?: number | null;
  avg_score?: number | null;
  created_at: string;
  angle?: Angle | null;
};

type GroupsResponse = { items: Group[] };

export default function LeadsAngles() {
  const [runId, setRunId] = useState("");
  const [groups, setGroups] = useState<Group[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState<number | null>(null);

  function load() {
    setLoading(true);
    setError(null);
    const q = runId ? `?run_id=${runId}` : "";
    Promise.all(
      // First get all groups, then enrich each with angle via GET /groups/{id}
      [fetchJson<GroupsResponse>(`/api/leads/groups${q}`)]
    )
      .then(([res]) => {
        return Promise.all(
          res.items.map((g) =>
            fetchJson<Group>(`/api/leads/groups/${g.id}`).catch(() => g)
          )
        );
      })
      .then(setGroups)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }

  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function regenerate(groupId: number) {
    setRegenerating(groupId);
    try {
      await fetchJson(`/api/leads/groups/${groupId}/angle`, { method: "POST" });
      // Reload single group
      const updated = await fetchJson<Group>(`/api/leads/groups/${groupId}`);
      setGroups((prev) => prev.map((g) => (g.id === groupId ? updated : g)));
    } catch (e) {
      alert(e instanceof Error ? e.message : "Erreur lors de la régénération");
    } finally {
      setRegenerating(null);
    }
  }

  return (
    <section className="panel">
      <h1>Groupes & Angles</h1>

      <div className="card" style={{ display: "flex", gap: "0.5rem", marginBottom: "1rem" }}>
        <input className="input" placeholder="Run ID" style={{ width: 100 }} value={runId} onChange={(e) => setRunId(e.target.value)} />
        <button className="button" onClick={load}>Charger</button>
      </div>

      {loading && <div className="muted">Chargement…</div>}
      {error && <div className="error-text">{error}</div>}
      {!loading && groups.length === 0 && <div className="muted">Aucun groupe trouvé.</div>}

      {groups.map((group) => (
        <div key={group.id} className="card" style={{ marginBottom: "1rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "0.75rem" }}>
            <div>
              <div className="label" style={{ marginBottom: 0 }}>
                <span className="badge" style={{ marginRight: 6 }}>{group.submode.toUpperCase()}</span>
                {group.label ?? group.group_key}
              </div>
              {group.lead_count != null && (
                <div className="muted small">{group.lead_count} leads · Score moy. {group.avg_score?.toFixed(1) ?? "—"}</div>
              )}
              {group.main_signal && <div className="muted small">Signal : {group.main_signal}</div>}
              {(group.secondary_signals ?? []).length > 0 && (
                <div className="muted small">Secondaires : {(group.secondary_signals ?? []).join(", ")}</div>
              )}
            </div>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <a
                className="button"
                href={`${apiBase}/api/leads/b2b/export?run_id=${group.run_id}&limit=500`}
                download={`leads_group_${group.id}.csv`}
              >
                CSV
              </a>
              <button
                className="button"
                disabled={regenerating === group.id}
                onClick={() => regenerate(group.id)}
              >
                {regenerating === group.id ? "Génération…" : "Regénérer l'angle"}
              </button>
            </div>
          </div>

          {group.angle ? (
            <div style={{ borderTop: "1px solid #eee", paddingTop: "0.75rem" }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.5rem" }}>
                {group.angle.context && (
                  <div>
                    <div className="label" style={{ fontSize: "0.78rem" }}>Contexte</div>
                    <div className="muted small">{group.angle.context}</div>
                  </div>
                )}
                {group.angle.visible_problem && (
                  <div>
                    <div className="label" style={{ fontSize: "0.78rem" }}>Problème visible</div>
                    <div className="muted small">{group.angle.visible_problem}</div>
                  </div>
                )}
                {group.angle.opening_angle && (
                  <div>
                    <div className="label" style={{ fontSize: "0.78rem" }}>Angle d'ouverture</div>
                    <div className="muted small">{group.angle.opening_angle}</div>
                  </div>
                )}
                {group.angle.email_subject && (
                  <div>
                    <div className="label" style={{ fontSize: "0.78rem" }}>Objet email</div>
                    <div className="muted small">{group.angle.email_subject}</div>
                  </div>
                )}
                {group.angle.best_timing && (
                  <div>
                    <div className="label" style={{ fontSize: "0.78rem" }}>Meilleur moment</div>
                    <div className="muted small">{group.angle.best_timing}</div>
                  </div>
                )}
              </div>
              <div className="muted small" style={{ marginTop: "0.5rem" }}>
                Généré le {new Date(group.angle.generated_at).toLocaleString()}
              </div>
            </div>
          ) : (
            <div className="muted small" style={{ borderTop: "1px solid #eee", paddingTop: "0.5rem" }}>
              Aucun angle généré — cliquez "Regénérer l'angle"
            </div>
          )}
        </div>
      ))}
    </section>
  );
}
