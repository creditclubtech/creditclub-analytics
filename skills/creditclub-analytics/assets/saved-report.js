"use strict";
const report = JSON.parse(document.getElementById("report").textContent);
const { definition, widgets, selector_values } = report;
const selections = new Map();
const panels = new Map();
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 8 });
const spec = definition.presentation_spec;
const layout = spec?.layout;
const components = new Map((layout?.components || []).map(c => [c.widget_id, c]));
const reportLinks = spec?.links || definition.links || [];
const selectors = spec?.selectors || definition.selectors || [];
const seriesColors = spec?.overrides?.series_colors || {};
const palette = layout ? ["#3068C6", "#69A397", "#CC8295", "#9876B0", "#A0A5A9"] : [
  "#087c81",
  "#4775b8",
  "#a35318",
  "#8264ac",
  "#497545",
  "#b04464",
];
const labels = {
  channel: "Канал",
  source: "Источник",
  day: "День",
  week: "Неделя",
  month: "Месяц",
  issuance_amount: "Выдачи, ₽",
  contract_amount: "Заключено, ₽",
  contracts_count: "Договоры",
  issuance_count: "Выдачи, шт.",
};
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function format(value) {
  return value == null ? "—" : number.format(value);
}
function sum(values) {
  if (values.some((value) => value == null)) return null;
  const decimals = values.map((value) => String(value).split("."));
  const scale = Math.max(
    0,
    ...decimals.map((parts) => (parts[1] || "").length),
  );
  const total = decimals.reduce(
    (n, [whole, frac = ""]) => n + BigInt(whole + frac.padEnd(scale, "0")),
    0n,
  );
  const digits = (total < 0n ? -total : total)
    .toString()
    .padStart(scale + 1, "0");
  return (
    (total < 0n ? "-" : "") +
    (scale ? digits.slice(0, -scale) + "." + digits.slice(-scale) : digits)
  );
}
function rowsFor(widget, series = widgets[widget.id]) {
  const filters = reportLinks.filter(
    (link) => link.target_id === widget.id && selections.has(link.source_id),
  );
  if (!filters.length) return series.rows;
  const matches = (series.linked_rows || series.rows).filter((row) =>
    filters.every((link) => {
      const selected = selections.get(link.source_id)[link.source_field];
      return selected.includes(String(row[link.target_field]));
    }),
  );
  if (!series.linked_rows) return matches;
  const groups = new Map();
  const { group_by, metrics } = widget.query;
  for (const row of matches) {
    const key = JSON.stringify(group_by.map((field) => row[field]));
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups.values()].map((group) =>
    Object.fromEntries([
      ...group_by.map((field) => [field, group[0][field]]),
      ...metrics.map((metric) => [
        metric,
        sum(group.map((row) => row[metric])),
      ]),
    ]),
  );
}
function clearDependents(id, seen = new Set([id])) {
  for (const link of reportLinks.filter((link) => link.source_id === id)) {
    if (seen.has(link.target_id)) continue;
    seen.add(link.target_id);
    selections.delete(link.target_id);
    clearDependents(link.target_id, seen);
  }
}
function selection(widget, row) {
  const links = reportLinks.filter((link) => link.source_id === widget.id);
  return links.length
    ? Object.fromEntries(
        links.map((link) => [
          link.source_field,
          [String(row[link.source_field])],
        ]),
      )
    : null;
}
function mark(node, widget, row) {
  const value = selection(widget, row);
  if (!value) return;
  const pressed =
    JSON.stringify(value) === JSON.stringify(selections.get(widget.id));
  node.setAttribute("role", "button");
  node.tabIndex = 0;
  node.setAttribute("aria-pressed", String(pressed));
  function choose() {
    clearDependents(widget.id);
    if (pressed) selections.delete(widget.id);
    else selections.set(widget.id, value);
    draw();
  }
  node.addEventListener("click", choose);
  node.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      choose();
    }
  });
}
function table(widget, rows, heat = false, interactive = true) {
  const node = el("table");
  const columns = [...widget.query.group_by, ...widget.query.metrics];
  const header = node.createTHead().insertRow();
  columns.forEach((key) => header.append(el("th", labels[key] || key)));
  const body = node.createTBody();
  const max = Math.max(
    1,
    ...rows.map((row) => Number(row[widget.query.metrics[0]])),
  );
  for (const row of rows) {
    const tr = body.insertRow();
    for (const key of columns) {
      const numeric = widget.query.metrics.includes(key);
      const td = tr.insertCell();
      td.textContent = numeric ? format(row[key]) : row[key];
      if (heat && numeric && row[key] != null)
        td.style.background =
          "rgba(8,124,129," +
          Math.min(0.45, 0.08 + (0.37 * Number(row[key])) / max) +
          ")";
    }
    if (interactive) mark(tr, widget, row);
  }
  return node;
}
function chart(widget, rows) {
  const { metrics, group_by } = widget.query;
  const metric = metrics[0],
    kind = widget.kind;
  if (kind === "table" || kind === "heatmap")
    return table(widget, rows, kind === "heatmap");
  const box = el("div");
  if (kind === "metric" && rows.length === 1) {
    for (const key of metrics) {
      box.append(el("span", labels[key] || key));
      const value = el("strong", format(rows[0][key]));
      value.className = "metric";
      box.append(value);
    }
    return box;
  }
  const maximum = Math.max(
    1,
    ...rows.flatMap((row) => metrics.map((key) => Number(row[key]) || 0)),
  );
  if (kind === "bar" || kind === "metric") {
    box.className = "bars";
    for (const row of rows) {
      const bar = el("div");
      bar.className = "bar";
      mark(bar, widget, row);
      bar.append(el("strong", group_by.map((key) => row[key]).join(" · ")));
      for (const key of metrics) {
        bar.append(el("span", (labels[key] || key) + " · " + format(row[key])));
        if (row[key] != null) {
          const meter = el("meter");
          meter.style.accentColor = seriesColors[key] || components.get(widget.id)?.color || palette[0];
          meter.max = maximum;
          meter.value = Number(row[key]);
          bar.append(meter);
        }
      }
      box.append(bar);
    }
    return box;
  }
  if (kind === "line") {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 400 140");
    for (const [index, key] of metrics.entries()) {
      let previous = null;
      rows.forEach((row, i) => {
        if (row[key] == null) {
          previous = null;
          return;
        }
        const x = 10 + (380 * i) / Math.max(1, rows.length - 1),
          y = 128 - (116 * Number(row[key])) / maximum;
        if (previous) {
          const line = document.createElementNS(ns, "line");
          for (const [attr, val] of Object.entries({
            x1: previous[0],
            y1: previous[1],
            x2: x,
            y2: y,
            stroke: seriesColors[key] || components.get(widget.id)?.color || palette[index % palette.length],
            "stroke-width": 2,
          }))
            line.setAttribute(attr, val);
          svg.append(line);
        }
        const point = document.createElementNS(ns, "circle");
        for (const [attr, val] of Object.entries({
          cx: x,
          cy: y,
          r: 5,
          fill: seriesColors[key] || components.get(widget.id)?.color || palette[index % palette.length],
        }))
          point.setAttribute(attr, val);
        point.setAttribute(
          "aria-label",
          group_by.map((d) => row[d]).join(" · ") + " " + format(row[key]),
        );
        mark(point, widget, row);
        svg.append(point);
        previous = [x, y];
      });
    }
    box.append(svg);
  } else if (kind === "pie") {
    const total = rows.reduce(
      (n, row) => n + Math.max(0, Number(row[metric])),
      0,
    );
    if (total > 0) {
      const ns = "http://www.w3.org/2000/svg",
        svg = document.createElementNS(ns, "svg");
      svg.setAttribute("viewBox", "0 0 100 100");
      let start = 0;
      rows.forEach((row, i) => {
        const ratio = Math.max(0, Number(row[metric])) / total;
        if (!ratio) return;
        const point = (a) =>
          [
            50 + 43 * Math.sin(2 * Math.PI * a),
            50 - 43 * Math.cos(2 * Math.PI * a),
          ].join(" ");
        const path = document.createElementNS(
          ns,
          ratio >= 1 ? "circle" : "path",
        );
        if (ratio >= 1) {
          path.setAttribute("cx", 50);
          path.setAttribute("cy", 50);
          path.setAttribute("r", 43);
        } else
          path.setAttribute(
            "d",
            "M50 50 L" +
              point(start) +
              " A43 43 0 " +
              (ratio > 0.5 ? 1 : 0) +
              " 1 " +
              point(start + ratio) +
              " Z",
          );
        start += ratio;
        path.setAttribute("fill", palette[i % palette.length]);
        mark(path, widget, row);
        svg.append(path);
      });
      box.append(svg);
    }
  }
  box.append(table(widget, rows));
  return box;
}
function draw() {
  for (const widget of definition.widgets) {
    const panel = panels.get(widget.id),
      rows = rowsFor(widget),
      series = widgets[widget.id];
    panel.replaceChildren(el("h2", widget.title));
    panel.append(
      el(
        "small",
        new Date(series.as_of).toLocaleString("ru-RU") +
          (series.status === "partial" ? " · Частичные данные" : ""),
      ),
    );
    panel.append(
      rows.length
        ? chart(widget, rows)
        : el("p", "Нет данных по выбранным фильтрам"),
    );
    if (series.comparison) {
      const info = el("details"),
        period = series.comparison.period;
      info.append(
        el("summary", "Сравнение за " + period.from + " — " + period.to),
        table(widget, rowsFor(widget, series.comparison), false, false),
      );
      panel.append(info);
    }
  }
}
document.getElementById("description").textContent =
  definition.description || "";
const controls = document.getElementById("controls");
for (const selector of selectors) {
  const label = el("label", selector.title),
    menu = el("select"),
    defaults = selector.default_values || [];
  menu.multiple = defaults.length > 1;
  menu.add(new Option("Все", ""));
  for (const value of selector_values[selector.id] || [])
    menu.add(
      new Option(
        value,
        value,
        defaults.includes(value),
        defaults.includes(value),
      ),
    );
  if (defaults.length)
    selections.set(selector.id, { [selector.field]: defaults });
  menu.addEventListener("change", () => {
    clearDependents(selector.id);
    const values = [...menu.selectedOptions]
      .map((x) => x.value)
      .filter(Boolean);
    if (values.length)
      selections.set(selector.id, { [selector.field]: values });
    else selections.delete(selector.id);
    draw();
  });
  label.append(menu);
  controls.append(label);
}
if (reportLinks.length) {
  const reset = el("button", "Сбросить выбор");
  reset.type = "button";
  reset.onclick = () => {
    selections.clear();
    controls.reset();
    for (const s of selectors) {
      if (s.default_values.length)
        selections.set(s.id, { [s.field]: s.default_values });
    }
    draw();
  };
  controls.append(reset);
}
for (const widget of definition.widgets) {
  const panel = el("section"),
    component = components.get(widget.id),
    p = component?.position || widget.position;
  if (component?.tab) panel.dataset.tab = component.tab;
  if (component?.color) panel.style.setProperty("--component-color", component.color);
  if (component?.narrow_position) {
    const small = component.narrow_position;
    panel.style.setProperty("--narrow-column", (small.column + 1) + " / span " + small.width);
    panel.style.setProperty("--narrow-row", (small.row + 1) + " / span " + small.height);
  }
  panel.dataset.widget = widget.id;
  panel.setAttribute("aria-label", widget.title);
  panel.style.gridColumn = p.column + 1 + " / span " + p.width;
  panel.style.gridRow = p.row + 1 + " / span " + p.height;
  document.querySelector("main").append(panel);
  panels.set(widget.id, panel);
}
if (layout?.tabs?.length) {
  const nav = el("nav");
  nav.setAttribute("aria-label", "Раздел отчёта");
  controls.before(nav);
  const choose = (id) => {
    for (const button of nav.children) button.setAttribute("aria-pressed", String(button.dataset.tab === id));
    for (const panel of panels.values()) panel.hidden = !!panel.dataset.tab && panel.dataset.tab !== id;
  };
  for (const tab of layout.tabs) {
    const button = el("button", tab.title);
    button.type = "button";
    button.dataset.tab = tab.id;
    button.onclick = () => choose(tab.id);
    nav.append(button);
  }
  choose(layout.initial_tab || layout.tabs[0].id);
}
draw();
