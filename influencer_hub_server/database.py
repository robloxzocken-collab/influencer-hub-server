from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    url TEXT NOT NULL UNIQUE,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_scanned_at TEXT,
                    last_status TEXT,
                    last_error TEXT
                );

                CREATE TABLE IF NOT EXISTS media (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER,
                    platform TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(platform, external_id),
                    FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def add_source(self, name: str, platform: str, url: str) -> dict[str, Any]:
        try:
            with self._connection() as connection:
                cursor = connection.execute(
                    "INSERT INTO sources (name, platform, url, created_at) VALUES (?, ?, ?, ?)",
                    (name.strip(), platform, url, utc_now()),
                )
                source_id = cursor.lastrowid
        except sqlite3.IntegrityError:
            raise ValueError("A source with this URL already exists") from None
        return self.get_source(source_id)

    def get_source(self, source_id: int) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            raise ValueError("Source not found")
        return dict(row)

    def list_sources(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM sources ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]

    def list_active_sources(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM sources WHERE active = 1 ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def update_source_status(self, source_id: int, status: str, error: str | None = None) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE sources
                SET last_scanned_at = ?, last_status = ?, last_error = ?
                WHERE id = ?
                """,
                (utc_now(), status, error, source_id),
            )

    def find_media_by_external_id(self, platform: str, external_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM media WHERE platform = ? AND external_id = ?",
                (platform, external_id),
            ).fetchone()
        return dict(row) if row else None

    def find_media_by_hash(self, sha256: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM media WHERE sha256 = ? LIMIT 1", (sha256,)).fetchone()
        return dict(row) if row else None

    def delete_media(self, media_id: int) -> None:
        with self._connection() as connection:
            connection.execute("DELETE FROM media WHERE id = ?", (media_id,))

    def add_media(
        self,
        source_id: int | None,
        platform: str,
        external_id: str,
        source_url: str,
        media_type: str,
        file_path: str,
        sha256: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO media
                    (source_id, platform, external_id, source_url, media_type, file_path, sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (source_id, platform, external_id, source_url, media_type, file_path, sha256, utc_now()),
            )
            media_id = cursor.lastrowid
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        return dict(row)

    def list_media(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT media.*, sources.name AS source_name
                FROM media
                LEFT JOIN sources ON sources.id = media.source_id
                ORDER BY media.id DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def log_activity(self, level: str, message: str) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO activity (level, message, created_at) VALUES (?, ?, ?)",
                (level, message, utc_now()),
            )
            connection.execute(
                """
                DELETE FROM activity
                WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 500)
                """
            )

    def list_activity(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
