"""Shared offline-safe HTML report shell and styling helpers for DotMatch."""

from __future__ import annotations

import html

STATIC_REPORT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
)

SHARED_REPORT_CSS = """
:root{color-scheme:light;--ink:#18212f;--muted:#57606a;--line:#d8dee4;--paper:#ffffff;--wash:#f7f9fb;--accent:#165e60;--surface-alt:#eef2f7;--ok-ink:#1a7f37;--ok-bg:#dafbe1;--ok-border:#82e596;--warn-ink:#9a6700;--warn-bg:#fff8c5;--warn-border:#e3c267;--bad-ink:#cf222e;--bad-bg:#ffebe9;--bad-border:#f5b3ae;--info-ink:#0969da;--info-bg:#ddf4ff;--info-border:#80ccff}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:var(--wash);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 24px}
h1{font-size:clamp(1.6rem,3vw,2rem);line-height:1.2;margin:0 0 8px}
h2{font-size:1.25rem;margin:28px 0 10px;border-bottom:1px solid var(--line);padding-bottom:6px}
h3{font-size:1.02rem;margin:18px 0 8px}
p,ul{margin:10px 0}
a{color:var(--accent);text-underline-offset:3px}
a:focus-visible,[tabindex]:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
code{font:.88em/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;background:var(--surface-alt);padding:2px 5px;border-radius:4px;overflow-wrap:anywhere}
pre{background:var(--surface-alt);padding:12px 14px;border-radius:8px;overflow-x:auto;font:.85em/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}
pre code{background:none;padding:0}
.scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch;margin:12px 0;border:1px solid var(--line);border-radius:8px;background:var(--paper)}
table{border-collapse:collapse;width:100%;background:var(--paper);margin:12px 0;font-size:.9rem;font-variant-numeric:tabular-nums}
.scroll table{margin:0}
th,td{border-bottom:1px solid var(--line);border-right:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th:last-child,td:last-child{border-right:0}
tr:last-child td{border-bottom:0}
th{background:var(--surface-alt);font-weight:600;white-space:nowrap}
.empty{color:var(--muted)}
.ok{color:var(--ok-ink)}
.warn{color:var(--warn-ink)}
.bad{color:var(--bad-ink)}
.info{color:var(--info-ink)}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.78rem;font-weight:650;line-height:1.4;white-space:nowrap;border:1px solid transparent;text-transform:lowercase}
.pill.ok{color:var(--ok-ink);background:var(--ok-bg);border-color:var(--ok-border)}
.pill.warn{color:var(--warn-ink);background:var(--warn-bg);border-color:var(--warn-border)}
.pill.bad{color:var(--bad-ink);background:var(--bad-bg);border-color:var(--bad-border)}
.pill.info{color:var(--info-ink);background:var(--info-bg);border-color:var(--info-border)}
@media(max-width:760px){main{padding:20px 14px}th,td{padding:7px 8px;font-size:.84rem}}
@media print{body{background:#fff}main{padding:0}.scroll{overflow:visible;border-radius:0}}
""".strip()

_ACRONYMS = {
    "id": "ID",
    "qc": "QC",
    "fastq": "FASTQ",
    "tsv": "TSV",
    "json": "JSON",
    "html": "HTML",
    "cpu": "CPU",
    "gpu": "GPU",
}


def humanize_column_label(column: str) -> str:
    """Convert a snake_case schema column name into a readable HTML table header."""
    parts = [part for part in column.split("_") if part]
    if not parts:
        return column
    return " ".join(_ACRONYMS.get(part.lower(), part.capitalize()) for part in parts)


def severity_level(value: str) -> str:
    """Map a finding severity or QC status string to a shared CSS tone token."""
    normalized = value.strip().lower()
    if normalized in {"blocked", "error", "fail", "failed", "critical"}:
        return "bad"
    if normalized in {"warning", "warn", "needs_review", "review"}:
        return "warn"
    if normalized in {"ok", "pass", "passed", "ready"}:
        return "ok"
    return "info"


def status_pill(value: str, level: str | None = None) -> str:
    """Render an inline status or severity pill with shared tone classes."""
    tone = level if level in {"ok", "warn", "bad", "info"} else severity_level(value)
    return f'<span class="pill {tone}">{html.escape(value)}</span>'


def scroll_table(table_html: str, *, aria_label: str | None = None) -> str:
    """Wrap an HTML table in a responsive horizontal scroll container."""
    label_attr = f' role="region" aria-label="{html.escape(aria_label, quote=True)}"' if aria_label else ""
    return f'<div class="scroll" tabindex="0"{label_attr}>{table_html}</div>'


def render_html_report(title: str, body_html: str, *, extra_css: str = "") -> str:
    """Render a standalone, offline-safe HTML document using DotMatch's shared shell."""
    css = SHARED_REPORT_CSS
    if extra_css.strip():
        css = f"{css}\n{extra_css.strip()}"
    return (
        "<!doctype html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{STATIC_REPORT_CSP}">'
        f"<title>{html.escape(title)}</title>"
        f"<style>{css}</style></head>"
        f"<body><main>{body_html}</main></body></html>\n"
    )
