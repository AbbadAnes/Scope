import { useEffect, useState } from "react";
import { fetchJson } from "../lib/api";

type CoverageResponse = {
  coverage_internal: Record<string, unknown>;
  coverage_reference: Record<string, unknown>;
  coverage_estimated: Record<string, unknown>;
};

function Coverage() {
  const [data, setData] = useState<CoverageResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchJson<CoverageResponse>("/api/stats/coverage")
      .then((payload) => setData(payload))
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <section className="panel">
      <h1>Coverage</h1>
      <p className="muted">Track internal, reference, and estimated coverage.</p>
      {error ? <div className="card error">Error: {error}</div> : null}
      <div className="card">
        <pre className="mono small">
          {data ? JSON.stringify(data, null, 2) : "Loading coverage stats..."}
        </pre>
      </div>
    </section>
  );
}

export default Coverage;
