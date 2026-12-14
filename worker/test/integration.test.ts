// End-to-end fast-track run against the real schema, using node:sqlite as a stand-in for D1.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";
import worker, { pollPublicInspection, type Env } from "../src/index";

const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite");

function fakeD1() {
  const db = new DatabaseSync(":memory:");
  for (const f of ["0001_init.sql", "0002_seed_sources.sql", "0003_headings.sql", "0004_main_track.sql", "0005_parser_version.sql"]) db.exec(readFileSync(`../schema/${f}`, "utf8"));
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

describe("main-track endpoints", () => {
  const call = (env: Env, path: string, init: RequestInit = {}, token = "tok") =>
    worker.fetch(new Request(`https://x.test${path}`, { ...init, headers: { authorization: `Bearer ${token}`, "content-type": "application/json" } }), env);

  it("rejects a wrong token", async () => {
    const { d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok" } as unknown as Env;
    expect((await call(env, "/api/collector/fr-work", {}, "nope")).status).toBe(401);
  });

  it("lists work, applies updates, records the status change once", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok" } as unknown as Env;
    await pollPublicInspection(env, okFetch);
    const work = (await (await call(env, "/api/collector/fr-work")).json()) as any;
    expect(work.results.length).toBe(5);                     // all trade-relevant rows still need their PDF read

    const res = await call(env, "/api/collector/fr-update", { method: "POST", body: JSON.stringify({
      updates: [{ document_number: "2099-90001", stage_detail: "admin_review:preliminary", case_numbers: ["A-552-818"],
                  effective_on: "2099-01-06", pdf_checked_at: "2099-01-05T14:00:00Z" },
                { document_number: "2099-90002", status: "published", published_at: "2099-01-07",
                  published_url: "https://www.federalregister.gov/d/2099-90002", note: "FR documents API" }],
      runs: [{ run_id: "main-1", track: "main", source_id: "US-FR-DOCS", started_at: "2099-01-05T14:00:00Z" }] }) });
    expect(res.status).toBe(200);
    const r1 = db.prepare("SELECT stage, stage_detail, case_numbers FROM fr_documents WHERE document_number='2099-90001'").get() as any;
    expect(r1).toEqual({ stage: "admin_review:preliminary", stage_detail: "admin_review:preliminary", case_numbers: '["A-552-818"]' });
    const r2 = db.prepare("SELECT status, published_at FROM fr_documents WHERE document_number='2099-90002'").get() as any;
    expect(r2).toEqual({ status: "published", published_at: "2099-01-07" });
    expect((db.prepare("SELECT COUNT(*) n FROM fr_document_versions WHERE document_number='2099-90002' AND status='published'").get() as any).n).toBe(1);

    // the fast track must not erase PDF-derived detail when it revises the short title
    const changed = { ...fixture, results: fixture.results.map((d: any) => d.document_number === "2099-90001" ? { ...d, title: d.title + " (corrected)" } : d) };
    await pollPublicInspection(env, (async () => new Response(JSON.stringify(changed))) as any);
    const r3 = db.prepare("SELECT stage_detail, case_numbers FROM fr_documents WHERE document_number='2099-90001'").get() as any;
    expect(r3.stage_detail).toBe("admin_review:preliminary");
    expect(r3.case_numbers).toBe('["A-552-818"]');

    const work2 = (await (await call(env, "/api/collector/fr-work")).json()) as any;
    expect(work2.results.map((r: any) => r.document_number)).not.toContain("2099-90001");

    // a newer parser version brings the document back, and a fresh read overwrites with NULL too
    const work3 = (await (await call(env, "/api/collector/fr-work?parser=2")).json()) as any;
    expect(work3.results.map((r: any) => r.document_number)).toContain("2099-90001");
    await call(env, "/api/collector/fr-update", { method: "POST", body: JSON.stringify({ updates: [
      { document_number: "2099-90001", pdf_parsed: true, pdf_parser_version: 2, stage_detail: "admin_review:final",
        case_numbers: null, pdf_checked_at: "2099-01-06T00:00:00Z" }] }) });
    const r4 = db.prepare("SELECT stage_detail, case_numbers, pdf_parser_version FROM fr_documents WHERE document_number='2099-90001'").get() as any;
    expect(r4).toEqual({ stage_detail: "admin_review:final", case_numbers: null, pdf_parser_version: 2 });
    const work4 = (await (await call(env, "/api/collector/fr-work?parser=2")).json()) as any;
    expect(work4.results.map((r: any) => r.document_number)).not.toContain("2099-90001");
  });
});
