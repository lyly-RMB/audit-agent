"""Write the B001 slice of the public dev set into .m2_check for local runs.

Materials still resolve to the official assets tree via O2_MATERIALS_DIR, so the
资料包 is never modified.
"""

import json
from pathlib import Path

from _paths import data_pack

DATASET = data_pack() / "03_公开开发集"
OUT = Path(r"C:\Users\Administrator\Desktop\o2-audit-agent\.m2_check")


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tasks = [t for t in rows(DATASET / "inputs" / "audit_inputs.jsonl") if t["rule_id"] == "B001"]
    refs = {r["audit_unit_id"]: r for r in rows(DATASET / "references" / "audit_gold.jsonl")}
    gold = [refs[t["audit_unit_id"]] for t in tasks if t["audit_unit_id"] in refs]
    (OUT / "inputs_b001.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tasks), encoding="utf-8")
    (OUT / "gold_b001.jsonl").write_text(
        "".join(json.dumps(g, ensure_ascii=False) + "\n" for g in gold), encoding="utf-8")
    print(f"tasks={len(tasks)} gold={len(gold)}")


if __name__ == "__main__":
    main()
