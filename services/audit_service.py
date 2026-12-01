"""Audit logging service."""

import json

from database.db import get_connection


def log_action(application_id: int, action: str, details: dict | None = None) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audit_log (application_id, action, details)
            VALUES (?, ?, ?)
            """,
            (application_id, action, json.dumps(details or {})),
        )
