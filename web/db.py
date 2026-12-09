"""SQLite persistence for the local web product.

Four object classes must survive a restart with unchanged IDs (P-TASK-16):
rules, builds (+ their per-rule items), audits (+ their units), plugin config.
Version pointers are stored too, because activation/rollback must be auditable.
"""

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules (
  id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, rule_version TEXT NOT NULL,
  rule_text TEXT NOT NULL, text_sha256 TEXT NOT NULL, source TEXT, source_line INTEGER,
  imported_at TEXT NOT NULL,
  UNIQUE(rule_id, rule_version)
);
CREATE TABLE IF NOT EXISTS builds (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, rule_key TEXT, status TEXT NOT NULL,
  pid INTEGER, command TEXT, out_dir TEXT, error_code TEXT, error_detail TEXT,
  params TEXT, superseded_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS build_items (
  id TEXT PRIMARY KEY, build_id TEXT NOT NULL, rule_id TEXT NOT NULL, rule_version TEXT NOT NULL,
  status TEXT NOT NULL, pid INTEGER, artifact_version TEXT, sha256 TEXT,
  error_code TEXT, error_detail TEXT, updated_at TEXT NOT NULL,
  UNIQUE(build_id, rule_id, rule_version)
);
CREATE TABLE IF NOT EXISTS audits (
  id TEXT PRIMARY KEY, build_id TEXT NOT NULL, status TEXT NOT NULL, units INTEGER DEFAULT 0,
  out_path TEXT, inputs_path TEXT, created_at TEXT NOT NULL, error_detail TEXT
);
CREATE TABLE IF NOT EXISTS audit_units (
  id TEXT PRIMARY KEY, audit_id TEXT NOT NULL, audit_unit_id TEXT NOT NULL, rule_id TEXT NOT NULL,
  rule_version TEXT NOT NULL, execution_status TEXT, label TEXT, applicability TEXT,
  reason_code TEXT, reason TEXT, artifact_version TEXT, trace_id TEXT,
  evidence TEXT, UNIQUE(audit_id, audit_unit_id)
);
CREATE TABLE IF NOT EXISTS plugin_config (
  plugin_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, plugin_version TEXT, entry TEXT, purpose TEXT
);
CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY, build_id TEXT NOT NULL, pointer TEXT NOT NULL,
  pointer_sha256 TEXT NOT NULL, active INTEGER NOT NULL, switched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, object_id TEXT,
  detail TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # --- generic helpers ---------------------------------------------------
    def q(self, sql, params=()):
        return [dict(row) for row in self.conn.execute(sql, params).fetchall()]

    def q1(self, sql, params=()):
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def exec(self, sql, params=()):
        self.conn.execute(sql, params)
        self.conn.commit()

    def many(self, sql, seq):
        self.conn.executemany(sql, seq)
        self.conn.commit()

    def event(self, kind, detail, object_id=None):
        from datetime import datetime, timezone
        self.exec("INSERT INTO events(kind, object_id, detail, created_at) VALUES (?,?,?,?)",
                  (kind, object_id, json.dumps(detail, ensure_ascii=False)[:2000],
                   datetime.now(timezone.utc).isoformat()))
