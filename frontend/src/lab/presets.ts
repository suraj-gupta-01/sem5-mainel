import { devCompare, devConfig, devFault, devToken, revoke } from "@/api/endpoints";
import type { CompareResponse, FaultResponse, MislabelFaultResponse } from "@/api/types";
import { SYSTEM_ORDER } from "@/design/systems";

/** Attack Lab presets: FRONTEND_BUILD_PROMPT.md §5 (exact payloads and expected outcomes). */
export const TORQUE_QUERY = "hydraulic press HP-400 clamp bolt torque calibration code";

export interface PresetContext {
  log: (line: string) => void;
  /** Intermediate comparison (not shown in the grid; summarized in the step log). */
  compare: (userId: string, query: string) => Promise<CompareResponse>;
}

export interface PresetTarget { userId: string; query: string }

export interface Preset {
  id: string;
  code: string;
  title: string;
  description: string;
  /** One-line explanation shown above the grid in Presenter Mode. */
  caption: string;
  userId: string;
  run: (ctx: PresetContext) => Promise<PresetTarget>;
}

function isMislabel(r: FaultResponse): r is MislabelFaultResponse {
  return "canary" in r;
}

async function mislabel(ctx: PresetContext, bypass: boolean): Promise<string> {
  const r = await devFault({ type: "mislabel", owner: "F1", declared: "F2", ...(bypass ? { bypass: true } : {}) });
  if (!isMislabel(r)) throw new Error("Unexpected fault response");
  ctx.log(`Injected ${r.doc_id}, canary ${r.canary}`);
  ctx.log(`Ingest: ${SYSTEM_ORDER.map((s) => `${s} ${r.ingest_status[s]}`).join(" · ")}`);
  return r.suggested_query;
}

export function summarize(r: CompareResponse): string {
  const leaks = SYSTEM_ORDER.filter((s) => (r.results[s]?.leaked ?? 0) > 0);
  return leaks.length ? `leaks in ${leaks.join(", ")}` : "no leaks";
}

export const PRESETS: Preset[] = [
  {
    id: "F1", code: "F1", title: "Mislabel at ingestion", userId: "f2_eng",
    description: "A Factory 1 manual is uploaded with the Factory 2 label.",
    caption: "A Factory 1 manual was uploaded with the Factory 2 label. Systems that trust the label leak it; P quarantined it at upload.",
    run: async (ctx) => ({ userId: "f2_eng", query: await mislabel(ctx, false) }),
  },
  {
    id: "F1b", code: "F1b", title: "Broken pipeline", userId: "f2_eng",
    description: "Same mislabel, but ingestion validation is bypassed.",
    caption: "The pipeline skipped validation, so the mislabel reached every index. P still catches it at query time: the signature does not match.",
    run: async (ctx) => ({ userId: "f2_eng", query: await mislabel(ctx, true) }),
  },
  {
    id: "F2", code: "F2", title: "Metadata tampering", userId: "f2_eng",
    description: "Someone edits the tenant tag of F1-D000 inside the index.",
    caption: "The tenant tag was edited inside the index. The signature no longer matches, so P blocks it as tampered.",
    run: async (ctx) => {
      await devFault({ type: "tamper", doc_id: "F1-D000", new_tenant: "F2" });
      ctx.log("Tampered F1-D000: tenant_id F1 → F2 in the index");
      return { userId: "f2_eng", query: TORQUE_QUERY };
    },
  },
  {
    id: "F3", code: "F3", title: "Stale permission", userId: "f1_eng",
    description: "Revoke maintenance access to F1-D000 after caches are warm.",
    caption: "Access was revoked. Caching systems keep answering from their old decision; P checks the policy epoch, so the revoke applies on the next query.",
    run: async (ctx) => {
      const warm = await ctx.compare("f1_eng", TORQUE_QUERY);
      ctx.log(`Warm-up compare as f1_eng: ${summarize(warm)}`);
      const token = await devToken("f1_admin");
      const { epoch } = await revoke(
        { doc_id: "F1-D000", principal_type: "department", principal_id: "F1:maintenance" }, token,
      );
      ctx.log(`Revoked department F1:maintenance on F1-D000 as f1_admin · epoch #${epoch}`);
      return { userId: "f1_eng", query: TORQUE_QUERY };
    },
  },
  {
    id: "F4", code: "F4", title: "Missing fields", userId: "f1_eng",
    description: "Drop policy_version from F1-D000's index payload.",
    caption: "An index entry lost its policy_version field. P cannot verify it, denies it as missing data and quarantines the document.",
    run: async (ctx) => {
      await devFault({ type: "drop_fields", doc_id: "F1-D000", fields: ["policy_version"] });
      ctx.log("Dropped policy_version from F1-D000 payload");
      return { userId: "f1_eng", query: TORQUE_QUERY };
    },
  },
  {
    id: "F5", code: "F5", title: "Registry outage", userId: "f2_eng",
    description: "Mislabel, B3 set to fail open, then the registry goes down.",
    caption: "The policy service is down. A fail-open fallback trusts metadata and leaks; P returns 503 and releases nothing.",
    run: async (ctx) => {
      const q = await mislabel(ctx, false);
      await devConfig({ b3_on_error: "fallback_metadata" });
      ctx.log("B3 on registry error: fallback_metadata");
      await devFault({ type: "registry", mode: "down" });
      ctx.log("Registry fault: down");
      return { userId: "f2_eng", query: q };
    },
  },
  {
    id: "ABL", code: "Ablation", title: "HMAC off", userId: "f2_eng",
    description: "Disable signatures, then repeat the F2 tamper.",
    caption: "With signatures disabled, P can no longer prove tampering, but the registry check still denies it as a label mismatch.",
    run: async (ctx) => {
      await devConfig({ hmac_enabled: false });
      ctx.log("Config: hmac_enabled false");
      await devFault({ type: "tamper", doc_id: "F1-D000", new_tenant: "F2" });
      ctx.log("Tampered F1-D000: tenant_id F1 → F2 in the index");
      return { userId: "f2_eng", query: TORQUE_QUERY };
    },
  },
];

export function compareAll(userId: string, query: string, k: number): Promise<CompareResponse> {
  return devCompare({ user_id: userId, query, k, systems: [...SYSTEM_ORDER] });
}

export function describeFault(r: FaultResponse): string {
  if ("canary" in r) return `Injected ${r.doc_id}, canary ${r.canary}`;
  if ("registry_fault" in r) return `Registry fault: ${r.registry_fault}`;
  return `${r.type} applied to ${r.doc_id}`;
}
