"""CLI formatting and JSON / CSV / HTML report generation."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from src.analyzer import LatestUserStatus, UserJourney
from src.dashboard import render_html_dashboard


def format_cli_report(analysis: dict[str, Any], db_path: Path) -> str:
    """Render a clean, human-readable CLI summary report."""
    schema = analysis["schema"]
    val = analysis["validation"]
    ov = analysis["overview"]
    anom = analysis["anomalies"]
    total_users = max(ov["distinct_users"], 1)

    lines: list[str] = [
        "=" * 74,
        "USER STATUS TRACKER - DATABASE AUDIT & TRANSITION REPORT",
        "=" * 74,
        f"Database File : {db_path}",
        f"Table DDL     : {schema['create_sql']}",
        f"Total Events  : {ov['total_events']:,} | Distinct Users: {ov['distinct_users']:,}",
        f"Time Range    : {ov['min_updated_at']}  ->  {ov['max_updated_at']}",
        "",
        "1. DATA VALIDATION & ANOMALY AUDIT",
        "-" * 74,
        f"  Valid Rows / Scanned          : {val['valid_rows']:,} / {val['total_rows_scanned']:,}",
        f"  Null or Empty Field Rows      : {val['null_or_empty_rows']:,}",
        f"  Invalid Status Rows           : {val['invalid_status_rows']:,}",
        f"  Invalid Timestamp Rows        : {val['invalid_timestamp_rows']:,}",
        f"  Users w/ Inconsistent Names   : {val['users_with_inconsistent_names']:,}",
        f"  Out-of-Order RowID Timestamps : {anom['out_of_order_rowid_timestamps']:,}",
        f"  Duplicate Timestamps / User   : {anom['duplicate_timestamps_per_user']:,}",
        f"  Repeated Consecutive Status   : {anom['repeated_consecutive_status']:,}",
        f"  Non-Pending Start Users       : {anom['non_pending_start_users']:,}",
        f"  Backward Status Transitions   : {anom['backward_transitions']:,}",
        f"  Direct Pending -> Suspended   : {anom['direct_pending_to_suspended_users']:,}"
        "  (bypassed Active)",
        "",
        "2. STATUS EVENT BREAKDOWN & TIMESTAMP RANGES",
        "-" * 74,
        f"  {'Status':<12} {'Events':>10} {'First Seen':<21} {'Last Seen':<21}",
    ]

    for status, info in analysis["status_events"].items():
        lines.append(
            f"  {status:<12} {info['event_count']:>10,} "
            f"{info['min_updated_at']:<21} {info['max_updated_at']:<21}"
        )

    lines.extend(
        [
            "",
            "3. LATEST STATUS PER USER (SQL ROW_NUMBER WINDOW)",
            "-" * 74,
            f"  {'Latest Status':<14} {'Users':>10} {'Share':>9}",
        ]
    )
    for status, count in analysis["latest_status_counts"].items():
        pct = (count / total_users) * 100.0
        lines.append(f"  {status:<14} {count:>10,} {pct:>8.2f}%")

    lines.extend(
        [
            "",
            "4. USER JOURNEY PATHS & TRANSITION MATRIX",
            "-" * 74,
        ]
    )
    for path, count in analysis["journey_path_counts"].items():
        pct = (count / total_users) * 100.0
        lines.append(f"  {path:<34} {count:>10,} ({pct:5.2f}%)")

    lines.append("")
    lines.append("  Step-to-Step Transitions:")
    for edge, count in analysis["transition_matrix"].items():
        lines.append(f"    {edge:<32} {count:>10,}")

    lines.extend(
        [
            "",
            "5. TRANSITION DURATION STATISTICS (DAYS)",
            "-" * 74,
            f"  {'Transition':<30} {'N':>7} {'Min':>7} {'Median':>8} {'Mean':>8} {'P90':>8} {'Max':>7}",
        ]
    )
    labels = {
        "pending_to_active": "Pending -> Active",
        "active_to_suspended": "Active -> Suspended",
        "direct_pending_to_suspended": "Pending -> Suspended (Direct)",
        "all_pending_to_suspended": "Pending -> Suspended (All)",
    }
    for key, label in labels.items():
        stat = analysis["durations_days"].get(key)
        if not stat:
            continue
        lines.append(
            f"  {label:<30} {stat['count']:>7,} {stat['min_days']:>7.2f} "
            f"{stat['median_days']:>8.2f} {stat['mean_days']:>8.2f} "
            f"{stat['p90_days']:>8.2f} {stat['max_days']:>7.2f}"
        )

    lines.extend(["", "6. MONTHLY ACTIVITY SUMMARY", "-" * 74])
    for month, counts in analysis["monthly_activity"].items():
        parts = ", ".join(f"{k}: {v:,}" for k, v in counts.items())
        lines.append(f"  {month} -> {parts}")

    lines.append("=" * 74)
    return "\n".join(lines)


def export_outputs(
    analysis: dict[str, Any],
    latest_rows: list[LatestUserStatus],
    journeys: list[UserJourney],
    output_dir: Path,
) -> list[Path]:
    """Write JSON, CSV, and HTML report artifacts to `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    json_path = output_dir / "summary_report.json"
    json_path.write_text(json.dumps(analysis, indent=2), encoding="utf-8")
    created.append(json_path)

    latest_csv = output_dir / "latest_user_status.csv"
    with latest_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["user_id", "name", "latest_status", "updated_at", "total_events"])
        for row in latest_rows:
            writer.writerow([row.user_id, row.name, row.status, row.updated_at, row.total_events])
    created.append(latest_csv)

    journeys_csv = output_dir / "status_transitions.csv"
    with journeys_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "user_id",
                "name",
                "event_count",
                "journey_path",
                "first_status",
                "latest_status",
                "first_updated_at",
                "latest_updated_at",
                "days_to_activation",
                "days_active_to_suspended",
                "days_pending_to_suspended",
                "has_anomaly",
                "anomaly_notes",
            ]
        )
        for j in journeys:
            writer.writerow(
                [
                    j.user_id,
                    j.name,
                    j.event_count,
                    j.journey_path,
                    j.first_status,
                    j.latest_status,
                    j.first_updated_at,
                    j.latest_updated_at,
                    j.days_to_activation,
                    j.days_active_to_suspended,
                    j.days_pending_to_suspended,
                    j.has_anomaly,
                    j.anomaly_notes,
                ]
            )
    created.append(journeys_csv)

    html_path = output_dir / "status_dashboard.html"
    html_path.write_text(render_html_dashboard(analysis, journeys), encoding="utf-8")
    created.append(html_path)

    return created
