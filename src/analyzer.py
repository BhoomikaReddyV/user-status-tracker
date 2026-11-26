"""Status history, transition, duration, and anomaly analysis."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import sqlite3
import statistics
from typing import Any

from src.db_loader import TableSchema, UserEvent, ValidationSummary


@dataclass(frozen=True, slots=True)
class LatestUserStatus:
    """Most recent status record per user derived via SQL window function."""

    user_id: str
    name: str
    status: str
    updated_at: str
    total_events: int


@dataclass(frozen=True, slots=True)
class UserJourney:
    """Chronological status journey and transition durations for a single user."""

    user_id: str
    name: str
    event_count: int
    journey_path: str
    first_status: str
    latest_status: str
    first_updated_at: str
    latest_updated_at: str
    days_to_activation: float | None
    days_active_to_suspended: float | None
    days_pending_to_suspended: float | None
    has_anomaly: bool
    anomaly_notes: str


@dataclass(frozen=True, slots=True)
class DurationStats:
    """Descriptive statistics (in days) for a transition interval."""

    count: int
    min_days: float
    median_days: float
    mean_days: float
    p90_days: float
    max_days: float


def fetch_latest_statuses_sql(
    conn: sqlite3.Connection, table_name: str = "users"
) -> list[LatestUserStatus]:
    """Use a SQL window function to isolate each user's most recent status."""
    query = f"""
        WITH ranked AS (
            SELECT
                user_id,
                name,
                status,
                updated_at,
                COUNT(*) OVER (PARTITION BY user_id) AS total_events,
                ROW_NUMBER() OVER (
                    PARTITION BY user_id
                    ORDER BY updated_at DESC, rowid DESC
                ) AS rn
            FROM {table_name}
        )
        SELECT user_id, name, status, updated_at, total_events
        FROM ranked
        WHERE rn = 1
        ORDER BY user_id ASC
    """
    return [
        LatestUserStatus(
            user_id=row[0],
            name=row[1],
            status=row[2],
            updated_at=str(row[3]),
            total_events=int(row[4]),
        )
        for row in conn.execute(query)
    ]


def _summarize_durations(values: list[float]) -> DurationStats | None:
    """Compute min, median, mean, p90, and max for a list of day durations."""
    if not values:
        return None
    ordered = sorted(values)
    p90_idx = min(len(ordered) - 1, int(0.90 * (len(ordered) - 1)))
    return DurationStats(
        count=len(ordered),
        min_days=round(ordered[0], 3),
        median_days=round(statistics.median(ordered), 3),
        mean_days=round(statistics.fmean(ordered), 3),
        p90_days=round(ordered[p90_idx], 3),
        max_days=round(ordered[-1], 3),
    )


def analyze_user_history(
    schema: TableSchema,
    events: list[UserEvent],
    validation: ValidationSummary,
    latest_rows: list[LatestUserStatus],
) -> tuple[dict[str, Any], list[UserJourney]]:
    """Analyze status distributions, transitions, durations, timelines, and anomalies."""
    events_by_user: dict[str, list[UserEvent]] = defaultdict(list)
    status_event_counts: Counter[str] = Counter()
    status_min_ts: dict[str, str] = {}
    status_max_ts: dict[str, str] = {}
    daily_status_counts: dict[str, Counter[str]] = defaultdict(Counter)
    monthly_status_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for ev in events:
        events_by_user[ev.user_id].append(ev)
        status_event_counts[ev.status] += 1
        ts_str = ev.updated_at_raw
        if ev.status not in status_min_ts or ts_str < status_min_ts[ev.status]:
            status_min_ts[ev.status] = ts_str
        if ev.status not in status_max_ts or ts_str > status_max_ts[ev.status]:
            status_max_ts[ev.status] = ts_str
        daily_status_counts[ts_str[:10]][ev.status] += 1
        monthly_status_counts[ts_str[:7]][ev.status] += 1

    latest_status_counts = Counter(row.status for row in latest_rows)
    history_length_dist: Counter[int] = Counter()
    journey_path_counts: Counter[str] = Counter()
    transition_matrix: Counter[str] = Counter()

    days_to_activation: list[float] = []
    days_active_to_suspended: list[float] = []
    days_direct_pending_to_suspended: list[float] = []
    days_all_pending_to_suspended: list[float] = []

    out_of_order_events = 0
    duplicate_timestamp_pairs = 0
    repeated_consecutive_status = 0
    direct_pending_to_suspended_users = 0
    backward_transitions = 0
    non_pending_start_users = 0

    expected_rank = {"Pending": 0, "Active": 1, "Suspended": 2}
    journeys: list[UserJourney] = []

    for uid in sorted(events_by_user):
        raw_seq = events_by_user[uid]
        history_length_dist[len(raw_seq)] += 1

        user_anomalies: list[str] = []
        for idx in range(1, len(raw_seq)):
            if raw_seq[idx].updated_at < raw_seq[idx - 1].updated_at:
                out_of_order_events += 1
                user_anomalies.append("out_of_order_rowid_timestamp")

        chronological = sorted(raw_seq, key=lambda e: (e.updated_at, e.rowid))
        path = " -> ".join(e.status for e in chronological)
        journey_path_counts[path] += 1

        if chronological[0].status != "Pending":
            non_pending_start_users += 1
            user_anomalies.append(f"starts_at_{chronological[0].status}")

        for idx in range(1, len(chronological)):
            prev_ev = chronological[idx - 1]
            curr_ev = chronological[idx]
            transition_matrix[f"{prev_ev.status} -> {curr_ev.status}"] += 1

            if curr_ev.updated_at == prev_ev.updated_at:
                duplicate_timestamp_pairs += 1
                user_anomalies.append("duplicate_timestamp")
            if curr_ev.status == prev_ev.status:
                repeated_consecutive_status += 1
                user_anomalies.append("repeated_status")
            if expected_rank.get(curr_ev.status, -1) < expected_rank.get(prev_ev.status, -1):
                backward_transitions += 1
                user_anomalies.append(f"backward_{prev_ev.status}_to_{curr_ev.status}")
            if prev_ev.status == "Pending" and curr_ev.status == "Suspended":
                direct_pending_to_suspended_users += 1
                user_anomalies.append("bypassed_active_status")

        first_by_status: dict[str, UserEvent] = {}
        for ev in chronological:
            if ev.status not in first_by_status:
                first_by_status[ev.status] = ev

        t_pend = first_by_status.get("Pending")
        t_act = first_by_status.get("Active")
        t_susp = first_by_status.get("Suspended")

        d_act = (
            (t_act.updated_at - t_pend.updated_at).total_seconds() / 86400.0
            if t_pend and t_act
            else None
        )
        d_act_susp = (
            (t_susp.updated_at - t_act.updated_at).total_seconds() / 86400.0
            if t_act and t_susp
            else None
        )
        d_pend_susp = (
            (t_susp.updated_at - t_pend.updated_at).total_seconds() / 86400.0
            if t_pend and t_susp
            else None
        )

        if d_act is not None:
            days_to_activation.append(d_act)
        if d_act_susp is not None:
            days_active_to_suspended.append(d_act_susp)
        if d_pend_susp is not None:
            days_all_pending_to_suspended.append(d_pend_susp)
            if t_act is None:
                days_direct_pending_to_suspended.append(d_pend_susp)

        dedup_notes = sorted(set(user_anomalies))
        journeys.append(
            UserJourney(
                user_id=uid,
                name=chronological[-1].name,
                event_count=len(chronological),
                journey_path=path,
                first_status=chronological[0].status,
                latest_status=chronological[-1].status,
                first_updated_at=chronological[0].updated_at_raw,
                latest_updated_at=chronological[-1].updated_at_raw,
                days_to_activation=round(d_act, 3) if d_act is not None else None,
                days_active_to_suspended=round(d_act_susp, 3) if d_act_susp is not None else None,
                days_pending_to_suspended=round(d_pend_susp, 3) if d_pend_susp is not None else None,
                has_anomaly=bool(dedup_notes),
                anomaly_notes=";".join(dedup_notes),
            )
        )

    all_timestamps = [ev.updated_at_raw for ev in events]
    status_ranges = {
        status: {
            "event_count": status_event_counts[status],
            "min_updated_at": status_min_ts[status],
            "max_updated_at": status_max_ts[status],
        }
        for status in sorted(status_event_counts)
    }

    duration_summary = {
        "pending_to_active": _summarize_durations(days_to_activation),
        "active_to_suspended": _summarize_durations(days_active_to_suspended),
        "direct_pending_to_suspended": _summarize_durations(days_direct_pending_to_suspended),
        "all_pending_to_suspended": _summarize_durations(days_all_pending_to_suspended),
    }

    analysis: dict[str, Any] = {
        "schema": {
            "table_name": schema.table_name,
            "create_sql": schema.create_sql,
            "row_count": schema.row_count,
            "columns": [
                {"name": c.name, "type": c.col_type, "notnull": c.notnull, "pk": c.primary_key}
                for c in schema.columns
            ],
        },
        "validation": {
            "total_rows_scanned": validation.total_rows_scanned,
            "valid_rows": validation.valid_rows,
            "null_or_empty_rows": validation.null_or_empty_rows,
            "invalid_status_rows": validation.invalid_status_rows,
            "invalid_timestamp_rows": validation.invalid_timestamp_rows,
            "unexpected_statuses": validation.unexpected_statuses,
            "users_with_inconsistent_names": validation.users_with_inconsistent_names,
            "sample_issues": list(validation.sample_issues),
        },
        "overview": {
            "distinct_users": len(events_by_user),
            "total_events": len(events),
            "min_updated_at": min(all_timestamps) if all_timestamps else None,
            "max_updated_at": max(all_timestamps) if all_timestamps else None,
            "history_length_distribution": dict(sorted(history_length_dist.items())),
        },
        "status_events": status_ranges,
        "latest_status_counts": dict(
            sorted(latest_status_counts.items(), key=lambda item: (-item[1], item[0]))
        ),
        "journey_path_counts": dict(
            sorted(journey_path_counts.items(), key=lambda item: (-item[1], item[0]))
        ),
        "transition_matrix": dict(
            sorted(transition_matrix.items(), key=lambda item: (-item[1], item[0]))
        ),
        "durations_days": {
            key: (
                {
                    "count": val.count,
                    "min_days": val.min_days,
                    "median_days": val.median_days,
                    "mean_days": val.mean_days,
                    "p90_days": val.p90_days,
                    "max_days": val.max_days,
                }
                if val is not None
                else None
            )
            for key, val in duration_summary.items()
        },
        "anomalies": {
            "out_of_order_rowid_timestamps": out_of_order_events,
            "duplicate_timestamps_per_user": duplicate_timestamp_pairs,
            "repeated_consecutive_status": repeated_consecutive_status,
            "non_pending_start_users": non_pending_start_users,
            "backward_transitions": backward_transitions,
            "direct_pending_to_suspended_users": direct_pending_to_suspended_users,
        },
        "monthly_activity": {
            month: dict(sorted(counts.items()))
            for month, counts in sorted(monthly_status_counts.items())
        },
        "daily_activity": {
            day: dict(sorted(counts.items()))
            for day, counts in sorted(daily_status_counts.items())
        },
    }
    return analysis, journeys
