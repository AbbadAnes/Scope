import { FormEvent, useState } from "react";
import { apiBase, fetchJson } from "../lib/api";

type DomainResult = {
  registrable_domain: string;
  risk_score_domain?: number | null;
  pages_count?: number | null;
  last_seen_at?: string | null;
};

type SearchResponse = {
  items: DomainResult[];
  page: number;
  page_size: number;
  total: number;
};

function Domains() {
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResponse | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (q.trim()) {
      params.set("q", q.trim());
    }
    try {
      const payload = await fetchJson<SearchResponse>(`/api/search/domains?${params.toString()}`);
      setResults(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="panel">
      <h1>Search Domains</h1>
      <p className="muted">Explore registrable domains and aggregated risk.</p>
      <form className="form-row" onSubmit={handleSubmit}>
        <input
          className="input"
          placeholder="Domain or keyword"
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <button className="button" type="submit">Search</button>
      </form>
      <div className="card">
        <div className="muted">API: {apiBase}/api/search/domains?q={q}</div>
      </div>
      <div className="card">
        {loading ? <div className="muted">Searching...</div> : null}
        {error ? <div className="error-text">Error: {error}</div> : null}
        {!loading && !error && results?.items?.length === 0 ? (
          <div className="muted">No results yet.</div>
        ) : null}
        <div className="results">
          {(results?.items ?? []).map((item) => (
            <article key={item.registrable_domain} className="result">
              <div className="result-header">
                <div className="result-title">{item.registrable_domain}</div>
                <div className="badge">Risk {item.risk_score_domain ?? "-"}</div>
              </div>
              <div className="muted small">Pages: {item.pages_count ?? "-"}</div>
              <div className="muted small">Last seen: {item.last_seen_at ?? "-"}</div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

export default Domains;
