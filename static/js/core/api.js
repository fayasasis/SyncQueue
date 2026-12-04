// Fetch wrapper: CSRF header, JSON, error-envelope → ApiError, aborts, 401 → login.
export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.name = "ApiError";
    Object.assign(this, { status, code, details });
  }
}

const csrf = () => document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? "";

async function request(method, url, body, { signal, redirectOn401 = true } = {}) {
  const started = performance.now();
  let res;
  try {
    res = await fetch(url, {
      method,
      signal,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(body !== undefined && { "Content-Type": "application/json" }),
        ...(method !== "GET" && { "X-CSRFToken": decodeURIComponent(csrf()) }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError(0, "NETWORK", "You appear to be offline.");
  }
  const rtt = performance.now() - started;
  if (res.status === 401 && redirectOn401) {
    location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
    throw new ApiError(401, "NOT_AUTHENTICATED", "Signed out");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const e = data?.error ?? {};
    throw new ApiError(res.status, e.code ?? "UNKNOWN", e.message ?? res.statusText, e.details ?? {});
  }
  return { data, rtt };
}

export const api = {
  get: (url, opts) => request("GET", url, undefined, opts),
  post: (url, body, opts) => request("POST", url, body ?? {}, opts),
  patch: (url, body, opts) => request("PATCH", url, body, opts),
  del: (url, body, opts) => request("DELETE", url, body, opts),
};

export async function ensureCsrf() {
  if (!csrf()) await api.get("/api/auth/csrf/");
}
