"""Free, local English -> Simplified Chinese machine translation (no paid API).

Model: Helsinki-NLP/opus-mt-en-zh (Marian, CC-BY 4.0), run on the GitHub Actions CPU. It is loaded
only when the optional packages in requirements-mt.txt are installed; otherwise `available()` is
False and the site keeps showing the English original.

Safety checks, because a trade notice must not change its numbers: every number and every
case/CSMS/HTS-like code in the source must reappear unchanged in the translation, or the
translation is rejected (the caller then keeps the English).
"""
from __future__ import annotations

import re

MODEL = "Helsinki-NLP/opus-mt-en-zh"
METHOD = "mt:opus-mt-en-zh"
_PREFIX = ">>cmn_Hans<< "          # this multi-target model needs the target-language token

_tok = _model = _t2s = None
_load_error: str | None = None

# Numbers, dates, case numbers (A-552-801), HTS codes (7307.92.3010), CSMS/Slip Op. numbers.
_NUMBER = re.compile(r"\d+(?:[.,/\-]\d+)*")


def available() -> bool:
    global _tok, _model, _t2s, _load_error
    if _model is not None:
        return True
    if _load_error:
        return False
    try:
        from transformers import MarianMTModel, MarianTokenizer  # type: ignore
        _tok = MarianTokenizer.from_pretrained(MODEL)
        _model = MarianMTModel.from_pretrained(MODEL)
        _model.eval()
    except Exception as e:  # packages missing or model download failed: stay in English
        _load_error = f"{type(e).__name__}: {e}"[:300]
        return False
    try:
        import opencc  # type: ignore
        _t2s = opencc.OpenCC("t2s")
    except Exception:
        _t2s = None
    return True


def load_error() -> str | None:
    return _load_error


def numbers_kept(src: str, out: str) -> bool:
    """Every number in the source must survive verbatim (thousand separators may be dropped)."""
    out_norm = out.replace(",", "").replace("，", "")
    for n in _NUMBER.findall(src):
        if n not in out and n.replace(",", "") not in out_norm and n.lstrip("0") not in out_norm:   # "09" -> "9" is fine
            return False
    return True


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;:])\s+(?=[A-Z(])", text.strip())
    return [p for p in parts if p]


def _raw(texts: list[str]) -> list[str]:
    import torch  # type: ignore
    out: list[str] = []
    for i in range(0, len(texts), 8):
        batch = [_PREFIX + t for t in texts[i:i + 8]]
        enc = _tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=400)
        with torch.no_grad():
            gen = _model.generate(**enc, num_beams=4, max_new_tokens=400)
        out.extend(_tok.batch_decode(gen, skip_special_tokens=True))
    if _t2s:
        out = [_t2s.convert(o) for o in out]
    return [o.strip() for o in out]


LAST_RAW: list[str] = []      # raw model output of the last call, for the failure log


def translate(text: str, check_numbers: bool = True) -> str | None:
    """Translate one title or paragraph; None if MT is unavailable or (when asked) a number did not survive.
    zh.py passes check_numbers=False and checks the final text against the original itself."""
    text = (text or "").strip()
    LAST_RAW.clear()
    if not text or not available():
        return None
    sentences = split_sentences(text) if len(text) > 300 else [text]
    pieces = _raw(sentences)
    LAST_RAW.extend(pieces)
    for s, p in zip(sentences, pieces):
        if not p or (check_numbers and not numbers_kept(s, p)):
            return None
    return "".join(pieces)
