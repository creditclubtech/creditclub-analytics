// Keep the chart's native axes, hit targets, legends and keyboard interactions.
function layoutBars(surface, config) {
  const grid = surface.querySelector(".recharts-cartesian-grid-horizontal line");
  if (!grid) return;
  const left = Number(grid.getAttribute("x1"));
  const step = (Number(grid.getAttribute("x2")) - left) / config.rows.length;
  if (!(step > 0)) return;
  const groups = new Map();
  const labels = new Map();
  for (const bar of surface.querySelectorAll(".recharts-bar-rectangle path.recharts-rectangle")) {
    const center = Number(bar.getAttribute("x")) + Number(bar.getAttribute("width")) / 2;
    const index = Math.floor((center - left) / step);
    if (!groups.has(index)) groups.set(index, []);
    groups.get(index).push({bar, center});
  }
  for (const [index, bars] of groups) {
    bars.sort((a, b) => a.center - b.center);
    const middle = left + (index + 0.5) * step;
    const width = step * (bars.length === 1 ? 0.52 : 0.38);
    for (const [i, {bar, center}] of bars.entries()) {
      const x = middle + (i - (bars.length - 1) / 2) * (width + step * 0.07);
      const y = Number(bar.getAttribute("y"));
      const height = Number(bar.getAttribute("height"));
      const row = config.rows[index];
      if (row && row[3] > 0 && row[4] > 0) {
        const svg = bar.ownerSVGElement;
        const id = config.id + "-mix-" + index;
        if (!svg.querySelector("#" + id)) {
          const gradient = document.createElementNS(svg.namespaceURI, "linearGradient");
          gradient.id = id;
          gradient.setAttribute("x2", "0%");
          gradient.setAttribute("y2", "100%");
          for (const color of ["#DFE8F1", "#3068C6"]) {
            const stop = document.createElementNS(svg.namespaceURI, "stop");
            stop.setAttribute("offset", String(row[4] / row[1]));
            stop.setAttribute("stop-color", color);
            gradient.append(stop);
          }
          svg.prepend(gradient);
        }
        bar.style.fill = "url(#" + id + ")";
      }
      const radius = Math.min(8, width / 2, height / 2);
      const a = x - width / 2, b = x + width / 2, bottom = y + height;
      const outline = `M${a+radius} ${y} H${b-radius} Q${b} ${y} ${b} ${y+radius} V${bottom-radius} Q${b} ${bottom} ${b-radius} ${bottom} H${a+radius} Q${a} ${bottom} ${a} ${bottom-radius} V${y+radius} Q${a} ${y} ${a+radius} ${y} Z`;
      if (bar.getAttribute("d") !== outline) bar.setAttribute("d", outline);
      labels.set(Math.round(center * 100), {offset:x-center, fill:bar.getAttribute("fill")});
    }
  }
  for (const label of surface.querySelectorAll(".recharts-label-list text")) {
    const item = labels.get(Math.round(Number(label.getAttribute("x")) * 100));
    label.style.transform = item ? `translateX(${item.offset}px)` : "";
    if (item) label.style.fill = item.fill.toLowerCase() === "#dfe8f1"
      ? "light-dark(#63778e,#c5d4e4)" : "light-dark(#3068c6,#93b7ff)";
  }
}

const chartCopy = new Map([
  ["Scroll horizontally to see all categories", "Прокрутите график по горизонтали, чтобы увидеть все значения."],
  ["Show fewer categories", "Свернуть список"],
  ["Reset zoom", "Сбросить масштаб"],
  ["Unknown", "Нет данных"], ["Unknown (blank)", "Нет данных"],
  ["No data to display", "Нет данных для отображения"],
  ["No rows are available for this view.", "Для этого периода нет данных."],
  ["Couldn’t load this chart", "Не удалось загрузить график"],
  ["The data is unavailable. Try again in a moment.", "Данные временно недоступны."],
  ["Try again", "Повторить"],
]);
function setText(element, value) {
  if (element?.firstChild?.nodeType === Node.TEXT_NODE && element.firstChild.data !== value)
    element.firstChild.data = value;
}
function localizeChart(surface) {
  for (const el of surface.querySelectorAll(".chart-axis-label,.chart-legend-toggle,.chart-reset-zoom,.chart-scale-unknown,.component-data-state strong,.component-data-state p,.component-data-state button")) {
    for (const text of el.childNodes) {
      if (text.nodeType !== Node.TEXT_NODE) continue;
      const count = /^Show all (\d+) categories$/.exec(text.data);
      const value = count ? "Показать все (" + count[1] + ")" : chartCopy.get(text.data);
      if (value) text.data = value;
    }
  }
  for (const el of surface.querySelectorAll(".chart-legend-button")) {
    const name = el.textContent.trim();
    el.setAttribute("aria-label", "Показать или скрыть ряд «" + name + "»");
    el.title = "Нажмите, чтобы показать или скрыть ряд. Двойное нажатие оставит только этот ряд.";
  }
  surface.querySelector(".chart-legend")?.setAttribute("aria-label","Обозначения графика");
  for (const el of surface.querySelectorAll(".chart-scale-legend,.chart-scale-band-legend")) {
    el.setAttribute("aria-label","Цветовая шкала");
  }
}

// Visualize mounts tooltips in a separate shadow root and copies the plot's CSS variables.
function bindBarTooltip(surface, config) {
  const selector = "[data-visualize-tooltip-root]";
  const portals = [...surface.querySelectorAll(selector), ...surface.host.ownerDocument.querySelectorAll(selector)];
  const portal = portals.find(el =>
    el.style.getPropertyValue("--creditclub-bar-tooltip").trim() === config.id);
  if (!portal) return false;

  const root = portal.shadowRoot;
  const metrics = ["Заключено", "Назначено"];
  const columns = metrics.map(name => config.columns.indexOf(name));
  const rows = new Map(config.rows.map(row => [String(row[0]), row]));
  const format = new Intl.NumberFormat("ru-RU", {maximumFractionDigits:config.spec.valueDecimals});
  const sheet = document.createElement("style");
  sheet.textContent = ".chart-tooltip > span:not([data-report-metric]) { display:none; }";
  root.append(sheet);
  function update() {
    const card = root.querySelector(".chart-tooltip");
    const row = rows.get(card?.querySelector("strong")?.textContent);
    if (!row) return;
    for (const [i, name] of metrics.entries()) {
      let field = card.querySelector('[data-report-metric="' + name + '"]');
      if (!field) {
        field = document.createElement("span");
        field.dataset.reportMetric = name;
        field.append(name, document.createElement("b"));
        card.append(field);
      }
      const value = row[columns[i]];
      const text = value == null ? "—" : format.format(value);
      if (field.lastChild.textContent !== text) field.lastChild.textContent = text;
    }
  }
  new MutationObserver(update).observe(root, {subtree:true, childList:true, characterData:true});
  update();
  return true;
}

function adaptChart(element, config) {
  const outer = element.shadowRoot;
  const seen = new WeakSet();
  function mount() {
    const loading = outer.querySelector(".loading-plot");
    if (loading) setText(loading, "Загрузка графика…");
    const error = outer.querySelector('[role="alert"]');
    if (error) setText(error, "Не удалось отобразить график.");
    for (const host of outer.querySelectorAll(".charts > div")) {
      const surface = host.shadowRoot;
      if (!surface || seen.has(surface)) continue;
      seen.add(surface);
      let tooltipReady = false;
      function refresh() {
        localizeChart(surface);
        if (config.spec.type === "bar") {
          layoutBars(surface, config);
          if (!tooltipReady) tooltipReady = bindBarTooltip(surface, config);
        }
      }
      new MutationObserver(refresh).observe(surface, {subtree:true, childList:true, characterData:true,
        attributes:true, attributeFilter:["x","y","width","height","d"]});
      refresh();
    }
  }
  new MutationObserver(mount).observe(outer, {subtree:true, childList:true});
  mount();
}
