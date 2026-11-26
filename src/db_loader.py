"""SQLite database connection, schema inspection, and record validation."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Iterable

DEFAULT_VALID_STATUSES = frozenset({"Pending", "Active", "Suspended"})


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    """Metadata for a single SQLite table column."""

    cid: int
    name: str
    col_type: str
    notnull: bool
    default_value: str | None
    primary_key: int


@dataclass(frozen=True, slots=True)
class TableSchema:
    """Schema and row count summary for the target SQLite table."""

    table_name: str
    create_sql: str
    row_count: int
    columns: tuple[ColumnInfo, ...]


@dataclass(frozen=True, slots=True)
class UserEvent:
    """Validated user status history record."""

    rowid: int
    user_id: str
    name: str
    status: str
    updated_at: datetime
    updated_at_raw: str


@dataclass(frozen=True, slots=True)
class ValidationSummary:
    """Counts and sample details of record-level validation checks."""

    total_rows_scanned: int
    valid_rows: int
    null_or_empty_rows: int
    invalid_status_rows: int
    invalid_timestamp_rows: int
    unexpected_statuses: dict[str, int]
    users_with_inconsistent_names: int
    sample_issues: tuple[str, ...]


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Open a read-only SQLite connection when the file exists."""
    resolved = db_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"SQLite database not found: {resolved}")
    uri = f"{resolved.as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def inspect_schema(conn: sqlite3.Connection, table_name: str = "users") -> TableSchema:
    """Inspect table DDL, columns, and row count from SQLite metadata."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Required table '{table_name}' does not exist in database.")

    pragma_rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    columns = tuple(
        ColumnInfo(
            cid=r[0],
            name=r[1],
            col_type=r[2],
            notnull=bool(r[3]),
            default_value=r[4],
            primary_key=r[5],
        )
        for r in pragma_rows
    )
    row_count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    return TableSchema(
        table_name=table_name,
        create_sql=row[0] or "",
        row_count=row_count,
        columns=columns,
    )


def _parse_timestamp(raw_value: object) -> datetime | None:
    """Parse an ISO-like SQLite timestamp string into a datetime object."""
    if not isinstance(raw_value, str):
        return None
    text = raw_value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def load_and_validate_users(
    conn: sqlite3.Connection,
    valid_statuses: Iterable[str] = DEFAULT_VALID_STATUSES,
    table_name: str = "users",
) -> tuple[TableSchema, list[UserEvent], ValidationSummary]:
    """Load all rows from `users`, validate schema and fields, and return clean events."""
    schema = inspect_schema(conn, table_name=table_name)
    expected_cols = {"user_id", "name", "status", "updated_at"}
    actual_cols = {col.name for col in schema.columns}
    missing = expected_cols - actual_cols
    if missing:
        raise ValueError(f"Table '{table_name}' is missing required columns: {sorted(missing)}")

    allowed = set(valid_statuses)
    events: list[UserEvent] = []
    names_by_user: dict[str, set[str]] = defaultdict(set)
    unexpected_statuses: dict[str, int] = defaultdict(int)
    sample_issues: list[str] = []

    null_or_empty = 0
    invalid_status = 0
    invalid_ts = 0
    total_scanned = 0

    query = f"SELECT rowid, user_id, name, status, updated_at FROM {table_name} ORDER BY rowid ASC"
    for rowid, user_id, name, status, updated_at_raw in conn.execute(query):
        total_scanned += 1
        if (
            not isinstance(user_id, str)
            or not user_id.strip()
            or not isinstance(name, str)
            or not name.strip()
            or not isinstance(status, str)
            or not status.strip()
            or updated_at_raw is None
        ):
            null_or_empty += 1
            if len(sample_issues) < 10:
                sample_issues.append(f"rowid={rowid}: null or empty required field")
            continue

        uid = user_id.strip()
        uname = name.strip()
        ustatus = status.strip()

        if ustatus not in allowed:
            invalid_status += 1
            unexpected_statuses[ustatus] += 1
            if len(sample_issues) < 10:
                sample_issues.append(f"rowid={rowid} ({uid}): unexpected status '{ustatus}'")
            continue

        parsed_ts = _parse_timestamp(updated_at_raw)
        if parsed_ts is None:
            invalid_ts += 1
            if len(sample_issues) < 10:
                sample_issues.append(
                    f"rowid={rowid} ({uid}): unparseable updated_at '{updated_at_raw}'"
                )
            continue

        names_by_user[uid].add(uname)
        events.append(
            UserEvent(
                rowid=rowid,
                user_id=uid,
                name=uname,
                status=ustatus,
                updated_at=parsed_ts,
                updated_at_raw=str(updated_at_raw).strip(),
            )
        )

    inconsistent_names = sum(1 for names in names_by_user.values() if len(names) > 1)
    summary = ValidationSummary(
        total_rows_scanned=total_scanned,
        valid_rows=len(events),
        null_or_empty_rows=null_or_empty,
        invalid_status_rows=invalid_status,
        invalid_timestamp_rows=invalid_ts,
        unexpected_statuses=dict(sorted(unexpected_statuses.items())),
        users_with_inconsistent_names=inconsistent_names,
        sample_issues=tuple(sample_issues),
    )
    return schema, events, summary
