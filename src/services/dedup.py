from __future__ import annotations

import os
import sqlite3
import time

from ..core.config import Settings


def claim_message_for_processing(message_id: str, settings: Settings) -> str:
    now = time.time()
    stale_before = now - settings.dedup_processing_ttl_seconds
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO bubble_message_dedup
                (message_id, status, created_at, updated_at)
            VALUES (?, 'processing', ?, ?)
            """,
            (message_id, now, now),
        )
        if cursor.rowcount == 1:
            return "claimed"

        row = connection.execute(
            "SELECT status, updated_at FROM bubble_message_dedup WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        if row is None:
            return "claimed"

        status, updated_at = row
        if status == "processing" and updated_at < stale_before:
            cursor = connection.execute(
                """
                UPDATE bubble_message_dedup
                SET updated_at = ?
                WHERE message_id = ? AND status = 'processing' AND updated_at < ?
                """,
                (now, message_id, stale_before),
            )
            if cursor.rowcount == 1:
                return "claimed"
            return "processing"

        return status


def mark_message_sent(message_id: str, settings: Settings) -> None:
    now = time.time()
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        connection.execute(
            """
            UPDATE bubble_message_dedup
            SET status = 'sent', updated_at = ?
            WHERE message_id = ?
            """,
            (now, message_id),
        )


def release_message_claim(message_id: str, settings: Settings) -> None:
    initialize_dedup_db(settings.dedup_db_path)

    with sqlite3.connect(settings.dedup_db_path) as connection:
        connection.execute(
            "DELETE FROM bubble_message_dedup WHERE message_id = ? AND status = 'processing'",
            (message_id,),
        )


def initialize_dedup_db(db_path: str) -> None:
    directory = os.path.dirname(db_path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS bubble_message_dedup (
                message_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
