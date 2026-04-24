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

type LeadB2CDetail = {
  id: number;
  run_id?: number | null;
  social_handle: string;
  full_name?: string | null;
  platform: string;
  profile_url?: string | null;
  email?: string | null;
  email_status?: string | null;
  rgpd_basis: string;
  opt_in_source?: string | null;
  opt_in_date?: string | null;
  followers_count?: number | null;
  engagement_rate?: number | null;
  platform_list?: string[] | null;
  niche?: string | null;
  sub_niche?: string | null;
  niche_confidence?: number | null;
  score?: number | null;
  delta_flag?: string | null;
  last_seen_at?: string | null;
  created_at: string;
  delta_history: DeltaEntry[];
};

const RGPD_COLOR: Record<string, string> = {
  "opt-in": "#4caf50",
  public_profile: "#ff9800",
  review_public: "#2196f3",
  giveaway: "#9c27b0",
};

function formatCount(n?: number | null): string {
  if (n == null) return "—";
  if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

export default function LeadsB2CDetail() {
  const { id } = useParams<{ id: string }>();
  const [lead, setLead] = useState<LeadB2CDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    fetchJson<LeadB2CDetail>(`/api/leads/b2c/${id}`)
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
        <Link className="link" to="/leads/b2c">← Retour à la liste</Link>
      </div>

      <h1>{lead.full_name ?? lead.social_handle}</h1>
      <div className="muted small" style={{ marginBottom: "1rem" }}>
        Lead B2C #{lead.id} · {lead.platform}{lead.run_id ? ` · Run #${lead.run_id}` : ""}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: "1rem" }}>

        {/* Profil */}
        <div className="card">
          <div className="label">Profil</div>
          <div><strong>Handle :</strong>{" "}
            {lead.profile_url
              ? <a className="link" href={lead.profile_url} target="_blank" rel="noreferrer">{lead.social_handle}</a>
              : lead.social_handle}
          </div>
          {lead.full_name && <div><strong>Nom :</strong> {lead.full_name}</div>}
          <div><strong>Plateforme :</strong> {lead.platform}</div>
          {lead.delta_flag && (
            <div><strong>Delta :</strong> <span style={{ padding: "1px 8px", borderRadius: 10, background: lead.delta_flag === "new" ? "#2196f3" : "#ff9800", color: "#fff", fontSize: "0.8rem" }}>{lead.delta_flag}</span></div>
          )}
        </div>

        {/* Contact */}
        <div className="card">
          <div className="label">Contact & RGPD</div>
          <div><strong>Email :</strong> {lead.email ?? "—"}
            {lead.email_status && (
              <span style={{ marginLeft: 6, padding: "1px 8px", borderRadius: 10, background: lead.email_status === "valid" ? "#4caf50" : lead.email_status === "invalid" ? "#f44336" : "#ff9800", color: "#fff", fontSize: "0.8rem" }}>{lead.email_status}</span>
            )}
          </div>
          <div><strong>Base RGPD :</strong>{" "}
            <span style={{ padding: "1px 8px", borderRadius: 10, background: RGPD_COLOR[lead.rgpd_basis] ?? "#9e9e9e", color: "#fff", fontSize: "0.8rem" }}>{lead.rgpd_basis}</span>
          </div>
          {lead.opt_in_source && <div className="muted small"><strong>Source opt-in :</strong> {lead.opt_in_source}</div>}
          {lead.opt_in_date && <div className="muted small"><strong>Date opt-in :</strong> {lead.opt_in_date}</div>}
        </div>

        {/* Audience */}
        <div className="card">
          <div className="label">Audience</div>
          <div><strong>Followers :</strong> {formatCount(lead.followers_count)}</div>
          {lead.engagement_rate != null && (
            <div>
              <strong>Engagement :</strong>{" "}
              <span style={{ color: lead.engagement_rate > 3 ? "#4caf50" : "inherit" }}>
                {lead.engagement_rate.toFixed(2)}%
              </span>
            </div>
          )}
          {(lead.platform_list ?? []).length > 0 && (
            <div><strong>Plateformes :</strong> {(lead.platform_list ?? []).join(", ")}</div>
          )}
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
