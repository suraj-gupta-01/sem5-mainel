import { request, requestRaw, toApiError } from "./client";
import type {
  AclChange, AskRequest, AskResponse, AuditParams, LedgerReconcileReport, LedgerVerify, SourceResponse, AuditResponse, CompareRequest, CompareResponse, ConfigPatch, DevState, DevUser,
  DevUsersResponse, DocumentRow, DocumentsResponse, EpochResponse, FaultRequest, FaultResponse, Health,
  IngestOutcome, IngestRequest, IngestResult, QuarantineResponse, QuarantineRow, QueryRequest, QueryResponse,
  ReassignRequest, ReconcileReport, RecoverResponse, Subject, TokenResponse,
} from "./types";

/** One client function per backend endpoint (FRONTEND_BUILD_PROMPT.md §3.2). */

// 1
export async function getHealth(): Promise<Health> {
  return request<Health>("GET", "/health", { auth: false, okStatuses: [503] });
}
// 2
export function getMe(token?: string): Promise<Subject> {
  return request<Subject>("GET", "/me", { token });
}
// 3
export function query(body: QueryRequest): Promise<QueryResponse> {
  return request<QueryResponse>("POST", "/query", { body });
}
// 4
export async function ingest(body: IngestRequest): Promise<IngestOutcome> {
  // 200 indexed, 202 quarantined, 422 rejected are results. A 422 carrying `detail` is a validation error.
  const r = await requestRaw<unknown>("POST", "/ingest", { body, okStatuses: [202, 422] });
  if (r.status === 422 && !isIngestResult(r.data)) throw toApiError(422, r.data);
  return { httpStatus: r.status as IngestOutcome["httpStatus"], result: r.data as IngestResult };
}

function isIngestResult(v: unknown): v is IngestResult {
  return typeof v === "object" && v !== null && "status" in v;
}
// 5
export async function listDocuments(token?: string): Promise<DocumentRow[]> {
  return (await request<DocumentsResponse>("GET", "/documents", { token })).documents;
}
// 6
export function grant(body: AclChange, token?: string): Promise<EpochResponse> {
  return request<EpochResponse>("POST", "/policy/grant", { body, token });
}
// 7
export function revoke(body: AclChange, token?: string): Promise<EpochResponse> {
  return request<EpochResponse>("POST", "/policy/revoke", { body, token });
}
// 8
export function reassign(body: ReassignRequest): Promise<EpochResponse> {
  return request<EpochResponse>("POST", "/policy/reassign", { body });
}
// 9
export async function listQuarantine(): Promise<QuarantineRow[]> {
  return (await request<QuarantineResponse>("GET", "/quarantine")).open;
}
// 10
export function recover(docId: string): Promise<RecoverResponse> {
  return request<RecoverResponse>("POST", `/quarantine/${encodeURIComponent(docId)}/recover`);
}
// 11
export function reconcile(): Promise<ReconcileReport> {
  return request<ReconcileReport>("POST", "/reconcile");
}
// 12
export async function devToken(userId: string): Promise<string> {
  return (await request<TokenResponse>("POST", `/dev/token/${encodeURIComponent(userId)}`, { auth: false })).token;
}
// 13
export async function devUsers(): Promise<DevUser[]> {
  return (await request<DevUsersResponse>("GET", "/dev/users", { auth: false })).users;
}
// 14
export function devState(): Promise<DevState> {
  return request<DevState>("GET", "/dev/state", { auth: false });
}
// 15
export function devConfig(patch: ConfigPatch): Promise<DevState> {
  return request<DevState>("PATCH", "/dev/config", { body: patch, auth: false });
}
// 16
export function devCompare(body: CompareRequest): Promise<CompareResponse> {
  return request<CompareResponse>("POST", "/dev/compare", { body, auth: false });
}
// 17
export function devFault(body: FaultRequest): Promise<FaultResponse> {
  return request<FaultResponse>("POST", "/dev/fault", { body, auth: false });
}
// 18
export async function devReindex(): Promise<number> {
  return (await request<{ refreshed_chunks: number }>("POST", "/dev/reindex", { auth: false })).refreshed_chunks;
}
// 19
export function devAudit(params: AuditParams): Promise<AuditResponse> {
  const q = new URLSearchParams({ limit: String(params.limit) });
  if (params.request_id) q.set("request_id", params.request_id);
  return request<AuditResponse>("GET", `/dev/audit?${q.toString()}`, { auth: false });
}
// 20
export async function devReset(): Promise<void> {
  await request<{ ok: true }>("POST", "/dev/reset", { auth: false });
}

// 21: answer with citations, or a refusal (PRD L1.1)
export function ask(body: AskRequest): Promise<AskResponse> {
  return request<AskResponse>("POST", "/v1/ask", { body });
}
// 22: one cited chunk with its neighbours, after a registry check (L5.3)
export function source(chunkId: string): Promise<SourceResponse> {
  return request<SourceResponse>("GET", `/v1/sources/${encodeURIComponent(chunkId)}`);
}
// 23: ledger history and agreement for one document (PRD section 7)
export function ledgerVerify(docId: string): Promise<LedgerVerify> {
  return request<LedgerVerify>("GET", `/v1/ledger/verify/${encodeURIComponent(docId)}`);
}
// 24: anchor pending events and compare every document against the ledger
export function ledgerReconcile(): Promise<LedgerReconcileReport> {
  return request<LedgerReconcileReport>("POST", "/v1/ledger/reconcile");
}
