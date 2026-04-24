const envBase = import.meta.env.VITE_API_BASE;
const adminToken = (import.meta.env.VITE_ADMIN_API_TOKEN ?? "").trim();
const internalToken = (import.meta.env.VITE_INTERNAL_API_TOKEN ?? "").trim();

export const apiBase = envBase && envBase.trim().length > 0 ? envBase : "";

const ADMIN_PREFIX = "/api/admin/";
const INTERNAL_PREFIX = "/api/internal/";

function toPath(input: string): string {
  try {
    return new URL(input, window.location.origin).pathname;
  } catch {
    return input;
  }
}

function mergeHeaders(
  inputHeaders?: HeadersInit,
  extraHeaderName?: string,
  extraHeaderValue?: string
): Headers {
  const headers = new Headers(inputHeaders ?? {});
  if (extraHeaderName && extraHeaderValue && !headers.has(extraHeaderName)) {
    headers.set(extraHeaderName, extraHeaderValue);
  }
  return headers;
}

function withAuthHeaders(pathOrUrl: string, init?: RequestInit): RequestInit | undefined {
  const path = toPath(pathOrUrl);
  if (path.startsWith(ADMIN_PREFIX) && adminToken) {
    return { ...init, headers: mergeHeaders(init?.headers, "X-Admin-Token", adminToken) };
  }
  if (path.startsWith(INTERNAL_PREFIX) && internalToken) {
    return { ...init, headers: mergeHeaders(init?.headers, "X-Internal-Token", internalToken) };
  }
  return init;
}

let fetchPatched = false;

export function patchGlobalFetchAuth(): void {
  if (fetchPatched || typeof window === "undefined") {
    return;
  }

  const originalFetch = window.fetch.bind(window);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    if (input instanceof Request) {
      const requestHeaders = mergeHeaders(input.headers);
      if (init?.headers) {
        const initHeaders = new Headers(init.headers);
        initHeaders.forEach((value, key) => requestHeaders.set(key, value));
      }
      const nextInit = withAuthHeaders(input.url, {
        ...init,
        headers: requestHeaders,
      });
      const nextRequest = new Request(input, nextInit);
      return originalFetch(nextRequest);
    }

    const url = input instanceof URL ? input.toString() : String(input);
    return originalFetch(input, withAuthHeaders(url, init));
  };

  fetchPatched = true;
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = apiBase ? `${apiBase}${path}` : path;
  const res = await fetch(url, withAuthHeaders(url, init));
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    const suffix = detail ? ` | ${detail}` : "";
    throw new Error(`Request failed: ${res.status} ${res.url}${suffix}`);
  }
  return (await res.json()) as T;
}
