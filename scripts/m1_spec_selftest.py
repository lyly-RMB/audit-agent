"""Unit tests for the M1 data structures: RuleSpec linter + EvidenceItem store.

These are negative controls: each test asserts that an invalid structure is
rejected, so a green run proves the linter and the store are not vacuous.
"""

import json
import sys
from pathlib import Path

from _paths import data_pack

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import evidence, rulespec  # noqa: E402

PACK = data_pack()
results = []


def check(name, ok, detail=""):
    results.append({"test": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail) if detail else ""))


def b001_text() -> str:
    rules = [json.loads(x) for x in
             (PACK / "01_规则包/基础规则版本.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return next(r["rule_text"] for r in rules if r["rule_id"] == "B001" and r["version"] == "3.1")


def b001_spec() -> dict:
    text = b001_text()
    return {
        "rule_id": "B001",
        "rule_version": "3.1",
        "spec_version": "rulespec-1.0",
        "source": {
            "file": "基础规则B001_3.1.json",
            "sha256": "0" * 64,
            "quotes": ["包装最长边小于 80 毫米时，可使用固定在包装上的附签",
                       "上述两个字段应出现在同一张标签上"],
        },
        "applicability": {
            "all": [
                {"field": "metadata.market", "op": "eq", "value": "Q"},
                {"field": "metadata.category", "op": "eq", "value": "桌面灯"},
                {"field": "metadata.power_mode", "op": "eq", "value": "可充电"},
            ],
            "unknown_policy": "ambiguous_with_missing_conditions",
            "short_circuit_false": True,
        },
        "evidence_needs": [
            {"need": "ocr_fields_v1", "fields": ["型号", "材料编号"], "scope": "same_label"},
            {"need": "label_boundary_v1"},
            {"need": "connection_v1", "when": "edge_lt_threshold"},
            {"need": "doc_structure_v1"},
        ],
        "priority_groups": [
            {"group": "conflict", "checks": ["dup_label_conflict", "same_no_cert_period_conflict"],
             "on_violated": "ambiguous", "reason_code": "material_conflict",
             "note": "B001 第5项，优先于一般违规"},
        ],
        "checks": [
            {"id": "model_match", "type": "normalized_equal",
             "left": "ev.label.model", "right": "meta.declared_model", "normalizer": "model_v1"},
            {"id": "matno_format", "type": "regex_match",
             "target": "ev.label.material_no", "pattern": "^QLAB-[0-9]{6}$"},
            {"id": "same_label", "type": "same_label_fields", "fields": ["型号", "材料编号"]},
            {"id": "carrier", "type": "carrier_by_edge",
             "edge_field": "meta.package_longest_edge_mm", "threshold_mm": 80,
             "lt_branch": "hangtag_with_connection", "ge_branch": "on_outer_package"},
            {"id": "cert_period", "type": "date_interval_contains",
             "start": "ev.cert.start", "end": "ev.cert.end", "at": "task.review_date",
             "inclusive": True},
            {"id": "dup_label_conflict", "type": "conflict_priority",
             "scope": "label", "on_conflict": "ambiguous"},
            {"id": "same_no_cert_period_conflict", "type": "conflict_priority",
             "scope": "certificate", "on_conflict": "ambiguous"},
        ],
        "capabilities": ["norm:model_v1", "norm:nfkc_strip_v1", "extract:ocr_fields_v1"],
        "clarifications": [],
    }, text


def test_spec():
    spec_dict, text = b001_spec()
    spec = rulespec.from_dict(spec_dict)
    issues = rulespec.lint(spec, rule_text=text)
    errors = [i for i in issues if i.severity == "error"]
    check("B001 3.1 spec lints with no errors", not errors, [i.as_dict() for i in errors])
    check("B001 3.1 spec warns only about unimplemented parts",
           all(i.code in ("check_not_implemented", "extractor_not_implemented") for i in issues),
           sorted({i.code for i in issues}))
    check("spec digest is stable", spec.digest() == rulespec.from_dict(spec_dict).digest())
    check("artifact version follows rule+version",
           spec.artifact_version == "b001-3.1-v1", spec.artifact_version)
    check("80mm threshold is a parameter, not code", spec.check_by_id("carrier").params["threshold_mm"] == 80)

    # negative controls
    bad_type = json.loads(json.dumps(spec_dict)); bad_type["checks"][0]["type"] = "magic_check"
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(bad_type))}
    check("unknown check type rejected", "check_type_unknown" in codes, codes)

    hardcoded = json.loads(json.dumps(spec_dict))
    hardcoded["checks"][0]["note"] = "only for B001"
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(hardcoded))}
    check("rule_id inside a check rejected", "rule_id_hardcoded_in_checks" in codes, codes)

    not_verbatim = json.loads(json.dumps(spec_dict))
    not_verbatim["source"]["quotes"] = ["这条原文并不存在"]
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(not_verbatim), rule_text=text)}
    check("fabricated quote rejected", "source_quote_not_verbatim" in codes, codes)

    no_threshold = json.loads(json.dumps(spec_dict))
    del no_threshold["checks"][3]["threshold_mm"]
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(no_threshold))}
    check("carrier check without threshold rejected", "threshold_missing" in codes, codes)

    bad_root = json.loads(json.dumps(spec_dict))
    bad_root["checks"][0]["left"] = "label.model"
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(bad_root))}
    check("non-DSL path root rejected", "param_path_root" in codes, codes)

    bad_group = json.loads(json.dumps(spec_dict))
    bad_group["priority_groups"][0]["checks"] = ["ghost_check"]
    codes = {i.code for i in rulespec.lint(rulespec.from_dict(bad_group))}
    check("priority group citing missing check rejected", "priority_group_unknown_check" in codes, codes)

    unknown_key = json.loads(json.dumps(spec_dict)); unknown_key["verdict"] = "pass"
    try:
        rulespec.from_dict(unknown_key)
        check("unknown top-level key rejected", False, "no exception")
    except rulespec.RuleSpecError as exc:
        check("unknown top-level key rejected", True, str(exc))


def test_evidence():
    task = {
        "audit_unit_id": "u1",
        "materials": [
            {"material_id": "m1", "page_index": 1},
            {"material_id": "m2", "page_index": 1},
            {"material_id": "m2", "page_index": 2},
        ],
    }
    store = evidence.EvidenceStore.for_task(task)
    base = dict(audit_unit_id="u1", material_id="m1", page_index=1,
                extractor="ocr_fields_v1", field="型号")
    good = evidence.EvidenceItem(evidence_id="e1", value="EDU-753", bbox=[0.1, 0.2, 0.3, 0.4], **base)
    store.add(good)
    check("readable fact accepted", good.is_readable and store.by_field("型号") == [good])

    for state in ("unreadable", "absent", "not_submitted", "download_failed"):
        item = evidence.EvidenceItem(evidence_id="e-" + state, readability=state,
                                     value=None, **base)
        store.add(item)
    check("all five readability states accepted", len(store.items) == 5, sorted({x.readability for x in store.items}))
    check("absent vs unreadable stay distinct",
           store.items[1].is_evidence_gap and store.items[2].is_absent_confirmed
           and not store.items[1].is_absent_confirmed)
    check("download failure surfaces as unit error material",
           store.has_tool_failure() and store.tool_failures()[0].readability == "download_failed")

    for name, kwargs, expected in [
        ("unordered bbox", dict(bbox=[0.9, 0.1, 0.2, 0.5]), "bbox"),
        ("out of range bbox", dict(bbox=[-0.1, 0.1, 0.5, 0.5]), "bbox"),
        ("zero-area bbox", dict(bbox=[0.2, 0.2, 0.2, 0.4]), "bbox"),
        ("bool page_index", dict(page_index=True), "page_index"),
        ("zero page_index", dict(page_index=0), "page_index"),
    ]:
        try:
            evidence.EvidenceItem(evidence_id="x", **{**base, **kwargs}, value="EDU-753")
            check(name + " rejected", False, "no exception")
        except evidence.EvidenceError:
            check(name + " rejected", True)

    try:
        store.add(evidence.EvidenceItem(evidence_id="e2", audit_unit_id="u2", material_id="m1",
                                        page_index=1, value="x", field="型号"))
        check("fact from another unit rejected", False, "no exception")
    except evidence.EvidenceError:
        check("fact from another unit rejected", True)

    try:
        store.add(evidence.EvidenceItem(evidence_id="e3", audit_unit_id="u1", material_id="m3",
                                        page_index=1, value="x", field="型号"))
        check("fact from undeclared material rejected", False, "no exception")
    except evidence.EvidenceError:
        check("fact from undeclared material rejected", True)

    try:
        store.add(evidence.EvidenceItem(evidence_id="e4", audit_unit_id="u1", material_id="m2",
                                        page_index=3, value="x", field="型号"))
        check("fact from undeclared page rejected", False, "no exception")
    except evidence.EvidenceError:
        check("fact from undeclared page rejected", True)

    ok_page = evidence.EvidenceItem(evidence_id="e5", audit_unit_id="u1", material_id="m2",
                                    page_index=2, value="QLAB-000123", field="材料编号")
    store.add(ok_page)
    check("declared multi-page material accepted", ok_page.page_index == 2)
    projected = ok_page.as_output_evidence()
    check("output projection keeps material/page/fact",
           projected["material_id"] == "m2" and projected["page_index"] == 2
           and projected["fact"].startswith("材料编号"), projected)
    check("output projection omits an absent bbox", "bbox" not in projected, projected)

    try:
        store.items[1].as_output_evidence()
        check("unreadable fact cannot be cited", False, "no exception")
    except evidence.EvidenceError:
        check("unreadable fact cannot be cited", True)

    check("duplicate evidence id rejected", _raises(lambda: store.add(good)))


def _raises(fn) -> bool:
    try:
        fn()
        return False
    except evidence.EvidenceError:
        return True


def main() -> int:
    test_spec()
    test_evidence()
    passed = all(r["ok"] for r in results)
    print(json.dumps({"passed": passed, "tests": results}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
