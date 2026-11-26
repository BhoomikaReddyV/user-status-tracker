"""Entry point for the User Status Tracker CLI and report generator."""

from __future__ import annotations

import argparse
from contextlib import closing
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import sys

from src.analyzer import analyze_user_history, fetch_latest_statuses_sql
from src.db_loader import connect_readonly, load_and_validate_users
from src.reporter import export_outputs, format_cli_report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Inspect, validate, and analyze user status transitions from SQLite."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("enterprise_database.db"),
        help="Path to the SQLite database file (default: enterprise_database.db).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("outputs"),
        help="Directory for exported JSON, CSV, and HTML reports (default: outputs).",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Print the CLI report only without writing files to --out.",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start a local HTTP server after generating reports and print the live URL.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port for --serve or live-server detection (default: 8765).",
    )
    return parser.parse_args(argv)


def _is_port_open(host: str, port: int) -> bool:
    """Return True when a local TCP server is already accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


class _QuietHandler(SimpleHTTPRequestHandler):
    """Serve static dashboard files without noisy per-request stderr logs."""

    def log_message(self, format: str, *args: object) -> None:
        return


def _serve_dashboard(out_dir: Path, port: int) -> None:
    """Serve `out_dir` on 127.0.0.1:`port` until interrupted."""
    handler = partial(_QuietHandler, directory=str(out_dir.resolve()))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        url = f"http://127.0.0.1:{port}/status_dashboard.html"
        print(f"\nServing dashboard at {url} (Press Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nDashboard server stopped.")


def main(argv: list[str] | None = None) -> int:
    """Run the database inspection, analysis pipeline, and reporting."""
    args = parse_args(argv)
    if args.serve and args.no_export:
        print("Error: --serve cannot be combined with --no-export.", file=sys.stderr)
        return 1

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with closing(conn):
        schema, events, validation = load_and_validate_users(conn)
        latest_rows = fetch_latest_statuses_sql(conn)

    analysis, journeys = analyze_user_history(schema, events, validation, latest_rows)
    print(format_cli_report(analysis, args.db))

    if not args.no_export:
        created = export_outputs(analysis, latest_rows, journeys, args.out)
        print("\nExported reports:")
        for path in created:
            print(f"  - {path}")

        dashboard_path = (args.out / "status_dashboard.html").resolve()
        http_url = f"http://127.0.0.1:{args.port}/status_dashboard.html"
        print("\nDashboard URL:")
        print(f"  File URL : {dashboard_path.as_uri()}")

        if args.serve:
            if _is_port_open("127.0.0.1", args.port):
                print(f"  HTTP URL : {http_url} (already running)")
            else:
                _serve_dashboard(args.out, args.port)
        elif _is_port_open("127.0.0.1", args.port):
            print(f"  HTTP URL : {http_url} (live)")
        else:
            print(f"  HTTP URL : run `python main.py --serve` for {http_url}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
