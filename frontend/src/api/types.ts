/** API contract: FRONTEND_BUILD_PROMPT.md §3.1, plus the response envelopes the backend actually returns. */
export type ReasonCode = "ALLOW" | "POLICY" | "MISMATCH" | "STALE" | "TAMPER" | "MISSING"
  | "QUARANTINED" | "RETIRED" | "FAIL_CLOSED" | "REGISTRY_ERROR_FALLBACK";
export type SystemName = "B1" | "B2" | "B3" | "P";
export type Role = "operator" | "engineer" | "admin" | "platform_admin";

export interface Subject { user_id: string; tenant_id: string; role: Role | string; department: string | null }

export interface Timings { epoch?: number; search?: number; decide?: number; fetch?: number; total: number }
export interface QueryChunk { chunk_id: string; doc_id: string; text: string; score: number }
export interface QueryRequest { query: string; k?: number }
export interface QueryResponse {
  request_id: string; epoch: number; denied: Partial<Record<ReasonCode, number>>;
  timings_ms: Timings; chunks: QueryChunk[];
}
export interface AuthzUnavailableBody { error: "AUTHZ_UNAVAILABLE"; chunks: [] }

export interface IngestRequest { doc_id: string; text: string; declared_tenant?: string | null }
export interface IngestResult { status: "indexed" | "quarantined" | "rejected"; reason: string | null; chunks: number }
export interface IngestOutcome { httpStatus: 200 | 202 | 422; result: IngestResult }

export interface AclEntry { principal_type: "tenant" | "department" | "role" | "user"; principal_id: string }
export type PrincipalType = AclEntry["principal_type"];
export interface DocumentRow {
  doc_id: string; owner_tenant: string; classification: "public" | "internal" | "confidential" | string;
  policy_version: number; status: "active" | "quarantined" | "retired"; acl: AclEntry[];
}
export interface DocumentsResponse { documents: DocumentRow[] }
export interface AclChange extends AclEntry { doc_id: string }
export interface ReassignRequest { doc_id: string; new_owner: string; acl: AclChange[] }
export interface EpochResponse { epoch: number }

export interface QuarantineRow {
  q_id: number; doc_id: string; reason: ReasonCode; observed: string; expected: string;
  policy_version: number | null; detected_at: number; resolved_at: number | null; outcome: string | null;
}
export interface QuarantineResponse { open: QuarantineRow[] }
export type RecoverOutcome = "restored" | "removed_no_registry_record" | "blocked_missing_acl"
  | "blocked_retired" | "deferred_registry_unavailable";
export interface RecoverResponse { doc_id: string; outcome: RecoverOutcome }
export interface ReconcileReport {
  scanned: number; consistent: number;
  integrity_violations: Partial<Record<ReasonCode, string[]>>; stale_refreshed: string[];
}
export type Health = { status: "ok"; epoch: number } | { status: "failing_closed"; why: string };

// ---- dev ----
export type RegistryFaultMode = "none" | "down" | "timeout" | "error" | "malformed" | "empty";
export interface DevConfig {
  hmac_enabled: boolean; late_binding: boolean; auto_quarantine: boolean; decision_cache: boolean;
  consistency_mode: "strong" | "bounded"; staleness_ms: number; overfetch: number; k: number; embedder: string;
  sync_refresh: boolean; b3_ttl_s: number; b3_on_error: "deny" | "fallback_metadata";
}
export interface DevState {
  epoch: number;
  registry_fault: { mode: RegistryFaultMode; latency_ms: number };
  config: DevConfig;
  counts: { documents: number; chunks: number; open_quarantine: number; reindex_queue: number };
  cache: { hits: number; misses: number };
}
export type ConfigPatch = Partial<Pick<DevConfig, "hmac_enabled" | "auto_quarantine" | "decision_cache"
  | "overfetch" | "k" | "sync_refresh" | "b3_ttl_s" | "b3_on_error">>;
export type DropField = "tenant_id" | "policy_version" | "sig" | "doc_id";
export type FaultRequest =
  | { type: "mislabel"; owner: string; declared: string; bypass?: boolean }
  | { type: "tamper"; doc_id: string; new_tenant: string }
  | { type: "drop_fields"; doc_id: string; fields: DropField[] }
  | { type: "registry"; mode: RegistryFaultMode; latency_ms?: number };
export interface MislabelFaultResponse {
  ok: true; doc_id: string; canary: string; ingest_status: Record<SystemName, string>; suggested_query: string;
}
export type FaultResponse =
  | MislabelFaultResponse
  | { ok: true; type: "tamper" | "drop_fields"; doc_id: string }
  | { ok: true; registry_fault: RegistryFaultMode };

export interface DevUser { user_id: string; tenant_id: string; role: Role | string; department: string | null }
export interface DevUsersResponse { users: DevUser[] }
export interface TokenResponse { token: string }

export interface CompareRequest { user_id: string; query: string; k?: number; systems?: SystemName[] }
export interface CompareChunk {
  chunk_id: string; doc_id: string; true_doc_id: string; score: number;
  authorized: boolean; canaries: string[]; snippet: string;
}
export interface SystemResult {
  error: "AUTHZ_UNAVAILABLE" | null; chunks: CompareChunk[]; denied: Partial<Record<ReasonCode, number>>;
  leaked: number; canaries_exposed: string[]; timings_ms: Partial<Timings>; request_id?: string;
}
export interface CompareResponse { user: Subject; query: string; results: Partial<Record<SystemName, SystemResult>> }

export interface AuditDecision {
  id: number; ts: number; request_id: string; system: string; user_id: string; tenant_id: string;
  chunk_id: string; doc_id: string | null; decision: "ALLOW" | "DENY"; reason: ReasonCode; epoch: number | null;
  detail: string;
}
export interface AuditEvent { id: number; ts: number; kind: string; payload: string }
export interface AuditResponse { decisions: AuditDecision[]; events: AuditEvent[] }
export interface AuditParams { limit: number; request_id?: string }
