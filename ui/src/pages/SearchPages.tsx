import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiBase, fetchJson } from "../lib/api";

type PageResult = {
  url: string;
  title?: string | null;
  text?: string | null;
  ocr_text?: string | null;
  lang?: string | null;
  snippet?: string | null;
  risk_score?: number | null;
  registrable_domain?: string | null;
  fetched_at?: string | null;
};

type SearchResponse = {
  items: PageResult[];
  page: number;
  page_size: number;
  total: number;
};

type CoverageResponse = {
  coverage_internal: {
    indexed_urls?: number;
  };
};

function SearchPages() {
  const [q, setQ] = useState("");
  const [riskMin, setRiskMin] = useState(50);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [durationMs, setDurationMs] = useState<number | null>(null);
  const [indexedUrls, setIndexedUrls] = useState<number | null>(null);
  const apiParams = new URLSearchParams();
  if (q.trim()) {
    apiParams.set("q", q.trim());
  }
  apiParams.set("risk_min", String(riskMin));
  const apiPath = `/api/search/pages?${apiParams.toString()}`;
  const apiUrl = apiBase ? `${apiBase}${apiPath}` : apiPath;

  useEffect(() => {
    fetchJson<CoverageResponse>("/api/stats/coverage")
      .then((payload) => setIndexedUrls(payload.coverage_internal.indexed_urls ?? null))
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (results === null) {
      const params = new URLSearchParams();
      params.set("risk_min", String(riskMin));
      const start = performance.now();
      fetchJson<SearchResponse>(`/api/search/pages?${params.toString()}`)
        .then((payload) => {
          setResults(payload);
          const end = performance.now();
          setDurationMs(Math.round(end - start));
        })
        .catch(() => null);
    }
  }, [results, riskMin]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (q.trim()) {
      params.set("q", q.trim());
    }
    params.set("risk_min", String(riskMin));
    try {
      const start = performance.now();
      const payload = await fetchJson<SearchResponse>(`/api/search/pages?${params.toString()}`);
      const end = performance.now();
      setDurationMs(Math.round(end - start));
      setResults(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="panel">
      <h1>Search Pages</h1>
      <p className="muted">Search suspect pages and filter by risk.</p>
      <form className="form-row" onSubmit={handleSubmit}>
        <input
          className="input"
          placeholder="Query (brand, keyword, domain)"
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <label className="field">
          <span>Risk min</span>
          <input
            className="input"
            type="number"
            min={0}
            max={100}
            value={riskMin}
            onChange={(event) => setRiskMin(Number(event.target.value))}
          />
        </label>
        <button className="button" type="submit">Search</button>
      </form>
      <div className="card">
        <div className="muted">API: {apiUrl}</div>
      </div>
      <div className="card">
        {loading ? <div className="muted">Searching...</div> : null}
        {error ? <div className="error-text">Error: {error}</div> : null}
        {!loading && !error && results?.items?.length === 0 ? (
          <div className="muted">No results yet.</div>
        ) : null}
        {results ? (
          <div className="muted small">
            Matches: {results.total} | Dataset: {indexedUrls ?? "-"} | Search time: {durationMs ?? "-"} ms
          </div>
        ) : null}
        <div className="results">
          {(results?.items ?? []).map((item) => {
            const textValue = (item.text ?? "").trim();
            const ocrValue = (item.ocr_text ?? "").trim();
            return (
              <article key={item.url} className="result">
                <div className="result-header">
                  <div>
                    <div className="result-title">
                      <a className="link" href={item.url} target="_blank" rel="noreferrer">
                        {item.title ?? item.url}
                      </a>
                    </div>
                    <a className="link small" href={item.url} target="_blank" rel="noreferrer">
                      {item.url}
                    </a>
                    <div className="muted small">{item.registrable_domain ?? "unknown domain"}</div>
                  </div>
                  <div className="badge">Risk {item.risk_score ?? "-"}</div>
                </div>
                <div className="label">Contenu extrait</div>
                <div className="muted small">Title: {item.title ?? "-"}</div>
                <div className="muted small">Lang: {item.lang ?? "-"}</div>
                <div className="muted">Snippet: {item.snippet ?? "No snippet available."}</div>
                <div className="muted">
                  Text: {textValue || "No extracted text available."}
                </div>
                <div className="muted">
                  Text (OCR): {ocrValue || "No OCR text available."}
                </div>
                <Link className="link" to={`/page?url=${encodeURIComponent(item.url)}`}>
                  View details
                </Link>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export default SearchPages;
