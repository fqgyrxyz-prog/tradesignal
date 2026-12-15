import { describe, expect, it } from "vitest";
import fixture from "../../collector/tests/fixtures/pi_current_sample.json";
import { diff, parseDoc, shouldPoll } from "../src/frpi";

const docs = fixture.results.map(parseDoc).filter(Boolean) as NonNullable<ReturnType<typeof parseDoc>>[];
const by = Object.fromEntries(docs.map((d) => [d.document_number, d]));

describe("FR public inspection (fast track) — must agree with the Python main track", () => {
  it("filters trade relevance", () => {
    expect(by["2099-90001"].relevance).toBe("agency");
    expect(by["2099-90003"].relevance).toBe("agency");
    expect(by["2099-90004"].relevance).toBe("none");
    expect(by["2099-90005"].relevance).toBe("none");
    expect(by["2099-90006"].relevance).toBe("keyword");
    expect(by["2099-90007"].relevance).toBe("agency");
  });
  it("detects proceeding and phase", () => {
    expect([by["2099-90001"].proceeding, by["2099-90001"].phase]).toEqual(["admin_review", "preliminary"]);
    expect([by["2099-90002"].proceeding, by["2099-90002"].phase]).toEqual(["investigation", "initiation"]);
    expect(by["2099-90002"].status).toBe("pi_special");
  });
  it("diffs new / revised / missing", () => {
    const rel = docs.filter((d) => d.relevance !== "none");
    const kinds = diff(rel, [
      { document_number: "2099-90002", title: "Old", status: "pi_special" },
      { document_number: "2099-80000", title: "Gone", status: "pi_regular" },
    ]).map((c) => `${c.document_number}:${c.kind}`);
    expect(kinds).toContain("2099-90001:new");
    expect(kinds).toContain("2099-90002:revised");
    expect(kinds).toContain("2099-80000:missing_check");
  });
  it("polls every tick in the 08:40-09:20 New York window, else every 30 min", () => {
    // 2026-12-14 is a Monday; EST = UTC-5 -> 08:45 NY = 13:45 UTC
    expect(shouldPoll(new Date("2026-12-14T13:45:00Z"))).toBe(true);
    expect(shouldPoll(new Date("2026-12-14T13:50:00Z"))).toBe(true);
    expect(shouldPoll(new Date("2026-12-14T15:10:00Z"))).toBe(false);
    expect(shouldPoll(new Date("2026-12-14T15:30:00Z"))).toBe(true);
    // Saturday window -> only half-hour slots
    expect(shouldPoll(new Date("2026-12-19T13:45:00Z"))).toBe(false);
    // Summer (EDT = UTC-4): 08:45 NY = 12:45 UTC
    expect(shouldPoll(new Date("2026-07-14T12:45:00Z"))).toBe(true);
  });
});


describe("collect dispatch", () => {
  it("fires on two ticks per hour and posts a workflow_dispatch", async () => {
    const { shouldDispatchCollect, dispatchCollect } = await import("../src/index");
    expect(shouldDispatchCollect(new Date("2026-12-15T04:05:00Z"))).toBe(true);
    expect(shouldDispatchCollect(new Date("2026-12-15T04:35:00Z"))).toBe(true);
    expect(shouldDispatchCollect(new Date("2026-12-15T04:10:00Z"))).toBe(false);
    let seen: any = null;
    const status = await dispatchCollect({ GH_DISPATCH_TOKEN: "t" } as any, (async (url: any, init: any) => {
      seen = { url, init }; return new Response(null, { status: 204 });
    }) as any);
    expect(status).toBe(204);
    expect(seen.url).toBe("https://api.github.com/repos/fqgyrxyz-prog/tradesignal/actions/workflows/collect.yml/dispatches");
    expect(JSON.parse(seen.init.body)).toEqual({ ref: "main" });
    expect(seen.init.headers.authorization).toBe("Bearer t");
  });
});
