import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../lib/api";

type PublicationTotals = {
  publications: number;
  fetched: number;
  blocked: number;
  error: number;
};

type PublicationPage = {
  page: string;
  publications: number;
  last_fetched_at?: string | null;
};

type PublicationItem = {
  url: string;
  title?: string | null;
  fetched_at?: string | null;
  http_status?: number | null;
  registrable_domain?: string | null;
  domain?: string | null;
};

type XPublicationsResponse = {
  totals: PublicationTotals;
  pages: PublicationPage[];
  selected_page?: string | null;
  items: PublicationItem[];
  page: number;
  page_size: number;
  total: number;
};

const formatDate = (value?: string | null) => {
  if (!value) return "-";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString();
};

const formatPageLabel = (value: string) => (value === "unknown" ? "Unknown" : `@${value}`);

function MonitoringPagesX() {
  const [data, setData] = useState<XPublicationsResponse | null>(null);
  const [selectedPage, setSelectedPage] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const queryString = useMemo(() => {
    const params = new URLSearchParams();
    params.set("page", String(page));
    params.set("page_size", String(pageSize));
    if (selectedPage) {
      params.set("page_handle", selectedPage);
    }
    return params.toString();
  }, [page, pageSize, selectedPage]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchJson<XPublicationsResponse>(`/api/monitor/x-publications?${queryString}`)
      .then((payload) => {
        if (!active) return;
        setData(payload);
        setError(null);
      })
      .catch((err: Error) => {
        if (!active) return;
        setError(err.message);
      })
      .finally(() => {
        if (!active) return;
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [queryString]);

  const activePage = selectedPage ?? data?.selected_page ?? null;
  const totalPages = Math.max(1, data ? Math.ceil(data.total / data.page_size) : 1);
  const activeLabel = activePage ? formatPageLabel(activePage) : "";

  return (
    <div className="stack">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="label">Publications (X)</div>
          <div className="stat-value">{data?.totals.publications ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Fetched</div>
          <div className="stat-value">{data?.totals.fetched ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Blocked</div>
          <div className="stat-value">{data?.totals.blocked ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Error</div>
          <div className="stat-value">{data?.totals.error ?? 0}</div>
        </div>
      </div>

      {error ? <div className="error-text">Error: {error}</div> : null}

      <div className="carousel">
        <div className="table-meta">
          <div className="muted small">Pages X: {data?.pages.length ?? 0}</div>
          {loading ? <div className="spinner" /> : null}
        </div>
        {data?.pages?.length ? (
          <div className="carousel-track">
            {data.pages.map((item) => (
              <button
                key={item.page}
                type="button"
                className={`carousel-card${activePage === item.page ? " active" : ""}`}
                onClick={() => {
                  setSelectedPage(item.page);
                  setPage(1);
                }}
              >
                <div className="carousel-title">{formatPageLabel(item.page)}</div>
                <div className="carousel-meta">{item.publications} publications</div>
                <div className="carousel-meta">Derniere: {formatDate(item.last_fetched_at)}</div>
              </button>
            ))}
          </div>
        ) : (
          <div className="muted small">Aucune page X detectee.</div>
        )}
      </div>

      <div className="table-card">
        <div className="table-meta">
          <div className="muted small">
            Publications {activeLabel}: {data?.total ?? 0} | Page {page} / {totalPages}
          </div>
          <label className="field">
            <span>Page size</span>
            <select
              className="input"
              value={pageSize}
              onChange={(event) => {
                setPageSize(Number(event.target.value));
                setPage(1);
              }}
            >
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </label>
        </div>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Fetched</th>
                <th>Publication</th>
                <th>Status</th>
                <th>Domain</th>
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((item) => (
                <tr key={item.url}>
                  <td className="mono small">{formatDate(item.fetched_at)}</td>
                  <td>
                    <div className="table-url">
                      <div className="result-title">{item.title ?? item.url}</div>
                      <a className="link small" href={item.url} target="_blank" rel="noreferrer">
                        {item.url}
                      </a>
                      <Link className="link small" to={`/page?url=${encodeURIComponent(item.url)}`}>
                        View details
                      </Link>
                    </div>
                  </td>
                  <td className="mono small">{item.http_status ?? "-"}</td>
                  <td className="mono small">{item.registrable_domain ?? item.domain ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data?.items?.length === 0 ? (
          <div className="muted small">Aucune publication pour la page selectionnee.</div>
        ) : null}
        <div className="pager">
          <button
            className="button secondary"
            type="button"
            onClick={() => setPage(Math.max(1, page - 1))}
            disabled={page <= 1}
          >
            Prev
          </button>
          <button
            className="button secondary"
            type="button"
            onClick={() => setPage(Math.min(totalPages, page + 1))}
            disabled={page >= totalPages}
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

export default MonitoringPagesX;
