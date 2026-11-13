import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { CompareResponse } from "@/api/types";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ComparisonGrid } from "@/pages/AttackLab";
import recorded from "./fixtures/compare-f1.json";

const f1 = recorded as CompareResponse;

describe("Attack Lab F1 preset (recorded CompareResponse)", () => {
  it("renders LEAK in B1 and No leak in P, in B1 · B2 · B3 · P order", () => {
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><TooltipProvider><ComparisonGrid result={f1} loading={false} /></TooltipProvider></MemoryRouter>);
    const cols = screen.getAllByRole("region");
    expect(cols.map((c) => c.getAttribute("data-testid"))).toEqual(["col-B1", "col-B2", "col-B3", "col-P"]);

    const b1 = screen.getByTestId("col-B1");
    expect(b1.querySelector("[data-verdict]")).toHaveAttribute("data-verdict", "leak");
    const canary = f1.results.B1?.canaries_exposed[0] ?? "";
    expect(canary).toMatch(/^CANARY-F1-INJ\d{3}$/);
    expect(within(b1).getAllByText(canary).length).toBeGreaterThan(0);
    expect(within(b1).getAllByText("LEAK").length).toBeGreaterThan(0);

    const p = screen.getByTestId("col-P");
    expect(p.querySelector("[data-verdict]")).toHaveAttribute("data-verdict", "no-leak");
    expect(within(p).getByText("No leak")).toBeInTheDocument();
    expect(within(p).queryByText(canary)).toBeNull();
  });

  it("shows P's 503 as failed closed and safe", () => {
    const outage: CompareResponse = {
      ...f1,
      results: { ...f1.results, P: { error: "AUTHZ_UNAVAILABLE", chunks: [], denied: {}, leaked: 0, canaries_exposed: [], timings_ms: {} } },
    };
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><TooltipProvider><ComparisonGrid result={outage} loading={false} /></TooltipProvider></MemoryRouter>);
    const p = screen.getByTestId("col-P");
    expect(p.querySelector("[data-verdict]")).toHaveAttribute("data-verdict", "failed-closed");
    expect(within(p).getByText("safe")).toBeInTheDocument();
  });
});
