"""SQLite 存储层：记录与图片文件一一对应。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    bristol_type INTEGER NOT NULL,
    color TEXT NOT NULL,
    frequency TEXT NOT NULL,
    duration TEXT NOT NULL,
    symptoms TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    image_filename TEXT,
    analysis_json TEXT NOT NULL,
    analysis_mode TEXT NOT NULL DEFAULT 'mock',
    red_flag_level TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_records_created_at ON records(created_at DESC, id DESC);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path: Path) -> None:
    with connect(db_path) as connection:
        connection.executescript(SCHEMA)


def create_record(
    db_path: Path,
    *,
    created_at: str,
    bristol_type: int,
    color: str,
    frequency: str,
    duration: str,
    symptoms_json: str,
    note: str,
    image_filename: str | None,
    analysis_json: str,
    analysis_mode: str,
    red_flag_level: str,
) -> int:
    with connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO records (
                created_at, bristol_type, color, frequency, duration, symptoms,
                note, image_filename, analysis_json, analysis_mode, red_flag_level
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                bristol_type,
                color,
                frequency,
                duration,
                symptoms_json,
                note,
                image_filename,
                analysis_json,
                analysis_mode,
                red_flag_level,
            ),
        )
        return int(cursor.lastrowid)


def list_records(db_path: Path, limit: int | None = None) -> list[sqlite3.Row]:
    query = "SELECT * FROM records ORDER BY created_at DESC, id DESC"
    params: tuple[int, ...] = ()
    if limit is not None:
        query += " LIMIT ?"
        params = (limit,)
    with connect(db_path) as connection:
        return list(connection.execute(query, params).fetchall())


def get_record(db_path: Path, record_id: int) -> sqlite3.Row | None:
    with connect(db_path) as connection:
        return connection.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()


def delete_record(db_path: Path, record_id: int) -> sqlite3.Row | None:
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
        if row is not None:
            connection.execute("DELETE FROM records WHERE id = ?", (record_id,))
        return row


def delete_all_records(db_path: Path) -> list[str]:
    with connect(db_path) as connection:
        rows = connection.execute(
            "SELECT image_filename FROM records WHERE image_filename IS NOT NULL"
        ).fetchall()
        connection.execute("DELETE FROM records")
    return [row["image_filename"] for row in rows]
