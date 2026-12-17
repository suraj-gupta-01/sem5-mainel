import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Subject } from "@/api/types";
import { AppRoutes } from "@/router";
import { renderApp } from "./render";
import { API, server } from "./server";

function signInAs(s: Subject) {
  sessionStorage.setItem("authz.token", "t");
  sessionStorage.setItem("authz.subject", JSON.stringify(s));
}

const devState = {
  epoch: 18, registry_fault: { mode: "none", latency_ms: 0 },
  config: { hmac_enabled: true, late_binding: true, auto_quarantine: true, decision_cache: true, consistency_mode: "strong",
    staleness_ms: 0, overfetch: 3, k: 5, embedder: "hashing", sync_refresh: true, b3_ttl_s: 30, b3_on_error: "deny" },
  counts: { documents: 18, chunks: 18, open_quarantine: 0, reindex_queue: 0 }, cache: { hits: 0, misses: 0 },
};

function backend({ dev }: { dev: boolean }) {
  server.use(
    http.get(`${API}/health`, () => HttpResponse.json({ status: "ok", epoch: 18 })),
    http.get(`${API}/dev/state`, () => (dev ? HttpResponse.json(devState) : HttpResponse.json({ detail: "Not Found" }, { status: 404 }))),
    http.get(`${API}/dev/users`, () => HttpResponse.json({ users: [] })),
    http.get(`${API}/documents`, () => HttpResponse.json({ documents: [] })),
    http.get(`${API}/quarantine`, () => HttpResponse.json({ open: [] })),
    http.post(`${API}/v1/ask`, () => HttpResponse.json({
      request_id: "r1", answer: "I could not find this in your documents.", refused: true, refusal_reason: "model_not_found",
      citations: [], prompt_version: "answer-v1", model: "stub", index_build_id: null, policy_epoch: 18,
      timings_ms: { total: 1 }, usage: {}, freshness_warnings: [], reranker: "none", context: [],
    })),
    http.get(`${API}/dev/audit`, () => HttpResponse.json({ decisions: [], events: [] })),
  );
}

const engineer: Subject = { user_id: "f2_eng", tenant_id: "F2", role: "engineer", department: "maintenance" };
const admin: Subject = { user_id: "f2_admin", tenant_id: "F2", role: "admin", department: null };
const platform: Subject = { user_id: "platform", tenant_id: "PLATFORM", role: "platform_admin", department: null };

describe("route guards", () => {
  it("signed out → /signin", async () => {
    backend({ dev: true });
    renderApp(<AppRoutes />, { route: "/policies" });
    expect(await screen.findByText(/Choose a persona/)).toBeInTheDocument();
  });

  it("engineer cannot open Policies or Integrity", async () => {
    backend({ dev: true });
    signInAs(engineer);
    renderApp(<AppRoutes />, { route: "/policies" });
    expect(await screen.findByRole("heading", { name: "Ask and trace" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Policies/ })).toBeNull();
  });

  it("admin opens Policies but not Integrity", async () => {
    backend({ dev: true });
    signInAs(admin);
    const { unmount } = renderApp(<AppRoutes />, { route: "/policies" });
    expect(await screen.findByRole("heading", { name: "Policies" })).toBeInTheDocument();
    unmount();
    renderApp(<AppRoutes />, { route: "/integrity" });
    expect(await screen.findByRole("heading", { name: "Ask and trace" })).toBeInTheDocument();
  });

  it("platform admin opens Integrity", async () => {
    backend({ dev: true });
    signInAs(platform);
    renderApp(<AppRoutes />, { route: "/integrity" });
    expect(await screen.findByRole("heading", { name: "Integrity" })).toBeInTheDocument();
  });

  it("research pages are hidden without the dev backend", async () => {
    backend({ dev: false });
    signInAs(platform);
    renderApp(<AppRoutes />, { route: "/lab" });
    expect(await screen.findByRole("heading", { name: "Ask and trace" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Attack lab/i })).toBeNull();
  });
});
