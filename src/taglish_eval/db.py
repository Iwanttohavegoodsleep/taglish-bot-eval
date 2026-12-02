import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    finished_at TEXT,
    suite_name TEXT NOT NULL,
    target_model TEXT NOT NULL,
    judge_model TEXT,
    total INTEGER NOT NULL,
    passed INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running' CHECK(status IN ('running', 'done', 'error'))
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    case_id TEXT NOT NULL,
    category TEXT NOT NULL,
    language TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    passed INTEGER NOT NULL,
    flags TEXT NOT NULL,
    reason TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    UNIQUE(run_id, case_id)
);
"""


def percent(passed: int, total: int) -> float:
    return 100 * passed / total if total else 0.0


def breakdown(results: list[dict]) -> dict[str, list[dict]]:
    summary = {}
    for field in ("category", "language"):
        groups = {}
        for result in results:
            group = groups.setdefault(
                result[field], {"label": result[field], "passed": 0, "total": 0}
            )
            group["total"] += 1
            group["passed"] += result["passed"]
        summary[field] = sorted(groups.values(), key=lambda group: group["label"])
        for group in summary[field]:
            group["rate"] = percent(group["passed"], group["total"])
    return summary


class Database:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.getenv("DB_PATH") or "data/eval.db")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)

    def create_run(self, suite_name, target_model, judge_model, total) -> int:
        with self.connect() as conn:
            return conn.execute(
                "INSERT INTO runs(suite_name, target_model, judge_model, total) VALUES (?, ?, ?, ?)",
                (suite_name, target_model, judge_model, total),
            ).lastrowid

    def finish_run(self, run_id: int, results: list[dict], status: str):
        with self.connect() as conn:
            conn.executemany(
                """INSERT INTO results(run_id, case_id, category, language, question, answer,
                   passed, flags, reason, latency_ms) VALUES
                   (:run_id, :case_id, :category, :language, :question, :answer,
                   :passed, :flags, :reason, :latency_ms)""",
                [
                    dict(row, run_id=run_id, flags=json.dumps(row["flags"]))
                    for row in results
                ],
            )
            conn.execute(
                """UPDATE runs SET status = ?, passed = ?,
                   finished_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE id = ?""",
                (status, sum(row["passed"] for row in results), run_id),
            )

    def runs(self) -> list[dict]:
        with self.connect() as conn:
            return [
                dict(row) for row in conn.execute("SELECT * FROM runs ORDER BY id DESC")
            ]

    def run(self, run_id: int) -> tuple[dict | None, list[dict]]:
        with self.connect() as conn:
            conn.execute("BEGIN")
            run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            results = [
                dict(row, flags=json.loads(row["flags"]))
                for row in conn.execute(
                    "SELECT * FROM results WHERE run_id = ? ORDER BY id", (run_id,)
                )
            ]
        return (dict(run) if run else None), results
