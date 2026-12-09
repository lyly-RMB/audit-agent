"""Local web product (five views / 16 operations).

Standard library only: `http.server` + `sqlite3`. No new dependency to install,
which keeps the M6 clean-environment reproduction honest. The server is single
threaded on purpose: one SQLite connection, one operator, deterministic answers.

Run:  python web/server.py --port 8765
"""

import argparse
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"

import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web import ops  # noqa: E402
from web.db import Store  # noqa: E402


def _json(handler, payload, status=200):
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _static(handler, name):
    path = (STATIC / name).resolve()
    if not str(path).startswith(str(STATIC.resolve())) or not path.exists():
        handler.send_error(404)
        return
    body = path.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    store: Store = None

    def log_message(self, fmt, *args):  # quieter console during the demo
        return

    # --- plumbing ---------------------------------------------------------
    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            return json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        if path == "/" or path == "/index.html":
            return _static(self, "index.html")
        if path.startswith("/static/"):
            return _static(self, path[len("/static/"):])
        try:
            return self._get(path, {key: values[0] for key, values in query.items()})
        except Exception as exc:  # never leak a stack trace into the UI
            _json(self, {"error_code": "internal_error", "detail": repr(exc)[:300]}, 500)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            return self._post(parsed.path, self._body())
        except Exception as exc:
            _json(self, {"error_code": "internal_error", "detail": repr(exc)[:300]}, 500)

    # --- routes -----------------------------------------------------------
    def _get(self, path, query):
        store = self.store
        if path == "/api/state":
            return _json(self, ops.state(store))
        if path == "/api/events":
            return _json(self, ops.events(store))
        if path == "/api/plugins":
            return _json(self, ops.plugins_state(store))
        if path == "/api/versions":
            return _json(self, ops.versions_state(store))
        if path == "/api/versions/gate":
            return _json(self, ops.version_gate(store, query.get("build_id")), 200 if query.get("build_id") else 400)

        match = re.fullmatch(r"/api/rules/([^/]+)/([^/]+)/text", path)
        if match:
            payload = ops.rule_text(store, match.group(1), match.group(2), query.get("match"))
            return _json(self, payload or {"error_code": "rule_not_found"}, 200 if payload else 404)
        if path == "/api/rules":
            return _json(self, ops.list_rules(store, query.get("prefix")))

        match = re.fullmatch(r"/api/builds/([^/]+)", path)
        if match:
            payload = ops.batch_status(store, match.group(1), query.get("error_code"))
            return _json(self, payload or {"error_code": "build_not_found"},
                         200 if payload else 404)

        match = re.fullmatch(r"/api/audits/([^/]+)/units/([^/]+)/materials/([^/]+)", path)
        if match:
            payload, error = ops.material_image(store, match.group(1), match.group(2), match.group(3))
            if error:
                return _json(self, {"error_code": error}, 404)
            body, media_type = payload
            handler = self
            handler.send_response(200)
            handler.send_header("Content-Type", media_type)
            handler.send_header("Content-Length", str(len(body)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(body)
            return None

        match = re.fullmatch(r"/api/audits/([^/]+)/units/([^/]+)", path)
        if match:
            payload = ops.audit_unit_detail(store, match.group(1), match.group(2))
            return _json(self, payload or {"error_code": "unit_not_found"},
                         200 if payload else 404)
        match = re.fullmatch(r"/api/audits/([^/]+)/units", path)
        if match:
            return _json(self, ops.audit_units(store, match.group(1)))
        match = re.fullmatch(r"/api/audits/([^/]+)/export", path)
        if match:
            payload = ops.export_audit(store, match.group(1), query.get("format", "jsonl"))
            return _json(self, payload or {"error_code": "audit_not_found"},
                         200 if payload else 404)
        return _json(self, {"error_code": "not_found", "path": path}, 404)

    def _post(self, path, body):
        store = self.store
        if path == "/api/rules/import":
            return _json(self, ops.import_rules(store, paths=body.get("paths"),
                                                content=body.get("content")))
        if path == "/api/builds":
            kind = body.get("kind", "single")
            if kind == "bundle":
                return _json(self, ops.build_bundle(store))
            if kind == "single":
                return _json(self, ops.build_single(store, body.get("rule_id"),
                                                    body.get("rule_version")))
            return _json(self, ops.start_batch(store, limit=body.get("limit")))
        match = re.fullmatch(r"/api/builds/([^/]+)/(resume|retry)", path)
        if match:
            action = match.group(2)
            payload = ops.resume_build(store, match.group(1)) if action == "resume" \
                else ops.retry_build(store, match.group(1))
            return _json(self, payload)
        if path == "/api/audits":
            return _json(self, ops.run_audit(store, body.get("build_id"),
                                             body.get("inputs_path"), body.get("refs_path")))
        if path == "/api/compare":
            return _json(self, ops.compare_audits(store, body.get("baseline_audit_id"),
                                                  body.get("candidate_audit_id"),
                                                  body.get("refs_path")))
        if path == "/api/versions/activate":
            if body.get("path") and not body.get("build_id"):
                registered = ops.register_candidate(store, body["path"], body.get("label"))
                if registered.get("error_code"):
                    return _json(self, registered)
                body["build_id"] = registered["task_id"]
            result = ops.activate(store, body.get("build_id"), force=bool(body.get("force")))
            return _json(self, result, 200 if not result.get("error_code") else 409)
        if path == "/api/versions/rollback":
            return _json(self, ops.rollback(store, body.get("version_id")))
        match = re.fullmatch(r"/api/plugins/([^/]+)/toggle", path)
        if match:
            return _json(self, ops.toggle_plugin(store, match.group(1),
                                                 bool(body.get("enabled"))))
        if path == "/api/plugins/run":
            return _json(self, ops.run_plugins(store, body.get("audit_id")))
        return _json(self, {"error_code": "not_found", "path": path}, 404)


def create_server(db_path=None, port=8765):
    store = Store(db_path or (Path(__file__).resolve().parent / "data" / "app.db"))
    ops.seed_plugins(store)
    handler = type("BoundHandler", (Handler,), {"store": store})
    server = HTTPServer(("127.0.0.1", port), handler)
    return server, store


def main() -> int:
    parser = argparse.ArgumentParser(description="O2 local web product")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=None)
    args = parser.parse_args()
    server, store = create_server(args.db, args.port)
    print(f"O2 商品审核官 web: http://127.0.0.1:{args.port}  (db={store.path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
