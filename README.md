# User Status Tracker

Self-contained SQLite audit and transition analysis project for `enterprise_database.db` (`users` table).

## Features
- **Schema & Record Validation (`src/db_loader.py`)**: Opens `enterprise_database.db` read-only, inspects `users` DDL/columns, validates non-null fields, status values (`Pending`, `Active`, `Suspended`), ISO timestamps, and per-user name consistency.
- **Status History & Transition Analysis (`src/analyzer.py`)**:
  - Uses a SQL `ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY updated_at DESC, rowid DESC)` window query to determine each user's latest status.
  - Computes per-status event counts, timestamp ranges, journey paths, step-to-step transition matrix, and transition duration statistics (min, median, mean, p90, max days).
  - Audits anomalies including out-of-order rowid timestamps, duplicate timestamps, repeated consecutive statuses, backward transitions, and direct `Pending -> Suspended` bypasses.
- **CLI & Exported Reports (`src/reporter.py`, `main.py`)**: Prints a formatted CLI summary and writes JSON, CSV, and an interactive standalone HTML dashboard into `outputs/`.

## Quick Start

Run the full audit and export reports in a single command:

```bash
python main.py
```

Optional flags:
- `python main.py --db enterprise_database.db --out outputs`
- `python main.py --serve` (serves the dashboard at `http://127.0.0.1:8765/status_dashboard.html`)
- `python main.py --no-export` (CLI summary only)

Run unit tests:

```bash
python -m unittest discover -s tests -v
```
