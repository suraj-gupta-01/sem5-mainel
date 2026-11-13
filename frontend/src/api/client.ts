/** HTTP client: FRONTEND_BUILD_PROMPT.md §3.3. */
export type ApiErrorCode = "UNAUTHORIZED" | "FORBIDDEN" | "NOT_FOUND" | "VALIDATION" | "AUTHZ_UNAVAILABLE"
  | "REJECTED" | "NETWORK" | "UNKNOWN";

export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  readonly body: unknown;

  constructor(status: number, code: ApiErrorCode, message: string, body: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

export const API_URL: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000";

interface Session { token: string | null; onUnauthorized: () => void }
const session: Session = { token: null, onUnauthorized: () => undefined };

export function setSessionToken(token: string | null): void {
  session.token = token;
}
export function setUnauthorizedHandler(fn: () => void): void {
  session.onUnauthorized = fn;
}

export interface RequestOptions {
  body?: unknown;
  /** Attach the signed-in user's token (default true). */
  auth?: boolean;
  /** One-off token for "act as" actions; never touches the signed-in identity. */
  token?: string;
  /** Non-2xx statuses whose body is a valid result rather than an error. */
  okStatuses?: number[];
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null;
}

function detailMessage(body: unknown): string | null {
  if (!isRecord(body)) return null;
  const d = body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map((item) => {
      if (!isRecord(item)) return String(item);
      const loc = Array.isArray(item.loc) ? item.loc.filter((p) => p !== "body").join(".") : "";
      return loc ? `${loc}: ${String(item.msg)}` : String(item.msg);
    }).join("; ");
  }
  return null;
}

export function toApiError(status: number, body: unknown): ApiError {
  const msg = detailMessage(body);
  if (status === 503 && isRecord(body) && (body.error === "AUTHZ_UNAVAILABLE" || body.detail === "AUTHZ_UNAVAILABLE")) {
    return new ApiError(status, "AUTHZ_UNAVAILABLE", "Authorization unavailable. Nothing was released.", body);
  }
  switch (status) {
    case 401: return new ApiError(status, "UNAUTHORIZED", msg ?? "Not signed in", body);
    case 403: return new ApiError(status, "FORBIDDEN", msg ?? "Not allowed", body);
    case 404: return new ApiError(status, "NOT_FOUND", msg ?? "Not found", body);
    case 422:
      if (isRecord(body) && body.status === "rejected") {
        return new ApiError(status, "REJECTED", typeof body.reason === "string" ? body.reason : "Rejected", body);
      }
      return new ApiError(status, "VALIDATION", msg ?? "Invalid request", body);
    default: return new ApiError(status, "UNKNOWN", msg ?? `Unexpected response (HTTP ${status})`, body);
  }
}

export interface RawResult<T> { status: number; data: T }

export async function requestRaw<T>(method: string, path: string, opts: RequestOptions = {}): Promise<RawResult<T>> {
  const headers: Record<string, string> = {};
  const usesSession = opts.token === undefined && (opts.auth ?? true);
  const token = opts.token ?? (usesSession ? session.token : null);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    });
  } catch {
    throw new ApiError(0, "NETWORK", "Backend unreachable", null);
  }

  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text) as unknown;
    } catch {
      body = text;
    }
  }

  if (res.ok || opts.okStatuses?.includes(res.status)) return { status: res.status, data: body as T };

  const err = toApiError(res.status, body);
  if (err.code === "UNAUTHORIZED" && usesSession) session.onUnauthorized();
  throw err;
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  return (await requestRaw<T>(method, path, opts)).data;
}
