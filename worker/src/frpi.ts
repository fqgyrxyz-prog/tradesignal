// Federal Register Public Inspection — fast-track logic (mirrors collector/tradesignal/fr_pi.py).
import rules from "../../config/rules.json";

export const PI_CURRENT_URL =
  "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json";

export interface PIDoc {
  document_number: string;
  title: string;
  doc_type: string | null;
  agencies: string[];
  filing_type: string | null;
  filed_at: string | null;
  scheduled_pub_date: string | null;
  pdf_url: string | null;
  html_url: string | null;
  relevance: "agency" | "keyword" | "low" | "none";
  heading: string | null;
  heading_kind: string | null;
  subject: string;
  proceeding: string | null;
  phase: string | null;
  status: "pi_regular" | "pi_special";
}

const tradeAgencies = new Set(rules.fr_trade_agencies.map((a) => a.toLowerCase()));
const keywordExcluded = new Set(((rules as any).fr_keyword_excluded_agencies || []).map((a: string) => a.toLowerCase()));
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const titleKeywords = rules.fr_trade_title_keywords.map(
  (k) => new RegExp(`(?<![a-z])${esc(k.toLowerCase())}(?![a-z])`),
);
const proceeding = rules.proceeding_patterns.map(([k, p]) => [k, new RegExp(p, "i")] as const);
const phase = rules.phase_patterns.map(([k, p]) => [k, new RegExp(p, "i")] as const);
const headings = [...rules.fr_title_headings].sort((a, b) => b[0].length - a[0].length);

/** Split a fixed FR category heading off the title (see rules.json fr_title_headings). */
export function splitHeading(title: string): { heading: string | null; kind: string | null; subject: string } {
  const low = title.toLowerCase();
  for (const [h, kind] of headings) {
    if (low.startsWith(h.toLowerCase())) {
      const rest = title.slice(h.length).trimStart();
      if (!rest || rest.startsWith(":") || rest.startsWith(";")) {
        return { heading: h, kind, subject: rest.replace(/^[:;\s]+/, "").trim() };
      }
    }
  }
  return { heading: null, kind: null, subject: title };
}

function agencyNames(raw: any): string[] {
  const fromObjs = Array.isArray(raw.agencies)
    ? raw.agencies.map((a: any) => a?.name || a?.raw_name).filter(Boolean)
    : [];
  return fromObjs.length ? fromObjs : (raw.agency_names || []).filter(Boolean);
}

export function parseDoc(raw: any): PIDoc | null {
  const number = String(raw?.document_number || "").trim();
  const title = String(raw?.title || "").trim();
  if (!number || !title) return null;
  const agencies = agencyNames(raw);
  const { heading, kind, subject } = splitHeading(title);
  const lowerSubject = subject.toLowerCase();
  let relevance: PIDoc["relevance"] = "none";
  if (agencies.some((a) => tradeAgencies.has(a.toLowerCase()))) relevance = "agency";
  else if (!agencies.some((a) => keywordExcluded.has(a.toLowerCase())) && titleKeywords.some((re) => re.test(lowerSubject)))
    relevance = "keyword";
  if (relevance !== "none" && kind === "noise") relevance = "low";
  let proc = relevance === "none" ? null : proceeding.find(([, re]) => re.test(subject))?.[0] ?? null;
  if (relevance !== "none" && proc === null && kind === "adcvd") proc = "adcvd"; // phase is only in the PDF
  const ph = relevance === "none" ? null : phase.find(([, re]) => re.test(subject))?.[0] ?? null;
  return {
    document_number: number,
    title,
    doc_type: raw.type ?? null,
    agencies,
    filing_type: raw.filing_type ?? null,
    filed_at: raw.filed_at ?? null,
    scheduled_pub_date: raw.publication_date ?? null,
    pdf_url: raw.pdf_url ?? null,
    html_url: raw.html_url ?? null,
    relevance,
    heading,
    heading_kind: kind,
    subject,
    proceeding: proc,
    phase: ph,
    status: String(raw.filing_type || "").toLowerCase() === "special" ? "pi_special" : "pi_regular",
  };
}

/** Should the PI poll run at this instant? Every 5 min in 08:40–09:20 New York time on weekdays,
 *  otherwise only in the first 5-minute slot of each half hour (cron fires every 5 minutes). */
export function shouldPoll(now: Date): boolean {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false,
  }).formatToParts(now);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  const weekday = get("weekday");
  const minutesOfDay = Number(get("hour")) % 24 * 60 + Number(get("minute"));
  const weekdayOk = !["Sat", "Sun"].includes(weekday);
  if (weekdayOk && minutesOfDay >= 8 * 60 + 40 && minutesOfDay <= 9 * 60 + 20) return true;
  return now.getUTCMinutes() % 30 < 5;
}

export interface StoredRow { document_number: string; title: string; status: string }
export interface Change { document_number: string; kind: "new" | "revised" | "missing_check"; detail: string }

export function diff(current: PIDoc[], stored: StoredRow[]): Change[] {
  const byNum = new Map(stored.map((r) => [r.document_number, r]));
  const now = new Set(current.map((d) => d.document_number));
  const out: Change[] = [];
  for (const d of current) {
    const old = byNum.get(d.document_number);
    if (!old) { out.push({ document_number: d.document_number, kind: "new", detail: d.status }); continue; }
    const diffs: string[] = [];
    if ((old.title || "").trim() !== d.title) diffs.push("title");
    if ((old.status === "pi_regular" || old.status === "pi_special") && old.status !== d.status) diffs.push("filing_type");
    if (diffs.length) out.push({ document_number: d.document_number, kind: "revised", detail: diffs.join(",") });
  }
  for (const r of stored) {
    if ((r.status === "pi_regular" || r.status === "pi_special") && !now.has(r.document_number)) {
      out.push({ document_number: r.document_number, kind: "missing_check", detail: "left public inspection" });
    }
  }
  return out;
}
