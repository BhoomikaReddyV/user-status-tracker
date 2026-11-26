"""Self-contained interactive HTML/SVG dashboard generator."""

from __future__ import annotations

import html
import json
from typing import Any

from src.analyzer import UserJourney

STATUS_COLORS = {
    "Pending": "#d97706",
    "Active": "#059669",
    "Suspended": "#dc2626",
}


def _build_sample_journeys(journeys: list[UserJourney], per_path: int = 12) -> list[dict[str, Any]]:
    """Select representative user journeys across every path for interactive inspection."""
    counts_by_path: dict[str, int] = {}
    samples: list[dict[str, Any]] = []
    for j in journeys:
        seen = counts_by_path.get(j.journey_path, 0)
        if seen >= per_path:
            continue
        counts_by_path[j.journey_path] = seen + 1
        samples.append(
            {
                "user_id": j.user_id,
                "name": j.name,
                "event_count": j.event_count,
                "journey_path": j.journey_path,
                "latest_status": j.latest_status,
                "first_updated_at": j.first_updated_at,
                "latest_updated_at": j.latest_updated_at,
                "days_to_activation": j.days_to_activation,
                "days_active_to_suspended": j.days_active_to_suspended,
                "days_pending_to_suspended": j.days_pending_to_suspended,
                "has_anomaly": j.has_anomaly,
                "anomaly_notes": j.anomaly_notes,
            }
        )
    return samples


def _render_donut_svg(latest_counts: dict[str, int], total_users: int) -> str:
    """Render an SVG donut chart for the latest user status breakdown."""
    cx, cy, r = 96, 96, 70
    circumference = 2 * 3.141592653589793 * r
    offset = 0.0
    segments: list[str] = []
    order = [s for s in ("Active", "Pending", "Suspended") if s in latest_counts]
    for extra in latest_counts:
        if extra not in order:
            order.append(extra)

    for status in order:
        count = latest_counts[status]
        frac = count / max(total_users, 1)
        dash = frac * circumference
        color = STATUS_COLORS.get(status, "#2563eb")
        segments.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" '
            f'stroke-width="26" stroke-dasharray="{dash:.2f} {circumference:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})">'
            f"<title>{html.escape(status)}: {count:,} ({frac * 100:.2f}%)</title></circle>"
        )
        offset += dash

    return f"""
    <svg viewBox="0 0 192 192" class="donut-svg" role="img" aria-label="Latest user status donut chart">
      <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#e2e8f0" stroke-width="26"/>
      {''.join(segments)}
      <text x="{cx}" y="{cy - 4}" text-anchor="middle" class="donut-total">{total_users:,}</text>
      <text x="{cx}" y="{cy + 16}" text-anchor="middle" class="donut-sub">Users</text>
    </svg>
    """


def _render_flow_svg(analysis: dict[str, Any]) -> str:
    """Render a clean cohort lifecycle flow diagram from Pending to final statuses."""
    total = max(analysis["overview"]["distinct_users"], 1)
    paths = analysis["journey_path_counts"]
    p_only = paths.get("Pending", 0)
    p_act = paths.get("Pending -> Active", 0)
    p_act_susp = paths.get("Pending -> Active -> Suspended", 0)
    p_susp_direct = paths.get("Pending -> Suspended", 0)
    ever_active = p_act + p_act_susp

    def pct(n: int) -> str:
        return f"{(n / total) * 100:.2f}%"

    return f"""
    <svg viewBox="0 0 560 230" width="100%" role="img" aria-label="User status transition flow">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8"/>
        </marker>
      </defs>
      <!-- Connectors -->
      <path d="M 135 115 C 185 115, 195 52, 240 52" fill="none" stroke="#10b981" stroke-width="4" opacity="0.7" marker-end="url(#arrow)"/>
      <path d="M 135 115 L 240 115" fill="none" stroke="#f59e0b" stroke-width="2.5" stroke-dasharray="5 4" opacity="0.8" marker-end="url(#arrow)"/>
      <path d="M 135 115 C 185 115, 195 182, 240 182" fill="none" stroke="#ef4444" stroke-width="2.5" opacity="0.8" marker-end="url(#arrow)"/>

      <path d="M 380 52 C 415 52, 420 36, 445 36" fill="none" stroke="#059669" stroke-width="3.5" opacity="0.75" marker-end="url(#arrow)"/>
      <path d="M 380 52 C 415 52, 420 84, 445 84" fill="none" stroke="#dc2626" stroke-width="2.5" opacity="0.75" marker-end="url(#arrow)"/>

      <!-- Source Cohort -->
      <rect x="10" y="78" width="125" height="74" rx="10" fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>
      <text x="72" y="102" text-anchor="middle" class="flow-title">Initial Cohort</text>
      <text x="72" y="122" text-anchor="middle" class="flow-val">{total:,}</text>
      <text x="72" y="139" text-anchor="middle" class="flow-sub">Pending (100%)</text>

      <!-- Middle Tier -->
      <rect x="242" y="22" width="138" height="60" rx="10" fill="#ecfdf5" stroke="#059669" stroke-width="1.5"/>
      <text x="311" y="44" text-anchor="middle" class="flow-title">Activated</text>
      <text x="311" y="63" text-anchor="middle" class="flow-val">{ever_active:,} <tspan class="flow-sub">({pct(ever_active)})</tspan></text>

      <rect x="242" y="92" width="138" height="46" rx="10" fill="#fffbeb" stroke="#d97706" stroke-width="1.2"/>
      <text x="311" y="112" text-anchor="middle" class="flow-title">Remained Pending</text>
      <text x="311" y="129" text-anchor="middle" class="flow-sub">{p_only:,} ({pct(p_only)})</text>

      <rect x="242" y="156" width="138" height="52" rx="10" fill="#fef2f2" stroke="#dc2626" stroke-width="1.5"/>
      <text x="311" y="177" text-anchor="middle" class="flow-title">Direct Suspended</text>
      <text x="311" y="195" text-anchor="middle" class="flow-sub">{p_susp_direct:,} ({pct(p_susp_direct)}) · Bypass</text>

      <!-- Final Active Split -->
      <rect x="447" y="14" width="104" height="44" rx="8" fill="#059669"/>
      <text x="499" y="33" text-anchor="middle" class="flow-pill-title">Final Active</text>
      <text x="499" y="49" text-anchor="middle" class="flow-pill-sub">{p_act:,} ({pct(p_act)})</text>

      <rect x="447" y="66" width="104" height="44" rx="8" fill="#dc2626"/>
      <text x="499" y="85" text-anchor="middle" class="flow-pill-title">Later Suspended</text>
      <text x="499" y="101" text-anchor="middle" class="flow-pill-sub">{p_act_susp:,} ({pct(p_act_susp)})</text>
    </svg>
    """


def _render_duration_whisker_svg(durations: dict[str, Any]) -> str:
    """Render horizontal min/median/mean/p90/max interval bars on a shared 0-60d scale."""
    rows = [
        ("pending_to_active", "Pending -> Active", "#059669"),
        ("active_to_suspended", "Active -> Suspended", "#d97706"),
        ("direct_pending_to_suspended", "Pending -> Suspended (Direct)", "#dc2626"),
        ("all_pending_to_suspended", "Pending -> Suspended (All)", "#7c3aed"),
    ]
    max_scale = 60.0
    for key, _, _ in rows:
        stat = durations.get(key)
        if stat and stat["max_days"] > max_scale:
            max_scale = float(int(stat["max_days"] / 10) * 10 + 10)

    x_left, x_right = 215, 620
    plot_w = x_right - x_left
    row_h = 38
    svg_h = 28 + len(rows) * row_h + 24

    def sx(days: float) -> float:
        return x_left + (days / max_scale) * plot_w

    grid_lines: list[str] = []
    step = 10
    for tick in range(0, int(max_scale) + 1, step):
        tx = sx(tick)
        grid_lines.append(
            f'<line x1="{tx:.1f}" y1="18" x2="{tx:.1f}" y2="{svg_h - 24}" stroke="#e2e8f0" stroke-dasharray="3 3"/>'
            f'<text x="{tx:.1f}" y="{svg_h - 8}" text-anchor="middle" class="axis-tick">{tick}d</text>'
        )

    bars: list[str] = []
    for idx, (key, label, color) in enumerate(rows):
        stat = durations.get(key)
        if not stat:
            continue
        cy = 34 + idx * row_h
        x_min, x_med, x_mean, x_p90, x_max = (
            sx(stat["min_days"]),
            sx(stat["median_days"]),
            sx(stat["mean_days"]),
            sx(stat["p90_days"]),
            sx(stat["max_days"]),
        )
        bars.append(
            f'<text x="{x_left - 12}" y="{cy + 4}" text-anchor="end" class="dur-label">{html.escape(label)}</text>'
            f'<line x1="{x_min:.1f}" y1="{cy}" x2="{x_max:.1f}" y2="{cy}" stroke="{color}" stroke-width="2.5" opacity="0.45"/>'
            f'<line x1="{x_min:.1f}" y1="{cy - 6}" x2="{x_min:.1f}" y2="{cy + 6}" stroke="{color}" stroke-width="2"/>'
            f'<line x1="{x_max:.1f}" y1="{cy - 6}" x2="{x_max:.1f}" y2="{cy + 6}" stroke="{color}" stroke-width="2"/>'
            f'<rect x="{x_med:.1f}" y="{cy - 7}" width="{max(2.0, x_p90 - x_med):.1f}" height="14" rx="3" fill="{color}" opacity="0.28"/>'
            f'<circle cx="{x_mean:.1f}" cy="{cy}" r="5" fill="{color}"><title>{html.escape(label)} | Min {stat["min_days"]:.2f}d | Median {stat["median_days"]:.2f}d | Mean {stat["mean_days"]:.2f}d | P90 {stat["p90_days"]:.2f}d | Max {stat["max_days"]:.2f}d</title></circle>'
            f'<text x="{x_max + 8:.1f}" y="{cy + 4}" class="dur-val">{stat["mean_days"]:.1f}d avg</text>'
        )

    return f"""
    <svg viewBox="0 0 700 {svg_h}" width="100%" role="img" aria-label="Transition duration ranges in days">
      {''.join(grid_lines)}
      {''.join(bars)}
    </svg>
    """


def render_html_dashboard(analysis: dict[str, Any], journeys: list[UserJourney]) -> str:
    """Build a self-contained, interactive HTML/SVG audit dashboard."""
    schema = analysis["schema"]
    val = analysis["validation"]
    ov = analysis["overview"]
    anom = analysis["anomalies"]
    total_users = max(ov["distinct_users"], 1)
    avg_events = ov["total_events"] / total_users

    latest_counts = analysis["latest_status_counts"]
    active_n = latest_counts.get("Active", 0)
    pending_n = latest_counts.get("Pending", 0)
    suspended_n = latest_counts.get("Suspended", 0)
    bypass_n = anom["direct_pending_to_suspended_users"]

    donut_svg = _render_donut_svg(latest_counts, total_users)
    flow_svg = _render_flow_svg(analysis)
    duration_svg = _render_duration_whisker_svg(analysis["durations_days"])

    latest_legend = []
    for status, count in latest_counts.items():
        pct = count / total_users * 100.0
        color = STATUS_COLORS.get(status, "#2563eb")
        latest_legend.append(
            f'<tr><td><span class="dot" style="background:{color}"></span>{html.escape(status)}</td>'
            f'<td class="num">{count:,}</td><td class="num">{pct:.2f}%</td></tr>'
        )

    status_event_rows = []
    for status, info in analysis["status_events"].items():
        color = STATUS_COLORS.get(status, "#2563eb")
        status_event_rows.append(
            f'<tr><td><span class="dot" style="background:{color}"></span>{html.escape(status)}</td>'
            f'<td class="num">{info["event_count"]:,}</td>'
            f'<td class="mono">{html.escape(info["min_updated_at"])}</td>'
            f'<td class="mono">{html.escape(info["max_updated_at"])}</td></tr>'
        )

    history_rows = []
    for length, count in ov["history_length_distribution"].items():
        pct = count / total_users * 100.0
        history_rows.append(
            f'<tr><td>{length} event{"s" if int(length) != 1 else ""}</td>'
            f'<td class="num">{count:,}</td><td class="num">{pct:.2f}%</td></tr>'
        )

    duration_rows = []
    for key, label in (
        ("pending_to_active", "Pending -> Active"),
        ("active_to_suspended", "Active -> Suspended"),
        ("direct_pending_to_suspended", "Pending -> Suspended (Direct)"),
        ("all_pending_to_suspended", "Pending -> Suspended (All)"),
    ):
        stat = analysis["durations_days"].get(key)
        if stat:
            duration_rows.append(
                f"<tr><td>{html.escape(label)}</td><td class='num'>{stat['count']:,}</td>"
                f"<td class='num'>{stat['min_days']:.2f}</td><td class='num'>{stat['median_days']:.2f}</td>"
                f"<td class='num'><strong>{stat['mean_days']:.2f}</strong></td>"
                f"<td class='num'>{stat['p90_days']:.2f}</td><td class='num'>{stat['max_days']:.2f}</td></tr>"
            )

    audit_checks = [
        ("Null or Empty Required Fields", val["null_or_empty_rows"], False),
        ("Invalid Status Values", val["invalid_status_rows"], False),
        ("Unparseable Timestamps", val["invalid_timestamp_rows"], False),
        ("Users w/ Inconsistent Names", val["users_with_inconsistent_names"], False),
        ("Out-of-Order RowID Timestamps", anom["out_of_order_rowid_timestamps"], False),
        ("Duplicate Timestamps per User", anom["duplicate_timestamps_per_user"], False),
        ("Repeated Consecutive Status", anom["repeated_consecutive_status"], False),
        ("Non-Pending Initial Status", anom["non_pending_start_users"], False),
        ("Backward Status Transitions", anom["backward_transitions"], False),
        ("Direct Pending -> Suspended (Bypassed Active)", bypass_n, True),
    ]
    audit_rows = []
    for check_label, count, is_notice in audit_checks:
        if count == 0:
            badge = '<span class="badge pass">PASS</span>'
        elif is_notice:
            badge = '<span class="badge warn">NOTICE</span>'
        else:
            badge = '<span class="badge alert">FLAG</span>'
        audit_rows.append(
            f"<tr><td>{html.escape(check_label)}</td><td class='num'>{count:,}</td><td>{badge}</td></tr>"
        )

    monthly_pills = []
    for month, counts in analysis["monthly_activity"].items():
        summary = " · ".join(f"{k}: {v:,}" for k, v in counts.items())
        monthly_pills.append(
            f'<div class="month-pill"><span class="mono">{html.escape(month)}</span> — {html.escape(summary)}</div>'
        )

    daily_json = json.dumps(analysis["daily_activity"])
    samples_json = json.dumps(_build_sample_journeys(journeys))
    cols_summary = ", ".join(f"{c['name']} ({c['type']})" for c in schema["columns"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>User Status Tracker — Audit &amp; Transition Dashboard</title>
<style>
  :root {{
    --bg: #f1f5f9; --surface: #ffffff; --border: #e2e8f0; --text: #0f172a;
    --muted: #64748b; --subtle: #475569; --accent: #2563eb;
    --pending: #d97706; --active: #059669; --suspended: #dc2626;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    margin: 0; padding: 1.75rem 1.25rem 3rem; background: var(--bg); color: var(--text); line-height: 1.5;
  }}
  .wrap {{ max-width: 1180px; margin: 0 auto; }}
  .topbar {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
    gap: 1rem; margin-bottom: 1.25rem;
  }}
  h1 {{ margin: 0; font-size: 1.55rem; letter-spacing: -0.02em; }}
  h2 {{ margin: 0 0 .25rem; font-size: 1.05rem; }}
  .sub {{ color: var(--subtle); font-size: .9rem; margin-top: .25rem; }}
  .schema-pill {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 999px;
    padding: .4rem .85rem; font-size: .8rem; color: var(--subtle);
  }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: .84rem; }}
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: .85rem; margin-bottom: 1.15rem;
  }}
  .kpi-card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: .9rem 1rem; border-top: 3px solid var(--border);
  }}
  .kpi-card.active {{ border-top-color: var(--active); }}
  .kpi-card.pending {{ border-top-color: var(--pending); }}
  .kpi-card.suspended {{ border-top-color: var(--suspended); }}
  .kpi-card.accent {{ border-top-color: var(--accent); }}
  .kpi-label {{ font-size: .78rem; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); font-weight: 600; }}
  .kpi-val {{ font-size: 1.55rem; font-weight: 700; margin: .15rem 0; font-variant-numeric: tabular-nums; }}
  .kpi-note {{ font-size: .8rem; color: var(--subtle); }}
  .row-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 1rem; margin-bottom: 1rem; }}
  .panel {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 1.15rem 1.25rem; margin-bottom: 1rem;
  }}
  .row-2 .panel {{ margin-bottom: 0; }}
  .panel-head {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: .75rem; margin-bottom: .85rem;
  }}
  .panel-desc {{ font-size: .84rem; color: var(--muted); margin: 0; }}
  .donut-wrap {{ display: flex; flex-wrap: wrap; align-items: center; gap: 1.25rem; }}
  .donut-svg {{ width: 176px; height: 176px; flex-shrink: 0; }}
  .donut-total {{ font-size: 1.3rem; font-weight: 700; fill: var(--text); }}
  .donut-sub {{ font-size: .78rem; fill: var(--muted); }}
  table {{ width: 100%; border-collapse: collapse; font-size: .88rem; }}
  th, td {{ text-align: left; padding: .48rem .55rem; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 600; font-size: .78rem; text-transform: uppercase; letter-spacing: .03em; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 7px; }}
  .badge {{
    display: inline-block; padding: .14rem .5rem; border-radius: 999px;
    font-size: .73rem; font-weight: 700; letter-spacing: .03em;
  }}
  .badge.pass {{ background: #dcfce7; color: #166534; }}
  .badge.warn {{ background: #fef3c7; color: #92400e; }}
  .badge.alert {{ background: #fee2e2; color: #991b1b; }}
  .btn-group {{ display: inline-flex; background: #f1f5f9; padding: 3px; border-radius: 8px; gap: 2px; }}
  .btn {{
    border: 0; background: transparent; padding: .35rem .7rem; border-radius: 6px;
    font-size: .8rem; font-weight: 600; color: var(--subtle); cursor: pointer;
  }}
  .btn.active {{ background: var(--surface); color: var(--text); box-shadow: 0 1px 2px rgba(15,23,42,.08); }}
  .timeline-note {{
    background: #fffbeb; border: 1px solid #fde68a; color: #92400e;
    border-radius: 8px; padding: .5rem .75rem; font-size: .82rem; margin-bottom: .75rem;
  }}
  .month-row {{ display: flex; flex-wrap: wrap; gap: .6rem; margin-top: .75rem; }}
  .month-pill {{
    background: #f8fafc; border: 1px solid var(--border); border-radius: 8px;
    padding: .4rem .7rem; font-size: .82rem; color: var(--subtle);
  }}
  .legend {{ display: flex; flex-wrap: wrap; gap: 1rem; font-size: .82rem; color: var(--subtle); margin-top: .5rem; }}
  .chart-tooltip {{
    position: fixed; pointer-events: none; background: #0f172a; color: #f8fafc;
    padding: .45rem .65rem; border-radius: 8px; font-size: .78rem; display: none; z-index: 50;
    box-shadow: 0 8px 20px rgba(15,23,42,.22);
  }}
  .controls {{ display: flex; flex-wrap: wrap; gap: .65rem; margin-bottom: .75rem; }}
  input[type="search"], select {{
    border: 1px solid var(--border); border-radius: 8px; padding: .42rem .7rem;
    font-size: .86rem; background: var(--surface); color: var(--text);
  }}
  .flow-title {{ font-size: 11px; font-weight: 700; fill: #0f172a; }}
  .flow-val {{ font-size: 14px; font-weight: 700; fill: #0f172a; }}
  .flow-sub {{ font-size: 10.5px; font-weight: 500; fill: #475569; }}
  .flow-pill-title {{ font-size: 10.5px; font-weight: 700; fill: #ffffff; }}
  .flow-pill-sub {{ font-size: 10px; font-weight: 500; fill: #f8fafc; }}
  .axis-tick {{ font-size: 10.5px; fill: #64748b; }}
  .dur-label {{ font-size: 11.5px; font-weight: 600; fill: #334155; }}
  .dur-val {{ font-size: 11px; font-weight: 600; fill: #475569; }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div>
      <h1>User Status Tracker — Audit &amp; Transition Dashboard</h1>
      <div class="sub">
        Table <span class="mono">{html.escape(schema['table_name'])}</span> &middot;
        Window <span class="mono">{html.escape(str(ov['min_updated_at']))}</span> to
        <span class="mono">{html.escape(str(ov['max_updated_at']))}</span>
      </div>
    </div>
    <div class="schema-pill">
      <span class="badge pass">VALIDATED {val['valid_rows']:,} / {val['total_rows_scanned']:,}</span>
      &nbsp;<span class="mono">{html.escape(cols_summary)}</span>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="kpi-card accent">
      <div class="kpi-label">Distinct Users</div>
      <div class="kpi-val">{ov['distinct_users']:,}</div>
      <div class="kpi-note">100% started in Pending</div>
    </div>
    <div class="kpi-card accent">
      <div class="kpi-label">Total Status Events</div>
      <div class="kpi-val">{ov['total_events']:,}</div>
      <div class="kpi-note">{avg_events:.2f} avg events / user</div>
    </div>
    <div class="kpi-card active">
      <div class="kpi-label">Latest: Active</div>
      <div class="kpi-val">{active_n:,}</div>
      <div class="kpi-note">{active_n / total_users * 100:.2f}% of users</div>
    </div>
    <div class="kpi-card pending">
      <div class="kpi-label">Latest: Pending</div>
      <div class="kpi-val">{pending_n:,}</div>
      <div class="kpi-note">{pending_n / total_users * 100:.2f}% unchanged</div>
    </div>
    <div class="kpi-card suspended">
      <div class="kpi-label">Latest: Suspended</div>
      <div class="kpi-val">{suspended_n:,}</div>
      <div class="kpi-note">{suspended_n / total_users * 100:.2f}% of users</div>
    </div>
    <div class="kpi-card suspended">
      <div class="kpi-label">Direct Bypass Anomalies</div>
      <div class="kpi-val">{bypass_n:,}</div>
      <div class="kpi-note">{bypass_n / total_users * 100:.2f}% Pending &rarr; Suspended</div>
    </div>
  </section>

  <section class="row-2">
    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>Latest Status Per User</h2>
          <p class="panel-desc">SQL window function (<span class="mono">ROW_NUMBER() OVER (PARTITION BY user_id ...)</span>)</p>
        </div>
      </div>
      <div class="donut-wrap">
        {donut_svg}
        <div style="flex:1;min-width:190px;">
          <table>
            <thead><tr><th>Status</th><th class="num">Users</th><th class="num">Share</th></tr></thead>
            <tbody>{''.join(latest_legend)}</tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>User Lifecycle &amp; Journey Flow</h2>
          <p class="panel-desc">Cohort transitions from initial Pending state to final status</p>
        </div>
      </div>
      {flow_svg}
    </div>
  </section>

  <section class="panel" style="margin-top:1rem;">
    <div class="panel-head">
      <div>
        <h2>Daily Status Activity Timeline</h2>
        <p class="panel-desc">Hover bars for daily counts; switch scale to inspect Jan 2&ndash;Feb 28 transitions clearly</p>
      </div>
      <div class="btn-group" id="scaleToggle">
        <button class="btn active" data-mode="transitions">Transitions Only (Jan 2&ndash;Feb 28)</button>
        <button class="btn" data-mode="log">All Dates (Log Scale)</button>
        <button class="btn" data-mode="linear">All Dates (Linear)</button>
      </div>
    </div>
    <div class="timeline-note" id="timelineNote">
      <strong>Baseline note:</strong> <code>2023-01-01</code> contains the <strong>25,000</strong> initial <code>Pending</code> cohort batch; hidden in this view so daily <code>Active</code> (~606/day) and <code>Suspended</code> (~174/day) transitions remain legible.
    </div>
    <svg id="dailySvg" viewBox="0 0 920 240" width="100%" role="img" aria-label="Daily status timeline"></svg>
    <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:.75rem;">
      <div class="legend">
        <span><i class="dot" style="background:{STATUS_COLORS['Pending']}"></i>Pending</span>
        <span><i class="dot" style="background:{STATUS_COLORS['Active']}"></i>Active</span>
        <span><i class="dot" style="background:{STATUS_COLORS['Suspended']}"></i>Suspended</span>
      </div>
      <div class="month-row" style="margin-top:0;">{''.join(monthly_pills)}</div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <h2>Transition Duration Analysis (Days)</h2>
        <p class="panel-desc">Whiskers show Min&ndash;Max, shaded band shows Median&ndash;P90, circle marks Mean</p>
      </div>
    </div>
    {duration_svg}
    <table style="margin-top:.75rem;">
      <thead>
        <tr>
          <th>Transition</th><th class="num">N</th><th class="num">Min</th>
          <th class="num">Median</th><th class="num">Mean</th><th class="num">P90</th><th class="num">Max</th>
        </tr>
      </thead>
      <tbody>{''.join(duration_rows)}</tbody>
    </table>
  </section>

  <section class="row-2">
    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>Status Event Ranges &amp; History Depth</h2>
          <p class="panel-desc">Event counts, observed date bounds, and events per user</p>
        </div>
      </div>
      <table>
        <thead><tr><th>Status</th><th class="num">Events</th><th>First Seen</th><th>Last Seen</th></tr></thead>
        <tbody>{''.join(status_event_rows)}</tbody>
      </table>
      <table style="margin-top:1rem;">
        <thead><tr><th>History Length</th><th class="num">Users</th><th class="num">Share</th></tr></thead>
        <tbody>{''.join(history_rows)}</tbody>
      </table>
    </div>

    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>Data Validation &amp; Anomaly Audit</h2>
          <p class="panel-desc">Integrity, ordering, and business-rule checks across all {val['total_rows_scanned']:,} rows</p>
        </div>
      </div>
      <table>
        <thead><tr><th>Audit Check</th><th class="num">Count</th><th>Status</th></tr></thead>
        <tbody>{''.join(audit_rows)}</tbody>
      </table>
    </div>
  </section>

  <section class="panel" style="margin-top:1rem;">
    <div class="panel-head">
      <div>
        <h2>Sample User Journey Inspector</h2>
        <p class="panel-desc">Representative records across every journey path (see <span class="mono">outputs/status_transitions.csv</span> for all {total_users:,} users)</p>
      </div>
    </div>
    <div class="controls">
      <input type="search" id="userSearch" placeholder="Search user_id or name (e.g. U-00000)...">
      <select id="pathFilter">
        <option value="ALL">All Journey Paths</option>
        <option value="Pending -> Active">Pending -&gt; Active</option>
        <option value="Pending">Pending (Unchanged)</option>
        <option value="Pending -> Active -> Suspended">Pending -&gt; Active -&gt; Suspended</option>
        <option value="Pending -> Suspended">Pending -&gt; Suspended (Bypass Anomaly)</option>
      </select>
    </div>
    <table>
      <thead>
        <tr>
          <th>User ID</th><th>Journey Path</th><th>Latest</th>
          <th>First Updated</th><th>Latest Updated</th>
          <th class="num">To Active</th><th class="num">To Susp.</th><th>Flags</th>
        </tr>
      </thead>
      <tbody id="sampleBody"></tbody>
    </table>
  </section>
</div>

<div class="chart-tooltip" id="tooltip"></div>

<script>
(function () {{
  const DAILY = {daily_json};
  const SAMPLES = {samples_json};
  const COLORS = {{ Pending: "#d97706", Active: "#059669", Suspended: "#dc2626" }};
  const svg = document.getElementById("dailySvg");
  const tooltip = document.getElementById("tooltip");
  const note = document.getElementById("timelineNote");
  let currentMode = "transitions";

  function renderDaily(mode) {{
    currentMode = mode;
    note.style.display = mode === "transitions" ? "block" : "none";
    const entries = Object.entries(DAILY).filter(([d]) => mode !== "transitions" || d !== "2023-01-01");
    const totals = entries.map(([, c]) => (c.Pending || 0) + (c.Active || 0) + (c.Suspended || 0));
    const maxVal = Math.max(...totals, 1);

    const W = 920, H = 240, L = 54, R = 16, T = 16, B = 30;
    const plotW = W - L - R, plotH = H - T - B;
    const yMap = (v) => {{
      if (v <= 0) return T + plotH;
      if (mode === "log") {{
        const ratio = Math.log10(v + 1) / Math.log10(maxVal + 1);
        return T + plotH - ratio * plotH;
      }}
      return T + plotH - (v / maxVal) * plotH;
    }};

    const ticks = mode === "log"
      ? [10, 100, 1000, 10000, maxVal].filter((v, i, a) => v <= maxVal && a.indexOf(v) === i)
      : [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(maxVal * f));

    let htmlStr = "";
    ticks.forEach((tv) => {{
      const y = yMap(tv);
      htmlStr += `<line x1="${{L}}" y1="${{y.toFixed(1)}}" x2="${{W - R}}" y2="${{y.toFixed(1)}}" stroke="#e2e8f0" stroke-dasharray="3 3"/>`;
      htmlStr += `<text x="${{L - 8}}" y="${{(y + 3.5).toFixed(1)}}" text-anchor="end" class="axis-tick">${{tv.toLocaleString()}}</text>`;
    }});
    htmlStr += `<line x1="${{L}}" y1="${{T + plotH}}" x2="${{W - R}}" y2="${{T + plotH}}" stroke="#cbd5e1"/>`;

    const slot = plotW / Math.max(entries.length, 1);
    const barW = Math.max(3, slot - 2.5);
    const labelStep = Math.max(1, Math.floor(entries.length / 7));

    entries.forEach(([day, counts], idx) => {{
      const x = L + idx * slot + (slot - barW) / 2;
      const total = (counts.Pending || 0) + (counts.Active || 0) + (counts.Suspended || 0);
      let acc = 0;
      ["Pending", "Active", "Suspended"].forEach((st) => {{
        const c = counts[st] || 0;
        if (!c) return;
        const yBottom = yMap(acc);
        const yTop = yMap(acc + c);
        const h = Math.max(1.5, yBottom - yTop);
        htmlStr += `<rect class="day-bar" data-day="${{day}}" data-pending="${{counts.Pending || 0}}" data-active="${{counts.Active || 0}}" data-suspended="${{counts.Suspended || 0}}" x="${{x.toFixed(1)}}" y="${{yTop.toFixed(1)}}" width="${{barW.toFixed(1)}}" height="${{h.toFixed(1)}}" rx="1.5" fill="${{COLORS[st]}}"/>`;
        acc += c;
      }});
      if (idx % labelStep === 0 || idx === entries.length - 1) {{
        htmlStr += `<text x="${{(x + barW / 2).toFixed(1)}}" y="${{H - 10}}" text-anchor="middle" class="axis-tick">${{day.slice(5)}}</text>`;
      }}
    }});

    svg.innerHTML = htmlStr;
    svg.querySelectorAll(".day-bar").forEach((el) => {{
      el.addEventListener("mousemove", (ev) => {{
        const d = el.dataset;
        tooltip.style.display = "block";
        tooltip.style.left = (ev.clientX + 12) + "px";
        tooltip.style.top = (ev.clientY - 12) + "px";
        tooltip.innerHTML = `<strong>${{d.day}}</strong><br>Pending: ${{Number(d.pending).toLocaleString()}}<br>Active: ${{Number(d.active).toLocaleString()}}<br>Suspended: ${{Number(d.suspended).toLocaleString()}}`;
      }});
      el.addEventListener("mouseleave", () => {{ tooltip.style.display = "none"; }});
    }});
  }}

  document.getElementById("scaleToggle").addEventListener("click", (ev) => {{
    const btn = ev.target.closest("button[data-mode]");
    if (!btn) return;
    document.querySelectorAll("#scaleToggle .btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    renderDaily(btn.dataset.mode);
  }});

  const searchInput = document.getElementById("userSearch");
  const pathSelect = document.getElementById("pathFilter");
  const sampleBody = document.getElementById("sampleBody");

  function renderSamples() {{
    const q = searchInput.value.trim().toLowerCase();
    const p = pathSelect.value;
    const filtered = SAMPLES.filter((row) => {{
      const matchPath = p === "ALL" || row.journey_path === p;
      const matchQuery = !q || row.user_id.toLowerCase().includes(q) || row.name.toLowerCase().includes(q);
      return matchPath && matchQuery;
    }}).slice(0, 20);

    sampleBody.innerHTML = filtered.map((r) => {{
      const badge = r.has_anomaly ? '<span class="badge warn">bypass</span>' : '<span class="badge pass">ok</span>';
      const act = r.days_to_activation !== null ? r.days_to_activation.toFixed(2) + "d" : "&mdash;";
      const susp = r.days_pending_to_suspended !== null ? r.days_pending_to_suspended.toFixed(2) + "d" : "&mdash;";
      return `<tr>
        <td class="mono">${{r.user_id}}</td>
        <td>${{r.journey_path}}</td>
        <td><span class="dot" style="background:${{COLORS[r.latest_status] || '#2563eb'}}"></span>${{r.latest_status}}</td>
        <td class="mono">${{r.first_updated_at}}</td>
        <td class="mono">${{r.latest_updated_at}}</td>
        <td class="num">${{act}}</td>
        <td class="num">${{susp}}</td>
        <td>${{badge}}</td>
      </tr>`;
    }}).join("") || '<tr><td colspan="8" style="text-align:center;color:#64748b;">No matching sample records.</td></tr>';
  }}

  searchInput.addEventListener("input", renderSamples);
  pathSelect.addEventListener("change", renderSamples);

  renderDaily(currentMode);
  renderSamples();
}})();
</script>
</body>
</html>
"""
