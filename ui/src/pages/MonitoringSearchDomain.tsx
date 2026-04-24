import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../lib/api";

type MonitorItem = {
  url: string;
  title?: string | null;
  registrable_domain?: string | null;
  domain?: string | null;
  http_status?: number | null;
  content_type?: string | null;
  risk_score?: number | null;
  crawl_id?: number | null;
  fetched_at?: string | null;
};

type MonitorStats = {
  pages: number;
  domains: number;
  crawls: number;
  with_text: number;
};

type MonitorResponse = {
  items: MonitorItem[];
  page: number;
  page_size: number;
  total: number;
  stats: MonitorStats;
};

type MonitorOptions = {
  domains: string[];
  crawl_ids: number[];
  http_statuses: number[];
};

type Filters = {
  q: string;
  domain: string[];
  crawlId: string[];
  httpStatus: string[];
  contentType: string;
  riskMin: string;
  riskMax: string;
  hasText: string;
  dateFrom: string;
  dateTo: string;
};

const emptyFilters: Filters = {
  q: "",
  domain: [],
  crawlId: [],
  httpStatus: [],
  contentType: "",
  riskMin: "",
  riskMax: "",
  hasText: "any",
  dateFrom: "",
  dateTo: "",
};

const EXECUTABLE_CONTENT_TYPES = new Set([
  "application/x-msdownload",
  "application/x-msdos-program",
  "application/x-msi",
  "application/x-ms-installer",
  "application/vnd.microsoft.portable-executable",
  "application/vnd.ms-cab-compressed",
  "application/x-apple-diskimage",
  "application/vnd.apple.installer+xml",
  "application/vnd.android.package-archive",
  "application/java-archive",
  "application/x-java-archive",
  "application/x-executable",
  "application/x-elf",
  "application/x-mach-binary",
  "text/x-shellscript",
  "application/x-sh",
  "application/x-bat",
]);

const isExecutableContentType = (value?: string | null) => {
  if (!value) return false;
  const normalized = value.split(";")[0].trim().toLowerCase();
  return EXECUTABLE_CONTENT_TYPES.has(normalized);
};

type MultiSelectProps = {
  label: string;
  options: string[];
  selected: string[];
  placeholder: string;
  emptyLabel: string;
  onChange: (next: string[]) => void;
  searchable?: boolean;
  searchPlaceholder?: string;
};

function MultiSelect({
  label,
  options,
  selected,
  placeholder,
  emptyLabel,
  onChange,
  searchable = false,
  searchPlaceholder = "Search...",
}: MultiSelectProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handle = (event: MouseEvent) => {
      if (!ref.current) return;
      if (!ref.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handle);
    return () => document.removeEventListener("mousedown", handle);
  }, []);

  useEffect(() => {
    if (!open) {
      setSearch("");
    }
  }, [open]);

  const normalizedSearch = search.trim().toLowerCase();
  const filteredOptions = normalizedSearch
    ? options.filter((option) => option.toLowerCase().includes(normalizedSearch))
    : options;

  const summary =
    selected.length === 0
      ? placeholder
      : selected.length <= 2
      ? selected.join(", ")
      : `${selected.length} selected`;

  return (
    <label className="field">
      <span>{label}</span>
      <div className={`multi-select ${open ? "open" : ""}`} ref={ref}>
        <button
          type="button"
          className="multi-select-trigger"
          onClick={() => setOpen((value) => !value)}
        >
          <span className="multi-select-summary">{summary}</span>
          <span className="multi-select-caret">{open ? "▲" : "▼"}</span>
        </button>
        {open ? (
          <div className="multi-select-menu">
            {searchable ? (
              <div className="multi-select-search">
                <input
                  className="input"
                  placeholder={searchPlaceholder}
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </div>
            ) : null}
            {filteredOptions.length === 0 ? (
              <div className="muted small">{emptyLabel}</div>
            ) : (
              filteredOptions.map((option) => (
                <label key={option} className="multi-select-option">
                  <input
                    type="checkbox"
                    checked={selected.includes(option)}
                    onChange={() => {
                      if (selected.includes(option)) {
                        onChange(selected.filter((value) => value !== option));
                      } else {
                        onChange([...selected, option]);
                      }
                    }}
                  />
                  <span>{option}</span>
                </label>
              ))
            )}
            {filteredOptions.length > 0 ? (
              <div className="multi-select-actions">
                <button
                  className="button secondary"
                  type="button"
                  onClick={() => onChange([])}
                >
                  Clear
                </button>
                <button className="button" type="button" onClick={() => setOpen(false)}>
                  Done
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </label>
  );
}

function MonitoringSearchDomain() {
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [appliedFilters, setAppliedFilters] = useState<Filters>(emptyFilters);
  const [sortBy, setSortBy] = useState("fetched_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [data, setData] = useState<MonitorResponse | null>(null);
  const [options, setOptions] = useState<MonitorOptions>({
    domains: [],
    crawl_ids: [],
    http_statuses: [],
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const queryString = useMemo(() => {
    const params = new URLSearchParams();
    if (appliedFilters.q.trim()) params.set("q", appliedFilters.q.trim());
    if (appliedFilters.domain.length > 0) params.set("domain", appliedFilters.domain.join(","));
    if (appliedFilters.crawlId.length > 0) {
      params.set("crawl_id", appliedFilters.crawlId.join(","));
    }
    if (appliedFilters.httpStatus.length > 0) {
      params.set("http_status", appliedFilters.httpStatus.join(","));
    }
    if (appliedFilters.contentType.trim()) {
      params.set("content_type", appliedFilters.contentType.trim());
    }
    if (appliedFilters.riskMin.trim()) params.set("risk_min", appliedFilters.riskMin.trim());
    if (appliedFilters.riskMax.trim()) params.set("risk_max", appliedFilters.riskMax.trim());
    if (appliedFilters.hasText !== "any") {
      params.set("has_text", appliedFilters.hasText === "yes" ? "true" : "false");
    }
    if (appliedFilters.dateFrom.trim()) {
      params.set("date_from", appliedFilters.dateFrom.trim());
    }
    if (appliedFilters.dateTo.trim()) {
      params.set("date_to", appliedFilters.dateTo.trim());
    }
    params.set("sort_by", sortBy);
    params.set("sort_dir", sortDir);
    params.set("page", String(page));
    params.set("page_size", String(pageSize));
    return params.toString();
  }, [appliedFilters, sortBy, sortDir, page, pageSize]);

  const loadData = () => {
    setLoading(true);
    setError(null);
    fetchJson<MonitorResponse>(`/api/monitor/pages?${queryString}`)
      .then((payload) => setData(payload))
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryString]);

  useEffect(() => {
    fetchJson<MonitorOptions>("/api/monitor/options")
      .then((payload) => setOptions(payload))
      .catch(() => null);
  }, []);

  const handleApply = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setAppliedFilters({ ...filters });
  };

  const handleReset = () => {
    setFilters(emptyFilters);
    setAppliedFilters(emptyFilters);
    setPage(1);
    setSortBy("fetched_at");
    setSortDir("desc");
  };

  const toggleSort = (next: string) => {
    if (sortBy === next) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortBy(next);
      setSortDir("desc");
    }
  };

  const totalPages = Math.max(1, data ? Math.ceil(data.total / data.page_size) : 1);

  return (
    <div className="stack">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="label">Pages</div>
          <div className="stat-value">{data?.stats.pages ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Domains</div>
          <div className="stat-value">{data?.stats.domains ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">Crawls</div>
          <div className="stat-value">{data?.stats.crawls ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="label">With Text</div>
          <div className="stat-value">{data?.stats.with_text ?? 0}</div>
        </div>
      </div>

      <form className="filter-grid" onSubmit={handleApply}>
        <label className="field">
          <span>Query</span>
          <input
            className="input"
            value={filters.q}
            onChange={(event) => setFilters({ ...filters, q: event.target.value })}
            placeholder="url, title, keyword"
          />
        </label>
        <MultiSelect
          label="Domain(s)"
          options={options.domains}
          selected={filters.domain}
          placeholder="Any domain"
          emptyLabel="No domains yet"
          searchable
          searchPlaceholder="Search domains"
          onChange={(next) => setFilters({ ...filters, domain: next })}
        />
        <MultiSelect
          label="Crawl ID(s)"
          options={options.crawl_ids.map((id) => String(id))}
          selected={filters.crawlId}
          placeholder="Any crawl"
          emptyLabel="No crawl IDs"
          onChange={(next) => setFilters({ ...filters, crawlId: next })}
        />
        <MultiSelect
          label="HTTP Status"
          options={options.http_statuses.map((status) => String(status))}
          selected={filters.httpStatus}
          placeholder="Any status"
          emptyLabel="No statuses"
          onChange={(next) => setFilters({ ...filters, httpStatus: next })}
        />
        <label className="field">
          <span>Content Type</span>
          <input
            className="input"
            value={filters.contentType}
            onChange={(event) => setFilters({ ...filters, contentType: event.target.value })}
            placeholder="text/html"
          />
        </label>
        <label className="field">
          <span>Risk Min</span>
          <input
            className="input"
            type="number"
            min={0}
            max={100}
            value={filters.riskMin}
            onChange={(event) => setFilters({ ...filters, riskMin: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Risk Max</span>
          <input
            className="input"
            type="number"
            min={0}
            max={100}
            value={filters.riskMax}
            onChange={(event) => setFilters({ ...filters, riskMax: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Has Text</span>
          <select
            className="input"
            value={filters.hasText}
            onChange={(event) => setFilters({ ...filters, hasText: event.target.value })}
          >
            <option value="any">Any</option>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>
        </label>
        <label className="field">
          <span>Date From</span>
          <input
            className="input"
            type="datetime-local"
            value={filters.dateFrom}
            onChange={(event) => setFilters({ ...filters, dateFrom: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Date To</span>
          <input
            className="input"
            type="datetime-local"
            value={filters.dateTo}
            onChange={(event) => setFilters({ ...filters, dateTo: event.target.value })}
          />
        </label>
        <div className="button-row">
          <button className="button" type="submit" disabled={loading}>
            {loading ? "Loading..." : "Apply Filters"}
          </button>
          <button className="button secondary" type="button" onClick={handleReset}>
            Reset
          </button>
        </div>
      </form>

      {error ? <div className="error-text">Error: {error}</div> : null}

      <div className="table-card">
        <div className="table-meta">
          <div className="muted small">
            Total: {data?.total ?? 0} | Page {page} / {totalPages}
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
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("fetched_at")}>
                    Fetched {sortBy === "fetched_at" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>URL</th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("domain")}>
                    Domain {sortBy === "domain" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("http_status")}>
                    Status {sortBy === "http_status" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>Type</th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("crawl_id")}>
                    Crawl ID {sortBy === "crawl_id" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("risk_score")}>
                    Risk {sortBy === "risk_score" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((item) => (
                <tr key={item.url}>
                  <td className="mono small">{item.fetched_at ?? "-"}</td>
                  <td>
                    <div className="table-url">
                      <div className="result-title">{item.title ?? item.url}</div>
                      {isExecutableContentType(item.content_type) ? (
                        <div className="mono small">{item.url}</div>
                      ) : (
                        <a
                          className="link small"
                          href={item.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {item.url}
                        </a>
                      )}
                      <Link className="link small" to={`/page?url=${encodeURIComponent(item.url)}`}>
                        View details
                      </Link>
                    </div>
                  </td>
                  <td className="mono small">{item.registrable_domain ?? item.domain ?? "-"}</td>
                  <td className="mono small">{item.http_status ?? "-"}</td>
                  <td className="mono small">{item.content_type ?? "-"}</td>
                  <td className="mono small">{item.crawl_id ?? "-"}</td>
                  <td className="mono small">{item.risk_score ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data?.items?.length === 0 ? (
          <div className="muted small">No results for the current filters.</div>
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

export default MonitoringSearchDomain;
