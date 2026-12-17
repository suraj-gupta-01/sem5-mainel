import {
  AlertTriangle, Archive, CheckCircle2, FileQuestion, GitCompare, HelpCircle, History, Lock, MinusCircle,
  PowerOff, ShieldAlert, type LucideIcon,
} from "lucide-react";

/** DESIGN.md §2.2: canonical reason-code mapping. Components read from here only. */
export interface Tone { fg: string; bg: string }

export const TONES = {
  ok: { fg: "var(--ok)", bg: "var(--ok-soft)" },
  neutral: { fg: "var(--neutral-deny)", bg: "var(--neutral-soft)" },
  accent: { fg: "var(--accent)", bg: "var(--accent-soft)" },
  warn: { fg: "var(--warn)", bg: "var(--warn-soft)" },
  info: { fg: "var(--info)", bg: "var(--info-soft)" },
  quarantine: { fg: "var(--quarantine)", bg: "var(--quarantine-soft)" },
  danger: { fg: "var(--danger)", bg: "var(--danger-soft)" },
} satisfies Record<string, Tone>;

export type ToneName = keyof typeof TONES;

export interface ReasonSpec { code: string; label: string; tone: ToneName; icon: LucideIcon; meaning: string }

export const REASONS: Record<string, ReasonSpec> = {
  ALLOW: { code: "ALLOW", label: "Allowed", tone: "ok", icon: CheckCircle2, meaning: "Registry ACL permits this subject" },
  POLICY: { code: "POLICY", label: "Not permitted", tone: "neutral", icon: MinusCircle, meaning: "Subject lacks access per registry" },
  MISMATCH: { code: "MISMATCH", label: "Label mismatch", tone: "warn", icon: GitCompare, meaning: "Index tenant ≠ registry owner (corruption)" },
  MISSING: { code: "MISSING", label: "Missing data", tone: "warn", icon: FileQuestion, meaning: "No registry record or payload fields absent" },
  STALE: { code: "STALE", label: "Stale index", tone: "info", icon: History, meaning: "Index reflects an older policy version" },
  LEDGER: { code: "LEDGER", label: "Ledger mismatch", tone: "danger", icon: ShieldAlert, meaning: "Registry disagrees with the signed ledger" },
  TAMPER: { code: "TAMPER", label: "Tampered", tone: "danger", icon: ShieldAlert, meaning: "Signature over auth attributes invalid" },
  QUARANTINED: { code: "QUARANTINED", label: "Quarantined", tone: "quarantine", icon: Lock, meaning: "Document isolated pending recovery" },
  RETIRED: { code: "RETIRED", label: "Retired", tone: "neutral", icon: Archive, meaning: "Document retired" },
  FAIL_CLOSED: { code: "FAIL_CLOSED", label: "Failed closed", tone: "danger", icon: PowerOff, meaning: "Authorization could not be established" },
  REGISTRY_ERROR_FALLBACK: {
    code: "REGISTRY_ERROR_FALLBACK", label: "Fail-open fallback", tone: "danger", icon: AlertTriangle,
    meaning: "Baseline fell back to metadata filter",
  },
};

/** Unknown codes: neutral tone, help-circle, raw code as label. */
export function reasonSpec(code: string): ReasonSpec {
  return REASONS[code] ?? { code, label: code, tone: "neutral", icon: HelpCircle, meaning: "Unknown reason code" };
}

/** Copy rule §7: "Denied 3 candidates (2 label mismatch, 1 not permitted)." */
export function deniedSentence(denied: Partial<Record<string, number>>): string | null {
  const entries = Object.entries(denied).filter((e): e is [string, number] => (e[1] ?? 0) > 0);
  const total = entries.reduce((n, [, c]) => n + c, 0);
  if (total === 0) return null;
  const parts = entries.map(([code, c]) => `${c} ${reasonSpec(code).label.toLowerCase()}`).join(", ");
  return `Denied ${total} candidate${total === 1 ? "" : "s"} (${parts}).`;
}
