"""Version comparison (FR-EVAL-05 / L-FUNC-16).

Given one frozen truth set and two prediction batches, classify every unit into
exactly one bucket:

  fixed        baseline wrong  -> candidate correct
  new_error    baseline correct -> candidate wrong
  unchanged    both correct
  still_wrong  both wrong

Plus the baseline that regressed from a *legal* output into error/invalid/missing,
which is the "new execution failure" list 02 §7 §gate() cares about.

Rule versions are never mixed: the result is bucketed by `rule_id@rule_version`,
and a batch that contradicts the reference version is reported instead of being
silently scored (official `quality.metric` already raises on that).
"""

from core.official import quality


def _legal(metric_result, uid) -> bool:
    return metric_result["outcomes"].get(uid) in ("pass", "reject", "ambiguous") \
        and uid in set(metric_result["correct_ids"])


def _status(metric_result, uid) -> str:
    return metric_result["outcomes"].get(uid, "missing")


def compare(references, baseline_outputs, candidate_outputs, inputs,
            baseline_versions=None, candidate_versions=None) -> dict:
    baseline = quality.metric(references, baseline_outputs, inputs, baseline_versions)
    candidate = quality.metric(references, candidate_outputs, inputs, candidate_versions)

    refs_by_id = {r["audit_unit_id"]: r for r in references}
    buckets = {name: [] for name in ("fixed", "new_error", "unchanged", "still_wrong")}
    new_failures = []
    per_unit, per_version = [], {}
    version_mismatch = []

    for uid, ref in refs_by_id.items():
        key = f"{ref['rule_id']}@{ref['rule_version']}"
        before, after = _status(baseline, uid), _status(candidate, uid)
        was_ok, is_ok = _legal(baseline, uid), _legal(candidate, uid)
        if was_ok and is_ok:
            name = "unchanged"
        elif is_ok:
            name = "fixed"
        elif was_ok:
            name = "new_error"
        else:
            name = "still_wrong"
        if before in ("pass", "reject", "ambiguous") and after in ("error", "invalid", "missing"):
            new_failures.append(uid)
        for batch in (baseline_outputs, candidate_outputs):
            for row in batch:
                if row.get("audit_unit_id") == uid and (
                        row.get("rule_id") != ref["rule_id"]
                        or str(row.get("rule_version")) != str(ref["rule_version"])):
                    version_mismatch.append(uid)
        buckets[name].append(uid)
        slot = per_version.setdefault(key, {"fixed": 0, "new_error": 0,
                                           "unchanged": 0, "still_wrong": 0})
        slot[name] += 1
        per_unit.append({"audit_unit_id": uid, "rule_version": key, "bucket": name,
                         "baseline_outcome": before, "candidate_outcome": after,
                         "baseline_correct": was_ok, "candidate_correct": is_ok})

    return {
        "schema_version": "1.3.1",
        "sets": {name: sorted(ids) for name, ids in buckets.items()},
        "counts": {name: len(ids) for name, ids in buckets.items()},
        "per_rule_version": dict(sorted(per_version.items())),
        "per_unit": per_unit,
        "new_execution_failure_ids": sorted(new_failures),
        "rule_version_mismatch_ids": sorted(set(version_mismatch)),
        "baseline": {"all": baseline["all"], "correct": baseline["correct"],
                     "accuracy": baseline["accuracy"]},
        "candidate": {"all": candidate["all"], "correct": candidate["correct"],
                      "accuracy": candidate["accuracy"]},
    }
