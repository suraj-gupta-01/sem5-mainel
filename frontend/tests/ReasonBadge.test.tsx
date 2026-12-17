import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ReasonBadge } from "@/components/ReasonBadge";
import { TooltipProvider } from "@/components/ui/tooltip";
import { REASONS, reasonSpec } from "@/design/reason";

const EXPECTED: Record<string, [string, string]> = {
  ALLOW: ["Allowed", "ok"], POLICY: ["Not permitted", "neutral"], MISMATCH: ["Label mismatch", "warn"],
  MISSING: ["Missing data", "warn"], STALE: ["Stale index", "info"], TAMPER: ["Tampered", "danger"],
  QUARANTINED: ["Quarantined", "quarantine"], RETIRED: ["Retired", "neutral"], FAIL_CLOSED: ["Failed closed", "danger"],
  REGISTRY_ERROR_FALLBACK: ["Fail-open fallback", "danger"], LEDGER: ["Ledger mismatch", "danger"],
};

describe("ReasonBadge mapping (DESIGN.md §2.2)", () => {
  it("covers every backend reason code", () => {
    expect(Object.keys(REASONS).sort()).toEqual(Object.keys(EXPECTED).sort());
  });

  it.each(Object.entries(EXPECTED))("%s renders label and tone", (code, [label, tone]) => {
    render(<TooltipProvider><ReasonBadge code={code} count={2} /></TooltipProvider>);
    const badge = screen.getByText(label).closest("[data-reason]");
    expect(badge).toHaveAttribute("data-reason", code);
    expect(badge).toHaveAttribute("data-tone", tone);
    expect(badge).toHaveTextContent(`${label}2`);
  });

  it("unknown code renders neutral with the raw code", () => {
    render(<TooltipProvider><ReasonBadge code="SOMETHING_NEW" /></TooltipProvider>);
    const badge = screen.getByText("SOMETHING_NEW").closest("[data-reason]");
    expect(badge).toHaveAttribute("data-tone", "neutral");
    expect(reasonSpec("SOMETHING_NEW").icon.displayName).toMatch(/help|circle/i);
  });
});
