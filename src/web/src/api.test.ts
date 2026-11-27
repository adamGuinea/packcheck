import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "./api";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  const fetch = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("apiFetch", () => {
  it("sends the bearer token and parses the reply", async () => {
    const fetch = stubFetch(200, { ok: true });
    const result = await apiFetch<{ ok: boolean }>("/expiries", {}, async () => "token-123");
    expect(result).toEqual({ ok: true });
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/expiries");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer token-123");
  });

  it("sends no Authorization header when sign-in is off", async () => {
    const fetch = stubFetch(200, {});
    await apiFetch("/expiries", {}, async () => null);
    const [, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
  });

  it("turns a problem reply into an ApiError with its detail", async () => {
    stubFetch(404, { title: "No expiry register", detail: "Run: uv run python -m expiries" });
    await expect(apiFetch("/expiries", {}, async () => null)).rejects.toEqual(new ApiError(404, "Run: uv run python -m expiries"));
  });
});
