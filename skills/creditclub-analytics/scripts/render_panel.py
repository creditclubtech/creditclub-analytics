"""Render one revision with the components installed in its verified bundle."""

import json
import sys
from pathlib import Path

from offline_report import save_report
from render_saved_report import document
from report_charts import html_report


def saved_panel(report):
    definition = report["definition"]
    if definition.get("kind") != "builtin":
        return document(report)
    sections = [report["sections"][period] for period in ("week", "month", "year")]
    data = {
        **report,
        "sections": sections,
        "name": definition["name"],
        "presentation_spec": definition["presentation_spec"],
    }
    return html_report(data, range(len(sections)), False, ())


if __name__ == "__main__":
    source, destination = map(Path, sys.argv[1:])
    save_report(
        destination, saved_panel(json.loads(source.read_text(encoding="utf-8")))
    )
