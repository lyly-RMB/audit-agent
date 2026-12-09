"""Rule-level consistency audit: rule text -> RuleSpec -> compiled artifact.

The 40-point quality block is scored per rule, and 50 of the 60 advanced rules
have no public sample. The only thing we can verify for them is that every spec
is a faithful, complete, executable reading of its own sentence. This script
checks exactly that, and never rewrites a rule to make itself pass.

Checks
  A  reference integrity   sha256 == sha256(rule_text); every quote is a substring
  B  structure             check type registered; capabilities cover checks;
                           check ids unique; reject/ambiguous branches present
  C  numeric grounding     every "number + unit" in the sentence lands in the spec
  D  evidence paths        every ev.* root is produced by a declared need
  E  compile agreement     spec_digest on disk == compiled meta == manifest entry
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import artifact_hash, rulespec  # noqa: E402
from core.checks.parts import PARTS  # noqa: E402

RULES_DIR = data_pack() / "01_规则包"

UNITS = {
    "毫米": "mm", "mm": "mm",
    "厘米": "cm", "cm": "cm",
    "千克": "kg", "kg": "kg", "公斤": "kg",
    "克": "g", "g": "g",
    "天": "day", "日": "day",
    "小时": "hour",
    "个月": "month", "月": "month",
    "年": "year",
    "%": "percent",
}
NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(毫米|厘米|千克|公斤|小时|个月|毫米|mm|cm|kg|天|日|月|年|克|g|%)")


def canon_numbers(text: str) -> list[tuple[float, str, str]]:
    out = []
    for m in NUM_RE.finditer(text):
        out.append((float(m.group(1)), UNITS[m.group(2)], m.group(0)))
    return out


def unit_of_key(key: str) -> str | None:
    k = key.lower()
    if "percent" in k or "pct" in k or "ratio" in k or k.endswith("total"):
        return "percent"
    if "kg" in k:
        return "kg"
    if k.endswith("_mm") or "mm" in k:
        return "mm"
    if "cm" in k:
        return "cm"
    if "days" in k or k.endswith("_day"):
        return "day"
    if "hours" in k:
        return "hour"
    if "months" in k:
        return "month"
    if "years" in k:
        return "year"
    if k == "g" or k.endswith("_g"):
        return "g"
    return None


def collect_numbers(obj, prefix="") -> list[tuple[float, str]]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(collect_numbers(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(collect_numbers(v, f"{prefix}[{i}]"))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        u = unit_of_key(prefix)
        if u:
            out.append((float(obj), u))
    return out


def declared_fields() -> set[str]:
    """Every `ns.name` a spec may address: literal fields, view aliases, and the
    fields the public run really produced (catches f-string built names)."""
    pat = re.compile(r'["\']([a-z][a-z_]*\.[a-z][a-z_0-9]*)["\']')
    found: set[str] = set()
    for path in (ROOT / "core" / "extractors").glob("*.py"):
        for m in pat.finditer(path.read_text(encoding="utf-8")):
            found.add(m.group(1))
    from core.checks.view import FIELD_ALIASES

    for key in FIELD_ALIASES:
        if key.startswith("ev."):
            found.add(key[3:])
    inv = ROOT / ".m6_check" / "field_inventory.json"
    if inv.exists():
        found.update(json.loads(inv.read_text(encoding="utf-8")).get("fields", {}))
    return found


def ev_roots(obj, out: set[str]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            ev_roots(v, out)
    elif isinstance(obj, list):
        for v in obj:
            ev_roots(v, out)
    elif isinstance(obj, str) and obj.startswith("ev."):
        # `ev.label.model` -> `label.model`: the whole tail is a field name.
        out.add(obj[3:])


def load_rules() -> dict[str, dict]:
    rules: dict[str, dict] = {}
    for name, rid_fmt in (("进阶规则60条.jsonl", None), ("基础规则版本.jsonl", "B001")):
        path = RULES_DIR / name
        if not path.exists():
            continue
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                key = f"{rec['rule_id']}@{rec.get('version') or rec.get('rule_version')}"
                rules[key] = rec
    return rules


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default=str(ROOT / ".m4_check" / "v1"))
    ap.add_argument("--specs", default=str(ROOT / "specs"))
    ap.add_argument("--out", default=str(ROOT / ".m6_check" / "rule_audit.json"))
    ap.add_argument("--md", default=str(ROOT / "docs" / "M6_rule_audit.md"))
    args = ap.parse_args()

    rules = load_rules()
    specs: dict[str, tuple[Path, dict]] = {}
    for path in sorted(Path(args.specs).glob("*/*.rulespec.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        specs[f"{spec['rule_id']}@{spec['rule_version']}"] = (path, spec)

    art = Path(args.artifacts)
    manifest = json.loads((art / "artifact_manifest.json").read_text(encoding="utf-8"))
    entries = {f"{e['rule_id']}@{e['rule_version']}": e for e in manifest["entries"]}

    a_bad: list[str] = []
    b_bad: list[str] = []
    c_warn: list[str] = []
    d_bad: list[str] = []
    e_bad: list[str] = []
    declared = declared_fields()

    for key, (path, spec) in specs.items():
        rid, ver = spec["rule_id"], spec["rule_version"]
        rec = rules.get(key)
        if not rec:
            a_bad.append(f"{key}: no source rule record")
            continue
        text = rec.get("rule_text", "")

        # A. reference integrity
        want = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if spec.get("source", {}).get("sha256") != want:
            a_bad.append(f"{key}: sha256 mismatch")
        quotes = spec.get("source", {}).get("quotes") or []
        if not quotes:
            a_bad.append(f"{key}: no verbatim quote")
        for q in quotes:
            if q not in text:
                a_bad.append(f"{key}: quote not in rule text -> {q[:40]}")

        # B. structure
        checks = spec.get("checks") or []
        ids = [c.get("id") for c in checks]
        dupes = [i for i, n in Counter(ids).items() if n > 1]
        if dupes:
            b_bad.append(f"{key}: duplicate check id {dupes}")
        caps = set(spec.get("capabilities") or [])
        for c in checks:
            t = c.get("type")
            if t not in PARTS:
                b_bad.append(f"{key}: unregistered part {t}")
            if f"check:{t}" not in caps:
                b_bad.append(f"{key}: capability missing check:{t}")
        if "reject" in text and not any(c.get("reason_code") for c in checks):
            b_bad.append(f"{key}: sentence says reject but no reason_code")
        if "ambiguous" in text:
            has_unknown = any(
                c.get("unknown_code") or c.get("identity_code") for c in checks
            ) or bool(spec.get("clarifications"))
            policy = (spec.get("applicability") or {}).get("unknown_policy", "")
            if not has_unknown and not policy.startswith("ambiguous"):
                b_bad.append(f"{key}: sentence says ambiguous but no gap branch")

        # C. numeric grounding
        spec_nums = collect_numbers(spec.get("checks") or [])
        for val, unit, raw in canon_numbers(text):
            same = [v for v, u in spec_nums if u == unit]
            if not any(abs(v - val) <= max(1e-9, abs(val) * 1e-9) for v in same):
                c_warn.append(f"{key}: 「{raw}」 not found in spec ({unit})")

        # D. every ev.* field must be a field some extractor can actually emit
        fields: set[str] = set()
        ev_roots(spec.get("checks") or [], fields)
        for f in sorted(fields):
            if f.startswith("meta.") or f in declared:
                continue
            d_bad.append(f"{key}: ev.{f} is never emitted by any extractor")

        # E. compile agreement
        entry = entries.get(key)
        if not entry:
            e_bad.append(f"{key}: not in artifact manifest")
            continue
        if not entry.get("compiled"):
            e_bad.append(f"{key}: manifest says compiled=false")
        meta_path = art / entry["path"] / "meta.json"
        if not meta_path.exists():
            e_bad.append(f"{key}: meta.json missing")
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        disk_digest = artifact_hash.digest_obj(rulespec.from_dict(spec).to_dict())
        if meta.get("spec_digest") != disk_digest:
            e_bad.append(f"{key}: spec_digest drift (disk {disk_digest[:12]} vs built {str(meta.get('spec_digest'))[:12]})")
        if meta.get("rule_text_sha256") != want:
            e_bad.append(f"{key}: compiled against a different rule text")

    # coverage both ways
    missing_spec = sorted(set(rules) - set(specs))
    extra_spec = sorted(set(specs) - set(rules))

    total = len(specs)
    report = {
        "specs": total,
        "source_rules": len(rules),
        "missing_spec": missing_spec,
        "extra_spec": extra_spec,
        "A_reference": a_bad,
        "B_structure": b_bad,
        "C_numeric_warnings": c_warn,
        "D_undecidable_fields": d_bad,
        "E_compile": e_bad,
        "declared_fields": len(declared),
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def verdict(name: str, bad: list[str], warn=False) -> str:
        if bad:
            return f"{'WARN' if warn else 'FAIL'} {name}: {len(bad)}"
        return f"PASS {name}"

    print(verdict("A 引用完整性", a_bad))
    print(verdict("B 结构完整性", b_bad))
    print(verdict("C 数值落地", c_warn, warn=True))
    print(verdict("D 证据字段可达", d_bad))
    print(verdict("E 编译一致性", e_bad))
    print(f"覆盖：原文 {len(rules)} 条、spec {total} 条、缺 spec {len(missing_spec)}、多出 {len(extra_spec)}、可声明字段 {len(declared)}")
    for label, items in (("A", a_bad), ("B", b_bad), ("C", c_warn), ("D", d_bad), ("E", e_bad), ("missing", missing_spec)):
        for line in items[:15]:
            print(f"  [{label}] {line}")

    hard = bool(a_bad or b_bad or d_bad or e_bad or missing_spec or extra_spec)
    print("\n结论：" + ("有硬问题" if hard else "无硬问题（C 为待判断提示）"))
    return 1 if hard else 0


if __name__ == "__main__":
    raise SystemExit(main())
