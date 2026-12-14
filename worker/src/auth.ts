// Authentication helpers.
// Two modes: (1) Cloudflare Access in front of the site (leave SITE_PASSWORD unset), or
// (2) a built-in password login with an HMAC-signed session cookie (set SITE_PASSWORD + SESSION_SECRET).
// Machine tokens: INGEST_TOKEN (main track, may write raw data) and EDITOR_TOKEN (editorial layer,
// may write annotations only). Every secret is a Worker secret, never in the repository.

const enc = new TextEncoder();

export function safeEqual(a: string, b: string): boolean {
  const x = enc.encode(a), y = enc.encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
  return diff === 0;
}

export function bearer(req: Request): string {
  const h = req.headers.get("authorization") || "";
  return h.startsWith("Bearer ") ? h.slice(7).trim() : "";
}

async function hmac(secret: string, data: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(data));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
}

const COOKIE = "ts_session";
const SESSION_DAYS = 14;

export async function makeSessionCookie(secret: string, now = Date.now()): Promise<string> {
  const exp = String(now + SESSION_DAYS * 864e5);
  const value = `${exp}.${await hmac(secret, exp)}`;
  return `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${SESSION_DAYS * 86400}`;
}

export async function hasValidSession(req: Request, secret: string, now = Date.now()): Promise<boolean> {
  const m = (req.headers.get("cookie") || "").match(new RegExp(`(?:^|;\\s*)${COOKIE}=([^;]+)`));
  if (!m) return false;
  const [exp, sig] = m[1].split(".");
  if (!exp || !sig || Number(exp) < now) return false;
  return safeEqual(sig, await hmac(secret, exp));
}
