"""Build a self-contained, private page from one authenticated welcome response."""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path

from offline_report import ZONE, save_report

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "welcome"
ICONS = json.loads((ASSETS / "icons.json").read_text(encoding="utf-8"))
FAILED_GUIDE = "Инструкция временно недоступна. Попробуйте открыть её позже."
CHOOSE = "Укажите в чате каталог «Сотрудники» или «Акционеры»."
DOMAINS = {"shareholders": "Акционеры", "employees": "Сотрудники"}
GROUPS = {
    "common": "Общие отчёты",
    "mine": "Мои отчёты",
    "shared_with_me": "Со мной поделились",
}
MISSING = "Описание пока не заполнено"
FAILURE = "Не удалось обновить каталог. Повторите запрос в чате."


def compact(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def report_count(n):
    if 11 <= n % 100 <= 14:
        word = "отчётов"
    elif n % 10 == 1:
        word = "отчёт"
    elif 2 <= n % 10 <= 4:
        word = "отчёта"
    else:
        word = "отчётов"
    return f"{n} {word}"


def cards(catalog, groups):
    """Вход — один полный ответ каталога. Между пользователями данные не объединяем."""
    domain = catalog["domain"]
    if domain not in DOMAINS or not all(
        isinstance(catalog.get(k), list) for k in GROUPS
    ):
        raise ValueError("Invalid catalog")
    rows = {}
    # Персональные назначения имеют приоритет при повторе общей публикации.
    for group in ("mine", "shared_with_me", "common"):
        for card in catalog[group]:
            if not (
                (card["domain"] == domain and card["origin"] == "user")
                or (card["domain"] is None and card["origin"] == "credit_club")
            ):
                continue
            if card["role"] not in ("reader", "owner") or not compact(card["name"]):
                raise ValueError("Invalid card")
            if not compact(card["report_id"]) or not isinstance(card["version"], int):
                raise ValueError("Invalid card identity")
            rows.setdefault(card["report_id"], (group, card))
    return sorted(
        rows.values(),
        key=lambda row: (groups.index(row[0]), row[1]["origin"] != "credit_club"),
    )


def render_catalog(catalog, style, stamp):
    if sorted(style["groups"]) != sorted(GROUPS) or style["columns"] not in (1, 2):
        raise ValueError("Unsupported catalog layout")
    grid = "single" if style["columns"] == 1 else "pair"
    domain = DOMAINS[catalog["domain"]]
    records = cards(catalog, style["groups"])
    names = Counter(compact(card["name"]).casefold() for _, card in records)
    result = [
        '<div class="catalog-head">',
        f"<h2>{domain} <span>· {report_count(len(records))}</span></h2>",
        f'<time datetime="{stamp.isoformat(timespec="minutes")}" title="Время обновления каталога">Обновлено {stamp:%d.%m.%Y в %H:%M}</time>',
        "</div>",
    ]
    if not records:
        return "\n".join(
            result + [f'<p class="card empty">{escape(style["empty"])}</p>']
        )
    result.append(f'<div class="viz-grid prompt-grid {grid}">')
    for index, (group, card) in enumerate(records):
        official = card["origin"] == "credit_club"
        name = compact(card["name"])
        label = "От Credit.Club" if official else GROUPS[group]
        phrase = style["prompt"].replace("{name}", name)
        if names[name.casefold()] > 1:
            author = "Credit.Club" if official else compact(card["author_name"])
            if not official:
                label += " · " + author
            phrase += f" из каталога «{domain}», автор {author}"
        description = card["description"].strip() or MISSING
        icon = style["icons"][group]
        if icon not in ("bars", "pie", "curve"):
            raise ValueError("Unsupported icon")
        result.append(
            f"""<button type="button" class="copy card tile" data-group="{group}" title="{escape(phrase)}" aria-label="Скопировать запрос «{escape(phrase)}»" aria-describedby="description-{index}">
  <span class="phrase sr-only">{escape(phrase)}</span>
  <span class="tile-top"><svg class="picture" viewBox="0 0 104 54" aria-hidden="true" focusable="false"><use href="#catalog-{icon}"/></svg>
    <span class="catalog-group">{escape(label)}</span></span>
  <span class="tile-text"><span class="label">{escape(name)}</span>
    <span id="description-{index}" class="caption">{escape(description)}</span></span>
  <span class="tool"><svg aria-hidden="true" class="icon no" viewBox="0 0 24 24"><use href="#catalog-copy"/></svg><svg aria-hidden="true" class="icon yes" viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg></span>
</button>"""
        )
    result.extend(["</div>", f'<p class="hint">{escape(style["hint"])}</p>'])
    return "\n".join(result)


def example(prompt, style="sample", label=None):
    text = escape(prompt)
    suffix = f'<span class="label">{escape(label)}</span>' if label else ""
    return (
        f'<div class="example"><button type="button" class="copy {style}" aria-label="Скопировать запрос «{text}»">'
        f'<span class="phrase{" sr-only" if label else ""}">{text}</span>{suffix}{ICONS["copy"]}</button></div>'
    )


def lesson(title, icon, body, first=False):
    starter = ' id="starter"' if first else ""
    return (
        f'<details class="expander"{" open" if first else ""}><summary>{ICONS[icon]}{escape(title)}{ICONS["toggle"]}</summary>'
        f'<div class="lesson"{starter}>{body}</div></details>'
    )


def render_guide(guide):
    if not guide or not guide["steps"]:
        return f'<p class="caption">{FAILED_GUIDE}</p>'
    steps = []
    for i, step in enumerate(guide["steps"], 1):
        note = escape(step["note"])
        if step.get("catalog_link"):
            text = escape(step["catalog_link"])
            note = note.replace(
                text,
                f'<a class="link" id="starter-catalog" href="#reports">{text}</a>',
                1,
            )
        steps.append(
            f'<li><div class="step-title"><span class="number" aria-hidden="true">{i}</span>{escape(step["title"])}</div>'
            f'<p class="step-note">{note}</p>{example(step["example"])}</li>'
        )
    body = (
        f'<p class="starter-intro">{escape(guide["intro"])}</p>'
        f'<ol class="steps" id="first-steps" aria-label="Пример диалога">{"".join(steps)}</ol>'
        f'<p class="hint copy-note">{escape(guide["hint"])}</p>'
        f'<div class="starter-return"><p>{escape(guide["again"])}</p>{example(guide["again_example"], "btn")}</div>'
        + ICONS["arrows"]
    )
    result = [lesson(guide["title"], "start", body, True)]
    for topic in guide["topics"]:
        if topic["icon"] not in (
            "find",
            "date",
            "format",
            "refresh",
            "save",
            "share",
            "history",
            "help",
        ):
            raise ValueError("Unsupported guide icon")
        paragraphs = "".join(f"<p>{escape(p)}</p>" for p in topic["paragraphs"])
        result.append(
            lesson(
                topic["title"],
                topic["icon"],
                paragraphs + "".join(example(p, "btn") for p in topic["examples"]),
            )
        )
    url = guide["documentation"]
    if not re.fullmatch(
        r"https://github\.com/creditclubtech/creditclub-analytics/(blob|tree)/[a-zA-Z0-9._/-]+(#[^/\s]+)?",
        url,
    ):
        raise ValueError("Unsupported documentation link")
    result.append(
        f'<div class="bottom">{example(guide["rules"], "btn", "Правила работы")}'
        f'<a class="btn" href="{escape(url)}" target="_blank" rel="noopener noreferrer">Документация</a></div>'
    )
    return "".join(result)


def render_news(news, changes, choose):
    result = [
        f'<div class="card release">{ICONS["release"]}<div><h2>{escape(n["title"])}</h2><p>{escape(n["text"])}</p></div></div>'
        for n in news
    ]
    result.append(
        '<details open class="expander changes"><summary>Мои изменения'
        + ICONS["toggle"]
        + "</summary>"
    )
    if not changes:
        message = (
            CHOOSE if choose else "История временно недоступна. Повторите запрос позже."
        )
    elif changes["first"]:
        message = "При первом просмотре запоминаем доступные отчёты. Здесь появятся изменения доступа."
    elif changes["pending"]:
        message = ""
    else:
        message = "Новых изменений доступа нет."
    if message:
        result.append(f'<p class="caption">{message}</p>')
    phrases = {
        "added": "Открыт доступ",
        "restored": "Доступ возвращён",
        "removed": "Доступ закрыт",
    }
    if changes:
        for key in ("pending", "history"):
            if not changes[key]:
                continue
            if key == "history":
                result.append("<h3>Ранее</h3>")
            result.append('<ul class="events">')
            for event in changes[key]:
                name = (
                    "Отчёт"
                    if event["kind"] == "removed"
                    else escape(event.get("name") or "Отчёт")
                )
                date = (
                    datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
                    .astimezone(ZONE)
                    .strftime("%d.%m.%Y · ")
                    if event.get("at")
                    else ""
                )
                result.append(
                    f'<li>{date}{name}<span class="event-type">{phrases[event["kind"]]}</span></li>'
                )
            result.append("</ul>")
        if not changes.get("snapshot") and (changes["first"] or changes["pending"]):
            result.append(example("Что нового в Credit.Club Analytics?", "btn"))
    return "".join(result) + "</details>"


def render(page, section="reports", greeting=None):
    layout = page["layout"]
    order = [t["id"] for t in layout["tabs"]]
    if layout["schema_version"] != 1 or sorted(order) != ["guide", "news", "reports"]:
        raise ValueError("Unsupported welcome interface")
    stamp = datetime.fromisoformat(page["as_of"].replace("Z", "+00:00")).astimezone(
        ZONE
    )
    choose = page["domain_required"]
    unavailable = (ValueError, TypeError, KeyError, AttributeError, IndexError)
    try:
        catalog = ICONS["catalog"] + render_catalog(
            page["catalog"], layout["catalog"], stamp
        )
    except unavailable:
        catalog = f'<p class="caption">{CHOOSE if choose else FAILURE}</p>'
    try:
        guide = render_guide(layout["guide"])
    except unavailable:
        guide = render_guide(None)
    try:
        news = render_news(layout["news"], page.get("changes"), choose)
    except unavailable:
        news = render_news([], None, choose)
    parts = {"reports": catalog, "news": news, "guide": guide}
    tabs = []
    articles = []
    for tab in layout["tabs"]:
        key = tab["id"]
        label = escape(tab["label"])
        tabs.append(f'<a class="btn" href="#{key}">{label}</a>')
        articles.append(
            f'<article class="{key} period" id="{key}" aria-label="{label}">{parts[key]}</article>'
        )
    css = "\n".join(
        style.read_text(encoding="utf-8")
        for style in (
            ASSETS.parent / "visualize" / "visualize.css",
            ASSETS.parent / "offline-report.css",
            ASSETS / "welcome.css",
        )
    )
    script = (ASSETS / "welcome.js").read_text(encoding="utf-8")
    target = section if section in parts else order[0]
    intro = ""
    if greeting in ("greeting", "returning"):
        title = layout["title"] if greeting == "greeting" else layout["returning"]
        intro = f'<div class="mast-row" id="intro"><h1>{escape(title)}</h1><p class="caption">{escape(layout["overview"])}</p></div>'
    return f"""<!doctype html>
<html lang="ru" data-section="{target}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>Credit.Club Analytics</title><style>{css}</style>
<noscript><style>.tool,.hint{{display:none}}.phrase{{position:static;width:auto;height:auto;clip:auto;white-space:normal}}.copy{{user-select:text}}.copy:not(.tile) .label{{display:none}}</style></noscript></head>
<body><main><header class="masthead"><div class="top">
<div class="brand"><strong>Credit.Club</strong><span>Analytics</span></div></div></header>
<div id="welcome">{intro}<nav class="links" aria-label="Разделы">{"".join(tabs)}</nav></div>
<div id="content">{"".join(articles)}</div>
<div id="copy-response"><p id="feedback" role="status" aria-live="polite"></p><textarea id="manual" rows="2" class="manual" aria-label="Текст для копирования" readonly hidden></textarea></div>
</main><script>{script}</script></body></html>"""


def present(page, path, section="reports", greeting=None):
    html = render(page, section, greeting)
    layout = page["layout"]
    save_report(path, html)
    links = [
        dict(label=t["label"], path=str(path.absolute()) + "#" + t["id"])
        for t in layout["tabs"]
    ]
    return dict(
        links=links,
        greeting=layout[greeting] if greeting else None,
        message=layout["message"] if greeting else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--section", choices=["reports", "guide", "news"], default="reports"
    )
    parser.add_argument("--login", choices=["greeting", "returning"])
    args = parser.parse_args()
    print(
        json.dumps(
            present(json.load(sys.stdin), args.output, args.section, args.login),
            ensure_ascii=False,
        )
    )
