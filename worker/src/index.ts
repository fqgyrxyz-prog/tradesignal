// TradeSignal 2.0 Worker: fast track (cron), read API, write endpoints for collectors, login gate.
import { bearer, hasValidSession, makeSessionCookie, safeEqual } from "./auth";
import rules from "../../config/rules.json";
import { diff, parseDoc, PI_CURRENT_URL, shouldPoll, type PIDoc, type StoredRow } from "./frpi";

export interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
  AUTH_MODE?: string;        // "password" (built-in login) | "access" (Cloudflare Access in front)
  SITE_PASSWORD?: string;    // secret, password mode (owner)
  GUEST_PASSWORD?: string;   // secret, optional visitor password for colleagues; change or delete it to revoke all visitor sessions
  SESSION_SECRET?: string;   // secret, password mode
  INGEST_TOKEN?: string;     // secret, main track
  EDITOR_TOKEN?: string;     // secret, editorial layer
  GH_DISPATCH_TOKEN?: string; // secret, optional: fine-grained GitHub token (this repo, Actions: read & write)
  USER_AGENT?: string;
}

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex" },
  });
const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");

// ---------------------------------------------------------------- auth gate
async function isHuman(req: Request, env: Env): Promise<boolean> {
  // "access" mode is disabled until Cf-Access-Jwt-Assertion signature verification is implemented:
  // a bare header check could be spoofed by anyone reaching the workers.dev hostname directly.
  if (env.AUTH_MODE === "access") return false;
  if (env.AUTH_MODE === "password" && env.SESSION_SECRET) {
    if (await hasValidSession(req, env.SESSION_SECRET)) return true;
    return !!env.GUEST_PASSWORD && hasValidSession(req, guestSecret(env));
  }
  return false; // auth not configured -> nothing is served
}

const LOGIN_PAGE = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="robots" content="noindex">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>贸观 TradeSignal · 登录</title>
<style>body{font:15px system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;background:#0f172a;color:#e2e8f0}
form{background:#1e293b;padding:28px;border-radius:12px;width:280px}input,button{width:100%;box-sizing:border-box;padding:10px;margin-top:12px;border-radius:8px;border:1px solid #334155;font:inherit}
button{background:#2563eb;color:#fff;border:0;cursor:pointer}p{color:#f87171;min-height:1em;margin:8px 0 0}</style>
<form method="post" action="/login"><b>贸观 TradeSignal</b><input type="password" name="password" placeholder="密码 / Password" autofocus required><button>登录</button><p>__MSG__</p></form></html>`;

/** Visitor sessions are signed with a key that depends on the visitor password, so changing or deleting
 *  GUEST_PASSWORD ends every visitor session at once while the owner stays signed in. */
function guestSecret(env: Env): string {
  return `${env.SESSION_SECRET}|guest|${env.GUEST_PASSWORD}`;
}

async function handleLogin(req: Request, env: Env): Promise<Response> {
  const html = (msg: string, status = 200) =>
    new Response(LOGIN_PAGE.replace("__MSG__", msg), { status, headers: { "content-type": "text/html; charset=utf-8" } });
  if (env.AUTH_MODE !== "password" || !env.SITE_PASSWORD || !env.SESSION_SECRET) return html("登录未配置", 503);
  if (req.method !== "POST") return html("");
  const form = await req.formData();
  const pw = String(form.get("password") || "");
  let secret: string | null = null;
  if (safeEqual(pw, env.SITE_PASSWORD)) secret = env.SESSION_SECRET;
  else if (env.GUEST_PASSWORD && env.GUEST_PASSWORD.length >= 8 && safeEqual(pw, env.GUEST_PASSWORD)) secret = guestSecret(env);
  if (!secret) {
    await new Promise((r) => setTimeout(r, 1200)); // slow down guessing
    return html("密码错误", 401);
  }
  return new Response(null, { status: 303, headers: { location: "/", "set-cookie": await makeSessionCookie(secret) } });
}

// ---------------------------------------------------------------- read API
async function apiPI(url: URL, env: Env): Promise<Response> {
  const days = Math.min(Math.max(Number(url.searchParams.get("days") || 30), 1), 90);
  const since = new Date(Date.now() - days * 864e5).toISOString();
  const includeLow = url.searchParams.get("all") === "1";   // routine notices are hidden unless asked for
  const { results } = await env.DB.prepare(
    `SELECT document_number, title, heading, subject, relevance, doc_type, agencies, filing_type, status, stage,
            stage_detail, case_numbers, countries, products, effective_on, published_title, summary_zh, summary_en, summary_vi,
            abstract_en, title_zh, abstract_zh, zh_method, pi_first_seen_at, pi_filed_at, scheduled_pub_date, published_at, pi_pdf_url, published_url
       FROM fr_documents
      WHERE (trade_relevant = 1 OR ?) AND pi_first_seen_at >= ?
      ORDER BY pi_first_seen_at DESC LIMIT 500`,
  ).bind(includeLow ? 1 : 0, since).all();
  return json({ days, include_low: includeLow, results });
}

async function apiHealth(env: Env): Promise<Response> {
  const { results } = await env.DB.prepare(
    `SELECT source_id, name, level, track, enabled, last_checked_at, last_success_at, consecutive_failures, disabled_reason
       FROM sources ORDER BY enabled DESC, level, source_id`,
  ).all();
  return json({ generated_at: nowIso(), sources: results });
}

// ---------------------------------------------------------------- write API (machines)
async function apiIngest(req: Request, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const body = (await req.json()) as { items?: any[]; entities?: any[]; runs?: any[] };
  const items = (body.items || []).slice(0, 200);
  const entities = (body.entities || []).slice(0, 2000);
  const stmts: D1PreparedStatement[] = [];
  for (const it of items) {
    stmts.push(env.DB.prepare(
      `INSERT INTO items (item_id, source_id, canonical_url, title, lang, published_at, published_tz, first_seen_at,
                          content_hash, title_simhash, summary, credibility, relevance, relevance_hits, status, is_statement,
                          tags, extra, doc_kind, summary_zh, summary_en, summary_vi)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
       ON CONFLICT(item_id) DO UPDATE SET title=excluded.title, summary=excluded.summary,
            published_at=COALESCE(excluded.published_at, items.published_at), content_hash=excluded.content_hash,
            relevance=excluded.relevance, relevance_hits=excluded.relevance_hits, tags=excluded.tags, extra=excluded.extra,
            summary_zh=excluded.summary_zh, summary_en=excluded.summary_en, summary_vi=excluded.summary_vi`,
    ).bind(it.item_id, it.source_id, it.canonical_url, it.title, it.lang ?? null, it.published_at ?? null,
           it.published_tz ?? null, it.first_seen_at, it.content_hash ?? null, it.title_simhash ?? null,
           it.summary ?? null, it.credibility, it.relevance ?? 0, JSON.stringify(it.relevance_hits ?? []),
           it.status ?? "active", it.is_statement ? 1 : 0, JSON.stringify(it.tags ?? []), JSON.stringify(it.extra ?? {}),
           it.doc_kind ?? null, it.summary_zh ?? null, it.summary_en ?? null, it.summary_vi ?? null));
  }
  for (const e of entities) {
    stmts.push(env.DB.prepare(
      `INSERT OR IGNORE INTO item_entities (item_id, type, value, snippet) VALUES (?,?,?,?)`,
    ).bind(e.item_id, e.type, e.value, e.snippet ?? null));
  }
  for (const r of body.runs || []) stmts.push(runStmt(env, r), ...sourceHealthStmts(env, r));
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, items: items.length, entities: entities.length });
}

async function apiAnnotations(req: Request, env: Env): Promise<Response> {
  if (!env.EDITOR_TOKEN || !safeEqual(bearer(req), env.EDITOR_TOKEN)) return json({ error: "unauthorized" }, 401);
  const body = (await req.json()) as { annotations?: any[] };
  const rows = (body.annotations || []).slice(0, 200);
  const stmts = rows.map((a) => env.DB.prepare(
    `INSERT INTO annotations (target_type, target_id, title_zh, title_en, title_vi, summary_zh, importance,
                              importance_reason, merge_suggestion, producer, created_at)
     VALUES (?,?,?,?,?,?,?,?,?,'claude',?)`,
  ).bind(a.target_type, a.target_id, a.title_zh ?? null, a.title_en ?? null, a.title_vi ?? null,
         a.summary_zh ?? null, a.importance ?? null, a.importance_reason ?? null, a.merge_suggestion ?? null, nowIso()));
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, annotations: rows.length });
}

// ---------------------------------------------------------------- main-track endpoints (INGEST_TOKEN)
const FR_STATUSES = new Set(["pi_regular", "pi_special", "published", "revised", "withdrawn", "missing_check"]);

/** Work list for the main track: documents whose PDF has not been read, and documents that left PI. */
async function apiCollectorWork(req: Request, url: URL, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const limit = Math.min(Math.max(Number(url.searchParams.get("limit") || 40), 1), 100);
  const parser = Math.max(Number(url.searchParams.get("parser") || 1), 1);   // current PDF parser version
  const recheckBefore = new Date(Date.now() - 2 * 3600e3).toISOString().replace(/\.\d{3}Z$/, "Z");
  const { results } = await env.DB.prepare(
    `SELECT document_number, title, subject, agencies, status, stage, stage_detail, case_numbers, countries, products,
            pi_pdf_url, scheduled_pub_date, published_at, effective_on, pdf_checked_at, pdf_parser_version, resolve_checked_at
       FROM fr_documents
      WHERE (status = 'missing_check' AND (resolve_checked_at IS NULL OR resolve_checked_at < ?))
         OR (trade_relevant = 1 AND status <> 'withdrawn'
             AND (pdf_checked_at IS NULL OR pdf_parser_version < ?))
      ORDER BY pi_first_seen_at DESC LIMIT ?`,
  ).bind(recheckBefore, parser, limit).all();
  return json({ generated_at: nowIso(), results });
}

/** Write main-track findings. A null field keeps the stored value. */
async function apiCollectorUpdate(req: Request, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const body = (await req.json()) as { updates?: any[]; runs?: any[] };
  const ts = nowIso();
  const stmts: D1PreparedStatement[] = [];
  const ups = (body.updates || []).slice(0, 100);
  for (const u of ups) {
    if (!u?.document_number) continue;
    const status = u.status && FR_STATUSES.has(u.status) ? u.status : null;
    const arr = (v: unknown) => (Array.isArray(v) ? JSON.stringify(v) : null);
    if (status) {
      stmts.push(env.DB.prepare(
        `INSERT OR IGNORE INTO fr_document_versions (document_number, observed_at, status, title, pdf_url, note)
         SELECT document_number, ?, ?, COALESCE(?, title), NULL, ? FROM fr_documents
          WHERE document_number = ? AND status <> ?`,
      ).bind(new Date().toISOString(), status, u.published_title ?? null, String(u.note ?? "main track").slice(0, 300), u.document_number, status));
    }
    // pdf_parsed = 1: a fresh PDF read replaces every PDF-derived field, including with "unknown" (NULL).
    const p = u.pdf_parsed ? 1 : 0;
    stmts.push(env.DB.prepare(
      `UPDATE fr_documents SET
          status = COALESCE(?1, status), published_at = COALESCE(?2, published_at), published_url = COALESCE(?3, published_url),
          published_title = COALESCE(?4, published_title),
          stage_detail = CASE WHEN ?5 = 1 THEN ?6 ELSE COALESCE(?6, stage_detail) END,
          case_numbers = CASE WHEN ?5 = 1 THEN ?7 ELSE COALESCE(?7, case_numbers) END,
          countries    = CASE WHEN ?5 = 1 THEN ?8 ELSE COALESCE(?8, countries) END,
          products     = CASE WHEN ?5 = 1 THEN ?9 ELSE COALESCE(?9, products) END,
          effective_on = CASE WHEN ?5 = 1 THEN ?10 ELSE COALESCE(?10, effective_on) END,
          pdf_checked_at = COALESCE(?11, pdf_checked_at),
          pdf_parser_version = COALESCE(?12, pdf_parser_version),
          pdf_error = CASE WHEN ?5 = 1 THEN NULL ELSE COALESCE(?13, pdf_error) END,
          resolve_checked_at = COALESCE(?14, resolve_checked_at), updated_at = ?15,
          summary_zh = COALESCE(?17, summary_zh), summary_en = COALESCE(?18, summary_en), summary_vi = COALESCE(?19, summary_vi),
          abstract_en = CASE WHEN ?5 = 1 THEN ?20 ELSE COALESCE(?20, abstract_en) END,
          zh_version = CASE WHEN ?5 = 1 THEN NULL ELSE zh_version END
        WHERE document_number = ?16`,
    ).bind(status, u.published_at ?? null, u.published_url ?? null, u.published_title ?? null, p,
           u.stage_detail ?? null, arr(u.case_numbers), arr(u.countries), arr(u.products), u.effective_on ?? null,
           u.pdf_checked_at ?? null, Number.isInteger(u.pdf_parser_version) ? u.pdf_parser_version : null,
           u.pdf_error ?? null, u.resolve_checked_at ?? null, ts, u.document_number,
           u.summary_zh ?? null, u.summary_en ?? null, u.summary_vi ?? null,
           typeof u.abstract_en === "string" ? u.abstract_en.slice(0, 2000) : null));
  }
  for (const r of body.runs || []) stmts.push(runStmt(env, r), ...sourceHealthStmts(env, r));
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, updates: ups.length });
}

function sourceHealthStmts(env: Env, r: any): D1PreparedStatement[] {
  if (!r?.source_id) return [];
  const ts = nowIso();
  return [r.error_type
    ? env.DB.prepare(`UPDATE sources SET last_checked_at=?, consecutive_failures=consecutive_failures+1 WHERE source_id=?`).bind(ts, r.source_id)
    : env.DB.prepare(`UPDATE sources SET last_checked_at=?, last_success_at=?, consecutive_failures=0 WHERE source_id=?`).bind(ts, ts, r.source_id)];
}

/** Records whose Chinese title is missing or older than the collector's current method. */
async function apiZhWork(req: Request, url: URL, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const limit = Math.min(Math.max(Number(url.searchParams.get("limit") || 60), 1), 200);
  const version = Math.max(Number(url.searchParams.get("version") || 1), 1);
  // FR documents wait until their PDF has been read, so the abstract can be translated together with the title.
  const fr = await env.DB.prepare(
    `SELECT document_number, title, subject, abstract_en FROM fr_documents
      WHERE trade_relevant = 1 AND status <> 'withdrawn' AND pdf_checked_at IS NOT NULL
        AND (zh_version IS NULL OR zh_version < ?)
      ORDER BY pi_first_seen_at DESC LIMIT ?`,
  ).bind(version, limit).all();
  const items = await env.DB.prepare(
    `SELECT item_id, doc_kind, title, summary, extra FROM items
      WHERE status = 'active' AND (zh_version IS NULL OR zh_version < ?) AND (doc_kind <> 'news' OR relevance >= 0.5)
      ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT ?`,
  ).bind(version, limit).all();
  return json({ generated_at: nowIso(), fr: fr.results, items: items.results });
}

async function apiZhUpdate(req: Request, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const body = (await req.json()) as { fr?: any[]; items?: any[] };
  const str = (v: unknown, n: number) => (typeof v === "string" && v.trim() ? v.trim().slice(0, n) : null);
  const method = (v: unknown) => (typeof v === "string" && /^(rule|failed|editor|mt:[\w.\-]{1,40})$/.test(v) ? v : "failed");
  const ver = (v: unknown) => (Number.isInteger(v) ? (v as number) : 1);
  const stmts: D1PreparedStatement[] = [];
  for (const u of (body.fr || []).slice(0, 200)) {
    if (!u?.document_number) continue;
    stmts.push(env.DB.prepare(
      `UPDATE fr_documents SET title_zh = ?, abstract_zh = ?, zh_method = ?, zh_version = ? WHERE document_number = ?`,
    ).bind(str(u.title_zh, 400), str(u.abstract_zh, 2000), method(u.zh_method), ver(u.zh_version), u.document_number));
  }
  for (const u of (body.items || []).slice(0, 200)) {
    if (!u?.item_id) continue;
    stmts.push(env.DB.prepare(
      `UPDATE items SET title_zh = ?, abstract_zh = ?, zh_method = ?, zh_version = ? WHERE item_id = ?`,
    ).bind(str(u.title_zh, 400), str(u.abstract_zh, 2000), method(u.zh_method), ver(u.zh_version), u.item_id));
  }
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, fr: (body.fr || []).length, items: (body.items || []).length });
}

// ---------------------------------------------------------------- editorial layer (Claude-written Chinese)
// EDITOR_TOKEN may only read the editing queue and write Chinese titles/abstracts; it cannot ingest or delete.
// Rows written here get zh_version 1000, so the machine-translation pass never overwrites them.
const EDITOR_VERSION = 1000;

async function apiEditorWork(req: Request, url: URL, env: Env): Promise<Response> {
  if (!env.EDITOR_TOKEN || !safeEqual(bearer(req), env.EDITOR_TOKEN)) return json({ error: "unauthorized" }, 401);
  const limit = Math.min(Math.max(Number(url.searchParams.get("limit") || 30), 1), 100);
  const days = Math.min(Math.max(Number(url.searchParams.get("days") || 45), 1), 400);
  const since = new Date(Date.now() - days * 86400_000).toISOString();
  const fr = await env.DB.prepare(
    `SELECT document_number, title, subject, agencies, stage_detail, case_numbers, countries, abstract_en,
            title_zh, abstract_zh, zh_method, COALESCE(published_url, pi_pdf_url) AS url, pi_first_seen_at AS seen
       FROM fr_documents
      WHERE trade_relevant = 1 AND status <> 'withdrawn' AND pdf_checked_at IS NOT NULL
        AND (zh_version IS NULL OR zh_version < ?1) AND pi_first_seen_at >= ?2
      ORDER BY pi_first_seen_at DESC LIMIT ?3`,
  ).bind(EDITOR_VERSION, since, limit).all();
  // official items first; media reports are many, so only the most relevant few join the editing queue
  const items = await env.DB.prepare(
    `SELECT item_id, doc_kind, source_id, title, substr(summary, 1, 2500) AS body, canonical_url AS url,
            COALESCE(published_at, first_seen_at) AS seen, title_zh, abstract_zh, zh_method
       FROM items
      WHERE status = 'active' AND relevance >= 0.5 AND doc_kind <> 'news' AND (zh_version IS NULL OR zh_version < ?1)
        AND COALESCE(published_at, first_seen_at) >= ?2
      ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT ?3`,
  ).bind(EDITOR_VERSION, since, limit).all();
  const news = await env.DB.prepare(
    `SELECT item_id, doc_kind, source_id, title, NULL AS body, canonical_url AS url, extra,
            COALESCE(published_at, first_seen_at) AS seen, title_zh, abstract_zh, zh_method
       FROM items
      WHERE status = 'active' AND doc_kind = 'news' AND relevance >= 0.8 AND (zh_version IS NULL OR zh_version < ?1)
        AND COALESCE(published_at, first_seen_at) >= ?2
      ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT 25`,
  ).bind(EDITOR_VERSION, new Date(Date.now() - 3 * 86400_000).toISOString()).all();
  return json({ generated_at: nowIso(), fr: fr.results, items: [...items.results, ...news.results] });
}

/** Operational health for the monitoring task (exported to the public editorial branch; public facts only). */
async function apiEditorHealth(req: Request, env: Env): Promise<Response> {
  if (!env.EDITOR_TOKEN || !safeEqual(bearer(req), env.EDITOR_TOKEN)) return json({ error: "unauthorized" }, 401);
  const day = new Date(Date.now() - 864e5).toISOString();
  const since72 = new Date(Date.now() - 3 * 864e5).toISOString();
  const [sources, errors, runs, newItems, newFr, pendingItems, pendingFr, recentItems, recentFr] = await env.DB.batch([
    env.DB.prepare(`SELECT source_id, name, enabled, last_checked_at, last_success_at, consecutive_failures, disabled_reason
                      FROM sources ORDER BY source_id`),
    env.DB.prepare(`SELECT source_id, started_at, error_type, substr(error_detail, 1, 300) AS error_detail FROM runs
                     WHERE started_at >= ? AND error_type IS NOT NULL ORDER BY started_at DESC LIMIT 40`).bind(day),
    env.DB.prepare(`SELECT source_id, COUNT(*) AS runs, SUM(CASE WHEN error_type IS NULL THEN 0 ELSE 1 END) AS failed,
                           SUM(new_count) AS new_items FROM runs WHERE started_at >= ? GROUP BY source_id`).bind(day),
    env.DB.prepare(`SELECT doc_kind, COUNT(*) AS n FROM items WHERE first_seen_at >= ? GROUP BY doc_kind`).bind(day),
    env.DB.prepare(`SELECT COUNT(*) AS n FROM fr_documents WHERE pi_first_seen_at >= ? AND trade_relevant = 1`).bind(day),
    env.DB.prepare(`SELECT doc_kind, zh_method, COUNT(*) AS n FROM items
                     WHERE status = 'active' AND relevance >= 0.5 AND (zh_method IS NULL OR zh_method IN ('editor', 'failed'))
                       AND COALESCE(published_at, first_seen_at) >= ? GROUP BY doc_kind, zh_method`)
      .bind(new Date(Date.now() - 7 * 864e5).toISOString()),
    env.DB.prepare(`SELECT COALESCE(zh_method, 'none') AS zh_method, COUNT(*) AS n FROM fr_documents
                     WHERE trade_relevant = 1 AND pi_first_seen_at >= ? GROUP BY zh_method`)
      .bind(new Date(Date.now() - 7 * 864e5).toISOString()),
    // what the site holds for the last 72 hours, so the monitor can compare it with the sources themselves
    env.DB.prepare(`SELECT item_id, source_id, doc_kind, substr(title, 1, 300) AS title, canonical_url AS url, published_at,
                           first_seen_at, relevance, status, substr(title_zh, 1, 300) AS title_zh, substr(abstract_zh, 1, 600) AS abstract_zh,
                           zh_method FROM items WHERE first_seen_at >= ? OR COALESCE(published_at, '') >= ?
                     ORDER BY first_seen_at DESC LIMIT 400`).bind(since72, since72),
    env.DB.prepare(`SELECT document_number, substr(title, 1, 300) AS title, trade_relevant, status, pi_first_seen_at, published_at,
                           substr(title_zh, 1, 300) AS title_zh, substr(abstract_zh, 1, 600) AS abstract_zh, zh_method,
                           COALESCE(published_url, pi_pdf_url) AS url
                      FROM fr_documents WHERE pi_first_seen_at >= ? ORDER BY pi_first_seen_at DESC LIMIT 400`).bind(since72),
  ]);
  return json({ generated_at: nowIso(), recent_items_72h: recentItems.results, recent_fr_72h: recentFr.results,
                sources: sources.results, errors_24h: errors.results, runs_24h: runs.results,
                new_items_24h: newItems.results, new_fr_24h: Number((newFr.results as any[])[0]?.n || 0),
                zh_items_7d_untranslated: pendingItems.results, zh_fr_7d_by_method: pendingFr.results });
}

async function apiEditorUpdate(req: Request, env: Env): Promise<Response> {
  if (!env.EDITOR_TOKEN || !safeEqual(bearer(req), env.EDITOR_TOKEN)) return json({ error: "unauthorized" }, 401);
  const body = (await req.json()) as { fr?: any[]; items?: any[] };
  const str = (v: unknown, n: number) => (typeof v === "string" && v.trim() ? v.trim().slice(0, n) : null);
  const stmts: D1PreparedStatement[] = [];
  let skipped = 0;
  for (const u of (body.fr || []).slice(0, 100)) {
    const t = str(u?.title_zh, 200), a = str(u?.abstract_zh, 1500);
    if (!u?.document_number || !t) { skipped++; continue; }
    stmts.push(env.DB.prepare(
      `UPDATE fr_documents SET title_zh = ?, abstract_zh = COALESCE(?, abstract_zh), zh_method = 'claude', zh_version = ? WHERE document_number = ?`,
    ).bind(t, a, EDITOR_VERSION, u.document_number));
  }
  for (const u of (body.items || []).slice(0, 100)) {
    const t = str(u?.title_zh, 200), a = str(u?.abstract_zh, 1500);
    if (!u?.item_id || !t) { skipped++; continue; }
    stmts.push(env.DB.prepare(
      `UPDATE items SET title_zh = ?, abstract_zh = COALESCE(?, abstract_zh), zh_method = 'claude', zh_version = ? WHERE item_id = ?`,
    ).bind(t, a, EDITOR_VERSION, u.item_id));
  }
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, written: stmts.length, skipped });
}

/** Which of these item ids are already stored? Lets collectors skip unchanged items (saves D1 writes). */
async function apiCollectorKnown(req: Request, env: Env): Promise<Response> {
  if (!env.INGEST_TOKEN || !safeEqual(bearer(req), env.INGEST_TOKEN)) return json({ error: "unauthorized" }, 401);
  const ids = ((await req.json()) as { item_ids?: string[] }).item_ids?.filter((x) => typeof x === "string").slice(0, 900) ?? [];
  const known: string[] = [];
  for (let i = 0; i < ids.length; i += 90) {           // D1 allows at most 100 bound parameters per query
    const chunk = ids.slice(i, i + 90);
    const { results } = await env.DB.prepare(
      `SELECT item_id FROM items WHERE item_id IN (${chunk.map(() => "?").join(",")})`,
    ).bind(...chunk).all<{ item_id: string }>();
    known.push(...(results || []).map((r) => r.item_id));
  }
  return json({ known });
}

/** Items from non-FR sources for the website. */
async function apiItems(url: URL, env: Env): Promise<Response> {
  const days = Math.min(Math.max(Number(url.searchParams.get("days") || 30), 1), 365);
  const since = new Date(Date.now() - days * 864e5).toISOString();
  const kind = url.searchParams.get("kind") || "";
  const includeLow = url.searchParams.get("all") === "1";
  const limit = Math.min(Math.max(Number(url.searchParams.get("limit") || 300), 1), 300);
  const { results } = await env.DB.prepare(
    `SELECT item_id, source_id, doc_kind, canonical_url, title, published_at, first_seen_at, credibility, relevance,
            tags, extra, summary_zh, summary_en, summary_vi, title_zh, abstract_zh, zh_method,
            CASE WHEN doc_kind IN ('csms', 'customs_bulletin') THEN substr(summary, 1, 600) END AS body_excerpt
       FROM items
      WHERE COALESCE(published_at, first_seen_at) >= ? AND status = 'active' AND (? = '' OR doc_kind = ?) AND (relevance >= 0.5 OR ?)
      ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT ?`,
  ).bind(since, kind, kind, includeLow ? 1 : 0, limit).all();
  return json({ days, kind, include_low: includeLow, results });
}

const COUNTRY_NAMES = (rules as any).countries as Record<string, { en?: string[]; zh?: string[]; vi?: string[] }>;
const countryPatterns = new Map<string, RegExp[]>();
/** True when the title names the country (aliases from config/rules.json; Latin names need word boundaries). */
export function namesCountry(title: string, code: string): boolean {
  let pats = countryPatterns.get(code);
  if (!pats) {
    const names = COUNTRY_NAMES[code] || {};
    pats = [...(names.en || []), ...(names.zh || []), ...(names.vi || [])].map((n) =>
      n === "EU" ? /(?<![A-Za-z])EU(?![A-Za-z])/
        : /^[A-Za-z0-9 .\-]+$/.test(n) ? new RegExp(`(?<![A-Za-z])${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![A-Za-z])`, "i")
        : new RegExp(n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    countryPatterns.set(code, pats);
  }
  const t = title.replace(/[\u2010-\u2014\u2212]/g, "-");
  return pats.some((p) => p.test(t));
}

/** Counts for the home page: tiles per content type and countries named in record titles (FR + other sources). */
async function apiStats(url: URL, env: Env): Promise<Response> {
  const days = Math.min(Math.max(Number(url.searchParams.get("days") || 30), 1), 365);
  const since = new Date(Date.now() - days * 864e5).toISOString();
  const [fr, kinds, frCountries, itemCountries, health] = await env.DB.batch([
    env.DB.prepare(`SELECT COUNT(*) AS n FROM fr_documents WHERE trade_relevant = 1 AND pi_first_seen_at >= ?`).bind(since),
    env.DB.prepare(`SELECT doc_kind AS kind, COUNT(*) AS n FROM items WHERE COALESCE(published_at, first_seen_at) >= ?
                    AND relevance >= 0.5 AND status = 'active' GROUP BY doc_kind`).bind(since),
    env.DB.prepare(`SELECT j.value AS country, f.title AS title FROM fr_documents f, json_each(f.countries) j
                    WHERE f.trade_relevant = 1 AND f.pi_first_seen_at >= ? AND f.countries IS NOT NULL`).bind(since),
    env.DB.prepare(`SELECT DISTINCT e.value AS country, e.item_id AS id, i.title AS title FROM item_entities e JOIN items i ON i.item_id = e.item_id
                    WHERE e.type = 'country' AND COALESCE(i.published_at, i.first_seen_at) >= ? AND i.relevance >= 0.5
                      AND i.doc_kind <> 'news' AND i.status = 'active'`).bind(since),
    env.DB.prepare(`SELECT MAX(last_success_at) AS last_success, SUM(CASE WHEN consecutive_failures > 0 THEN 1 ELSE 0 END) AS failing,
                    COUNT(*) AS sources FROM sources WHERE enabled = 1`),
  ]);
  const countries: Record<string, number> = {};
  // a record counts for a country only when the country is named in its title (directly concerned),
  // not when it is merely mentioned in the body (e.g. a comparison country)
  for (const r of [...(frCountries.results as any[]), ...(itemCountries.results as any[])]) {
    if (namesCountry(String(r.title || ""), r.country)) countries[r.country] = (countries[r.country] || 0) + 1;
  }
  const tiles: Record<string, number> = { fr: Number((fr.results as any[])[0]?.n || 0) };
  for (const r of kinds.results as any[]) tiles[r.kind || "other"] = Number(r.n);
  return json({ days, tiles, countries, health: (health.results as any[])[0] || {} });
}

function runStmt(env: Env, r: any): D1PreparedStatement {
  return env.DB.prepare(
    `INSERT OR REPLACE INTO runs (run_id, track, source_id, started_at, finished_at, read_count, new_count,
                                  changed_count, filtered_count, error_type, error_detail, cost_note)
     VALUES (?,?,?,?,?,?,?,?,?,?,?,?)`,
  ).bind(r.run_id, r.track, r.source_id ?? null, r.started_at, r.finished_at ?? null, r.read_count ?? 0,
         r.new_count ?? 0, r.changed_count ?? 0, r.filtered_count ?? 0, r.error_type ?? null,
         r.error_detail ?? null, r.cost_note ?? null);
}

// ---------------------------------------------------------------- fast track: FR public inspection
export async function pollPublicInspection(env: Env, fetcher: typeof fetch = fetch): Promise<Record<string, unknown>> {
  const started = nowIso();
  const runId = `fast-pi-${started}`;
  const source = "US-FR-PI";
  try {
    const res = await fetcher(PI_CURRENT_URL, {
      headers: { "user-agent": env.USER_AGENT || "TradeSignal/0.1 (private research monitor)", accept: "application/json" },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = (await res.json()) as { results?: any[] };
    const all = (payload.results || []).map(parseDoc).filter((d): d is PIDoc => d !== null);
    const relevant = all.filter((d) => d.relevance !== "none");

    const { results: storedRows } = await env.DB.prepare(
      `SELECT document_number, title, status FROM fr_documents WHERE status IN ('pi_regular','pi_special')`,
    ).all<StoredRow>();
    const changes = diff(relevant, storedRows || []);
    const ts = nowIso();
    const byNum = new Map(relevant.map((d) => [d.document_number, d]));
    const stmts: D1PreparedStatement[] = [];
    for (const c of changes) {
      if (c.kind === "missing_check") {
        stmts.push(env.DB.prepare(`UPDATE fr_documents SET status='missing_check', updated_at=? WHERE document_number=?`)
          .bind(ts, c.document_number));
      } else {
        const d = byNum.get(c.document_number)!;
        stmts.push(env.DB.prepare(
          `INSERT INTO fr_documents (document_number, title, doc_type, agencies, filing_type, pi_first_seen_at, pi_filed_at,
                                     pi_pdf_url, pi_last_seen_at, scheduled_pub_date, status, trade_relevant, stage,
                                     heading, subject, relevance, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(document_number) DO UPDATE SET title=excluded.title, filing_type=excluded.filing_type,
                pi_pdf_url=excluded.pi_pdf_url, pi_last_seen_at=excluded.pi_last_seen_at, status=excluded.status,
                trade_relevant=excluded.trade_relevant, stage=excluded.stage, heading=excluded.heading,
                subject=excluded.subject, relevance=excluded.relevance, updated_at=excluded.updated_at`,
        ).bind(d.document_number, d.title, d.doc_type, JSON.stringify(d.agencies), d.filing_type, ts, d.filed_at,
               d.pdf_url, ts, d.scheduled_pub_date, d.status, d.relevance === "low" ? 0 : 1,
               [d.proceeding, d.phase].filter(Boolean).join(":") || null, d.heading, d.subject, d.relevance, ts));
      }
      stmts.push(env.DB.prepare(
        `INSERT OR IGNORE INTO fr_document_versions (document_number, observed_at, status, title, pdf_url, note) VALUES (?,?,?,?,?,?)`,
      ).bind(c.document_number, ts, c.kind, byNum.get(c.document_number)?.title ?? null,
             byNum.get(c.document_number)?.pdf_url ?? null, c.detail));
    }
    stmts.push(runStmt(env, { run_id: runId, track: "fast", source_id: source, started_at: started, finished_at: nowIso(),
      read_count: all.length, new_count: changes.filter((c) => c.kind === "new").length,
      changed_count: changes.filter((c) => c.kind !== "new").length, filtered_count: all.length - relevant.length }));
    stmts.push(env.DB.prepare(
      `UPDATE sources SET last_checked_at=?, last_success_at=?, consecutive_failures=0 WHERE source_id=?`,
    ).bind(ts, ts, source));
    await env.DB.batch(stmts);
    return { ok: true, read: all.length, relevant: relevant.length, changes: changes.length };
  } catch (err) {
    const ts = nowIso();
    await env.DB.batch([
      runStmt(env, { run_id: runId, track: "fast", source_id: source, started_at: started, finished_at: ts,
        error_type: "fetch_or_parse", error_detail: String(err).slice(0, 500) }),
      // last_success_at is NOT advanced on failure; stored rows are left untouched.
      env.DB.prepare(`UPDATE sources SET last_checked_at=?, consecutive_failures=consecutive_failures+1 WHERE source_id=?`)
        .bind(ts, source),
    ]);
    return { ok: false, error: String(err) };
  }
}

// ---------------------------------------------------------------- entry points
// GitHub runs scheduled workflows late or not at all at busy times (seen 2026-12-15: a "every 30 min" schedule
// ran every 1.5-2 h). With GH_DISPATCH_TOKEN set, the Worker's own cron starts the Collect workflow twice an hour.
export const COLLECT_REPO = "fqgyrxyz-prog/tradesignal";
export function shouldDispatchCollect(at: Date): boolean {
  const m = at.getUTCMinutes();
  return m === 5 || m === 35;            // the cron fires every 5 minutes; dispatch on two of those ticks
}

export async function dispatchCollect(env: Env, fetcher: typeof fetch = fetch): Promise<number> {
  const r = await fetcher(`https://api.github.com/repos/${COLLECT_REPO}/actions/workflows/collect.yml/dispatches`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`, accept: "application/vnd.github+json",
               "x-github-api-version": "2022-11-28", "user-agent": env.USER_AGENT || "TradeSignal",
               "content-type": "application/json" },
    body: JSON.stringify({ ref: "main" }),
  });
  if (r.status !== 204) console.log(`collect dispatch failed: HTTP ${r.status}`);
  return r.status;
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    if (url.pathname === "/robots.txt") return new Response("User-agent: *\nDisallow: /\n");
    if (url.pathname === "/login") return handleLogin(req, env);
    if (req.method === "POST" && url.pathname === "/api/ingest") return apiIngest(req, env);
    if (req.method === "POST" && url.pathname === "/api/annotations") return apiAnnotations(req, env);
    if (req.method === "GET" && url.pathname === "/api/collector/fr-work") return apiCollectorWork(req, url, env);
    if (req.method === "POST" && url.pathname === "/api/collector/fr-update") return apiCollectorUpdate(req, env);
    if (req.method === "POST" && url.pathname === "/api/collector/known") return apiCollectorKnown(req, env);
    if (req.method === "GET" && url.pathname === "/api/collector/zh-work") return apiZhWork(req, url, env);
    if (req.method === "GET" && url.pathname === "/api/editor/work") return apiEditorWork(req, url, env);
    if (req.method === "GET" && url.pathname === "/api/editor/health") return apiEditorHealth(req, env);
    if (req.method === "POST" && url.pathname === "/api/editor/update") return apiEditorUpdate(req, env);
    if (req.method === "POST" && url.pathname === "/api/collector/zh-update") return apiZhUpdate(req, env);

    if (!(await isHuman(req, env))) {
      if (url.pathname.startsWith("/api/")) return json({ error: "login required" }, 401);
      return env.AUTH_MODE === "password" ? Response.redirect(new URL("/login", url).toString(), 302)
                                          : new Response("Authentication is not configured.", { status: 503 });
    }
    if (url.pathname === "/api/pi") return apiPI(url, env);
    if (url.pathname === "/api/health") return apiHealth(env);
    if (url.pathname === "/api/items") return apiItems(url, env);
    if (url.pathname === "/api/stats") return apiStats(url, env);
    if (url.pathname.startsWith("/api/")) return json({ error: "not found" }, 404);
    return env.ASSETS.fetch(req);
  },

  async scheduled(controller: ScheduledController, env: Env, ctx: ExecutionContext): Promise<void> {
    const at = new Date(controller.scheduledTime);
    if (shouldPoll(at)) ctx.waitUntil(pollPublicInspection(env));
    if (shouldDispatchCollect(at) && env.GH_DISPATCH_TOKEN) ctx.waitUntil(dispatchCollect(env));
  },
};
