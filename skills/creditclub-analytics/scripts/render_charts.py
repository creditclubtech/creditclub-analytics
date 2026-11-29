"""Собирает фрагмент отчёта из разрешённых агрегатов, используя дизайн плагина."""

import argparse
import base64
import hashlib
import html
import json
import re
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
DESIGN = json.loads((ASSETS / "lending-design.json").read_text(encoding="utf-8"))
TEMPLATE = (
    (ASSETS / "lending-charts.html")
    .read_text(encoding="utf-8")
    .replace(
        "{{presentation}}",
        (ASSETS / "chart-presentation.js").read_text(encoding="utf-8"),
    )
)


def apply_colors(key, chart, palette, grouped):
    actual, scheduled = palette["actual"], palette["scheduled"]
    rows, spec = chart["rows"], chart["spec"]
    if spec["type"] == "line":
        spec["colors"] = {"Заключено": actual, "Прогноз": scheduled}
    elif spec["type"] == "bar" and grouped:
        chart["columns"] = [spec["x"], "Заключено", "Назначено"]
        chart["rows"] = [[r[0], r[3], r[4]] for r in rows]
        spec.update(y=["Заключено", "Назначено"], showLegend=True)
        spec["colors"] = {"Заключено": actual, "Назначено": scheduled}
    elif spec["type"] == "bar":
        # Accept blocks produced by earlier skill versions as well.
        for row in rows:
            fact, plan = row[3:]
            row[1] = float(Decimal(str(fact or 0)) + Decimal(str(plan or 0)))
        spec["colors"] = {
            r[0]: scheduled if r[4] and not r[3] else actual for r in rows
        }
    elif key.startswith("channel-"):
        spec["colors"] = {name: palette["channels"][name] for name, _ in rows}
    elif key == "broker-amount":
        colors = iter(palette["brokerRank"])
        fixed = {
            "Другие брокеры": palette["otherBrokers"],
            "Без названия": palette["unnamed"],
        }
        spec["colors"] = {
            name: fixed[name] if name in fixed else next(colors) for name, _ in rows
        }
    else:
        colors = palette["spaSource"][1:]
        names = sorted(name for name, _ in rows if name != "Банки.ру")
        spec["colors"] = {name: colors[i % len(colors)] for i, name in enumerate(names)}
        if any(name == "Банки.ру" for name, _ in rows):
            spec["colors"]["Банки.ру"] = palette["spaSource"][0]


def configure_heatmap(chart):
    rows, spec = chart["rows"], chart["spec"]
    measure = chart["columns"].index(spec["value"])
    totals = {}
    coordinates = set()
    maximum = 0
    for row in rows:
        period, broker = row[:2]
        if (period, broker) in coordinates:
            raise ValueError("Повтор ячейки брокер × период")
        coordinates.add((period, broker))
        value = row[measure]
        totals.setdefault(broker, 0)
        if value is not None:
            totals[broker] += value
            maximum = max(maximum, value)
    spec["xOrder"] = list(dict.fromkeys(row[0] for row in rows))
    if len(spec["xOrder"]) > 2000:
        raise ValueError("Укрупни интервалы тепловой карты")
    spec["yOrder"] = sorted(totals, key=lambda broker: (-totals[broker], broker))
    spec["colorDomain"] = [0, maximum or 1]


def render(data, requested=(), *, offline=False):
    if data["design"] != DESIGN["version"]:
        raise ValueError("Неизвестная версия дизайна")
    palette = {**DESIGN["colors"], **data.get("series_colors", {})}
    blocks = data["blocks"]
    unknown = (set(blocks) | set(requested)) - DESIGN["blocks"].keys()
    if unknown or set(requested) - blocks.keys():
        raise ValueError("Запрошен неизвестный или отсутствующий блок")
    keys = [
        k for k in DESIGN["blocks"] if k in blocks and (not requested or k in requested)
    ]
    if not keys:
        raise ValueError("В выборке нет блоков")
    seed = json.dumps([data["period"], keys], ensure_ascii=False)
    root = "lending-" + hashlib.sha256(seed.encode()).hexdigest()[:12]
    panels, charts = [], []
    for key in keys:
        item = blocks[key]
        chart = deepcopy(DESIGN["blocks"][key])
        if "{month}" in chart["title"]:
            chart["title"] = chart["title"].format(month=data["month"])
        chart.update(id=f"{root}-{key}", showHeader=False, rows=item["rows"])
        if any(len(r) != len(chart["columns"]) for r in chart["rows"]):
            raise ValueError(f"Проверь поля строк для {key}")
        caption = " · ".join(filter(None, [data["period"], item.get("description")]))
        chart["description"] = caption
        heatmap = chart["spec"]["type"] == "heatmap"
        if heatmap:
            configure_heatmap(chart)
        else:
            grouped = data.get("saved_panel", False) and (
                key.startswith("monthly-")
                or (
                    chart["spec"]["type"] == "bar"
                    and any(r[3] and r[4] for r in chart["rows"])
                )
            )
            apply_colors(key, chart, palette, grouped)
        positive = chart["rows"] and (
            chart["spec"]["type"] != "pie" or any(r[1] > 0 for r in chart["rows"])
        )
        slot = ""
        table = ""
        if positive:
            charts.append(chart)
            slot = f'<div data-viz-container id="{chart["id"]}"></div>'
        if positive and offline:
            from static_charts import data_table, label, static_chart

            if heatmap:
                table = data_table(
                    chart["columns"],
                    [
                        [str(row[0]), str(row[1]), label(row[2]), label(row[3], 0)]
                        for row in chart["rows"]
                    ],
                )
                graph = "<p>Значения карты приведены в таблице под итогом.</p>"
            else:
                graph, table = static_chart(chart, palette)
            slot = (
                f'<div class="chart-preview" data-preview-for="{chart["id"]}">'
                + graph
                + "</div>"
                + slot
            )
        elif positive and item.get("preview_png"):
            image = base64.b64decode(item["preview_png"], validate=True)
            if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Для резервной диаграммы нужен снимок PNG")
            alt = html.escape(chart["title"])
            slot = (
                f'<img class="chart-preview" alt="{alt}" '
                f'src="data:image/png;base64,{item["preview_png"]}">' + slot
            )
        annual_bars = key in {"monthly-count", "monthly-amount"}
        if annual_bars and slot:
            slot = (
                '<div class="annual-plot"><div class="plot-scroll" tabindex="0" role="region" '
                f'aria-label="{html.escape(chart["title"], quote=True)}"><div class="plot-canvas">{slot}</div></div>'
                '<p class="plot-hint">Прокрутите график вправо, чтобы увидеть все месяцы.</p></div>'
            )
        item_class = "report-item annual-bars" if annual_bars else "report-item"
        panels.append(
            f'<section class="{item_class}" data-viz-composition aria-labelledby="{chart["id"]}-heading">'
            f'<header><h2 id="{chart["id"]}-heading"><strong>'
            + html.escape(chart["title"])
            + '</strong></h2><p class="text-small text-muted">'
            + html.escape(caption)
            + "</p></header>"
            + slot
            + '<p class="chart-total"><strong>'
            + html.escape(item["total"])
            + "</strong></p><p>"
            + html.escape(item["note"])
            + "</p>"
            + table
            + "</section>"
        )
    payload = json.dumps(charts, ensure_ascii=False, allow_nan=False).replace(
        "<", "\\u003c"
    )
    fields = {"root": root, "panels": "\n".join(panels), "charts": payload}
    return re.sub(
        r"\{\{(root|panels|charts)\}\}",
        lambda m: fields[m[1]],
        TEMPLATE,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--html", type=Path, help="Отдельный отчёт в правой панели")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--block", action="append", default=[])
    mode.add_argument("--text", choices=["metric", "report"])
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        if args.html and args.text:
            parser.error("--text формирует только текст")
        if args.html:
            from offline_report import chart_document, save_report

            save_report(args.html, chart_document(data, args.block))
        elif args.text:
            if data["design"] != DESIGN["version"]:
                raise ValueError("Неизвестная версия дизайна")
            filename = (
                "metric-answer.md" if args.text == "metric" else "lending-report.md"
            )
            text_template = (ASSETS / filename).read_text(encoding="utf-8")
            print(text_template.format_map(data), end="")
        else:
            print(render(data, args.block))
    except (ValueError, KeyError, TypeError, StopIteration) as error:
        sys.exit(f"Проверь входные данные шаблона: {error}")
