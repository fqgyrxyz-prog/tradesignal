// End-to-end fast-track run against the real schema, using node:sqlite as a stand-in for D1.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";
import { pollPublicInspection, type Env } from "../src/index";

const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite");

function fakeD1() {
  const db = new DatabaseSync(":memory:");
  for (const f of ["0001_init.sql", "0002_seed_sources.sql", "0003_headings.sql"]) db.exec(readFileSync(`../schema/${f}`, "utf8"));
  const prep = (sql: string, args: unknown[] = []) => ({
    bind: (...a: unknown[]) => prep(sql, a),
    all: async () => ({ results: db.prepare(sql).all(...(args as any[])) }),
    run: async () => db.prepare(sql).run(...(args as any[])),
    _sql: sql, _args: args,
  });
  return {
    db,
    d1: {
      prepare: (sql: string) => prep(sql),
      batch: async (stmts: any[]) => {
        db.exec("BEGIN");
        try { for (const s of stmts) db.prepare(s._sql).run(...s._args); db.exec("COMMIT"); }
        catch (e) { db.exec("ROLLBACK"); throw e; }
        return [];
      },
    },
  };
}

const fixture = JSON.parse(readFileSync("../collector/tests/fixtures/pi_current_sample.json", "utf8"));
const okFetch = (async () => new Response(JSON.stringify(fixture), { status: 200 })) as unknown as typeof fetch;

describe("fast track end-to-end", () => {
  it("stores only trade-relevant documents, then detects departures", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1 } as unknown as Env;
    const r1 = await pollPublicInspection(env, okFetch);
    expect(r1).toMatchObject({ ok: true, read: 7, relevant: 5, changes: 5 });
    const rows = db.prepare("SELECT document_number, status, stage FROM fr_documents ORDER BY 1").all() as any[];
    expect(rows.map((r) => r.document_number)).toEqual(["2099-90001", "2099-90002", "2099-90003", "2099-90006", "2099-90007"]);
    expect(rows.find((r) => r.document_number === "2099-90001").stage).toBe("admin_review:preliminary");

    // second identical run: no changes, no duplicates
    const r2 = await pollPublicInspection(env, okFetch);
    expect(r2).toMatchObject({ ok: true, changes: 0 });

    // document 2099-90007 leaves public inspection
    const shrunk = { ...fixture, results: fixture.results.filter((d: any) => d.document_number !== "2099-90007") };
    const r3 = await pollPublicInspection(env, (async () => new Response(JSON.stringify(shrunk))) as any);
    expect(r3).toMatchObject({ ok: true, changes: 1 });
    expect((db.prepare("SELECT status FROM fr_documents WHERE document_number='2099-90007'").get() as any).status)
      .toBe("missing_check");
    const src = db.prepare("SELECT consecutive_failures, last_success_at FROM sources WHERE source_id='US-FR-PI'").get() as any;
    expect(src.consecutive_failures).toBe(0);
    expect(src.last_success_at).toBeTruthy();
  });

  it("a failed fetch keeps data and does not advance last_success_at", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1 } as unknown as Env;
    await pollPublicInspection(env, okFetch);
    const before = (db.prepare("SELECT last_success_at FROM sources WHERE source_id='US-FR-PI'").get() as any).last_success_at;
    const r = await pollPublicInspection(env, (async () => new Response("busy", { status: 429 })) as any);
    expect(r).toMatchObject({ ok: false });
    const src = db.prepare("SELECT consecutive_failures, last_success_at FROM sources WHERE source_id='US-FR-PI'").get() as any;
    expect(src.consecutive_failures).toBe(1);
    expect(src.last_success_at).toBe(before);
    expect((db.prepare("SELECT COUNT(*) n FROM fr_documents").get() as any).n).toBe(5);
    expect((db.prepare("SELECT COUNT(*) n FROM runs WHERE error_type IS NOT NULL").get() as any).n).toBe(1);
  });
});
