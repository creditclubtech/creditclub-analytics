"""Coordinate the local login state for one Codex profile across chats."""

import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class SessionState:
    def __init__(self, server, endpoint_id):
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        self.path = home / "creditclub-investor-insights" / "sessions.sqlite3"
        self.key = f"{server}:{endpoint_id}"

    @contextmanager
    def database(self):
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS sessions "
                "(server TEXT PRIMARY KEY, revision INTEGER, signed_out INTEGER)"
            )
            yield db

    def snapshot(self):
        if not self.path.exists():
            return 0, False
        with self.database() as db:
            return self.read(db)

    def read(self, db):
        row = db.execute(
            "SELECT revision, signed_out FROM sessions WHERE server=?", (self.key,)
        ).fetchone()
        return row or (0, False)

    @contextmanager
    def change(self, *, signed_out, expected_revision=None):
        # Serialize the native credential change and the local marker. A link
        # opened before a logout in another chat cannot restore that session.
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            revision, _ = self.read(db)
            if expected_revision is not None and revision != expected_revision:
                raise RuntimeError(
                    "The reporting service session changed in another chat."
                )
            yield revision + 1
            db.execute(
                "INSERT OR REPLACE INTO sessions VALUES (?, ?, ?)",
                (self.key, revision + 1, signed_out),
            )
