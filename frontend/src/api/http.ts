/** One fetch wrapper for the whole app: JSON in/out, the write header, readable errors. */

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// The API refuses writes without this header (CSRF guard, backend app/core/security.py).
const WRITE_HEADERS = { "Content-Type": "application/json", "X-FT-Client": "1" };

async function parse<T>(r: Response): Promise<T> {
  if (r.status === 204) return undefined as T;
  const body = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(r.status, detail(body) ?? `${r.status} ${r.statusText}`);
  return body as T;
}

/** FastAPI errors are {detail: string} or {detail: [{msg, loc}]} for validation. */
function detail(body: unknown): string | null {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e: { msg?: string; loc?: unknown[] }) => `${e.loc?.slice(1).join(".") ?? ""}: ${e.msg ?? ""}`).join("; ");
  return null;
}

export const http = {
  get: <T>(url: string) => fetch(url).then((r) => parse<T>(r)),
  post: <T>(url: string, body?: unknown) =>
    fetch(url, { method: "POST", headers: WRITE_HEADERS, body: body === undefined ? undefined : JSON.stringify(body) }).then((r) => parse<T>(r)),
  put: <T>(url: string, body: unknown) =>
    fetch(url, { method: "PUT", headers: WRITE_HEADERS, body: JSON.stringify(body) }).then((r) => parse<T>(r)),
  patch: <T>(url: string, body: unknown) =>
    fetch(url, { method: "PATCH", headers: WRITE_HEADERS, body: JSON.stringify(body) }).then((r) => parse<T>(r)),
  del: (url: string) => fetch(url, { method: "DELETE", headers: WRITE_HEADERS }).then((r) => parse<void>(r)),
};
