"""Преобразуй structuredContent отчёта в стандартные блоки оформления."""

import argparse
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from offline_report import MONTHS, ZONE, document, period_kind, save_report
from render_charts import DESIGN, render

MILLION = Decimal(1_000_000)


def scaled(value, measure):
    return int(value) if measure == "count" else float(Decimal(value) / MILLION)


def value_at_sentence_end(value, measure):
    if measure == "count":
        return f"{value} шт."
    return f"{Decimal(value)/MILLION:.2f}".replace(".", ",") + " млн ₽."


def leading_share(rows, name, field, total):
    total = Decimal(total)
    if not rows or not total:
        return ""
    top = max(Decimal(row[field]) for row in rows)
    leaders = [row[name] for row in rows if Decimal(row[field]) == top]
    share = f"{top * 100 / total:.1f}".replace(".", ",")
    if len(leaders) == 1:
        return f"{leaders[0]} — {share}% итога."
    return f'Наибольшие доли у каналов {", ".join(leaders)} — по {share}%.'


def bar_status(fact, plan):
    if fact and plan:
        return "Заключено и назначено"
    return "Назначено" if plan or fact is None else "Заключено"


def months_for_year(section, measure, cutoff, *, include_empty=False):
    labels = "Янв Фев Мар Апр Май Июн Июл Авг Сен Окт Ноя Дек".split()
    year = date.fromisoformat(section["period"]["from"]).year
    sums = [[Decimal(0), Decimal(0)] for _ in labels]
    for row in section["days"]:
        month = date.fromisoformat(row["day"]).month
        for i, status in enumerate(("actual", "scheduled")):
            sums[month - 1][i] += Decimal((row.get(status) or {}).get(measure, 0))
    result = []
    current = cutoff.year, cutoff.month
    for month, (fact, plan) in enumerate(sums, 1):
        position = year, month
        actual = scaled(fact, measure) if position <= current else None
        planned = (
            scaled(plan, measure)
            if section["scheduled"] is not None and position >= current
            else None
        )
        if include_empty or actual is not None or planned is not None:
            result.append(
                [
                    labels[month - 1],
                    scaled(fact + plan, measure),
                    bar_status(actual, planned),
                    actual,
                    planned,
                ]
            )
    return result


def blocks_for(report, section_index, *, cumulative, offline=False):
    section = report["sections"][section_index]
    start, end = (date.fromisoformat(section["period"][k]) for k in ("from", "to"))
    cutoff = datetime.fromisoformat(report["as_of"]).astimezone(ZONE).date()

    def fmt(day):
        return day.strftime("%d.%m.%Y")

    annual = period_kind(section["period"]) == "Год"
    days = {r["day"]: r for r in section["days"]}
    available = section["scheduled"] is not None
    marketing = section.get("issuance_marketing")
    combined = marketing is not None and available
    marketing = marketing if marketing is not None else section
    marketing_total = section["forecast"] if combined else section["contracts"]
    basis = (
        "Заключено и назначено на период."
        if combined
        else "Заключённые договоры за период."
    )
    if not combined and end >= cutoff:
        basis += " Разбивка назначений недоступна."
    blocks = {}
    for measure in ("count", "amount"):
        rows = []
        running = Decimal(0)
        pending = Decimal(0)
        day = start
        while not annual and day <= end:
            row = days.get(day.isoformat(), {})
            actual = Decimal((row.get("actual") or {}).get(measure, 0))
            planned = Decimal((row.get("scheduled") or {}).get(measure, 0))
            display = day.strftime("%d.%m")
            if cumulative:
                running += actual
                pending += planned
                fact = scaled(running, measure) if day <= cutoff else None
                forecast = None
                if available and day >= cutoff:
                    forecast = scaled(
                        running if day == cutoff else running + pending, measure
                    )
                rows.append([display, fact, forecast])
            elif day <= cutoff or available:
                fact = scaled(actual, measure)
                plan = scaled(planned, measure) if available else None
                if offline and day > cutoff:
                    fact = None
                if offline and day < cutoff:
                    plan = None
                rows.append(
                    [
                        display,
                        scaled(actual + planned, measure),
                        bar_status(fact, plan),
                        fact,
                        plan,
                    ]
                )
            day += timedelta(days=1)
        if annual:
            rows = months_for_year(
                section,
                measure,
                cutoff,
                include_empty=bool(report.get("presentation_spec")),
            )
        if (
            not annual
            and cumulative
            and cutoff == end
            and available
            and section["scheduled"]["count"]
        ):
            rows[-1][0] = f"{end:%d.%m} · срез"
            rows.append(
                [f"{end:%d.%m} · прогноз", None, scaled(running + pending, measure)]
            )
        fact = section["contracts"][measure]
        caption = f"Заключено по {fmt(min(cutoff, end))} — {value_at_sentence_end(fact, measure)}"
        forecast = section["forecast"]
        if forecast is not None and end >= cutoff:
            caption += f" Прогноз на {fmt(end)} — {value_at_sentence_end(forecast[measure], measure)}"
        note = (
            "Прогноз учитывает сделки с действующей датой встречи."
            if available
            else "Сведения о назначениях недоступны."
        )
        if offline and report.get("plan_state") == "historical_plan_unavailable":
            note = "Показаны заключённые договоры за закрытый период."
        series = "monthly-" if annual else "cumulative-" if cumulative else "daily-"
        blocks[series + measure] = {
            "rows": rows,
            "total": caption,
            "note": note,
        }
        field = "contracts_count" if measure == "count" else "contract_amount"
        blocks["channel-" + measure] = {
            "rows": [
                [r["channel"], scaled(r[field], measure)] for r in marketing["channels"]
            ],
            "total": "Итого — "
            + value_at_sentence_end(marketing_total[measure], measure),
            "note": " ".join(
                filter(
                    None,
                    [
                        basis,
                        (
                            leading_share(
                                marketing["channels"],
                                "channel",
                                field,
                                marketing_total[measure],
                            )
                            if offline
                            else ""
                        ),
                    ],
                )
            ),
        }
    for key, source, amount_key, count_key in (
        ("broker-amount", "brokers", "amount", "count"),
        ("spa-amount", "spa", "contract_amount", "contracts_count"),
    ):
        values = sorted(marketing[source], key=lambda r: -Decimal(r[amount_key]))
        amount = sum((Decimal(r[amount_key]) for r in values), Decimal(0))
        note = " · ".join(f'{r["source"]} — {r[count_key]} шт.' for r in values)
        blocks[key] = {
            "rows": [[r["source"], scaled(r[amount_key], "amount")] for r in values],
            "total": "Итого — " + value_at_sentence_end(amount, "amount"),
            "note": basis + (" " + note if note else ""),
        }
    return {
        "design": DESIGN["version"],
        "month": MONTHS[start.month - 1],
        "period": fmt(start) + "–" + fmt(end),
        "blocks": blocks,
    }


def html_report(report, indices, cumulative, blocks, year_report=None):
    periods = []
    for i in indices:
        section = report["sections"][i]
        monthly = cumulative or period_kind(section["period"]) == "Месяц"
        data = blocks_for(report, i, cumulative=monthly, offline=True)
        if report.get("presentation_spec"):
            data["saved_panel"] = True
            data["series_colors"] = (
                report["presentation_spec"]
                .get("overrides", {})
                .get("series_colors", {})
            )
        periods.append((report["as_of"], section, data))
    full = not blocks and len(periods) == len(report["sections"])
    dashboard = full and [
        period_kind(section["period"]) for _, section, _ in periods
    ] == ["Неделя", "Месяц"]
    if year_report is not None:
        if not dashboard:
            raise ValueError(
                "Годовой ответ можно добавить только к полной сводке недели и месяца"
            )
        context_keys = ("report_id", "environment", "rules_version")
        if (
            any(
                not report.get(key) or report[key] != year_report.get(key)
                for key in context_keys
            )
            or report.get("snapshot_id")
            or year_report.get("snapshot_id")
        ):
            raise ValueError(
                "Ответы MCP относятся к разным отчётам, режимам, правилам или снимкам"
            )
        (section,) = year_report["sections"]
        cutoff = datetime.fromisoformat(report["as_of"]).astimezone(ZONE).date()
        year_cutoff = (
            datetime.fromisoformat(year_report["as_of"]).astimezone(ZONE).date()
        )
        if (
            section["period"]
            != {"from": f"{cutoff.year}-01-01", "to": f"{cutoff.year}-12-31"}
            or year_cutoff != cutoff
        ):
            raise ValueError("Годовой ответ относится к другому году или дню среза")
        data = blocks_for(year_report, 0, cumulative=False, offline=True)
        periods.append((year_report["as_of"], section, data))
    return document(
        report,
        periods,
        blocks,
        full=full,
        missing_year=dashboard and year_report is None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--section", type=int)
    parser.add_argument(
        "--year-report",
        type=Path,
        help="Отдельный ответ reports_get за календарный год для полной панели",
    )
    parser.add_argument(
        "--html",
        type=Path,
        help="Отчёт с графиками и тезисами для панели Codex и Claude Desktop",
    )
    parser.add_argument("--cumulative", action="store_true")
    parser.add_argument("--block", action="append", default=[])
    args = parser.parse_args()
    report = json.loads(args.input.read_text(encoding="utf-8"))
    if args.year_report and not args.html:
        parser.error("--year-report используется вместе с --html")
    if args.html:
        year_report = (
            json.loads(args.year_report.read_text(encoding="utf-8"))
            if args.year_report
            else None
        )
        indices = (
            range(len(report["sections"])) if args.section is None else [args.section]
        )
        save_report(
            args.html,
            html_report(report, indices, args.cumulative, args.block, year_report),
        )
    elif args.section is None:
        parser.error("Укажите --section или --html")
    else:
        print(
            render(
                blocks_for(report, args.section, cumulative=args.cumulative), args.block
            )
        )
