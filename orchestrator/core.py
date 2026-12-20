"""Lightweight stage-1 orchestrator: employees, SQLite queue, one worker lease.

Stdlib only, so it runs on low-RAM hardware without a build step.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

HANDLE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees(
  handle TEXT PRIMARY KEY, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT UNIQUE NOT NULL,
  employee TEXT NOT NULL REFERENCES employees(handle),
  prompt TEXT NOT NULL,
  request_id TEXT UNIQUE,
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK(status IN ('queued','running','done','failed')),
  result TEXT, error TEXT,
  lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
"""


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.home / "orchestrator.db")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    # -- employees -----------------------------------------------------
    def create_employee(self, handle: str) -> Path:
        if not HANDLE.match(handle):
            raise ValueError(f"invalid handle: {handle!r}")
        root = self.home / "employees" / handle
        (root / "skills").mkdir(parents=True, exist_ok=True)
        for name, body in (
            ("IDENTITY.md", f"# {handle}\n\nRole: \n"),
            ("SOUL.md", "# Soul\n\nHow this employee speaks and what it cares about.\n"),
            ("MEMORY.md", "# Memory\n"),
        ):
            path = root / name
            if not path.exists():
                path.write_text(body, encoding="utf-8")
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO employees VALUES (?,?)", (handle, time.time()))
        return root

    def employees(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT handle FROM employees ORDER BY handle")]

    # -- tasks ---------------------------------------------------------
    def assign(self, employee: str, prompt: str, request_id: str | None = None) -> dict:
        if employee not in self.employees():
            raise ValueError(f"unknown employee: {employee}")
        if not prompt.strip():
            raise ValueError("prompt is empty")
        now = time.time()
        with self.db:
            if request_id:
                row = self.db.execute(
                    "SELECT * FROM tasks WHERE request_id=?", (request_id,)).fetchone()
                if row:  # idempotent replay, no duplicate task
                    return dict(row)
            cur = self.db.execute(
                "INSERT INTO tasks(code,employee,prompt,request_id,created_at,updated_at)"
                " VALUES ('',?,?,?,?,?)", (employee, prompt, request_id, now, now))
            code = f"T-{cur.lastrowid:04d}"
            self.db.execute("UPDATE tasks SET code=? WHERE id=?", (code, cur.lastrowid))
        return self.task(code)

    def task(self, code: str) -> dict:
        row = self.db.execute("SELECT * FROM tasks WHERE code=?", (code,)).fetchone()
        if not row:
            raise ValueError(f"unknown task: {code}")
        return dict(row)

    def list_tasks(self, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM tasks", ()
        if status:
            sql, args = sql + " WHERE status=?", (status,)
        return [dict(r) for r in self.db.execute(sql + " ORDER BY id", args)]

    def recover_expired(self, now: float | None = None) -> int:
        """Requeue tasks whose worker lease expired (crash recovery)."""
        now = time.time() if now is None else now
        with self.db:
            cur = self.db.execute(
                "UPDATE tasks SET status='queued', lease_until=NULL, updated_at=?"
                " WHERE status='running' AND lease_until<?", (now, now))
        return cur.rowcount

    def claim(self, lease_seconds: float = 300) -> dict | None:
        """Claim next queued task. Stage 1: at most one running task (one account)."""
        self.recover_expired()
        now = time.time()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute(
                    "SELECT 1 FROM tasks WHERE status='running'").fetchone():
                return None
            row = self.db.execute(
                "SELECT code FROM tasks WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                return None
            self.db.execute(
                "UPDATE tasks SET status='running', lease_until=?, attempts=attempts+1,"
                " updated_at=? WHERE code=?", (now + lease_seconds, now, row[0]))
            code = row[0]
        return self.task(code)

    def finish(self, code: str, result: str | None = None, error: str | None = None) -> dict:
        status = "failed" if error else "done"
        with self.db:
            cur = self.db.execute(
                "UPDATE tasks SET status=?, result=?, error=?, lease_until=NULL, updated_at=?"
                " WHERE code=? AND status='running'",
                (status, result, error, time.time(), code))
            if not cur.rowcount:
                raise ValueError(f"task not running: {code}")
        return self.task(code)

    def status(self) -> dict:
        counts = {r[0]: r[1] for r in self.db.execute(
            "SELECT status, COUNT(*) FROM tasks GROUP BY status")}
        return {"employees": self.employees(),
                "tasks": {s: counts.get(s, 0) for s in ("queued", "running", "done", "failed")}}
