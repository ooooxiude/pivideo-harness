"""Initialize the Python backend schema without Spring Boot or Flyway.

Run from server-python: python -m app.bootstrap. MySQL DDL auto-commits;
rerunning after an interruption is safe. Existing records are never rewritten.
"""

import argparse
import os
from pathlib import Path
import sys
from urllib.parse import urlparse

from .database import connect_mysql


REQUIRED_COLUMNS = {
    "users": ("id", "username", "password", "nickname", "avatar", "role"),
    "media_files": ("id", "user_id", "filename", "status", "file_path", "content_hash",
                    "ai_summary", "transcript_text", "cover_url", "upload_time"),
    "agent_checkpoints": ("media_id", "checkpoint_key", "stage", "payload", "updated_at"),
    "failed_analysis_tasks": ("id", "media_id", "action", "mode", "content_hash", "user_goal",
                              "attempt_count", "error_type", "error_message", "status",
                              "created_at", "updated_at"),
}
LEGACY_ADDITIONS = {
    ("media_files", "content_hash"): "VARCHAR(64) NULL",
    ("failed_analysis_tasks", "mode"): "VARCHAR(32) NOT NULL DEFAULT 'GENERAL'",
}


class SchemaError(RuntimeError):
    """Known, safe-to-display schema compatibility error."""


def validate_schema(connection):
    """Read all columns used by Python repositories without reading user rows."""
    cursor = connection.cursor()
    try:
        for table, columns in REQUIRED_COLUMNS.items():
            names = ", ".join(f"`{column}`" for column in columns)
            cursor.execute(f"SELECT {names} FROM `{table}` LIMIT 0")
            # Drain even zero-row result sets for mysql-connector.
            cursor.fetchall()
    finally:
        cursor.close()


def initialize_schema(connection):
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT table_name, column_name FROM information_schema.columns "
                       "WHERE table_schema = DATABASE()")
        existing = {}
        for table, column in cursor.fetchall():
            existing.setdefault(table, set()).add(column)
        for table, columns in REQUIRED_COLUMNS.items():
            if table not in existing:
                continue
            missing = set(columns) - existing[table]
            unsupported = missing - {column for name, column in LEGACY_ADDITIONS if name == table}
            if unsupported:
                raise SchemaError(f"Existing table {table} is incompatible; missing columns: "
                                  + ", ".join(sorted(unsupported)))

        schema = Path(__file__).resolve().parents[1] / "migrations" / "001_core.sql"
        # This checked-in file contains only CREATE TABLE statements; no stored
        # routines or embedded semicolons. Never execute arbitrary SQL input.
        for statement in schema.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                cursor.execute(statement.strip())
        for (table, column), definition in LEGACY_ADDITIONS.items():
            if table in existing and column not in existing[table]:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        cursor.execute("SELECT table_name, index_name FROM information_schema.statistics "
                       "WHERE table_schema = DATABASE() AND table_name = 'media_files' "
                       "AND index_name = 'idx_media_content_hash'")
        if not cursor.fetchall():
            cursor.execute("ALTER TABLE media_files ADD INDEX idx_media_content_hash(content_hash)")
        connection.commit()
    finally:
        cursor.close()
    validate_schema(connection)


def connect_for_bootstrap():
    """Create a missing DB only; use the normal application connection otherwise."""
    import mysql.connector

    try:
        return connect_mysql()
    except mysql.connector.Error as error:
        if error.errno != 1049:  # Unknown database; never retry auth/config failures.
            raise
    parsed = urlparse(os.getenv("DB_URL", "jdbc:mysql://localhost:3307/media_db").removeprefix("jdbc:"))
    database = parsed.path.lstrip("/")
    if not database or "\x00" in database or "/" in database:
        raise ValueError("Invalid database name")
    connection = mysql.connector.connect(
        host=parsed.hostname, port=parsed.port or 3306,
        user=os.environ["DB_USERNAME"], password=os.environ["DB_PASSWORD"],
        charset="utf8mb4", connection_timeout=3,
    )
    try:
        cursor = connection.cursor()
        try:
            quoted_name = database.replace("`", "``")
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{quoted_name}` "
                           "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        finally:
            cursor.close()
    finally:
        connection.close()
    return connect_mysql()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    connection = None
    try:
        connection = connect_for_bootstrap()
        initialize_schema(connection)
    except SchemaError as error:
        print(f"Bootstrap failed: {error}. Back up and review the existing schema.", file=sys.stderr)
        return 1
    except Exception:
        print("Bootstrap failed. Check DB configuration, privileges and schema compatibility. "
              "DDL may partially commit; resolve the problem and rerun.", file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                # A cleanup exception must not expose connector configuration
                # or replace the already determined bootstrap outcome.
                pass
    print("Python backend schema ready; existing records preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
