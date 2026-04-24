import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchJson } from "../../lib/api";

type DeltaEntry = {
  id: number;
  change_type: string;
  previous_value?: string | null;
  new_value?: string | null;
  recommended_action?: string | null;
  detected_at: string;
};

type LeadB2BDetail = {
  id: number;
  run_id?: number | null;
  domain: string;
  shop_name?: string | null;
  email?: string | null;
  email_status?: string | null;
  products_count?: number | null;
  has_ads: boolean;
  tech_stack?: string[] | null;
  pagespeed_score?: number | null;
  social_profiles?: Record<string, string> | null;
  payment_signals?: string[] | null;
  niche?: string | null;
  sub_niche?: string | null;
  niche_confidence?: number | null;
  score?: number | null;
  delta_flag?: string | null;
  last_seen_at?: string | null;
  created_at: string;
  delta_history: DeltaEntry[];
};

const EMAIL_COLOR: Record<string, string> = { valid: "#4caf50", risky: "#ff9800", unknown: "#9e9e9e", invalid: "#f44336" };

export default function LeadsB2BDetail() {
  const { id } = useParams<{ id: string }>();
  const [lead, setLead] = useState<LeadB2BDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    fetchJson<LeadB2BDetail>(`/api/leads/b2b/${id}`)
      .then(setLead)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) return <section className="panel"><div className="muted">Chargement…</div></section>;
  if (error) return <section className="panel"><div className="error-text">{error}</div></section>;
  if (!lead) return null;

  const scoreColor = (lead.score ?? 0) >= 60 ? "#4caf50" : "#ff9800";

  return (
    <section className="panel">
      <div style={{ marginBottom: "1rem" }}>
        <Link className="link" to="/leads/b2b">← Retour à la liste</Link>
      </div>

      <h1>{lead.shop_name ?? lead.domain}</h1>
      <div className="muted small" style={{ marginBottom: "1rem" }}>Lead B2B #{lead.id}{lead.run_id ? ` · Run #${lead.run_id}` : ""}</div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: "1rem" }}>

        {/* Boutique */}
        <div className="card">
          <div className="label">Boutique</div>
          <div><strong>Domaine :</strong> <a className="link" href={`https://${lead.domain}`} target="_blank" rel="noreferrer">{lead.domain}</a></div>
          {lead.shop_name && <div><strong>Nom :</strong> {lead.shop_name}</div>}
          {lead.delta_flag && (
            <div><strong>Delta :</strong> <span style={{ padding: "1px 8px", borderRadius: 10, background: lead.delta_flag === "new" ? "#2196f3" : lead.delta_flag === "closed" ? "#f44336" : "#ff9800", color: "#fff", fontSize: "0.8rem" }}>{lead.delta_flag}</span></div>
          )}
          {lead.last_seen_at && <div className="muted small">Vu le : {new Date(lead.last_seen_at).toLocaleString()}</div>}
        </div>

        {/* Contact */}
        <div className="card">
          <div className="label">Contact</div>
          <div><strong>Email :</strong> {lead.email ?? "—"}
            {lead.email_status && (
              <span style={{ marginLeft: 6, padding: "1px 8px", borderRadius: 10, background: EMAIL_COLOR[lead.email_status] ?? "#999", color: "#fff", fontSize: "0.8rem" }}>{lead.email_status}</span>
            )}
          </div>
          {(lead.social_profiles && Object.keys(lead.social_profiles).length > 0) && (
            <div style={{ marginTop: "0.5rem" }}>
              <strong>Réseaux :</strong>{" "}
              {Object.entries(lead.social_profiles).map(([k, v]) => (
                <a key={k} className="link" href={v} target="_blank" rel="noreferrer" style={{ marginRight: 8 }}>{k}</a>
              ))}
            </div>
          )}
        </div>

        {/* Catalogue */}
        <div className="card">
          <div className="label">Catalogue</div>
          <div><strong>Produits :</strong> {lead.products_count ?? "—"}</div>
          {(lead.payment_signals ?? []).length > 0 && (
            <div><strong>Paiement :</strong> {(lead.payment_signals ?? []).join(", ")}</div>
          )}
        </div>

        {/* Tech stack */}
        <div className="card">
          <div className="label">Tech stack</div>
          {(lead.tech_stack ?? []).length === 0 ? (
            <div className="muted">Aucun outil détecté</div>
          ) : (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
              {(lead.tech_stack ?? []).map((t) => (
                <span key={t} style={{ padding: "2px 8px", background: "#e0e0e0", borderRadius: 10, fontSize: "0.82rem" }}>{t}</span>
              ))}
            </div>
          )}
        </div>

        {/* Performance */}
        <div className="card">
          <div className="label">Performance</div>
          <div><strong>PageSpeed :</strong> {lead.pagespeed_score ?? "—"}</div>
          <div><strong>Publicités :</strong> {lead.has_ads ? "Oui" : "Non"}</div>
        </div>

        {/* Qualification */}
        <div className="card">
          <div className="label">Qualification</div>
          <div><strong>Niche :</strong> {lead.niche ?? "—"}{lead.sub_niche ? ` › ${lead.sub_niche}` : ""}</div>
          {lead.niche_confidence != null && (
            <div><strong>Confiance :</strong> {Math.round(lead.niche_confidence * 100)}%</div>
          )}
          {lead.score != null && (
            <div style={{ marginTop: "0.5rem" }}>
              <strong>Score :</strong> {lead.score}
              <div style={{ marginTop: 4, width: "100%", height: 8, background: "#eee", borderRadius: 4, overflow: "hidden" }}>
                <div style={{ width: `${lead.score}%`, height: "100%", background: scoreColor, borderRadius: 4 }} />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Delta history */}
      {lead.delta_history.length > 0 && (
        <div className="card" style={{ marginTop: "1rem" }}>
          <div className="label">Historique delta</div>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
            <thead>
              <tr>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Type</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Avant</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Après</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Action recommandée</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Date</th>
              </tr>
            </thead>
            <tbody>
              {lead.delta_history.map((d) => (
                <tr key={d.id} style={{ borderTop: "1px solid #eee" }}>
                  <td style={{ padding: "4px 8px" }}><span className="badge">{d.change_type}</span></td>
                  <td style={{ padding: "4px 8px" }} className="muted">{d.previous_value ?? "—"}</td>
                  <td style={{ padding: "4px 8px" }}>{d.new_value ?? "—"}</td>
                  <td style={{ padding: "4px 8px" }} className="muted">{d.recommended_action ?? "—"}</td>
                  <td style={{ padding: "4px 8px" }} className="muted small">{new Date(d.detected_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
