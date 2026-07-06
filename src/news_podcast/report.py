"""HTML trace report generator for pipeline runs.

Produces a self-contained HTML file with per-step status, duration,
error messages, and expandable trace details showing raw step outputs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .state import PipelineState

_STATUS_ICONS = {
    "completed": "&#x2705;",
    "failed": "&#x274C;",
    "skipped": "&#x23ED;",
    "pending": "&#x23F3;",
    "running": "&#x1F504;",
}


def generate_html_report(state: PipelineState, output_dir: str, filename: str) -> Path:
    """Generate a self-contained HTML trace report.

    Args:
        state: Final pipeline state after all steps.
        output_dir: Directory to write the report file.
        filename: Output filename (e.g. 'report_2026-06-30.html').

    Returns:
        Path to the generated HTML file.
    """
    output_path = Path(output_dir) / filename
    output_path.parent.mkdir(parents=True, exist_ok=True)

    html = _build_html(state)
    output_path.write_text(html, encoding="utf-8")
    return output_path


def _build_html(state: PipelineState) -> str:
    """Build the complete HTML document."""
    steps_html = _build_steps_table(state)
    cost_html = _build_cost_table(state)
    events_html = _build_events(state)
    traces_html = _build_traces(state)

    if state.audio_output:
        overall_status = "&#x2705; Complete"
        status_class = "ok"
    elif state.has_news:
        overall_status = "&#x26A0; Partial"
        status_class = "warn"
    else:
        overall_status = "&#x274C; No News"
        status_class = "err"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Pipeline Report — {state.run_id[:8]}</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background: #0f1117; color: #e1e4e8; padding: 32px; line-height: 1.5;
}}
.container {{ max-width: 960px; margin: 0 auto; }}
h1 {{ font-size: 24px; margin-bottom: 4px; }}
h2 {{ font-size: 18px; margin: 32px 0 12px; border-bottom: 1px solid #30363d; padding-bottom: 8px; }}
.run-id {{ color: #8b949e; font-size: 13px; font-family: monospace; }}

.summary-grid {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px; margin: 20px 0;
}}
.card {{
  background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 16px;
}}
.card-label {{ font-size: 12px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.05em; }}
.card-value {{ font-size: 22px; font-weight: 600; margin-top: 4px; }}
.card-value.ok {{ color: #56d364; }}
.card-value.warn {{ color: #d29922; }}
.card-value.err {{ color: #f85149; }}

.steps-table {{ width: 100%; border-collapse: collapse; margin: 12px 0; }}
.steps-table th, .steps-table td {{
  text-align: left; padding: 10px 12px; border-bottom: 1px solid #21262d;
}}
.steps-table th {{ font-size: 12px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.05em; }}
.steps-table td {{ font-size: 14px; }}
.steps-table tr:hover {{ background: #1c2128; }}
.steps-table code {{
  font-family: 'SF Mono', 'Fira Code', monospace; font-size: 12px;
  background: #1c2128; padding: 1px 6px; border-radius: 4px; color: #79c0ff;
}}
.status-badge {{
  display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 12px; font-weight: 500;
}}
.status-completed {{ background: #033a16; color: #56d364; }}
.status-failed {{ background: #3a0316; color: #f85149; }}
.status-skipped {{ background: #1c2128; color: #8b949e; }}
.status-running {{ background: #1a2e3a; color: #79c0ff; }}
.status-pending {{ background: #1c2128; color: #8b949e; }}

.trace-section {{ margin: 8px 0; }}
.trace-toggle {{
  background: #161b22; border: 1px solid #30363d; border-radius: 8px;
  padding: 12px 16px; width: 100%; text-align: left; cursor: pointer;
  font-size: 14px; color: #e1e4e8; font-family: inherit;
  display: flex; justify-content: space-between; align-items: center;
}}
.trace-toggle:hover {{ background: #1c2128; }}
.trace-content {{
  display: none; background: #0d1117; border: 1px solid #30363d;
  border-top: none; border-radius: 0 0 8px 8px; padding: 16px;
}}
.trace-content.open {{ display: block; }}
.trace-content pre {{
  white-space: pre-wrap; word-break: break-word;
  font-size: 12px; font-family: 'SF Mono', 'Fira Code', monospace;
  color: #c9d1d9; max-height: 400px; overflow-y: auto;
  background: #0d1117; padding: 12px; border-radius: 6px;
}}

.footer {{
  margin-top: 40px; padding-top: 16px; border-top: 1px solid #30363d;
  font-size: 12px; color: #484f58;
}}
</style>
</head>
<body>
<div class="container">
<h1>&#x1F399;&#xFE0F; News Podcast Pipeline Report</h1>
<div class="run-id">Run: {state.run_id} &middot; {state.started_at.strftime('%Y-%m-%d %H:%M:%S UTC')}</div>

<div class="summary-grid">
  <div class="card">
    <div class="card-label">Status</div>
    <div class="card-value {status_class}">{overall_status}</div>
  </div>
  <div class="card">
    <div class="card-label">Sources</div>
    <div class="card-value">{len(state.sources)}</div>
  </div>
  <div class="card">
    <div class="card-label">Has News</div>
    <div class="card-value {'ok' if state.has_news else 'err'}">{'Yes' if state.has_news else 'No'}</div>
  </div>
  <div class="card">
    <div class="card-label">Audio Output</div>
    <div class="card-value {'ok' if state.audio_output else 'warn'}">{'Yes' if state.audio_output else 'No'}</div>
  </div>
  <div class="card">
    <div class="card-label">Est. Cost</div>
    <div class="card-value">${state.total_cost_usd:.4f}</div>
  </div>
  <div class="card">
    <div class="card-label">Total Tokens</div>
    <div class="card-value">{state.total_tokens:,}</div>
  </div>
</div>

<h2>Step Details</h2>
{steps_html}

<h2>Cost &amp; Usage</h2>
{cost_html}

<h2>Run Trace (What happened)</h2>
{events_html}

<h2>Trace Details</h2>
{traces_html}

<div class="footer">
  Generated at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
  &middot; News Podcast AI
</div>
</div>

<script>
function toggleTrace(id) {{
  var el = document.getElementById('trace-' + id);
  el.classList.toggle('open');
  var toggle = document.getElementById('toggle-' + id);
  var arrow = toggle.querySelector('.arrow');
  arrow.innerHTML = el.classList.contains('open') ? '&#x25BC;' : '&#x25B6;';
}}
</script>
</body>
</html>"""


def _build_steps_table(state: PipelineState) -> str:
    """Build the per-step details table."""
    step_order = ["search", "fetch", "summarize", "tts"]
    rows = []

    for name in step_order:
        step = state.steps.get(name)
        if not step:
            continue

        status_class = f"status-{step.status.value}"
        icon = _STATUS_ICONS.get(step.status.value, "?")
        duration = f"{step.duration_ms:,.0f}ms" if step.duration_ms else "—"
        retries = str(step.retry_count)

        error = ""
        if step.error_message:
            error = (
                f'<br><span style="color:#f85149;font-size:12px;">'
                f"{_escape_html(step.error_message[:300])}</span>"
            )

        rows.append(
            f"<tr>"
            f"<td>{icon}</td>"
            f"<td><strong>{name.title()}</strong></td>"
            f'<td><span class="status-badge {status_class}">{step.status.value}</span>{error}</td>'
            f"<td>{duration}</td>"
            f"<td>{retries}</td>"
            f"</tr>"
        )

    return f"""<table class="steps-table">
<thead><tr>
  <th></th><th>Step</th><th>Status</th><th>Duration</th><th>Retries</th>
</tr></thead>
<tbody>{"".join(rows)}</tbody>
</table>"""


def _build_cost_table(state: PipelineState) -> str:
    """Build the per-call token usage and estimated cost table."""
    if not state.usage_records:
        return (
            '<p style="color:#8b949e;font-size:14px;">'
            "No usage recorded (no LLM/TTS calls were made)."
            "</p>"
        )

    rows = []
    for rec in state.usage_records:
        if rec.characters:
            tokens_cell = f"{rec.characters:,} chars"
        else:
            tokens_cell = (
                f"{rec.input_tokens:,} in / {rec.output_tokens:,} out"
            )
        rows.append(
            f"<tr>"
            f"<td><strong>{_escape_html(rec.step_name.title())}</strong></td>"
            f"<td><code>{_escape_html(rec.model_id)}</code></td>"
            f"<td>{tokens_cell}</td>"
            f"<td>{rec.requests}</td>"
            f"<td>${rec.cost_usd:.4f}</td>"
            f"</tr>"
        )

    total_row = (
        f'<tr style="border-top:2px solid #30363d;">'
        f"<td><strong>Total</strong></td>"
        f"<td></td>"
        f"<td><strong>{state.total_tokens:,} tokens</strong></td>"
        f"<td></td>"
        f"<td><strong>${state.total_cost_usd:.4f}</strong></td>"
        f"</tr>"
    )

    return f"""<table class="steps-table">
<thead><tr>
  <th>Step</th><th>Model</th><th>Usage</th><th>Requests</th><th>Est. Cost</th>
</tr></thead>
<tbody>{"".join(rows)}{total_row}</tbody>
</table>
<p style="color:#8b949e;font-size:12px;margin-top:8px;">
  Costs are estimated from the configured price table and reported token/character counts.
</p>"""


def _build_events(state: PipelineState) -> str:
    """Render structured run events (URLs visited, model traces, errors)."""
    if not state.events:
        return (
            '<p style="color:#8b949e;font-size:14px;">'
            "No trace events recorded."
            "</p>"
        )

    rows = []
    for i, ev in enumerate(state.events):
        ts = ev.ts.strftime("%H:%M:%S")
        data_preview = _escape_html(_serialize(ev.data))
        if len(data_preview) > 3000:
            data_preview = data_preview[:3000] + "\n... [truncated]"
        rows.append(
            f"<tr>"
            f"<td><code>{ts}</code></td>"
            f"<td><strong>{_escape_html(ev.step)}</strong></td>"
            f"<td>{_escape_html(ev.kind)}</td>"
            f"<td>{_escape_html(ev.message)}</td>"
            f"<td>"
            f'<button class="trace-toggle" style="padding:6px 10px;font-size:12px;" onclick="toggleTrace(10000+{i})">'
            f"<span>details</span><span class=\"arrow\" style=\"color:#8b949e;\">&#x25B6;</span>"
            f"</button>"
            f'<div class="trace-content" id="trace-{10000+i}">'
            f"<pre>{data_preview}</pre>"
            f"</div>"
            f"</td>"
            f"</tr>"
        )

    return (
        "<table class=\"steps-table\">"
        "<thead><tr>"
        "<th>Time</th><th>Step</th><th>Kind</th><th>Message</th><th>Data</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
        "<p style=\"color:#8b949e;font-size:12px;margin-top:8px;\">"
        "This table shows URLs visited, model prompts/outputs (truncated), and errors."
        "</p>"
    )


def _build_traces(state: PipelineState) -> str:
    """Build expandable trace sections for each step."""
    sections = []

    trace_data = [
        ("search", "Search Results", _serialize(state.search_results)),
        ("fetch", "Fetched Articles", _serialize(state.fetched_articles)),
        ("summarize", "Podcast Script", _serialize_podcast_script(state)),
        ("tts", "Audio Output", _serialize(state.audio_output)),
    ]

    for idx, (step_id, label, data_json) in enumerate(trace_data):
        step = state.steps.get(step_id)
        status = step.status.value if step else "pending"
        icon = _STATUS_ICONS.get(status, "?")

        display_data = data_json
        if len(data_json) > 10000:
            display_data = data_json[:10000] + "\n... [truncated]"

        sections.append(
            f'<div class="trace-section">'
            f'<button class="trace-toggle" id="toggle-{idx}" onclick="toggleTrace({idx})">'
            f'<span>{icon} {label}</span>'
            f'<span class="arrow" style="color:#8b949e;">&#x25B6;</span>'
            f'</button>'
            f'<div class="trace-content" id="trace-{idx}">'
            f'<pre>{_escape_html(display_data)}</pre>'
            f'</div>'
            f'</div>'
        )

    return "".join(sections)


def _serialize(obj) -> str:
    """Serialize an object to pretty-printed JSON, handling Pydantic models."""
    if obj is None:
        return "(no data)"
    try:
        if hasattr(obj, "model_dump"):
            return json.dumps(obj.model_dump(mode="json"), indent=2, default=str)
        return json.dumps(obj, indent=2, default=str)
    except Exception:
        return str(obj)


def _serialize_podcast_script(state: PipelineState) -> str:
    """Serialize podcast script with a preview of the full text."""
    if not state.podcast_script:
        return "(no data)"
    script = state.podcast_script
    data = script.model_dump(mode="json")
    full_len = len(data.get("full_text", ""))
    data["full_text"] = data.get("full_text", "")[:2000]
    if full_len > 2000:
        data["full_text"] += f"\n\n... [{full_len - 2000} more characters]"
    data["_full_text_length"] = full_len
    return json.dumps(data, indent=2, default=str)


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
