import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { ApiError, setSessionToken, setUnauthorizedHandler } from "@/api/client";
import { getHealth, ingest, listDocuments, query } from "@/api/endpoints";
import { API, server } from "./server";

async function codeOf(p: Promise<unknown>): Promise<string> {
  try {
    await p;
    return "resolved";
  } catch (e) {
    return e instanceof ApiError ? e.code : "not-api-error";
  }
}

describe("client error mapping", () => {
  it("401 maps to UNAUTHORIZED and clears the session", async () => {
    const onUnauth = vi.fn();
    setUnauthorizedHandler(onUnauth);
    setSessionToken("expired");
    server.use(http.post(`${API}/query`, () => HttpResponse.json({ detail: "invalid token" }, { status: 401 })));
    expect(await codeOf(query({ query: "x" }))).toBe("UNAUTHORIZED");
    expect(onUnauth).toHaveBeenCalledOnce();
  });

  it("403 maps to FORBIDDEN", async () => {
    server.use(http.get(`${API}/documents`, () => HttpResponse.json({ detail: "admin only" }, { status: 403 })));
    expect(await codeOf(listDocuments())).toBe("FORBIDDEN");
  });

  it("422 with detail[] is VALIDATION, 422 with status=rejected is an ingest result", async () => {
    server.use(http.post(`${API}/ingest`, () => HttpResponse.json(
      { detail: [{ loc: ["body", "text"], msg: "String should have at least 1 character", type: "string_too_short" }] },
      { status: 422 },
    )));
    const p = ingest({ doc_id: "F2-D000", text: "" });
    await expect(p).rejects.toMatchObject({ code: "VALIDATION", message: "text: String should have at least 1 character" });

    server.use(http.post(`${API}/ingest`, () => HttpResponse.json(
      { status: "rejected", reason: "unknown_document", chunks: 0 }, { status: 422 },
    )));
    await expect(ingest({ doc_id: "NOPE", text: "t" })).resolves.toEqual({
      httpStatus: 422, result: { status: "rejected", reason: "unknown_document", chunks: 0 },
    });
  });

  it("202 quarantined is a result, not an error", async () => {
    server.use(http.post(`${API}/ingest`, () => HttpResponse.json(
      { status: "quarantined", reason: "label_mismatch", chunks: 1 }, { status: 202 },
    )));
    await expect(ingest({ doc_id: "F1-X", text: "t", declared_tenant: "F2" })).resolves.toMatchObject({ httpStatus: 202 });
  });

  it("503 AUTHZ_UNAVAILABLE maps to AUTHZ_UNAVAILABLE (both body shapes)", async () => {
    server.use(http.post(`${API}/query`, () => HttpResponse.json({ error: "AUTHZ_UNAVAILABLE", chunks: [] }, { status: 503 })));
    expect(await codeOf(query({ query: "x" }))).toBe("AUTHZ_UNAVAILABLE");
    server.use(http.get(`${API}/documents`, () => HttpResponse.json({ detail: "AUTHZ_UNAVAILABLE" }, { status: 503 })));
    expect(await codeOf(listDocuments())).toBe("AUTHZ_UNAVAILABLE");
  });

  it("/health 503 is data", async () => {
    server.use(http.get(`${API}/health`, () => HttpResponse.json({ status: "failing_closed", why: "registry unreachable" }, { status: 503 })));
    await expect(getHealth()).resolves.toEqual({ status: "failing_closed", why: "registry unreachable" });
  });

  it("network failure maps to NETWORK", async () => {
    server.use(http.get(`${API}/health`, () => HttpResponse.error()));
    expect(await codeOf(getHealth())).toBe("NETWORK");
  });
});
