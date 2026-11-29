"""Open the presentation saved in an authorized reports_get response."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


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
        subprocess.run(
            [
                sys.executable,
                str(scripts / "render_panel.py"),
                str(input_file),
                str(output_file),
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
                ["node", str(scripts / "snapshot_charts.cjs"), str(output_file)],
                env=env,
                check=True,
            )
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
