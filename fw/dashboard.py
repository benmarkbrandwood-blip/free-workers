"""Build and open the free-workers usage dashboard."""

from __future__ import annotations

import json
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from string import Template


def build_dashboard_data(state_dir: Path | None = None) -> dict:
    """Aggregate run records into dashboard-ready data."""
    if state_dir is None:
        state_dir = Path.cwd() / "state"

    runs_dir = state_dir / "runs"
    if not runs_dir.exists():
        return _empty_data()

    run_files = sorted(runs_dir.glob("*.json"))
    if not run_files:
        return _empty_data()

    _ADVISORY = {"advise", "critique", "devils_advocate"}

    by_provider: dict[str, dict] = {}
    by_task: dict[str, dict] = {}
    outcomes = {"applied": 0, "discarded": 0, "pending": 0, "failed": 0, "refused": 0}
    timeline: dict[str, int] = {}
    task_types: dict[str, int] = {}
    tokens_in_total = 0
    tokens_out_total = 0
    advisory_count = 0
    advisory_words = 0

    for path in run_files:
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        run_id: str = data.get("run_id", path.stem)
        provider = data.get("provider") or "none"
        status = data.get("status", "")
        tokens_in = data.get("tokens_in") or 0
        tokens_out = data.get("tokens_out") or 0
        task_type = run_id[16:].replace("_", " ") if len(run_id) > 16 else "task"

        if provider not in by_provider:
            by_provider[provider] = {
                "provider": provider, "total": 0, "ok": 0, "failed": 0,
                "applied": 0, "discarded": 0, "pending": 0,
                "tokens_in": 0, "tokens_out": 0,
            }
        if task_type not in by_task:
            by_task[task_type] = {
                "task": task_type, "total": 0, "ok": 0, "failed": 0,
                "applied": 0, "discarded": 0, "pending": 0,
            }
        p = by_provider[provider]
        bt = by_task[task_type]
        p["total"] += 1
        bt["total"] += 1
        p["tokens_in"] += tokens_in
        p["tokens_out"] += tokens_out

        if status == "ok":
            p["ok"] += 1
            bt["ok"] += 1
            if data.get("applied_at") or data.get("accepted_at"):
                p["applied"] += 1
                bt["applied"] += 1
                outcomes["applied"] += 1
            elif data.get("discarded_at"):
                p["discarded"] += 1
                bt["discarded"] += 1
                outcomes["discarded"] += 1
            else:
                p["pending"] += 1
                bt["pending"] += 1
                outcomes["pending"] += 1
        elif status == "failed":
            p["failed"] += 1
            bt["failed"] += 1
            outcomes["failed"] += 1
        else:
            outcomes["refused"] += 1

        tokens_in_total += tokens_in
        tokens_out_total += tokens_out

        # Count advisory runs and approximate word count from output files.
        raw_task = run_id[19:] if len(run_id) > 19 else ""
        if data.get("advisory") or raw_task in _ADVISORY:
            advisory_count += 1
            if status == "ok" and data.get("output_path"):
                try:
                    text = Path(data["output_path"]).read_text()
                    advisory_words += len(text.split())
                except OSError:
                    pass

        # Timeline: group by date (run_id starts with YYYYMMDDTHHMMSS)
        date_str = run_id[:8] if len(run_id) >= 8 else "unknown"
        try:
            d = datetime.strptime(date_str, "%Y%m%d")
            date_key = d.strftime("%Y-%m-%d")
        except ValueError:
            date_key = date_str
        timeline[date_key] = timeline.get(date_key, 0) + 1

        task_types[task_type] = task_types.get(task_type, 0) + 1

    total_runs = sum(p["total"] for p in by_provider.values())
    start_date = run_files[0].stem[:8] if run_files else None
    end_date = run_files[-1].stem[:8] if run_files else None

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total_runs": total_runs,
        "tokens_in_total": tokens_in_total,
        "tokens_out_total": tokens_out_total,
        "start_date": start_date,
        "end_date": end_date,
        "by_provider": list(by_provider.values()),
        "outcomes": outcomes,
        "timeline": [{"date": k, "count": v} for k, v in sorted(timeline.items())],
        "task_types": sorted(
            [{"name": k, "count": v} for k, v in task_types.items()],
            key=lambda x: x["count"], reverse=True,
        )[:10],
        "by_task": sorted(by_task.values(), key=lambda x: x["total"], reverse=True)[:10],
        "advisory_count": advisory_count,
        "advisory_words": advisory_words,
    }


def _empty_data() -> dict:
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total_runs": 0,
        "tokens_in_total": 0,
        "tokens_out_total": 0,
        "start_date": None,
        "end_date": None,
        "by_provider": [],
        "outcomes": {"applied": 0, "discarded": 0, "pending": 0, "failed": 0, "refused": 0},
        "timeline": [],
        "task_types": [],
        "by_task": [],
        "advisory_count": 0,
        "advisory_words": 0,
    }


def render_html(data: dict) -> str:
    """Render the dashboard HTML from aggregated data."""
    ok_total = sum(p["ok"] for p in data["by_provider"])
    applied = data["outcomes"]["applied"]
    acceptance_pct = int(100 * applied / ok_total) if ok_total > 0 else 0
    # tokens_saved = output tokens generated by workers (work Claude didn't do)
    tokens_saved = data["tokens_out_total"]

    def _fmt(n: int) -> str:
        if n >= 1_000_000:
            return f"{n // 1_000_000}M"
        if n >= 1_000:
            return f"{n // 1_000}k"
        return str(n)

    advisory_count = data.get("advisory_count", 0)
    advisory_words = data.get("advisory_words", 0)

    return _HTML_TEMPLATE.substitute(
        generated_at=data["generated_at"],
        total_runs=data["total_runs"],
        tokens_in=_fmt(data["tokens_in_total"]),
        tokens_out=_fmt(data["tokens_out_total"]),
        tokens_saved=_fmt(tokens_saved),
        acceptance_pct=acceptance_pct,
        advisory_count=advisory_count,
        advisory_words=_fmt(advisory_words),
        json_data=json.dumps(data, indent=2),
    )


def open_dashboard(
    state_dir: Path | None = None,
    open_browser: bool = True,
) -> Path:
    """Write dashboard HTML to /tmp and open in browser."""
    data = build_dashboard_data(state_dir)
    html = render_html(data)
    out_path = Path("/tmp/fw_dashboard.html")
    out_path.write_text(html, encoding="utf-8")
    if open_browser:
        webbrowser.open(out_path.as_uri())
    return out_path


def install_mcp(
    project_dir: Path | None = None,
    dest: Path | None = None,
) -> Path:
    """Write ~/.mcp.json so all Claude Code sessions can use fw_run, fw_accept etc.

    Claude Code walks the directory tree reading .mcp.json files, so placing one
    in ~ makes the free-workers MCP server available in every project session.
    """
    import json

    if project_dir is None:
        project_dir = Path.cwd()

    venv_python = project_dir / ".venv" / "bin" / "python"
    if not venv_python.exists():
        venv_python = Path(sys.executable)

    if dest is None:
        dest = Path.home() / ".mcp.json"

    # Merge with any existing .mcp.json rather than overwriting it.
    existing: dict = {}
    if dest.exists():
        try:
            existing = json.loads(dest.read_text())
        except (json.JSONDecodeError, OSError):
            pass

    existing["free-workers"] = {
        "command": str(venv_python),
        "args": ["-m", "fw.mcp_server"],
        "cwd": str(project_dir),
    }

    dest.write_text(json.dumps(existing, indent=2))
    return dest


def install_desktop(
    project_dir: Path | None = None,
    dest: Path | None = None,
) -> Path:
    """Write a .desktop launcher entry for the dashboard."""
    if project_dir is None:
        project_dir = Path.cwd()

    venv_python = project_dir / ".venv" / "bin" / "python"
    if not venv_python.exists():
        venv_python = Path(sys.executable)

    if dest is None:
        dest = Path.home() / ".local" / "share" / "applications" / "free-workers.desktop"

    content = (
        "[Desktop Entry]\n"
        "Name=Free Workers\n"
        "Comment=Free Workers usage dashboard\n"
        f"Exec={venv_python} -m fw.cli dashboard\n"
        f"Path={project_dir}\n"
        "Icon=utilities-terminal\n"
        "Type=Application\n"
        "Categories=Development;Utility;\n"
        "StartupNotify=false\n"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content)
    return dest


# ---------------------------------------------------------------------------
# HTML template — uses string.Template ($placeholder) to avoid escaping {}.
# ---------------------------------------------------------------------------

_HTML_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Free Workers Dashboard</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%231e2433'/%3E%3Ctext x='16' y='22' font-family='system-ui,sans-serif' font-weight='700' font-size='15' fill='%237dd3fc' text-anchor='middle'%3Efw%3C/text%3E%3C/svg%3E">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  body { font-family: system-ui, sans-serif; background: #0f1117; color: #e2e8f0; margin: 0; padding: 24px; }
  h1 { color: #7dd3fc; font-size: 1.4rem; margin: 0 0 4px; letter-spacing: -0.01em; }
  .subtitle { color: #475569; font-size: 0.82rem; margin-bottom: 24px; }
  .stats { display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 24px; }
  .stat { background: #1e2433; border-radius: 8px; padding: 14px 20px; min-width: 110px; }
  .stat-label { font-size: 0.72rem; color: #64748b; text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 4px; }
  .stat-value { font-size: 1.7rem; font-weight: 700; color: #7dd3fc; }
  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 18px; }
  .chart-card { background: #1e2433; border-radius: 10px; padding: 20px; }
  .chart-title { font-size: 0.85rem; font-weight: 600; color: #94a3b8; margin: 0 0 14px; text-transform: uppercase; letter-spacing: 0.05em; }
  canvas { max-height: 240px; }
  .footer { margin-top: 20px; font-size: 0.72rem; color: #334155; text-align: center; }
</style>
</head>
<body>
<h1>Free Workers Dashboard</h1>
<div class="subtitle">Generated $generated_at</div>

<div class="stats">
  <div class="stat">
    <div class="stat-label">Total Runs</div>
    <div class="stat-value">$total_runs</div>
  </div>
  <div class="stat">
    <div class="stat-label">Tokens In</div>
    <div class="stat-value">$tokens_in</div>
  </div>
  <div class="stat">
    <div class="stat-label">Tokens Out</div>
    <div class="stat-value">$tokens_out</div>
  </div>
  <div class="stat">
    <div class="stat-label">Tokens Saved</div>
    <div class="stat-value">$tokens_saved</div>
  </div>
  <div class="stat">
    <div class="stat-label">Acceptance</div>
    <div class="stat-value">$acceptance_pct%</div>
  </div>
  <div class="stat">
    <div class="stat-label">Council Advice</div>
    <div class="stat-value" style="color:#a78bfa">$advisory_count</div>
  </div>
  <div class="stat">
    <div class="stat-label">Advice Words</div>
    <div class="stat-value" style="color:#a78bfa">$advisory_words</div>
  </div>
</div>

<div class="charts">
  <div class="chart-card">
    <div class="chart-title">Outcomes</div>
    <canvas id="chartOutcomes"></canvas>
  </div>
  <div class="chart-card">
    <div class="chart-title">Runs by Provider</div>
    <canvas id="chartProviders"></canvas>
  </div>
  <div class="chart-card">
    <div class="chart-title">Tokens Delegated</div>
    <canvas id="chartTokens"></canvas>
  </div>
  <div class="chart-card">
    <div class="chart-title">Daily Runs</div>
    <canvas id="chartTimeline"></canvas>
  </div>
  <div class="chart-card">
    <div class="chart-title">Acceptance by Task Type</div>
    <canvas id="chartTaskTypes"></canvas>
  </div>
</div>

<div class="footer">Free Workers &middot; $generated_at</div>

<script>
const DATA = $json_data;

Chart.defaults.color = '#64748b';
Chart.defaults.borderColor = '#2d3748';

const outcomes = DATA.outcomes;
new Chart(document.getElementById('chartOutcomes'), {
  type: 'doughnut',
  data: {
    labels: ['Applied', 'Discarded', 'Pending', 'Failed', 'Refused'],
    datasets: [{
      data: [outcomes.applied, outcomes.discarded, outcomes.pending, outcomes.failed, outcomes.refused],
      backgroundColor: ['#22c55e', '#ef4444', '#f59e0b', '#6366f1', '#94a3b8'],
      borderWidth: 2,
      borderColor: '#1e2433',
    }]
  },
  options: {
    plugins: { legend: { position: 'right', labels: { boxWidth: 12 } } },
    cutout: '62%',
  }
});

const providers = DATA.by_provider;
new Chart(document.getElementById('chartProviders'), {
  type: 'bar',
  data: {
    labels: providers.map(function(p) { return p.provider; }),
    datasets: [
      { label: 'OK', data: providers.map(function(p) { return p.ok; }), backgroundColor: '#22c55e', borderRadius: 3 },
      { label: 'Failed', data: providers.map(function(p) { return p.failed; }), backgroundColor: '#ef4444', borderRadius: 3 },
    ]
  },
  options: {
    scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } },
    plugins: { legend: { position: 'top', labels: { boxWidth: 12 } } }
  }
});

new Chart(document.getElementById('chartTokens'), {
  type: 'bar',
  data: {
    labels: providers.map(function(p) { return p.provider; }),
    datasets: [
      { label: 'In', data: providers.map(function(p) { return p.tokens_in; }), backgroundColor: '#7dd3fc', borderRadius: 3 },
      { label: 'Out', data: providers.map(function(p) { return p.tokens_out; }), backgroundColor: '#a78bfa', borderRadius: 3 },
    ]
  },
  options: {
    scales: { y: { beginAtZero: true } },
    plugins: { legend: { position: 'top', labels: { boxWidth: 12 } } }
  }
});

const timeline = DATA.timeline;
new Chart(document.getElementById('chartTimeline'), {
  type: 'line',
  data: {
    labels: timeline.map(function(t) { return t.date; }),
    datasets: [{
      label: 'Runs',
      data: timeline.map(function(t) { return t.count; }),
      borderColor: '#7dd3fc',
      backgroundColor: 'rgba(125,211,252,0.12)',
      fill: true,
      tension: 0.35,
      pointRadius: 4,
      pointBackgroundColor: '#7dd3fc',
    }]
  },
  options: {
    scales: { y: { beginAtZero: true } },
    plugins: { legend: { display: false } }
  }
});

const byTask = DATA.by_task;
new Chart(document.getElementById('chartTaskTypes'), {
  type: 'bar',
  data: {
    labels: byTask.map(function(t) { return t.task; }),
    datasets: [
      { label: 'Applied', data: byTask.map(function(t) { return t.applied; }), backgroundColor: '#22c55e', borderRadius: 3 },
      { label: 'Discarded', data: byTask.map(function(t) { return t.discarded; }), backgroundColor: '#ef4444', borderRadius: 3 },
      { label: 'Pending', data: byTask.map(function(t) { return t.pending; }), backgroundColor: '#f59e0b', borderRadius: 3 },
      { label: 'Failed', data: byTask.map(function(t) { return t.failed; }), backgroundColor: '#6366f1', borderRadius: 3 },
    ]
  },
  options: {
    scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } },
    plugins: { legend: { position: 'top', labels: { boxWidth: 12 } } }
  }
});
</script>
</body>
</html>
"""
)
