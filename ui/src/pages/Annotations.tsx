import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiBase, fetchJson } from "../lib/api";

type AnnotationItem = {
  page_id?: number | null;
  url: string;
  title?: string | null;
  text?: string | null;
  ocr_text?: string | null;
  registrable_domain?: string | null;
  domain?: string | null;
  crawl_id?: number | null;
  risk_score?: number | null;
  fetched_at?: string | null;
  annotation_label?: string | null;
  annotation_comment?: string | null;
  annotation_verified?: boolean | null;
  annotation_created_at?: string | null;
};

type AnnotationsResponse = {
  items: AnnotationItem[];
  page: number;
  page_size: number;
  total: number;
};

type AnnotationsOptions = {
  domains: string[];
  crawl_ids: number[];
  annotation_labels: string[];
  annotation_categories: string[];
  annotation_ai_configured: boolean;
  annotation_ai_model_key?: string | null;
  annotation_ai_model_label?: string | null;
};

type SaveAnnotationResponse = {
  status: string;
  url: string;
  label: string;
  comment?: string | null;
  verified?: boolean;
  created_at?: string | null;
};

type SuggestAnnotationResponse = {
  status: string;
  url: string;
  category: string;
  explanation: string;
  model: string;
  model_key?: string | null;
  model_label?: string | null;
};

type VerifyAnnotationResponse = {
  status: string;
  url: string;
  verified: boolean;
  created_at?: string | null;
};

type CsvImportError = {
  row: number;
  page_id?: number | null;
  message: string;
};

type CsvImportResponse = {
  status: string;
  received: number;
  imported: number;
  failed: number;
  errors: CsvImportError[];
};

type AnnotationDraft = {
  label: string;
  comment: string;
};

type Filters = {
  q: string;
  domain: string[];
  crawlId: string[];
  annotationLabel: string[];
  riskMin: string;
  riskMax: string;
  hasText: string;
  hasOcr: string;
  dateFrom: string;
  dateTo: string;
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
  optionLabel?: (value: string) => string;
};

const BADGE_TONES = ["alert-high", "alert-info", "alert-medium"];

const emptyFilters: Filters = {
  q: "",
  domain: [],
  crawlId: [],
  annotationLabel: [],
  riskMin: "",
  riskMax: "",
  hasText: "any",
  hasOcr: "any",
  dateFrom: "",
  dateTo: "",
};

function normalizeAnnotationValue(value?: string | null): string {
  return (value ?? "")
    .trim()
    .toLowerCase()
    .replace(/[^\p{Letter}\p{Number}_]+/gu, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
}

function toPreview(value?: string | null, maxLength = 220): string {
  const normalized = (value ?? "").replace(/\s+/g, " ").trim();
  if (!normalized) {
    return "-";
  }
  return normalized.length <= maxLength ? normalized : `${normalized.slice(0, maxLength)}...`;
}

function annotationLabelText(value?: string | null): string {
  if (value === "none") {
    return "Non annoté";
  }
  const normalized = (value ?? "").replace(/[_-]+/g, " ").trim();
  if (!normalized) {
    return "Non annoté";
  }
  return normalized.charAt(0).toUpperCase() + normalized.slice(1);
}

function resolveAnnotationCategory(
  value: string | null | undefined,
  categories: string[]
): string | null {
  const normalized = normalizeAnnotationValue(value);
  if (!normalized) {
    return null;
  }
  return (
    categories.find((category) => normalizeAnnotationValue(category) === normalized) ??
    (value?.trim() || null)
  );
}

function defaultAnnotationCategory(categories: string[]): string {
  const unknown = resolveAnnotationCategory("unknown", categories);
  if (unknown) {
    return unknown;
  }
  return categories[0] ?? "";
}

function buildDraftFromItem(item: AnnotationItem, categories: string[]): AnnotationDraft {
  return {
    label: resolveAnnotationCategory(item.annotation_label, categories) ?? defaultAnnotationCategory(categories),
    comment: item.annotation_comment ?? "",
  };
}

function annotationBadgeClass(value: string | null | undefined, categories: string[]): string {
  const normalized = normalizeAnnotationValue(value);
  if (!normalized) {
    return "badge";
  }
  const index = categories.findIndex(
    (category) => normalizeAnnotationValue(category) === normalized
  );
  if (index < 0) {
    return "badge";
  }
  return `badge ${BADGE_TONES[index % BADGE_TONES.length]}`;
}

function buildCategoryOptions(categories: string[], ...extraValues: Array<string | null | undefined>): string[] {
  const values = [...categories];
  for (const extraValue of extraValues) {
    const resolved = extraValue?.trim();
    if (!resolved || values.includes(resolved)) {
      continue;
    }
    values.push(resolved);
  }
  return values;
}

function MultiSelect({
  label,
  options,
  selected,
  placeholder,
  emptyLabel,
  onChange,
  searchable = false,
  searchPlaceholder = "Search...",
  optionLabel,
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
    ? options.filter((option) => {
        const candidate = optionLabel ? optionLabel(option) : option;
        return candidate.toLowerCase().includes(normalizedSearch);
      })
    : options;

  const summary =
    selected.length === 0
      ? placeholder
      : selected.length <= 2
      ? selected.map((item) => (optionLabel ? optionLabel(item) : item)).join(", ")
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
                  <span>{optionLabel ? optionLabel(option) : option}</span>
                </label>
              ))
            )}
            {filteredOptions.length > 0 ? (
              <div className="multi-select-actions">
                <button className="button secondary" type="button" onClick={() => onChange([])}>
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

function Annotations() {
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [appliedFilters, setAppliedFilters] = useState<Filters>(emptyFilters);
  const [sortBy, setSortBy] = useState("fetched_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<AnnotationsResponse | null>(null);
  const [options, setOptions] = useState<AnnotationsOptions>({
    domains: [],
    crawl_ids: [],
    annotation_labels: [],
    annotation_categories: [],
    annotation_ai_configured: false,
  });
  const [drafts, setDrafts] = useState<Record<string, AnnotationDraft>>({});
  const [savingByUrl, setSavingByUrl] = useState<Record<string, boolean>>({});
  const [savingVerifyByUrl, setSavingVerifyByUrl] = useState<Record<string, boolean>>({});
  const [suggestingByUrl, setSuggestingByUrl] = useState<Record<string, boolean>>({});
  const [messageByUrl, setMessageByUrl] = useState<Record<string, string | null>>({});
  const [exportingCsv, setExportingCsv] = useState(false);
  const [importingCsv, setImportingCsv] = useState(false);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [csvMessage, setCsvMessage] = useState<string | null>(null);
  const [csvError, setCsvError] = useState<string | null>(null);
  const [csvImportErrors, setCsvImportErrors] = useState<CsvImportError[]>([]);

  const filterQueryString = useMemo(() => {
    const params = new URLSearchParams();
    if (appliedFilters.q.trim()) params.set("q", appliedFilters.q.trim());
    if (appliedFilters.domain.length > 0) params.set("domain", appliedFilters.domain.join(","));
    if (appliedFilters.crawlId.length > 0) {
      params.set("crawl_id", appliedFilters.crawlId.join(","));
    }
    if (appliedFilters.annotationLabel.length > 0) {
      params.set("annotation_label", appliedFilters.annotationLabel.join(","));
    }
    if (appliedFilters.riskMin.trim()) params.set("risk_min", appliedFilters.riskMin.trim());
    if (appliedFilters.riskMax.trim()) params.set("risk_max", appliedFilters.riskMax.trim());
    if (appliedFilters.hasText !== "any") {
      params.set("has_text", appliedFilters.hasText === "yes" ? "true" : "false");
    }
    if (appliedFilters.hasOcr !== "any") {
      params.set("has_ocr", appliedFilters.hasOcr === "yes" ? "true" : "false");
    }
    if (appliedFilters.dateFrom.trim()) params.set("date_from", appliedFilters.dateFrom.trim());
    if (appliedFilters.dateTo.trim()) params.set("date_to", appliedFilters.dateTo.trim());
    params.set("sort_by", sortBy);
    params.set("sort_dir", sortDir);
    return params.toString();
  }, [appliedFilters, sortBy, sortDir]);

  const queryString = useMemo(() => {
    const params = new URLSearchParams(filterQueryString);
    params.set("page", String(page));
    params.set("page_size", String(pageSize));
    return params.toString();
  }, [filterQueryString, page, pageSize]);

  const apiPath = `/api/annotations/pages?${queryString}`;
  const apiUrl = apiBase ? `${apiBase}${apiPath}` : apiPath;

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchJson<AnnotationsResponse>(apiPath);
      setData(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryString]);

  useEffect(() => {
    fetchJson<AnnotationsOptions>("/api/annotations/options")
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
    setSortBy("fetched_at");
    setSortDir("desc");
    setPage(1);
  };

  const toggleSort = (next: string) => {
    if (sortBy === next) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortBy(next);
      setSortDir("desc");
    }
  };

  const getDraft = (item: AnnotationItem): AnnotationDraft =>
    drafts[item.url]
      ? {
          label:
            drafts[item.url]?.label || buildDraftFromItem(item, options.annotation_categories).label,
          comment: drafts[item.url]?.comment ?? "",
        }
      : buildDraftFromItem(item, options.annotation_categories);

  const handleSave = async (item: AnnotationItem) => {
    const draft = getDraft(item);
    if (!draft.label) {
      setMessageByUrl((previous) => ({
        ...previous,
        [item.url]: "Erreur: aucune catégorie configurée.",
      }));
      return;
    }
    setSavingByUrl((previous) => ({ ...previous, [item.url]: true }));
    setMessageByUrl((previous) => ({ ...previous, [item.url]: null }));
    try {
      const payload = await fetchJson<SaveAnnotationResponse>("/api/annotations/page", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: item.url,
          label: draft.label,
          comment: draft.comment.trim() || null,
          verified: false,
        }),
      });
      setDrafts((previous) => ({
        ...previous,
        [item.url]: {
          label: payload.label,
          comment: payload.comment ?? "",
        },
      }));
      setMessageByUrl((previous) => ({ ...previous, [item.url]: "Annotation enregistrée." }));
      await loadData();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      setMessageByUrl((previous) => ({ ...previous, [item.url]: `Erreur: ${message}` }));
    } finally {
      setSavingByUrl((previous) => ({ ...previous, [item.url]: false }));
    }
  };

  const handleSuggest = async (item: AnnotationItem) => {
    setSuggestingByUrl((previous) => ({ ...previous, [item.url]: true }));
    setMessageByUrl((previous) => ({ ...previous, [item.url]: null }));
    try {
      const payload = await fetchJson<SuggestAnnotationResponse>("/api/annotations/suggest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: item.url }),
      });
      setDrafts((previous) => ({
        ...previous,
        [item.url]: {
          label: payload.category,
          comment: payload.explanation,
        },
      }));
      setMessageByUrl((previous) => ({
        ...previous,
        [item.url]: `Suggestion ${payload.model_label || "LLM"} chargée (${payload.model}).`,
      }));
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      setMessageByUrl((previous) => ({ ...previous, [item.url]: `Erreur: ${message}` }));
    } finally {
      setSuggestingByUrl((previous) => ({ ...previous, [item.url]: false }));
    }
  };

  const handleVerifyToggle = async (item: AnnotationItem, verified: boolean) => {
    if (!item.annotation_label) {
      return;
    }
    setSavingVerifyByUrl((previous) => ({ ...previous, [item.url]: true }));
    setMessageByUrl((previous) => ({ ...previous, [item.url]: null }));
    try {
      await fetchJson<VerifyAnnotationResponse>("/api/annotations/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: item.url,
          verified,
        }),
      });
      setMessageByUrl((previous) => ({ ...previous, [item.url]: "Statut vérifié mis à jour." }));
      await loadData();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      setMessageByUrl((previous) => ({ ...previous, [item.url]: `Erreur: ${message}` }));
    } finally {
      setSavingVerifyByUrl((previous) => ({ ...previous, [item.url]: false }));
    }
  };

  const handleExportCsv = () => {
    setExportingCsv(true);
    setCsvError(null);
    setCsvMessage(null);
    setCsvImportErrors([]);
    try {
      const path = `/api/annotations/export?${filterQueryString}`;
      const url = apiBase ? `${apiBase}${path}` : path;
      const link = document.createElement("a");
      link.href = url;
      link.download = "annotations.csv";
      link.rel = "noreferrer";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setCsvMessage("Export lance. Le telechargement doit demarrer.");
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      setCsvError(message);
    } finally {
      setExportingCsv(false);
    }
  };

  const handleImportCsv = async () => {
    if (!csvFile) {
      setCsvError("Veuillez choisir un fichier CSV.");
      return;
    }
    setImportingCsv(true);
    setCsvError(null);
    setCsvMessage(null);
    setCsvImportErrors([]);
    try {
      const csvContent = await csvFile.text();
      const payload = await fetchJson<CsvImportResponse>("/api/annotations/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv_content: csvContent }),
      });
      setCsvImportErrors(payload.errors ?? []);
      setCsvMessage(
        `Import terminé: ${payload.imported}/${payload.received} ligne(s) appliquée(s).`
      );
      if (payload.failed > 0) {
        setCsvError(`${payload.failed} ligne(s) en erreur.`);
      }
      await loadData();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unknown error";
      setCsvError(message);
    } finally {
      setImportingCsv(false);
    }
  };

  const totalPages = Math.max(1, data ? Math.ceil(data.total / data.page_size) : 1);

  return (
    <section className="panel">
      <h1>Annotations</h1>
      <p className="muted">
        Filtres, tri et annotation des pages selon le meme principe que Monitoring.
      </p>

      <form className="filter-grid" onSubmit={handleApply}>
        <label className="field">
          <span>Query</span>
          <input
            className="input"
            value={filters.q}
            onChange={(event) => setFilters({ ...filters, q: event.target.value })}
            placeholder="url, title, text, ocr"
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
          label="Annotation(s)"
          options={options.annotation_labels}
          selected={filters.annotationLabel}
          placeholder="Any label"
          emptyLabel="No labels"
          optionLabel={annotationLabelText}
          onChange={(next) => setFilters({ ...filters, annotationLabel: next })}
        />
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
          <span>Has OCR</span>
          <select
            className="input"
            value={filters.hasOcr}
            onChange={(event) => setFilters({ ...filters, hasOcr: event.target.value })}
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
          <button
            className="button secondary"
            type="button"
            onClick={() => void handleExportCsv()}
            disabled={exportingCsv}
          >
            {exportingCsv ? "Export..." : "Exporter CSV"}
          </button>
        </div>
      </form>

      <div className="card">
        <div className="label">Import CSV</div>
        <div className="button-row">
          <input
            className="input"
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => setCsvFile(event.target.files?.[0] ?? null)}
          />
          <button
            className="button"
            type="button"
            onClick={() => void handleImportCsv()}
            disabled={!csvFile || importingCsv}
          >
            {importingCsv ? "Import..." : "Importer et appliquer"}
          </button>
        </div>
        <div className="small muted">
          Colonnes requises: `page_id` et `annotation`. Colonne optionnelle: `commentaire`.
          L’annotation doit correspondre à une catégorie active dans les settings.
        </div>
        {csvMessage ? <div className="success small">{csvMessage}</div> : null}
        {csvError ? <div className="error-text small">{csvError}</div> : null}
        {csvImportErrors.length > 0 ? (
          <div className="small muted">
            {csvImportErrors.slice(0, 10).map((entry) => (
              <div key={`${entry.row}-${entry.page_id ?? "x"}-${entry.message}`}>
                Ligne {entry.row}
                {entry.page_id ? ` (page_id ${entry.page_id})` : ""}: {entry.message}
              </div>
            ))}
            {csvImportErrors.length > 10 ? (
              <div>...{csvImportErrors.length - 10} erreur(s) supplémentaire(s).</div>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="card">
        <div className="label">API</div>
        <div className="mono small">{apiUrl}</div>
      </div>

      <div className="card">
        <div className="label">LLM</div>
        <div className="muted small">
          {options.annotation_ai_configured
            ? `Le bouton LLM utilise ${options.annotation_ai_model_label || "le modèle actif"} pour pré-remplir la catégorie et une courte justification à partir du texte + OCR.`
            : "Configurez un profil dans Settings > LLM pour activer la catégorisation assistée."}
        </div>
      </div>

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
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("page_id")}>
                    Page ID {sortBy === "page_id" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("url")}>
                    URL {sortBy === "url" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" className="sort" onClick={() => toggleSort("domain")}>
                    Domain {sortBy === "domain" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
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
                <th>
                  <button
                    type="button"
                    className="sort"
                    onClick={() => toggleSort("annotation_label")}
                  >
                    Annotation {sortBy === "annotation_label" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button
                    type="button"
                    className="sort"
                    onClick={() => toggleSort("annotation_verified")}
                  >
                    Vérifié{" "}
                    {sortBy === "annotation_verified" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>Text</th>
                <th>OCR</th>
                <th>Annoter</th>
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((item) => {
                const draft = getDraft(item);
                const rowCategories = buildCategoryOptions(
                  options.annotation_categories,
                  item.annotation_label,
                  draft.label
                );
                const rowMessage = messageByUrl[item.url];
                const isSaving = savingByUrl[item.url] ?? false;
                const isSavingVerify = savingVerifyByUrl[item.url] ?? false;
                const isSuggesting = suggestingByUrl[item.url] ?? false;
                const hasAnnotation = Boolean(item.annotation_label);
                return (
                  <tr key={item.url}>
                    <td className="mono small">{item.fetched_at ?? "-"}</td>
                    <td className="mono small">{item.page_id ?? "-"}</td>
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
                    <td className="mono small">{item.registrable_domain ?? item.domain ?? "-"}</td>
                    <td className="mono small">{item.crawl_id ?? "-"}</td>
                    <td className="mono small">{item.risk_score ?? "-"}</td>
                    <td>
                      <div className="stack">
                        <div className={annotationBadgeClass(item.annotation_label, options.annotation_categories)}>
                          {annotationLabelText(item.annotation_label)}
                        </div>
                        <div className="small muted">{item.annotation_comment ?? "No comment"}</div>
                        <div className="small muted mono">
                          {item.annotation_created_at ?? "-"}
                        </div>
                        <button
                          type="button"
                          className="sort"
                          onClick={() => toggleSort("annotation_created_at")}
                        >
                          Sort by date{" "}
                          {sortBy === "annotation_created_at" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                        </button>
                      </div>
                    </td>
                    <td>
                      <label className="checkbox-item" style={{ minWidth: 130 }}>
                        <input
                          type="checkbox"
                          checked={Boolean(item.annotation_verified)}
                          disabled={!hasAnnotation || isSavingVerify}
                          onChange={(event) =>
                            void handleVerifyToggle(item, event.target.checked)
                          }
                        />
                        <span>{item.annotation_verified ? "Oui" : "Non"}</span>
                      </label>
                    </td>
                    <td>
                      <div className="small" style={{ maxWidth: 340 }}>
                        {toPreview(item.text)}
                      </div>
                    </td>
                    <td>
                      <div className="small" style={{ maxWidth: 340 }}>
                        {toPreview(item.ocr_text)}
                      </div>
                    </td>
                    <td>
                      <div className="stack" style={{ minWidth: 240 }}>
                        <select
                          className="input"
                          value={draft.label}
                          onChange={(event) =>
                            setDrafts((previous) => ({
                              ...previous,
                              [item.url]: {
                                ...draft,
                                label: event.target.value,
                              },
                            }))
                          }
                        >
                          {rowCategories.length === 0 ? (
                            <option value="">Aucune catégorie</option>
                          ) : null}
                          {rowCategories.map((category) => (
                            <option key={category} value={category}>
                              {annotationLabelText(category)}
                            </option>
                          ))}
                        </select>
                        <textarea
                          className="input"
                          rows={3}
                          placeholder="Commentaire analyste ou explication LLM"
                          value={draft.comment}
                          onChange={(event) =>
                            setDrafts((previous) => ({
                              ...previous,
                              [item.url]: {
                                ...draft,
                                comment: event.target.value,
                              },
                            }))
                          }
                        />
                        <button
                          className="button"
                          type="button"
                          onClick={() => void handleSuggest(item)}
                          disabled={!options.annotation_ai_configured || isSuggesting}
                        >
                          {isSuggesting ? "LLM..." : "Catégoriser LLM"}
                        </button>
                        <button
                          className="button secondary"
                          type="button"
                          onClick={() => void handleSave(item)}
                          disabled={isSaving}
                        >
                          {isSaving ? "Saving..." : "Enregistrer"}
                        </button>
                        {rowMessage ? (
                          <div
                            className={
                              rowMessage.startsWith("Erreur:") ? "error-text small" : "success small"
                            }
                          >
                            {rowMessage}
                          </div>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {loading ? <div className="muted small">Loading pages...</div> : null}
        {!loading && (data?.items?.length ?? 0) === 0 ? (
          <div className="muted small">No pages available for the current filters.</div>
        ) : null}

        <div className="pager">
          <button
            className="button secondary"
            type="button"
            onClick={() => setPage(Math.max(1, page - 1))}
            disabled={page <= 1 || loading}
          >
            Prev
          </button>
          <button
            className="button secondary"
            type="button"
            onClick={() => setPage(Math.min(totalPages, page + 1))}
            disabled={page >= totalPages || loading}
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}

export default Annotations;
