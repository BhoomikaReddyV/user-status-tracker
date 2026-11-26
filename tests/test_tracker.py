"""Unit tests for user-status-tracker loading, SQL queries, transitions, and anomalies."""

from __future__ import annotations

from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest

import main as cli_main
from src.analyzer import analyze_user_history, fetch_latest_statuses_sql
from src.db_loader import connect_readonly, load_and_validate_users
from src.reporter import export_outputs, format_cli_report


def _build_test_db(path: Path, rows: list[tuple[object, ...]]) -> None:
    with closing(sqlite3.connect(path)) as conn:
        with conn:
            conn.execute(
                "CREATE TABLE users (user_id TEXT, name TEXT, status TEXT, updated_at TIMESTAMP)"
            )
            conn.executemany(
                "INSERT INTO users (user_id, name, status, updated_at) VALUES (?, ?, ?, ?)",
                rows,
            )


class UserStatusTrackerTests(unittest.TestCase):
    """Test validation, window-function queries, transition stats, and anomaly detection."""

    def test_pipeline_detects_validation_issues_and_anomalies(self) -> None:
        rows = [
            # U-1: normal Pending -> Active -> Suspended (10 days, then 20 days)
            ("U-1", "Alice", "Pending", "2023-01-01 00:00:00"),
            ("U-1", "Alice", "Active", "2023-01-11 00:00:00"),
            ("U-1", "Alice", "Suspended", "2023-01-31 00:00:00"),
            # U-2: out-of-order rowid vs updated_at + direct Pending -> Suspended
            ("U-2", "Bob", "Suspended", "2023-02-05 00:00:00"),
            ("U-2", "Bob", "Pending", "2023-01-01 00:00:00"),
            # U-3: duplicate timestamp + repeated status + name change
            ("U-3", "Cara", "Pending", "2023-01-01 00:00:00"),
            ("U-3", "Cara M", "Pending", "2023-01-01 00:00:00"),
            # Invalid rows that should be flagged & skipped by loader
            ("U-4", "Dan", "UnknownState", "2023-01-02 00:00:00"),
            ("U-5", "Eve", "Active", "not-a-date"),
            (None, "NoId", "Pending", "2023-01-01 00:00:00"),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            out_dir = Path(tmp) / "out"
            _build_test_db(db_path, rows)

            with closing(connect_readonly(db_path)) as conn:
                schema, events, validation = load_and_validate_users(conn)
                latest = fetch_latest_statuses_sql(conn)

            self.assertEqual(schema.row_count, 10)
            self.assertEqual(validation.valid_rows, 7)
            self.assertEqual(validation.invalid_status_rows, 1)
            self.assertEqual(validation.invalid_timestamp_rows, 1)
            self.assertEqual(validation.null_or_empty_rows, 1)
            self.assertEqual(validation.users_with_inconsistent_names, 1)

            latest_map = {r.user_id: r.status for r in latest}
            self.assertEqual(latest_map["U-1"], "Suspended")
            self.assertEqual(latest_map["U-2"], "Suspended")
            self.assertEqual(latest_map["U-3"], "Pending")

            analysis, journeys = analyze_user_history(schema, events, validation, latest)
            anom = analysis["anomalies"]
            self.assertEqual(anom["out_of_order_rowid_timestamps"], 1)
            self.assertEqual(anom["direct_pending_to_suspended_users"], 1)
            self.assertEqual(anom["duplicate_timestamps_per_user"], 1)
            self.assertEqual(anom["repeated_consecutive_status"], 1)

            self.assertEqual(analysis["durations_days"]["pending_to_active"]["mean_days"], 10.0)
            self.assertEqual(analysis["durations_days"]["active_to_suspended"]["mean_days"], 20.0)
            self.assertEqual(
                analysis["durations_days"]["direct_pending_to_suspended"]["mean_days"], 35.0
            )

            report_text = format_cli_report(analysis, db_path)
            self.assertIn("USER STATUS TRACKER", report_text)

            exported = export_outputs(analysis, latest, journeys, out_dir)
            self.assertEqual(len(exported), 4)
            for path in exported:
                self.assertTrue(path.exists())

            dashboard_html = (out_dir / "status_dashboard.html").read_text(encoding="utf-8")
            self.assertIn("User Lifecycle &amp; Journey Flow", dashboard_html)
            self.assertIn("Data Validation &amp; Anomaly Audit", dashboard_html)
            self.assertIn("Transition Duration Analysis", dashboard_html)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main.main(["--db", str(db_path), "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            cli_out = buf.getvalue()
            self.assertIn("Dashboard URL:", cli_out)
            self.assertIn("status_dashboard.html", cli_out)
            self.assertIn("File URL : file:///", cli_out)


if __name__ == "__main__":
    unittest.main()
