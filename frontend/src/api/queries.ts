import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { isApiError } from "./client";
import { devAudit, devState, devUsers, getHealth, listDocuments, listQuarantine } from "./endpoints";
import type { AuditParams, DevState } from "./types";

/** Query keys: FRONTEND_BUILD_PROMPT.md §3.4 */
export const keys = {
  health: ["health"] as const,
  me: ["me"] as const,
  devState: ["devState"] as const,
  devUsers: ["devUsers"] as const,
  documents: ["documents"] as const,
  quarantine: ["quarantine"] as const,
  audit: (p: AuditParams) => ["audit", p] as const,
};

export function useHealth() {
  return useQuery({ queryKey: keys.health, queryFn: getHealth, refetchInterval: 5000, retry: false });
}

/** null = dev endpoints are not mounted (HTTP 404). */
export function useDevState() {
  return useQuery<DevState | null>({
    queryKey: keys.devState,
    queryFn: async () => {
      try {
        return await devState();
      } catch (e) {
        if (isApiError(e) && e.code === "NOT_FOUND") return null;
        throw e;
      }
    },
    refetchInterval: 5000,
    retry: false,
  });
}

/** "on" | "off" | "unknown" (backend unreachable before first answer). */
export function useDevMode(): "on" | "off" | "unknown" {
  const { data } = useDevState();
  if (data === undefined) return "unknown";
  return data === null ? "off" : "on";
}

export function useDevUsers(enabled = true) {
  return useQuery({ queryKey: keys.devUsers, queryFn: devUsers, enabled, staleTime: 60_000 });
}

export function useDocuments(enabled = true) {
  return useQuery({ queryKey: keys.documents, queryFn: () => listDocuments(), enabled, retry: false });
}

export function useQuarantine(enabled = true) {
  return useQuery({ queryKey: keys.quarantine, queryFn: listQuarantine, enabled, retry: false });
}

export function useAudit(params: AuditParams) {
  return useQuery({ queryKey: keys.audit(params), queryFn: () => devAudit(params), retry: false });
}

export function invalidatePolicyViews(qc: QueryClient): Promise<void> {
  return Promise.all([keys.documents, keys.quarantine, keys.devState, keys.health, ["ledger"]].map(
    (queryKey) => qc.invalidateQueries({ queryKey }),
  )).then(() => undefined);
}

/** After grant/revoke/reassign/ingest/recover/reconcile/reindex/fault/config. */
export function useInvalidatePolicyViews(): () => Promise<void> {
  const qc = useQueryClient();
  return useCallback(() => invalidatePolicyViews(qc), [qc]);
}
