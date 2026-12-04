"""Persistent recent print history. Printer queues and submission live outside this store."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3

from i18n import AppError

MAX_JOBS = 50
logger = logging.getLogger(__name__)


class JobLog:
    def __init__(self, path: Path, max_jobs: int = MAX_JOBS):
        self.path = path
        self.max_jobs = max_jobs

    @contextmanager
    def _transaction(self):
        # Use a short-lived connection per operation. No database lock spans printing.
        try:
            uri = self.path.resolve().as_uri() + "?mode=rw"
            with closing(sqlite3.connect(uri, uri=True, timeout=5)) as conn, conn:
                conn.row_factory = sqlite3.Row
                yield conn
        except (OSError, sqlite3.Error, json.JSONDecodeError) as error:
            logger.exception("Print history operation failed for %s", self.path)
            raise AppError(503, "job_history_unavailable", "Print history is unavailable") from error

    def initialize(self):
        """Create the store on first use and recover records left by a previous backend."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not self.path.exists():
                self.path.touch(mode=0o600, exist_ok=True)
        except OSError as error:
            logger.exception("Could not create print history at %s", self.path)
            raise AppError(503, "job_history_unavailable", "Print history is unavailable") from error
        with self._transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS print_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time TEXT NOT NULL,
                    label_type TEXT NOT NULL,
                    label_name TEXT NOT NULL,
                    input_values TEXT NOT NULL,
                    lang TEXT NOT NULL,
                    printer TEXT NOT NULL,
                    copies INTEGER NOT NULL,
                    status TEXT,
                    error TEXT
                )
            """)
            conn.execute("UPDATE print_jobs SET status = 'interrupted' WHERE status = 'pending'")
            self._prune(conn)

    def begin(self, *, label_type: str, label_name, values: dict, lang: str, printer: str, copies: int) -> int:
        """Commit a pending record before allowing a submission to reach a printer."""
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._transaction() as conn:
            cursor = conn.execute("""
                INSERT INTO print_jobs (time, label_type, label_name, input_values, lang, printer, copies, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
            """, (timestamp, label_type, json.dumps(label_name), json.dumps(values), lang, printer, copies))
            return cursor.lastrowid

    def finish(self, job_id: int, *, status: str | None = None, error: dict | None = None):
        with self._transaction() as conn:
            cursor = conn.execute("""
                UPDATE print_jobs SET status = ?, error = ? WHERE id = ? AND status = 'pending'
            """, (status, json.dumps(error) if error is not None else None, job_id))
            if cursor.rowcount != 1:
                logger.error("Pending print history record %s is missing", job_id)
                raise AppError(503, "job_history_unavailable", "Print history could not be updated")
            self._prune(conn)

    def _prune(self, conn: sqlite3.Connection):
        # Keep unfinished records regardless of their age until finish() or recovery.
        conn.execute("""
            DELETE FROM print_jobs WHERE id IN (
                SELECT id FROM print_jobs WHERE status IS NOT 'pending' ORDER BY id DESC LIMIT -1 OFFSET ?
            )
        """, (self.max_jobs,))

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict:
        job = dict(row)
        job["label_name"] = json.loads(job["label_name"])
        job["values"] = json.loads(job.pop("input_values"))
        if job["error"] is not None:
            job["error"] = json.loads(job["error"])
        return job

    def list(self) -> list[dict]:
        """Newest first, including any pending jobs in the recent window."""
        with self._transaction() as conn:
            rows = conn.execute("SELECT * FROM print_jobs ORDER BY id DESC LIMIT ?", (self.max_jobs,))
            return [self._decode(row) for row in rows]

    def get(self, job_id: int) -> dict | None:
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM print_jobs WHERE id = ?", (job_id,)).fetchone()
            return self._decode(row) if row is not None else None
