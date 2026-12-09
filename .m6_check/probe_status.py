import json, sys, threading, urllib.error, urllib.request
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from web import ops, server
ops.DATA = ROOT / ".m6_check" / "probe"; ops.BUILD_ROOT = ops.DATA / "builds"; ops.AUDIT_ROOT = ops.DATA / "audits"; ops.EXPORT_ROOT = ops.DATA / "exports"
ops.DATA.mkdir(exist_ok=True)
for p in (ops.BUILD_ROOT, ops.AUDIT_ROOT, ops.EXPORT_ROOT): p.mkdir(exist_ok=True)
httpd, store = server.create_server(ops.DATA / "x.db", port=0)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{httpd.server_address[1]}"
req = urllib.request.Request(base + "/api/versions/activate", data=b'{"build_id":"nope"}', method="POST", headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req) as r: print("status", r.status, r.read()[:80])
except urllib.error.HTTPError as e: print("HTTPError", e.code, e.read()[:80])
httpd.shutdown(); store.close()
