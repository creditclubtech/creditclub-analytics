"""Inline SVG and accessible data tables for offline lending reports."""

from html import escape
from math import ceil, cos, floor, log10, pi, sin


def label(value, digits=2, trim=True):
    if value is None:
        return "—"
    result = f"{value:,.{digits}f}"
    if trim and digits:
        result = result.rstrip("0").rstrip(".")
    return result.replace(",", " ").replace(".", ",")


def text(x, y, value, anchor="middle", style="axis"):
    return f'<text class="{style}" x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}">{escape(str(value))}</text>'


def drawing(chart, parts, width, height):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(chart["title"], quote=True)}">'
        + "".join(parts)
        + "</svg>"
    )


def swatch(color):
    return f'<i class="swatch" style="background:{color}" aria-hidden="true"></i>'


def data_table(headers, rows):
    head = "".join(f'<th scope="col">{escape(v)}</th>' for v in headers)
    body = []
    for name, *values in rows:
        cells = "".join(f"<td>{escape(value)}</td>" for value in values)
        body.append(f'<tr><th scope="row">{escape(name)}</th>{cells}</tr>')
    return (
        '<details class="values"><summary>Данные таблицей</summary><div class="table-scroll">'
        "<table><thead><tr>"
        + head
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table></div></details>"
    )


def pie(chart):
    rows = chart["rows"]
    total = sum(value for _, value in rows)
    colors = chart["spec"]["colors"]
    digits = chart["spec"].get("valueDecimals", 0)
    positive = sum(value > 0 for _, value in rows)
    parts, legend, table = [], [], []
    labels = []
    angle = -pi / 2
    for name, value in rows:
        share = value / total
        formatted = label(value, digits, trim=False)
        percent = label(share * 100, 1) + "%"
        tooltip = f"<title>{escape(name)} · {formatted} · {percent}</title>"
        if value > 0:
            end = angle + 2 * pi * share
            if positive == 1:
                parts.append(
                    f'<circle cx="84" cy="84" r="78" fill="{colors[name]}">{tooltip}</circle>'
                )
            else:
                x, y = 84 + 78 * cos(angle), 84 + 78 * sin(angle)
                u, v = 84 + 78 * cos(end), 84 + 78 * sin(end)
                path = f"M84 84 L{x:.3f} {y:.3f} A78 78 0 {int(share > 0.5)} 1 {u:.3f} {v:.3f} Z"
                parts.append(
                    f'<path fill="{colors[name]}" d="{path}" stroke="white" stroke-width="1.25">{tooltip}</path>'
                )
            if share >= 0.18:
                direction = (angle + end) / 2
                radius = 0 if positive == 1 else 48
                style = "pie-light" if colors[name] == "#3068C6" else "pie-dark"
                labels.append(
                    text(
                        84 + radius * cos(direction),
                        88 + radius * sin(direction),
                        percent,
                        style=style,
                    )
                )
            angle = end
        legend.append(
            f"<li>{swatch(colors[name])}<span>{escape(name)}</span><b>{formatted}</b><small>{percent}</small></li>"
        )
        table.append([name, formatted, percent])
    return (
        '<div class="pie-wrap">'
        + drawing(chart, parts + labels, 168, 168)
        + '<ul class="pie-key">'
        + "".join(legend)
        + "</ul></div>",
        data_table([*chart["columns"], "Доля"], table),
    )


def axis_scale(maximum, integer):
    if maximum <= 0:
        return (2, 1) if integer else (2, 0.5)
    order = 10 ** floor(log10(maximum / 4))
    unit = next(n for n in (1, 2, 2.5, 5, 10) if n * order >= maximum / 4)
    tick = unit * order
    if integer:
        tick = max(1, ceil(tick))
    return ceil(maximum / tick), tick


def cartesian(chart, palette):
    rows, columns, spec = chart["rows"], chart["columns"], chart["spec"]
    line = spec["type"] == "line"
    split = isinstance(spec["y"], list)
    keys = spec["y"] if split else ["Заключено", "Назначено"]
    indexes = [columns.index(key) for key in keys]
    unit = "шт." if spec["valueDecimals"] == 0 else "млн ₽"
    digits = spec["valueDecimals"]
    maximum = max(
        (row[i] for row in rows for i in indexes if row[i] is not None), default=0
    )
    if not line and not split:
        maximum = max((r[1] for r in rows), default=0)
    ticks, tick = axis_scale(maximum, digits == 0)
    top = ticks * tick
    annual = columns[0] == "Месяц" and not line
    plot_width = 768 if annual else 444
    base, height, left, right = 158, 128, 46, plot_width - 12
    step = (right - left) / len(rows)
    xs = [left + (n + 0.5) * step for n in range(len(rows))]
    parts, targets, table = [], [], []
    for n in range(ticks + 1):
        value = tick * n
        y = base - height * n / ticks
        parts.extend(
            [
                f'<path class="gridline" d="M{left} {y:.2f}H{right}"/>',
                text(left - 8, y + 4, label(value), "end"),
            ]
        )
    label_positions = (
        {round(n * (len(rows) - 1) / 5) for n in range(6)}
        if len(rows) > 8 and not annual
        else set(range(len(rows)))
    )
    for n in sorted(label_positions):
        parts.append(text(xs[n], 181, rows[n][0][:5]))
    legend = []
    for k, (name, index) in enumerate(zip(keys, indexes)):
        planned = k == 1
        color = palette["scheduled" if planned else "actual"]
        if not any(row[index] is not None for row in rows):
            continue
        if not split and planned and not any(row[index] for row in rows):
            continue
        legend.append(
            f'<li class="{"planned" if planned else "actual"}">{swatch(color)}{escape(name)}</li>'
        )
        previous = None
        for n, row in enumerate(rows):
            value = row[index]
            if value is None:
                previous = None
                continue
            x, y = xs[n], base - height * value / top
            if line:
                if previous:
                    a, b = previous
                    style = "forecast" if planned else "fact"
                    parts.append(
                        f'<path class="{style}" d="M{a:.2f} {b:.2f}L{x:.2f} {y:.2f}"/>'
                    )
                if (
                    len(rows) <= 8
                    or previous is None
                    or n == len(rows) - 1
                    or rows[n + 1][index] is None
                ):
                    parts.append(
                        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.8" fill="{color}" stroke="{("#657e9c" if planned else color)}"/>'
                    )
                previous = x, y
            elif value:
                actual, scheduled = (row[i] or 0 for i in indexes)
                lower = actual if planned and not split else 0
                y = base - height * (lower + value) / top
                bar_height = height * value / top
                pair = split and actual and scheduled
                width = step * (0.38 if pair else 0.52)
                center = x + ((k - 0.5) * (width + step * 0.07) if pair else 0)
                radius = min(8, width / 2, bar_height / 2)
                parts.append(
                    f'<rect x="{center-width/2:.2f}" y="{y:.2f}" width="{width:.2f}" height="{bar_height:.2f}" rx="{radius:.2f}" fill="{color}"/>'
                )
                if (split or planned or not scheduled) and (annual or len(rows) <= 8):
                    parts.append(
                        text(
                            center,
                            y - 6,
                            label(value if split else row[1], digits),
                            style="bar-value planned" if planned else "bar-value",
                        )
                    )
    for n, row in enumerate(rows):
        x = xs[n]
        values = [label(row[i], digits, trim=False) for i in indexes]
        table.append(
            [row[0], *values]
            if line or split
            else [row[0], *values, label(row[1], digits, trim=False)]
        )
        # The readout is contained within the plot, including at both ends.
        box_x = min(max(x - 72, 1), plot_width - 150)
        highest = max((row[i] for i in indexes if row[i] is not None), default=0)
        box_y = 95 if highest > top * 0.50 else 3
        tip = [
            f'<rect x="{box_x:.1f}" y="{box_y}" width="145" height="58" rx="6"/>',
            text(box_x + 8, box_y + 14, row[0], "start", "tip-date"),
        ]
        for j, (key, value) in enumerate(zip(keys, values)):
            tip.append(
                text(
                    box_x + 8,
                    box_y + 31 + j * 15,
                    f"{key}  {value}",
                    "start",
                    "tip-text",
                )
            )
        targets.append(
            f'<g class="probe"><rect class="hit" x="{x-step/2:.2f}" y="18" width="{step:.2f}" height="143"/>'
            f'<g class="readout"><path d="M{x:.2f} 18V{base}"/>'
            + "".join(tip)
            + "</g></g>"
        )
    return (
        drawing(chart, parts + targets, plot_width, 190)
        + '<ul class="line-key">'
        + "".join(legend)
        + "</ul>",
        data_table(
            [
                columns[0],
                *(f"{k}, {unit}" for k in keys),
                *([] if line or split else [f"Итого, {unit}"]),
            ],
            table,
        ),
    )


def static_chart(chart, palette):
    if chart["spec"]["type"] == "pie":
        return pie(chart)
    if chart["spec"]["type"] in {"line", "bar"}:
        return cartesian(chart, palette)
    raise ValueError("Этот тип диаграммы не входит в стандартную сводку")
