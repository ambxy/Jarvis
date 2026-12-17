"""SQLite logging for compiles and user feedback signals."""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from typing import Any


def default_db_path() -> Path:
    env = os.environ.get("JARVIS_DB")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "data" / "jarvis.db"


class MetricsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS compiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    raw TEXT NOT NULL,
                    stage1 TEXT,
                    stage2 TEXT,
                    final TEXT,
                    profile TEXT,
                    provider TEXT,
                    mode TEXT,
                    tokens_in INTEGER,
                    tokens_out INTEGER,
                    latency_ms REAL,
                    stage2_ran INTEGER,
                    cache_hit INTEGER,
                    guardrail_ok INTEGER,
                    guardrail_reasons TEXT,
                    user_action TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stage2_cache (
                    key TEXT PRIMARY KEY,
                    json TEXT NOT NULL,
                    ts REAL NOT NULL
                )
                """
            )

    def log_compile(self, row: dict[str, Any]) -> int:
        cols = [
            "ts",
            "raw",
            "stage1",
            "stage2",
            "final",
            "profile",
            "provider",
            "mode",
            "tokens_in",
            "tokens_out",
            "latency_ms",
            "stage2_ran",
            "cache_hit",
            "guardrail_ok",
            "guardrail_reasons",
            "user_action",
        ]
        values = {
            "ts": row.get("ts", time.time()),
            "raw": row.get("raw", ""),
            "stage1": row.get("stage1"),
            "stage2": row.get("stage2"),
            "final": row.get("final"),
            "profile": row.get("profile"),
            "provider": row.get("provider"),
            "mode": row.get("mode"),
            "tokens_in": row.get("tokens_in"),
            "tokens_out": row.get("tokens_out"),
            "latency_ms": row.get("latency_ms"),
            "stage2_ran": 1 if row.get("stage2_ran") else 0,
            "cache_hit": 1 if row.get("cache_hit") else 0,
            "guardrail_ok": None
            if row.get("guardrail_ok") is None
            else (1 if row.get("guardrail_ok") else 0),
            "guardrail_reasons": row.get("guardrail_reasons"),
            "user_action": row.get("user_action"),
        }
        placeholders = ", ".join("?" for _ in cols)
        with self._connect() as conn:
            cur = conn.execute(
                f"INSERT INTO compiles ({', '.join(cols)}) VALUES ({placeholders})",
                [values[c] for c in cols],
            )
            return int(cur.lastrowid)

    def get_stage2_cache(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT json FROM stage2_cache WHERE key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            val = row["json"]
            if val is None or val == "":
                return None
            return str(val)

    def set_stage2_cache(self, key: str, json_payload: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO stage2_cache (key, json, ts) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET json = excluded.json, ts = excluded.ts
                """,
                (key, json_payload, time.time()),
            )

    def fetch_compiles(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent compile rows, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, ts, raw, stage1, final, profile, provider, mode,
                       tokens_in, tokens_out, latency_ms, stage2_ran,
                       cache_hit, guardrail_ok, guardrail_reasons, user_action
                FROM compiles
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def set_user_action(self, log_id: int, action: str) -> None:
        """Record a user action (accepted/rejected) on a compile log entry."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE compiles SET user_action = ? WHERE id = ?",
                (action, log_id),
            )
