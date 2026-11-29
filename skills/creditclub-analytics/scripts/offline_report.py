"""Standalone presentation of the approved lending report sections in Claude."""

import os
import tempfile
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from native_visualize import VENDOR, import_map
from render_charts import ASSETS, render

MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
try:
    ZONE = ZoneInfo("Asia/Yekaterinburg")
except ZoneInfoNotFoundError:
    # Standalone Windows installations may omit the IANA database.
    ZONE = timezone(timedelta(hours=5))


def period_label(period):
    start, end = (date.fromisoformat(period[key]) for key in ("from", "to"))
    if start == end:
        return f"{end.day} {MONTHS[end.month - 1]} {end.year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {MONTHS[end.month - 1]} {end.year}"
    return f"{start:%d.%m.%Y} – {end:%d.%m.%Y}"


def number(value, divisor):
    return f"{Decimal(value) / divisor:,.2f}".replace(",", " ").replace(".", ",")


def amount(totals):
    return number(totals["amount"], 1_000_000)


def counted(count, forms=("договор", "договора", "договоров")):
    ending = forms[2]
    if count % 10 == 1 and count % 100 != 11:
        ending = forms[0]
    elif 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        ending = forms[1]
    return f"{count:,} {ending}".replace(",", " ")


def format_change(delta, before, field):
    if not before:
        return (
            str(abs(int(delta))) + " шт."
            if field == "count"
            else number(abs(delta), 1_000_000) + " млн ₽"
        )
    return number(abs(delta) * 100, before) + "%"


def metric(title, totals, aside=""):
    value = "Нет данных" if totals is None else f"{amount(totals)} <small>млн ₽</small>"
    detail = aside if totals is None else counted(totals["count"])
    return (
        f'<div class="card viz-stat metric"><dt>{title}</dt><dd class="viz-stat-value">{value}</dd>'
        f'<dd class="metric-detail">{detail}</dd></div>'
    )


def period_summary(section, open_period):
    items = [metric("Заключено", section["contracts"])]
    if open_period:
        items.append(
            metric("Назначено", section["scheduled"], "Сведения о встречах недоступны")
        )
        items.append(
            metric("Прогноз", section["forecast"], "Сведения о встречах недоступны")
        )
    cards = '<dl class="viz-grid metrics">' + "".join(items) + "</dl>"
    if open_period and section["forecast"] is not None:
        cards += '<p class="condition">Прогноз на конец периода, если все назначенные сделки состоятся.</p>'
    rows = []
    comparison = section.get("comparison")
    if comparison:
        current, previous = comparison
        pairs = []
        for item in (current, previous):
            pairs.append(
                f'{period_label(item)} · {counted(item["count"])} на {amount(item)} млн ₽'
            )
        differences = []
        for field, title in (("count", "Количество"), ("amount", "Сумма")):
            before = Decimal(previous[field])
            delta = Decimal(current[field]) - before
            sign = "+" if delta > 0 else "−" if delta < 0 else ""
            differences.append(f"{title} {sign}{format_change(delta, before, field)}")
        pairs.append(" · ".join(differences))
        rows.append(
            "<div><dt>Сопоставимые периоды</dt><dd>"
            + "<br>".join(pairs)
            + "</dd></div>"
        )
    transfers = section.get("transfers")
    if transfers is not None:
        rows.append(
            f'<div><dt>Фактически перечислено</dt><dd>{amount(transfers)} млн ₽ · {counted(transfers["count"], ("заём", "займа", "займов"))}</dd></div>'
        )
    return cards + ('<dl class="context">' + "".join(rows) + "</dl>" if rows else "")


def pipeline_footer(report, show_cutoff=False):
    if "pipeline" not in report:
        return ""
    pipeline = report["pipeline"]
    text = "Сведения о назначениях недоступны."
    if report.get("plan_state") == "historical_plan_unavailable":
        text = "Для закрытого периода сведения о назначениях не сохранялись."
    if pipeline is not None:
        text = f'{counted(pipeline["count"], ("заявка", "заявки", "заявок"))} · {amount(pipeline)} млн ₽'
    stamp = cutoff_stamp(report["as_of"]) if show_cutoff else ""
    return f'<section id="pipeline" class="pipeline"><h2>Согласованные заявки без даты встречи</h2><p>{text}</p>{stamp}</section>'


def save_report(path, content):
    path = path.expanduser().absolute()
    # A panel can reread the file while the user requests another slice.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as draft:
        temp = Path(draft.name)
    try:
        temp.write_text(content, encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def shell(title, stamp, body):
    theme = (VENDOR / "visualize.css").read_text(encoding="utf-8")
    layout = (ASSETS / "offline-report.css").read_text(encoding="utf-8")
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline' data:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'\">"
        f"<title>{escape(title)} · Credit.Club Analytics</title><style>{theme}\n{layout}</style>"
        + import_map()
        + "</head><body><main>"
        '<header class="masthead"><div class="brand"><strong>Credit.Club</strong><span>Управленческая отчётность</span></div>'
        f'<div class="mast-row"><h1>{escape(title)}</h1>{stamp}</div></header>'
        + body
        + "</main></body></html>"
    )


def cutoff_stamp(value):
    at = datetime.fromisoformat(value).astimezone(ZONE)
    stamp = f"{at.day} {MONTHS[at.month - 1]} {at.year} · {at:%H:%M}"
    return (
        f'<div class="stamp"><span>Срез данных · Екатеринбург</span> '
        f'<time datetime="{escape(at.isoformat())}">{stamp}</time></div>'
    )


def chart_document(data, blocks):
    return shell(
        "Кредитование",
        cutoff_stamp(data["as_of"]),
        '<div class="period">' + render(data, blocks, offline=True) + "</div>",
    )


def period_kind(period):
    start, end = (date.fromisoformat(period[key]) for key in ("from", "to"))
    if start == date(start.year, 1, 1) and end == date(start.year, 12, 31):
        return "Год"
    if start.day == 1 and end == start.replace(
        day=monthrange(start.year, start.month)[1]
    ):
        return "Месяц"
    if start.weekday() == 0 and end - start == timedelta(days=6):
        return "Неделя"
    return "Период"


def select_period(views):
    # Radio controls also switch panels in offline viewers with scripts disabled.
    controls, panels, rules = [], [], []
    for index, (label, body) in enumerate(views):
        key = f"show-period-{index}"
        panel = f"period-{index}"
        checked = " checked" if index == 0 else ""
        controls.append(
            f'<input class="period-choice" type="radio" name="report-period" id="{key}" aria-controls="{panel}"{checked}>'
            f'<label class="btn" id="{key}-label" for="{key}">{escape(label)}</label>'
        )
        panels.append(
            f'<section class="period" id="{panel}" data-switch="{key}" aria-labelledby="{key}-label">{body}</section>'
        )
        rules.append(f"#{key}:checked ~ #{panel} {{ display: block; }}")
    return (
        "<style>" + "".join(rules) + '</style><fieldset class="period-workspace">'
        '<legend class="sr-only">Период отчёта</legend>'
        + "".join(controls + panels)
        + "</fieldset>"
    )


def document(report, periods, blocks, *, full, missing_year):
    views = []
    multiple = len(periods) > 1
    for as_of, section, data in periods:
        period = section["period"]
        kind = period_kind(period)
        label = period_label(period) if kind == "Период" else kind
        heading = {
            "Неделя": "За неделю",
            "Месяц": "За месяц",
            "Год": "За год",
            "Период": "За период",
        }[kind]
        end = date.fromisoformat(period["to"])
        cutoff = datetime.fromisoformat(as_of).astimezone(ZONE).date()
        intro = "" if blocks else period_summary(section, end >= cutoff)
        stamp = cutoff_stamp(as_of) if multiple else ""
        body = (
            f'<header class="section-head"><h2>{heading}</h2><p>{period_label(period)}</p>{stamp}</header>'
            + intro
            + render(data, blocks, offline=True)
        )
        views.append((label, body))
    if missing_year:
        year = datetime.fromisoformat(report["as_of"]).astimezone(ZONE).year
        views.append(
            (
                "Год",
                f'<header class="section-head"><h2>За год</h2><p>{year}</p></header>'
                "<p>Данные за год не получены. Запросите годовой отчёт в чате.</p>",
            )
        )
    body = (
        select_period(views)
        if multiple
        else '<section class="period">' + views[0][1] + "</section>"
    )
    if full:
        body += pipeline_footer(report, show_cutoff=multiple)
    return shell(
        report.get("name", "Кредитование"),
        "" if multiple else cutoff_stamp(report["as_of"]),
        body,
    )
