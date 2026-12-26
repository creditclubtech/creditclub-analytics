"""Open the presentation saved in an authorized reports_get response."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from offline_report import ZONE, save_report

ROOT = Path(__file__).resolve().parents[1]


def panel_data(report):
    """Keep diagnostics out of downloaded HTML, including pinned renderers."""
    definition = report["definition"].copy()
    definition.pop("text_instruction", None)
    if definition.get("kind") == "builtin":
        fields = ("as_of", "sections", "pipeline", "plan_state", "status")
        return {
            "definition": definition,
            **{key: report[key] for key in fields if key in report},
        }
    # Saved dashboards serialize their entire input. Keep business dimensions
    # (including rows[].source) and interactive data, not the service envelope.
    fields = ("as_of", "period", "status", "rows", "linked_rows", "comparison")
    return {
        "definition": definition,
        "selector_values": report.get("selector_values", {}),
        "widgets": {
            key: {field: series[field] for field in fields if field in series}
            for key, series in report["widgets"].items()
        },
    }


def availability_notice(report):
    if (
        report.get("status") != "partial"
        or report["definition"].get("kind") != "builtin"
    ):
        return ""
    if report.get("plan_state") == "historical_plan_unavailable":
        return ""
    today = datetime.fromisoformat(report["as_of"]).astimezone(ZONE).date().isoformat()
    active = [
        section
        for section in report["sections"].values()
        if section["period"]["to"] >= today
    ]
    if active and all(
        section["scheduled"] is None and section["forecast"] is None
        for section in active
    ):
        return "Не удалось получить данные о назначенных сделках. Прогноз временно недоступен."
    return ""


def render_report(
    input_file, output_file, *, text_only=False, preview=False, snapshots=False
):
    report = json.loads(input_file.read_text(encoding="utf-8"))
    definition = report["definition"]
    presentation = definition.get("presentation_spec", {"mode": "panel"})
    if (
        text_only
        or presentation["mode"] == "text"
        or (not preview and not definition.get("text_instruction"))
    ):
        return False
    bundles = json.loads(
        (ROOT / "assets/panel-bundles.json").read_text(encoding="utf-8")
    )
    bundle_id = (
        presentation.get("bundle")
        if "presentation_spec" in definition
        else bundles["default"]
    )
    bundle = bundles["versions"].get(bundle_id)
    if bundle is None:
        raise ValueError(
            "Для этой редакции требуется комплект оформления " + str(bundle_id)
        )
    data = (ROOT / bundle["archive"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != bundle["sha256"]:
        raise ValueError("Не удалось проверить комплект оформления " + bundle_id)
    with TemporaryDirectory(prefix="creditclub-panel-") as directory:
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(directory)
        scripts = Path(directory) / "scripts"
        source = Path(directory) / "panel.json"
        source.write_text(
            json.dumps(panel_data(report), ensure_ascii=False), encoding="utf-8"
        )
        rendered = Path(directory) / "report.html"
        subprocess.run(
            [
                sys.executable,
                str(scripts / "render_panel.py"),
                str(source),
                str(rendered),
            ],
            check=True,
        )
        if snapshots and definition.get("kind") == "builtin":
            env = os.environ.copy()
            if not env.get("PLAYWRIGHT_MODULE"):
                env["PLAYWRIGHT_MODULE"] = subprocess.check_output(
                    [
                        "node",
                        "-p",
                        "require.resolve('playwright', {paths: [process.cwd(), process.argv[1]]})",
                        str(ROOT),
                    ],
                    text=True,
                ).strip()
            subprocess.run(
                ["node", str(scripts / "snapshot_charts.cjs"), str(rendered)],
                env=env,
                check=True,
            )
        # A status notice belongs to the current data, outside the versioned
        # chart layout. Publish only once the entire panel is ready.
        html = rendered.read_text(encoding="utf-8")
        message = availability_notice(report)
        if message:
            notice = (
                '<p role="status" style="border-inline-start:3px solid #ca8729;'
                'padding:.55rem .85rem;margin:.75rem 0 1rem;line-height:1.5">'
                f"{message}</p>"
            )
            html = html.replace("</header>", "</header>" + notice, 1)
        save_report(output_file, html)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--html", type=Path, required=True)
    parser.add_argument(
        "--snapshots",
        action="store_true",
        help="Добавить снимки диаграмм для статического просмотра",
    )
    parser.add_argument("--text-only", action="store_true")
    parser.add_argument(
        "--preview", action="store_true", help="Явный запрос графиков при разработке"
    )
    args = parser.parse_args()
    built = render_report(
        args.input,
        args.html,
        text_only=args.text_only,
        preview=args.preview,
        snapshots=args.snapshots,
    )
    print(args.html if built else "text")
