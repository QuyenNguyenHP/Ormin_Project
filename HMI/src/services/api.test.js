import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchPressureTrendHistory, requestJson } from "./api";

const mockFetch = (body, ok = true, status = 200) =>
  vi.fn().mockResolvedValue({ ok, status, json: () => Promise.resolve(body) });

afterEach(() => vi.unstubAllGlobals());

describe("requestJson", () => {
  it("builds query strings, skipping empty values and repeating arrays", async () => {
    const fetchMock = mockFetch({ records: [] });
    vi.stubGlobal("fetch", fetchMock);
    await fetchPressureTrendHistory({ engine: 2, windowMinutes: 0, channelDescriptions: ["A", "", "B C"] });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/pressure_trend?engine=2&channelDescription=A&channelDescription=B+C");
  });

  it("throws the backend error message", async () => {
    vi.stubGlobal("fetch", mockFetch({ error: "PLC offline" }, false, 500));
    await expect(requestJson("/api/engine")).rejects.toThrow("PLC offline");
  });

  it("falls back to the status code when the body is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 502, json: () => Promise.reject(new Error("x")) }));
    await expect(requestJson("/api/engine")).rejects.toThrow("/api/engine request failed with status 502");
  });

  it("sends JSON bodies with the right content type", async () => {
    const fetchMock = mockFetch({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    await requestJson("/api/admin/login", { method: "POST", body: "{}" });
    expect(fetchMock.mock.calls[0][1].headers["Content-Type"]).toBe("application/json");
  });
});
