"""Build a standalone interactive HTML from an authorized reports_get result."""

import argparse
import json
from html import escape
from pathlib import Path

from offline_report import save_report

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def static_tables(report):
    sections = []
    for widget in report["definition"]["widgets"]:
        series = report["widgets"][widget["id"]]
        keys = [*widget["query"]["group_by"], *widget["query"]["metrics"]]
        header = "".join(f"<th>{escape(key)}</th>" for key in keys)
        rows = []
        for row in series["rows"]:
            cells = "".join(
                "<td>"
                + escape(str(row[key]) if row.get(key) is not None else "—")
                + "</td>"
                for key in keys
            )
            rows.append("<tr>" + cells + "</tr>")
        sections.append(
            f"<section><h2>{escape(widget['title'])}</h2><p>{escape(series['as_of'])}</p>"
            f"<table><thead><tr>{header}</tr></thead><tbody>{''.join(rows)}</tbody></table></section>"
        )
    return "<noscript>" + "".join(sections) + "</noscript>"


def document(report):
    title = escape(report["definition"]["name"])
    layout = "saved" if report["definition"].get("presentation_spec") else "legacy"
    payload = json.dumps(
        report, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", r"\u003c")
    style = (ASSETS / "saved-report.css").read_text(encoding="utf-8")
    script = (ASSETS / "saved-report.js").read_text(encoding="utf-8")
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'">
<title>{title}</title><style>{style}</style></head><body data-layout="{layout}">
<header><h1>{title}</h1><p id="description"></p></header><form id="controls"></form><main>{static_tables(report)}</main>
<script type="application/json" id="report">{payload}</script><script>{script}</script></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--html", type=Path, required=True)
    args = parser.parse_args()
    save_report(args.html, document(json.loads(args.input.read_text(encoding="utf-8"))))
