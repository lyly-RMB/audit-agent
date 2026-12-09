import io, json, sys
sys.stdout.reconfigure(encoding="utf-8")
for ver in ("3.0", "3.1"):
    p = f"specs/B001/{ver}.rulespec.json"
    d = json.load(io.open(p, encoding="utf-8"))
    types = []
    for c in d["checks"]:
        t = f"check:{c['type']}"
        if t not in types:
            types.append(t)
    caps = list(d.get("capabilities") or [])
    added = [t for t in types if t not in caps]
    d["capabilities"] = caps + added
    io.open(p, "w", encoding="utf-8", newline="\n").write(
        json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    print(f"B001 {ver}: +{len(added)} -> {len(d['capabilities'])} capabilities")
