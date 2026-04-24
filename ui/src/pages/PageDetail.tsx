import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiBase, fetchJson } from "../lib/api";

type PageDetailResponse = {
  url: string;
  final_url?: string | null;
  title?: string | null;
  text?: string | null;
  ocr_text?: string | null;
  lang?: string | null;
  risk_score?: number | null;
  risk_reasons?: string[];
  redirect_chain?: string[];
  out_links?: string[];
  crawl_id?: number | null;
};

function PageDetail() {
  const [params] = useSearchParams();
  const url = params.get("url") ?? "";
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<PageDetailResponse | null>(null);

  const apiPath = useMemo(() => {
    if (!url) {
      return "";
    }
    return `/api/page?url=${encodeURIComponent(url)}`;
  }, [url]);

  const apiUrl = useMemo(() => {
    if (!apiPath) {
      return "";
    }
    return apiBase ? `${apiBase}${apiPath}` : apiPath;
  }, [apiPath]);

  useEffect(() => {
    if (!url) {
      setDetail(null);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    fetchJson<PageDetailResponse>(apiPath)
      .then((payload) => {
        setDetail(payload);
      })
      .catch((err) => {
        setDetail(null);
        setError(err instanceof Error ? err.message : "Unknown error");
      })
      .finally(() => setLoading(false));
  }, [url, apiPath]);

  const ocrTextValue = (detail?.ocr_text ?? "").trim();
  const extractedTextValue = (detail?.text ?? "").trim();
  const riskReasons = detail?.risk_reasons ?? [];
  const outLinks = detail?.out_links ?? [];

  return (
    <section className="panel">
      <h1>Page Detail</h1>
      <p className="muted">Inspect a specific URL and its risk reasons.</p>
      <div className="card">
        <div className="label">URL</div>
        {url ? (
          <a className="link mono" href={url} target="_blank" rel="noreferrer">
            {url}
          </a>
        ) : (
          <div className="mono">(none)</div>
        )}
      </div>
      <div className="card">
        <div className="label">API</div>
        <div className="mono small">{apiUrl || "(none)"}</div>
      </div>

      {loading ? (
        <div className="card">
          <div className="muted">Loading page details...</div>
        </div>
      ) : null}

      {error ? (
        <div className="card error">
          <div className="error-text">Error: {error}</div>
        </div>
      ) : null}

      {!loading && !error && detail ? (
        <>
          <div className="card">
            <div className="label">Metadata</div>
            <div className="muted small">Title: {detail.title ?? "-"}</div>
            <div className="muted small">Final URL: {detail.final_url ?? "-"}</div>
            <div className="muted small">Lang: {detail.lang ?? "-"}</div>
            <div className="muted small">Risk score: {detail.risk_score ?? "-"}</div>
            <div className="muted small">Crawl ID: {detail.crawl_id ?? "-"}</div>
          </div>

          <div className="card">
            <div className="label">Extracted Text</div>
            <pre className="detail-pre mono small">
              {extractedTextValue || "No extracted text available."}
            </pre>
          </div>

          <div className="card">
            <div className="label">OCR Text</div>
            <pre className="detail-pre mono small">
              {ocrTextValue || "No OCR text available."}
            </pre>
          </div>

          <div className="card">
            <div className="label">Risk Reasons</div>
            {riskReasons.length ? (
              <div className="results">
                {riskReasons.map((reason, index) => (
                  <div key={`${reason}-${index}`} className="result mono small">
                    {reason}
                  </div>
                ))}
              </div>
            ) : (
              <div className="muted">No risk reasons.</div>
            )}
          </div>

          <div className="card">
            <div className="label">Out Links</div>
            {outLinks.length ? (
              <div className="results">
                {outLinks.map((link, index) => (
                  <a
                    key={`${link}-${index}`}
                    className="link mono small"
                    href={link}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {link}
                  </a>
                ))}
              </div>
            ) : (
              <div className="muted">No out links.</div>
            )}
          </div>
        </>
      ) : null}

      {!loading && !error && !detail && url ? (
        <div className="card">
          <div className="muted">No detail found for this URL.</div>
        </div>
      ) : null}

      {!url ? (
        <div className="card">
          <div className="muted">Provide a `url` query parameter to load details.</div>
        </div>
      ) : null}
      <div className="card">
        <div className="muted small">
          Example: <span className="mono">/page?url=https%3A%2F%2Fexample.com</span>
        </div>
      </div>
    </section>
  );
}

export default PageDetail;
