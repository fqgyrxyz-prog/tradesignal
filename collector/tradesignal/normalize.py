"""URL canonicalisation, fingerprints and time normalisation."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|ref$|ref_src$|cmpid$|ocid$)", re.I)


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/{2,}", "/", parts.path) or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                             if not _TRACKING.match(k)))
    return urlunsplit((scheme, host, path, query, ""))


def item_id_for(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()


def normalize_title(title: str) -> str:
    t = unicodedata.normalize("NFKC", title).lower()
    t = re.sub(r"[\W_]+", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def content_hash(title: str, summary: str | None = None) -> str:
    return hashlib.sha1((normalize_title(title) + "|" + (summary or "")).encode("utf-8")).hexdigest()


def simhash64(text: str) -> int:
    """64-bit SimHash over word 3-shingles (CJK falls back to character 2-grams)."""
    norm = normalize_title(text)
    tokens = norm.split()
    if len(tokens) < 3:  # short or CJK text
        compact = norm.replace(" ", "")
        grams = [compact[i:i + 2] for i in range(max(1, len(compact) - 1))]
    else:
        grams = [" ".join(tokens[i:i + 3]) for i in range(len(tokens) - 2)]
    v = [0] * 64
    for g in grams:
        h = int.from_bytes(hashlib.md5(g.encode("utf-8")).digest()[:8], "big")
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    return sum(1 << i for i in range(64) if v[i] > 0)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


_PUBLISHER_SUFFIX = re.compile(r"\\s+[-|\u2013\u2014]\\s+[^-|\u2013\u2014]{2,40}$")


def strip_publisher_suffix(title: str) -> str:
    """'US probes Vietnamese furniture - Reuters' -> 'US probes Vietnamese furniture'."""
    return _PUBLISHER_SUFFIX.sub("", title.strip())


def _tokens(title: str) -> set[str]:
    norm = normalize_title(strip_publisher_suffix(title))
    words = norm.split()
    if len(words) < 3:  # CJK: character bigrams
        compact = norm.replace(" ", "")
        return {compact[i:i + 2] for i in range(max(1, len(compact) - 1))}
    return set(words)


def title_similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def near_duplicate(title_a: str, title_b: str, threshold: float = 0.8) -> bool:
    """Titles are short, so token Jaccard beats SimHash here; SimHash is kept for longer text."""
    return title_similarity(title_a, title_b) >= threshold


def to_utc_iso(value: str | None) -> str | None:
    """Parse common ISO-like timestamps into 'YYYY-MM-DDTHH:MM:SSZ'. Returns None if unknown."""
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    for fmt in (None, "%Y%m%dT%H%M%S%z", "%Y%m%d%H%M%S"):
        try:
            dt = datetime.fromisoformat(v) if fmt is None else datetime.strptime(v, fmt)
        except ValueError:
            continue
        if dt.tzinfo is None:
            if fmt == "%Y%m%d%H%M%S":  # GDELT seendate is UTC
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                return None  # ambiguous local time: do not guess
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
