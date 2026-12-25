import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, createSseParser, refreshSession, setAccessToken, setSignedOutHandler, toQuery } from "./api";
import { bucketLabel, change, initials, label, moneyShort, relative } from "./format";

describe("format", () => {
  it("uses lakh and crore", () => {
    expect(moneyShort(800_000)).toBe("₹8 L");
    expect(moneyShort(12_400_000)).toBe("₹1.24 Cr");
    expect(moneyShort(950)).toBe("₹950");
  });
  it("formats buckets without shifting the timezone", () => {
    expect(bucketLabel("2026-01-05T23:00:00", "hour")).toBe("23:00");
    expect(bucketLabel("2026-01-05T00:00:00", "day")).toBe("5 Jan");
  });
  it("handles labels, initials, change and relative time", () => {
    expect(label("otp_verification")).toBe("OTP verification");
    expect(initials("Priya R Sharma")).toBe("PS");
    expect(change(5, 0)).toBeNull();
    expect(change(15, 10)).toBeCloseTo(0.5);
    expect(relative(new Date(1_000_000).toISOString(), 1_000_000 + 120_000)).toBe("2 min ago");
  });
});

describe("api helpers", () => {
  it("drops empty params and repeats arrays", () => {
    expect(toQuery({ a: "", b: undefined, c: ["x", "y"], d: 0, e: false })).toBe("?c=x&c=y&d=0");
  });
  it("parses SSE messages split across chunks", () => {
    const p = createSseParser();
    expect(p('event: item\ndata: {"a"')).toEqual([]);
    expect(p(':1}\n\nevent: run\ndata: 2\n\n')).toEqual([{ event: "item", data: '{"a":1}' }, { event: "run", data: "2" }]);
  });
});

describe("session refresh", () => {
  const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
  const expired = () => reply(401, { error: { code: "invalid_token", message: "x" } });
  beforeEach(() => {
    vi.stubGlobal("document", { cookie: "fs_csrf=abc" });
    vi.stubGlobal("navigator", {});
    setAccessToken("old");
  });

  it("refreshes once for parallel 401s, then retries each request", async () => {
    let refreshes = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/auth/refresh")) { refreshes++; return reply(200, { access_token: "new", user: {} }); }
      return (init.headers as Record<string, string>).Authorization === "Bearer new" ? reply(200, { ok: url }) : expired();
    }));
    await Promise.all([api.get("/a"), api.get("/b"), api.get("/c")]);
    expect(refreshes).toBe(1);
  });
  it("retries when another tab already rotated the cookie", async () => {
    let n = 0;
    vi.stubGlobal("fetch", vi.fn(async () => (n++ === 0
      ? reply(401, { error: { code: "refresh_superseded", message: "x" } }) : reply(200, { access_token: "t", user: {} }))));
    await expect(refreshSession()).resolves.toMatchObject({ access_token: "t" });
  });
  it("signs out when the session is gone, but not when the network fails", async () => {
    const out = vi.fn();
    setSignedOutHandler(out);
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/auth/refresh")) throw new TypeError("offline");
      return expired();
    }));
    await expect(api.get("/a")).rejects.toBeInstanceOf(ApiError);
    expect(out).not.toHaveBeenCalled();
    vi.stubGlobal("fetch", vi.fn(async () => expired()));
    await expect(api.get("/a")).rejects.toBeInstanceOf(ApiError);
    expect(out).toHaveBeenCalledOnce();
  });
});
