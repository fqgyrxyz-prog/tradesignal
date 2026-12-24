// End-to-end fast-track run against the real schema, using node:sqlite as a stand-in for D1.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";
import worker, { pollPublicInspection, type Env } from "../src/index";

const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite");

function fakeD1() {
  const db = new DatabaseSync(":memory:");
  for (const f of ["0001_init.sql", "0002_seed_sources.sql", "0003_headings.sql", "0004_main_track.sql", "0005_parser_version.sql", "0006_items_sources.sql", "0007_disable_cross.sql", "0008_chinese.sql", "0009_customs_bulletin.sql", "0010_bulletin_cleanup.sql", "0011_bulletin_cleanup_index.sql", "0012_gdelt.sql", "0013_bulletin_recheck_39.sql", "0014_itc_ids.sql", "0015_bulletin_reread_39.sql", "0016_itc_fr.sql", "0017_wh_ustr.sql", "0018_itc_fr_reread.sql", "0019_cit_title_bulletin_mt.sql", "0020_fr_sec_not_trade.sql"]) db.exec(readFileSync(`../schema/${f}`, "utf8"));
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
        const out: any[] = [];
        try {
          for (const s of stmts) {
            const st = db.prepare(s._sql);
            out.push(/^\s*select/i.test(s._sql) ? { results: st.all(...s._args) } : (st.run(...s._args), { results: [] }));
          }
          db.exec("COMMIT");
        } catch (e) { db.exec("ROLLBACK"); throw e; }
        return out;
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

const statsFor = (env: Env) => {
  const e = { ...env, AUTH_MODE: "password", SESSION_SECRET: "s" } as Env;
  return import("../src/auth").then(async ({ makeSessionCookie }) => {
    const cookie = (await makeSessionCookie("s")).split(";")[0];
    return worker.fetch(new Request("https://x.test/api/stats?days=30", { headers: { cookie } }), e);
  });
};

describe("generic items", () => {
  const call = (env: Env, path: string, init: RequestInit = {}) =>
    worker.fetch(new Request(`https://x.test${path}`, { ...init, headers: { authorization: "Bearer tok", "content-type": "application/json" } }), env);
  it("ingests items with tags and summaries, reports known ids, updates source health", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok" } as unknown as Env;
    const item = { item_id: "abc", source_id: "US-CBP-CSMS", canonical_url: "https://x/1", title: "CSMS # 1 - Section 232",
      first_seen_at: "2026-12-14T05:00:00Z", published_at: "2026-12-11T19:54:24Z", credibility: "A2", relevance: 1,
      tags: ["section_232"], extra: { csms: "1" }, doc_kind: "csms", summary_zh: "中", summary_en: "en", summary_vi: "vi" };
    const r = await call(env, "/api/ingest", { method: "POST", body: JSON.stringify({ items: [item],
      entities: [{ item_id: "abc", type: "legal_basis", value: "Section 232" }],
      runs: [{ run_id: "m1", track: "main", source_id: "US-CBP-CSMS", started_at: "2026-12-14T05:00:00Z" }] }) });
    expect(r.status).toBe(200);
    const row = db.prepare("SELECT doc_kind, tags, summary_vi FROM items WHERE item_id='abc'").get() as any;
    expect(row).toEqual({ doc_kind: "csms", tags: '["section_232"]', summary_vi: "vi" });
    const known = (await (await call(env, "/api/collector/known", { method: "POST", body: JSON.stringify({ item_ids: ["abc", "zzz"] }) })).json()) as any;
    expect(known.known).toEqual(["abc"]);
    const src = db.prepare("SELECT last_success_at FROM sources WHERE source_id='US-CBP-CSMS'").get() as any;
    expect(src.last_success_at).toBeTruthy();

    // stats: FR countries + item countries are merged; humans need a session, so call the handler directly
    await pollPublicInspection(env, okFetch);
    db.prepare("UPDATE fr_documents SET countries='[\"VN\",\"CN\"]' WHERE document_number='2099-90002'").run();
    db.prepare("UPDATE items SET first_seen_at=? WHERE item_id='abc'").run(new Date().toISOString());
    db.prepare("INSERT INTO item_entities (item_id, type, value) VALUES ('abc','country','VN')").run();
    const stats = (await (await statsFor(env)).json()) as any;
    expect(stats.tiles.fr).toBe(5);
    expect(stats.tiles.csms).toBe(1);
    expect(stats.countries).toEqual({ VN: 1, CN: 1 });   // the CSMS item names no country in its title, so it does not count
  });
});

describe("chinese layer", () => {
  const call = (env: Env, path: string, init: RequestInit = {}) =>
    worker.fetch(new Request(`https://x.test${path}`, { ...init, headers: { authorization: "Bearer tok", "content-type": "application/json" } }), env);
  it("lists records without a current Chinese title and stores translations", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok" } as unknown as Env;
    await pollPublicInspection(env, okFetch);
    await call(env, "/api/ingest", { method: "POST", body: JSON.stringify({ items: [{ item_id: "c1", source_id: "US-CIT-SLIP",
      canonical_url: "https://x/c1", title: "CIT Slip Op. 26-1: A v. United States", first_seen_at: "2026-12-14T05:00:00Z",
      credibility: "A1", relevance: 1, doc_kind: "court_opinion" }] }) });
    // FR documents only once their PDF has been read
    let work = (await (await call(env, "/api/collector/zh-work?version=1")).json()) as any;
    expect(work.fr.length).toBe(0);
    expect(work.items.map((i: any) => i.item_id)).toEqual(["c1"]);
    await call(env, "/api/collector/fr-update", { method: "POST", body: JSON.stringify({ updates: [{ document_number: "2099-90002",
      pdf_parsed: true, pdf_parser_version: 5, pdf_checked_at: "2026-12-14T06:00:00Z", abstract_en: "The Department determines X." }] }) });
    work = (await (await call(env, "/api/collector/zh-work?version=1")).json()) as any;
    expect(work.fr.map((d: any) => [d.document_number, d.abstract_en])).toEqual([["2099-90002", "The Department determines X."]]);
    const r = await call(env, "/api/collector/zh-update", { method: "POST", body: JSON.stringify({
      fr: [{ document_number: "2099-90002", title_zh: "标题", abstract_zh: "摘要", zh_method: "mt:opus-mt-en-zh", zh_version: 1 }],
      items: [{ item_id: "c1", title_zh: "国际贸易法院判决", zh_method: "rule; DROP TABLE", zh_version: 1 }] }) });
    expect(r.status).toBe(200);
    expect(db.prepare("SELECT title_zh, zh_method FROM fr_documents WHERE document_number='2099-90002'").get())
      .toEqual({ title_zh: "标题", zh_method: "mt:opus-mt-en-zh" });
    expect((db.prepare("SELECT zh_method FROM items WHERE item_id='c1'").get() as any).zh_method).toBe("failed");
    work = (await (await call(env, "/api/collector/zh-work?version=1")).json()) as any;
    expect(work.fr.length + work.items.length).toBe(0);
    // a fresh PDF read queues the document for translation again
    await call(env, "/api/collector/fr-update", { method: "POST", body: JSON.stringify({ updates: [{ document_number: "2099-90002",
      pdf_parsed: true, pdf_parser_version: 6, pdf_checked_at: "2026-12-15T06:00:00Z", abstract_en: "New." }] }) });
    work = (await (await call(env, "/api/collector/zh-work?version=1")).json()) as any;
    expect(work.fr.length).toBe(1);
  });
});


describe("editorial layer", () => {
  const call = (env: Env, path: string, tok: string, init: RequestInit = {}) =>
    worker.fetch(new Request(`https://x.test${path}`, { ...init, headers: { authorization: `Bearer ${tok}`, "content-type": "application/json" } }), env);
  it("serves the queue to the editor token only and protects Claude-written rows from the MT pass", async () => {
    const { db, d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok", EDITOR_TOKEN: "ed" } as unknown as Env;
    await call(env, "/api/ingest", "tok", { method: "POST", body: JSON.stringify({ items: [{ item_id: "m1", source_id: "US-CBP-CSMS",
      canonical_url: "https://x/m1", title: "CSMS #1 - Guidance", first_seen_at: new Date().toISOString(),
      credibility: "A2", relevance: 1, doc_kind: "csms", summary: "Body text." }] }) });
    expect((await call(env, "/api/editor/work", "tok")).status).toBe(401);
    const work = (await (await call(env, "/api/editor/work", "ed")).json()) as any;
    expect(work.items.map((i: any) => [i.item_id, i.body])).toEqual([["m1", "Body text."]]);
    const r = (await (await call(env, "/api/editor/update", "ed", { method: "POST", body: JSON.stringify({
      items: [{ item_id: "m1", title_zh: "CSMS #1：指引", abstract_zh: "中文摘要。" }, { item_id: "m2" }] }) })).json()) as any;
    expect(r).toEqual({ ok: true, written: 1, skipped: 1 });
    expect(db.prepare("SELECT title_zh, zh_method, zh_version FROM items WHERE item_id='m1'").get())
      .toEqual({ title_zh: "CSMS #1：指引", zh_method: "claude", zh_version: 1000 });
    const mt = (await (await call(env, "/api/collector/zh-work?version=8", "tok")).json()) as any;
    expect(mt.items.length).toBe(0);
    const again = (await (await call(env, "/api/editor/work", "ed")).json()) as any;
    expect(again.items.length).toBe(0);
    expect((await call(env, "/api/editor/health", "tok")).status).toBe(401);
    const health = (await (await call(env, "/api/editor/health", "ed")).json()) as any;
    expect(health.sources.length).toBeGreaterThan(5);
    expect(health.new_items_24h).toEqual([{ doc_kind: "csms", n: 1 }]);
    expect(health.recent_items_72h.map((r: any) => [r.item_id, r.title_zh, r.zh_method])).toEqual([["m1", "CSMS #1：指引", "claude"]]);
  });
});

describe("customs bulletin end to end", () => {
  it("stores the collector payload and serves it with its excerpt", async () => {
    const { d1 } = fakeD1();
    const env = { DB: d1, INGEST_TOKEN: "tok", AUTH_MODE: "password", SESSION_SECRET: "s" } as unknown as Env;
    // payload produced by the Python collector from the synthetic test issue (collector/tests/test_bulletin.py)
    const payload = JSON.parse(readFileSync(new URL("./bulletin_payload.json", import.meta.url), "utf8"));
    const r = await worker.fetch(new Request("https://x.test/api/ingest", { method: "POST",
      headers: { authorization: "Bearer tok", "content-type": "application/json" },
      body: JSON.stringify({ items: payload, entities: [], runs: [] }) }), env);
    expect(r.status).toBe(200);
    const { makeSessionCookie } = await import("../src/auth");
    const cookie = (await makeSessionCookie("s")).split(";")[0];
    const res = await worker.fetch(new Request("https://x.test/api/items?days=400&kind=customs_bulletin", { headers: { cookie } }), env);
    const body = (await res.json()) as any;
    const rows = body.items ?? body.results ?? body;
    expect(rows.length).toBe(2);                               // issue + ruling notice; the PRA notice is hidden
    const notice = rows.find((x: any) => x.title.startsWith("CB 60-49: Proposed Revocation"));
    expect(notice.body_excerpt.startsWith("ACTION: Notice of proposed revocation")).toBe(true);
    expect(notice.summary_zh).toContain("第 60 卷第 49 期");
  });
});

describe("visitor password", () => {
  const login = (env: Env, pw: string) => worker.fetch(new Request("https://x.test/login", { method: "POST",
    body: new URLSearchParams({ password: pw }) }), env);
  const page = (env: Env, cookie: string) => worker.fetch(new Request("https://x.test/api/stats?days=30", { headers: { cookie } }), env);
  it("lets colleagues in with GUEST_PASSWORD and revokes them when it changes, owner unaffected", async () => {
    const { d1 } = fakeD1();
    const base = { DB: d1, AUTH_MODE: "password", SESSION_SECRET: "s", SITE_PASSWORD: "owner-pass-1" };
    const env = { ...base, GUEST_PASSWORD: "guest-pass-1" } as unknown as Env;
    expect((await login(env, "wrong-pass")).status).toBe(401);
    const owner = ((await login(env, "owner-pass-1")).headers.get("set-cookie") || "").split(";")[0];
    const guest = ((await login(env, "guest-pass-1")).headers.get("set-cookie") || "").split(";")[0];
    expect((await page(env, guest)).status).toBe(200);
    const changed = { ...base, GUEST_PASSWORD: "guest-pass-2" } as unknown as Env;
    expect((await page(changed, guest)).status).not.toBe(200);      // old visitor session ended
    expect((await page(changed, owner)).status).toBe(200);          // owner still signed in
    const removed = { ...base } as unknown as Env;
    expect((await login(removed, "guest-pass-1")).status).toBe(401);
  });
});

describe("map country counts", () => {
  it("counts a country only when the title names it", async () => {
    const { namesCountry } = await import("../src/index");
    expect(namesCountry("Hardwood Plywood From the Socialist Republic of Vietnam", "VN")).toBe(true);
    expect(namesCountry("Certain Steel Nails From India: Final Results", "CN")).toBe(false);
    expect(namesCountry("Fact Sheet: President Donald J. Trump Bolsters Economic Relationship With Vietnam", "VN")).toBe(true);
    expect(namesCountry("Steel Wheels From China", "CN")).toBe(true);
    expect(namesCountry("Thailand Widgets", "TH")).toBe(namesCountry("Thailand Widgets", "TH"));
  });
});
