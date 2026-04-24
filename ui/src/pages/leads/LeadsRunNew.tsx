import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchJson } from "../../lib/api";

const SEGMENTS_B2B = ["all", "agency", "b2b_supplier", "saas"];
const SEGMENTS_B2C = ["all", "brand", "creator", "influencer"];

const SEGMENT_LABELS: Record<string, string> = {
  all: "Tous",
  agency: "Agence",
  b2b_supplier: "Fournisseur B2B",
  saas: "SaaS",
  brand: "Marque",
  creator: "Créateur",
  influencer: "Influenceur",
};

export default function LeadsRunNew() {
  const navigate = useNavigate();
  const defaultSubmode = (localStorage.getItem("leads_submode") as "b2b" | "b2c") ?? "b2b";

  const [submode, setSubmode] = useState<"b2b" | "b2c">(defaultSubmode);
  const [niche, setNiche] = useState("");
  const [country, setCountry] = useState("");
  const [target, setTarget] = useState(300);
  const [segment, setSegment] = useState("all");
  const [scoreMin, setScoreMin] = useState(60);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const segments = submode === "b2b" ? SEGMENTS_B2B : SEGMENTS_B2C;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!niche.trim()) {
      setError("La niche est obligatoire.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const run = await fetchJson<{ id: number; submode: string }>("/api/leads/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          submode,
          niche: niche.trim(),
          country: country.trim() || null,
          target,
          segment,
          score_min: scoreMin,
        }),
      });
      localStorage.setItem("leads_submode", submode);
      navigate(`/leads/${run.submode}?run_id=${run.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur inconnue");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel">
      <h1>Nouveau run</h1>
      <div className="card" style={{ maxWidth: 480 }}>
        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <label className="field">
            <span>Submode</span>
            <div className="tab-row" style={{ margin: 0 }}>
              <button
                type="button"
                className={`tab ${submode === "b2b" ? "active" : ""}`}
                onClick={() => { setSubmode("b2b"); setSegment("all"); }}
              >B2B</button>
              <button
                type="button"
                className={`tab ${submode === "b2c" ? "active" : ""}`}
                onClick={() => { setSubmode("b2c"); setSegment("all"); }}
              >B2C</button>
            </div>
          </label>

          <label className="field">
            <span>Niche *</span>
            <input
              className="input"
              placeholder="ex : fitness, skincare"
              value={niche}
              onChange={(e) => setNiche(e.target.value)}
              required
            />
          </label>

          <label className="field">
            <span>Pays (optionnel)</span>
            <input
              className="input"
              placeholder="ex : fr, us — vide = tous"
              value={country}
              onChange={(e) => setCountry(e.target.value)}
            />
          </label>

          <label className="field">
            <span>Objectif (leads)</span>
            <input
              className="input"
              type="number"
              min={10}
              max={5000}
              value={target}
              onChange={(e) => setTarget(Number(e.target.value))}
            />
          </label>

          <label className="field">
            <span>Segment</span>
            <select
              className="input"
              value={segment}
              onChange={(e) => setSegment(e.target.value)}
            >
              {segments.map((s) => (
                <option key={s} value={s}>{SEGMENT_LABELS[s] ?? s}</option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Score minimum</span>
            <input
              className="input"
              type="number"
              min={0}
              max={100}
              value={scoreMin}
              onChange={(e) => setScoreMin(Number(e.target.value))}
            />
          </label>

          {error && <div className="error-text">{error}</div>}

          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button className="button" type="submit" disabled={loading}>
              {loading ? "Création…" : "Lancer le run"}
            </button>
            <button className="button" type="button" onClick={() => navigate("/leads")}>
              Annuler
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
