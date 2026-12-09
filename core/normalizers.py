"""Normalizers named by the rule DSL (`normalizer` / `capabilities`).

Rules from 04_规则实现文档 §1.4:
  * default text: NFKC + strip, inner characters kept
  * model compare: additionally ignore latin case, half-width space, half-width
    hyphen; O != 0 and I != 1 are never folded
  * identifier compare: NFKC + strip only, inner characters must match exactly
"""

import datetime as dt
import re
import unicodedata

MODEL_STRIP = (" ", "-")
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def nfkc_strip(value) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    return text.strip()


def model_v1(value) -> str:
    """Model identity: case/spacing/hyphen insensitive, O≠0 and I≠1 preserved."""
    text = nfkc_strip(value)
    for ch in MODEL_STRIP:
        text = text.replace(ch, "")
    return text.lower()


def exact_v1(value) -> str:
    return nfkc_strip(value)


def number_v1(value):
    text = nfkc_strip(value).replace(",", "")
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def gregorian_date_v1(value):
    """Strict real-calendar YYYY-MM-DD. Returns (date|None, code)."""
    text = nfkc_strip(value)
    match = DATE_RE.match(text)
    if not match:
        return None, "date_format"
    year, month, day = (int(x) for x in match.groups())
    try:
        return dt.date(year, month, day), "ok"
    except ValueError:
        return None, "date_not_real"


NORMALIZERS = {
    "nfkc_strip_v1": nfkc_strip,
    "model_v1": model_v1,
    "exact_v1": exact_v1,
    "number_v1": number_v1,
    "date_v1": gregorian_date_v1,
}


def get(name: str):
    if name not in NORMALIZERS:
        raise KeyError(f"unknown normalizer: {name}")
    return NORMALIZERS[name]
