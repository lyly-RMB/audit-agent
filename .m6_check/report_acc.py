import json
d = json.load(open(r".m3_check\m3_report.json", encoding="utf-8"))
def find(o, keys, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in keys and isinstance(v, (int, float)):
                print(f"{path}{k} = {v}")
            find(v, keys, path + k + ".")
    elif isinstance(o, list):
        for i, v in enumerate(o[:3]):
            find(v, keys, path + f"[{i}].")
find(d, {"accuracy", "correct", "total", "machine_review_rate", "n_units"})