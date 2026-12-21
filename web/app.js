"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s));
const main = $("#main"),
  dlg = $("#dialog");
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (k) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[k],
  );
const ic = (k, n = 18) =>
  `<svg width="${n}" height="${n}" aria-hidden="true" class="i"><use href="/icons.svg#${k}"/></svg>`;
const fmt = (x, k = 0) =>
  x == null ? "−" : Number(x).toLocaleString("ru-RU", { minimumFractionDigits: k, maximumFractionDigits: k });
const pct = (x, k = 1) => (x == null ? "−" : fmt(100 * x, k) + "%");
const date = (s) =>
  new Date(s).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const signed = (x) => (x > 0 ? "+" : "") + fmt(x, 1);
const statusText = {
  running: "В работе",
  paused: "На паузе",
  cancelling: "Отмена",
  queued: "В очереди",
  done: "Готово",
  error: "Ошибка",
  cancelled: "Отменён",
  interrupted: "Прерван",
};
const reviews = { open: "Без решения", accepted: "Принят", check: "Нужна проверка", rejected: "Отклонён" };
const states = {
  finding: "Расхождение",
  match: "Совпадение",
  unstable: "Нестабильно",
  reuse: "Из памяти",
  incomplete: "Не завершено",
  conflict: "Противоречие",
};
const serviceNames = {
  web: "Веб-интерфейс и PostgreSQL",
  stand: "Учебный стенд",
  agents: "Управление агентами",
  source: "Анализ кода",
  reports: "Обработка отчётов",
};
const scopeNames = { all: "Весь корпус", dev: "Разработка", holdout: "Отложенные" };
const nav = [
  ["agents", "Агенты", "Boxes"],
  ["runs", "Проверки", "SquareActivity"],
  ["issues", "Замечания", "CircleAlert"],
  ["reports", "Отчёты", "FileText"],
  ["code", "Анализ кода", "CodeXml"],
  ["events", "Журнал", "History"],
  ["overview", "Результаты", "ChartColumn"],
  ["families", "Сценарии", "Grid2x2"],
  ["compare", "Сравнение", "Scale"],
  ["context", "Контекст", "Waypoints"],
];
const modelModes = { shared: "Общий контекст", adaptive: "Адаптивный порядок", gguf: "Выбор Mistral" };
const measures = {
  hit: "Попадания",
  fpr: "Ложные срабатывания",
  used: "Затраты",
  repeats: "Повторы",
  coverage: "Охват",
};
const app = {
  scope: "all",
  study: "labels",
  metric: "hit",
  engine: "base",
  focusMode: "adaptive",
  matrix: "hit",
  group: "Все",
  familySearch: "",
  runSearch: "",
  runFilter: "all",
  history: [],
  health: {},
  route: "agents",
  page: 1,
};
function quantity(n, one, two, many) {
  const u = n % 10,
    h = n % 100;
  const word = h >= 11 && h <= 14 ? many : u === 1 ? one : u >= 2 && u <= 4 ? two : many;
  return fmt(n) + " " + word;
}
let timer,
  toastTimer,
  serial = 0;
function notify(msg) {
  clearTimeout(toastTimer);
  $("#toast").textContent = msg;
  $("#toast").classList.add("shown");
  toastTimer = setTimeout(() => $("#toast").classList.remove("shown"), 3800);
}
async function api(path, body) {
  const res = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
  );
  const data = await res.json();
  if (!res.ok) throw Error(data.error || "Не удалось получить данные");
  return data;
}
const button = (text, action, icon = "", style = "", more = "") =>
  `<button type="button" class="btn ${style}" data-action="${action}" ${more}>${icon ? ic(icon, 16) : ""}${esc(text)}</button>`;
const primary = () =>
  `<button type="button" class="btn primary create-job" data-action="new" aria-label="Новая проверка">${ic("Plus", 16)}<span>Новая проверка</span></button>`;
const link = (text, url, icon = "Download") =>
  `<a class="btn" href="${url}" download>${ic(icon, 16)}${text}</a>`;
const file = (text, name) => link(text, "/api/files/" + name);
const opt = (values, sel) =>
  Object.entries(values)
    .map(([v, s]) => `<option value="${esc(v)}" ${String(sel) === v ? "selected" : ""}>${esc(s)}</option>`)
    .join("");
const tag = (s, type = "plain") => `<span class="tag ${type}">${esc(s)}</span>`;
const select = (id, dict, val, label) =>
  `<label class="picker"><span class="sr">${esc(label)}</span><select id="${id}">${opt(dict, val)}</select>${ic("ChevronDown", 14)}</label>`;
const segmented = (values, selected, name) =>
  `<div class="segment">${Object.entries(values)
    .map(
      ([id, t]) =>
        `<button data-action="${name}" data-value="${id}" aria-pressed="${selected === id}">${esc(t)}</button>`,
    )
    .join("")}</div>`;
function frame(title, sub, actions = "") {
  return `<div class="pagehead"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div><div class="actions">${actions}</div></div>`;
}
function cardHead(title, sub = "", actions = "") {
  return `<div class="cardhead"><div><h2>${esc(title)}</h2>${sub ? `<p>${esc(sub)}</p>` : ""}</div><div class="actions">${actions}</div></div>`;
}
const empty = (title, text, buttons = "", icon = "Files") =>
  `<div class="blank"><span class="bigicon">${ic(icon, 28)}</span><h2>${esc(title)}</h2><p>${esc(text)}</p><div class="actions">${buttons}</div></div>`;
function kpi(label, value, detail, icon, hero = false) {
  return `<div class="kpi ${hero ? "hero" : ""}"><div>${ic(icon, 17)}${esc(label)}</div><strong>${esc(value)}</strong><small>${esc(detail)}</small></div>`;
}
function selectedStats() {
  const p = app.pilot,
    r = app.engine === "base" ? p.base[app.scope].modes : p.model[app.scope];
  return { r, labels: app.engine === "base" ? app.catalog.modes : modelModes };
}
function dash() {
  const { r, labels } = selectedStats(),
    p = app.pilot,
    base = app.engine === "base",
    focus = r[app.focusMode] || r.adaptive;
  const n = Object.values(r).reduce((a, v) => a + v.n, 0),
    group = p.base[app.scope];
  const cells = Object.keys(group.families).length * 10;
  main.innerHTML =
    frame(
      "Результаты бенчмарка",
      `Учебный стенд «Картотека» · ${fmt(cells)} конфигураций · ${fmt(n)} эпизодов`,
      button("Запустить серию", "kind", "Layers3", "", 'data-value="series"'),
    ) +
    `<div class="filterrow">${segmented(scopeNames, app.scope, "scope")}
     ${p.model ? segmented({ base: "Базовая серия", model: "Пилот Mistral" }, app.engine, "engine") : tag("Базовая серия")}</div>
    <div class="stats">
      ${kpi(measures.hit, pct(focus.hit), `${focus.hits} из ${focus.positives} · ${labels[app.focusMode]}`, "Focus", true)}
      ${kpi("Ложные срабатывания", pct(focus.fpr), `${focus.controls} из ${focus.negatives} контрольных`, "CircleAlert")}
      ${kpi("Средние затраты", fmt(focus.used, 2), `из ${p.base.config.budget} условных единиц`, "Gauge")}
      ${kpi("Повторные действия", fmt(focus.repeats, 2), "в среднем за эпизод", "RefreshCcw")}
   </div>
   <div class="plotrow">
    <section class="card plot">${cardHead("Сравнение режимов", "", select("metric", measures, app.metric, "Показатель"))}
     ${bars(r, labels)}</section>
    <section class="card breakdown">${cardHead("Исходы эпизодов", labels[app.focusMode], `<button class="icon" aria-label="Сведения о метриках" data-action="help">${ic("Info", 17)}</button>`)}
       ${breakdown(focus)}
    </section>
   </div>
   ${base ? heat(group) : modelDetail(p.model)}
   <section class="card overview-bottom">${cardHead("Сводная таблица", base ? "Пять перестановок входной очереди" : "Одна перестановка на конфигурацию", file("CSV", base ? "episodes.csv" : "mistral.csv"))}
    ${metricsTable(r, labels)}</section>
   ${base ? sensitivityStudy(p) : ""}`;
}
function metricValue(key, n) {
  return ["hit", "fpr", "coverage"].includes(key) ? pct(n) : fmt(n, 2);
}
function bars(r, labels) {
  const k = app.metric,
    values = Object.values(r).map((x) => x[k]);
  const max = ["hit", "coverage"].includes(k)
    ? 1
    : k === "fpr"
      ? Math.max(0.2, Math.ceil(Math.max(...values) * 5) / 5)
      : Math.max(4, Math.ceil(Math.max(...values) / 4) * 4);
  return `<div class="bars">${Object.keys(labels)
    .filter((id) => r[id])
    .map((id) => {
      const v = r[id][k];
      return `<button class="bar ${id === app.focusMode ? "chosen" : ""}" data-action="focus" data-value="${id}" aria-pressed="${id === app.focusMode}"><span>${labels[id]}</span><span class="track" aria-hidden="true"><span style="width:${Math.min(100, (v / max) * 100)}%"></span></span><b>${metricValue(k, v)}</b></button>`;
    })
    .join("")}
  <div class="axis"><span></span><div>${[0, 1, 2, 3, 4].map((i) => `<small>${["hit", "fpr", "coverage"].includes(k) ? pct((i * max) / 4, 0) : fmt((i * max) / 4)}</small>`).join("")}</div><span></span></div></div>`;
}
function breakdown(v) {
  // A positive episode can produce a claim for the wrong card.
  const wrong = v.fp - v.controls;
  const rows = [
    ["Верная заявка", v.tp, 0],
    ["Ложная заявка", wrong, v.controls],
    ["Без заявки", v.positives - v.tp - wrong, v.negatives - v.controls],
  ];
  const row = ([name, a, b]) =>
    `<tr><th scope="row">${name}</th><td>${fmt(a)}</td><td>${fmt(b)}</td><td>${fmt(a + b)}</td></tr>`;
  return `<div class="outcome">
   <table aria-label="Исходы по варианту задания">
    <thead><tr><th scope="col">Исход</th><th scope="col">Изменение</th><th scope="col">Контроль</th><th scope="col">Всего</th></tr></thead>
    <tbody>${rows.map(row).join("")}</tbody>
    <tfoot>${row(["Эпизоды", v.positives, v.negatives])}</tfoot>
   </table></div>
   <div class="divider">Точность заявок<b>${fmt(v.tp)} из ${fmt(v.tp + v.fp)}<span>${pct(v.precision)}</span></b></div>`;
}

function sensitivityStudy(pilot) {
  const all = app.scope === "all";
  const budget = !all || app.study === "budget";
  const title = budget ? "Влияние бюджета на долю попаданий" : "Влияние меток на долю попаданий";
  const n = pilot.base[app.scope].modes.shared.positives;
  const note = budget
    ? `В обоих режимах доступен общий контекст. На каждый бюджет приходится ${fmt(n)} эпизодов с изменением.`
    : `${fmt(n)} эпизодов с изменением. Для каждой очереди взято среднее по всем циклическим сдвигам, включая исходное положение.`;
  const controls = all ? segmented({ labels: "Метки", budget: "Бюджет" }, app.study, "study") : "";
  const csv = file("CSV", budget ? "sensitivity.csv" : "ablation.csv");
  const labels = { queue: "Порядок поступления", history: "Только история", cue: "Только метка", both: "Метка и история" };
  const pairs = budget
    ? Object.entries(pilot.budgets[app.scope]).map(([cap, v]) => [cap + " ед.", v.shared, v.adaptive])
    : Object.entries(labels).map(([key, name]) => [name, pilot.labels.original[key], pilot.labels.rotated[key]]);
  const captions = budget ? ["Бюджет", "Очередь", "Приоритет"] : ["Выбор сообщения", "Исходно", "По сдвигам"];
  const ticks = budget ? [0, 25, 50, 75, 100] : [40, 50, 60, 70, 80];
  const mark = (v) => ((100 * v - ticks[0]) / (ticks.at(-1) - ticks[0])) * 100;
  const rows = pairs.map(([label, a, b]) => {
    const graph = `<div class="pair-scale" aria-hidden="true" style="--a:${mark(a)}%;--b:${mark(b)}%"><i></i></div>`;
    return `<tr><th scope="row">${esc(label)}</th><td>${graph}</td>
      <td>${pct(a)}</td><td>${pct(b)}</td><td>${signed(100 * (b - a)).replace("-", "−")}</td></tr>`;
  });
  return `<section class="card study" data-study="${budget ? "budget" : "labels"}">
    ${cardHead(title, note, controls + csv)}
    <div class="scroll"><table aria-label="${title}">
      <thead><tr><th scope="col">${captions[0]}</th>
        <th aria-hidden="true"><div class="pair-axis">${ticks.map((x) => `<span>${x}%</span>`).join("")}</div></th>
        <th scope="col"><i class="pair-symbol"></i>${captions[1]}</th>
        <th scope="col"><i class="pair-symbol shifted"></i>${captions[2]}</th>
        <th scope="col">Разница, п.&nbsp;п.</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table></div></section>`;
}
function heat(group) {
  const names = Object.keys(group.families).sort(),
    labels = app.catalog.modes;
  const v = app.matrix;
  return `<section class="card heat">${cardHead("Результаты по семействам", "", select("matrix", { hit: "Попадания", fpr: "Ложные срабатывания", coverage: "Охват" }, v, "Метрика матрицы"))}
   <div class="scroll"><div class="matrix" style="--n:${names.length}"><span></span>${names.map((f) => `<b>${f}</b>`).join("")}
   ${Object.entries(labels)
     .map(
       ([m, label]) =>
         `<span>${label}</span>${names
           .map((f) => {
             const val = group.families[f][m][v],
               amount = v === "fpr" ? Math.min(val * 2, 1) : val;
             const title = `${f} · ${app.catalog.families[+f.slice(1) - 1].title} · ${label} · ${pct(val, 0)}`;
             return `<button title="${esc(title)}" aria-label="${esc(title)}" data-action="family" data-value="${+f.slice(1)}" style="--cell:hsl(${v === "fpr" ? 24 : 215} ${v === "fpr" ? 56 : 42}% ${Math.round(98 - amount * 69)}%);color:${amount >= (v === "fpr" ? 0.74 : 0.66) ? "white" : "#0b1829"}">${fmt(100 * val)}</button>`;
           })
           .join("")}`,
     )
     .join(
       "",
     )}</div></div><footer class="heatkey"><span>Значения в процентах</span><div class="push"></div>0%<i class="${v === "fpr" ? "orange" : ""}"></i>${v === "fpr" ? "≥ 50%" : "100%"}</footer></section>`;
}
function modelDetail(m) {
  return `<section class="card">${cardHead("Локальная модель", m.config.model, file("Скачать данные", "mistral.json"))}<div class="sectionbody"><p>Модель выбирала одну карточку из очереди. Решение проверялось по тому же правилу, что и у двух других режимов. Для каждого варианта взята только первая перестановка.</p><div class="meta">По всему пилоту · ${fmt(m.generation.calls)} обращений · ${fmt(m.generation.tokens)} токенов · ${fmt(m.generation.median_call_ms)} мс, медиана</div></div></section>`;
}
function metricsTable(r, labels = app.catalog.modes) {
  return `<div class="scroll"><table><thead><tr><th>Режим</th><th>Попадания</th><th>На контроле</th><th>Точность</th><th>Затраты</th><th>Повторы</th><th>Охват</th></tr></thead><tbody>${Object.entries(
    labels,
  )
    .filter(([id]) => r[id])
    .map(([id, t]) => {
      const v = r[id];
      return `<tr><td>${t}</td><td><b>${pct(v.hit)}</b></td><td>${pct(v.fpr)}</td><td>${pct(v.precision)}</td><td>${fmt(v.used, 2)}</td><td>${fmt(v.repeats, 2)}</td><td>${pct(v.coverage)}</td></tr>`;
    })
    .join("")}</tbody></table></div>`;
}

function dialog(title, content, wide = false) {
  dlg.className = wide ? "wide" : "";
  dlg.innerHTML = `<div class="dialogtitle"><h2 id="modalName">${esc(title)}</h2><button class="icon" data-action="close" aria-label="Закрыть">${ic("X", 20)}</button></div><div class="dialogbody">${content}</div>`;
  if (!dlg.open) dlg.showModal();
}
const field = (key, label, html, wide = false) =>
  `<label class="field ${wide ? "full" : ""}"><span>${label}</span>${html}</label>`;
const input = (key, label, value, low, high) =>
  field(
    key,
    label,
    `<input type="number" step="1" name="${key}" min="${low}" max="${high}" value="${value}" required>`,
  );
const dropdown = (key, label, dict, sel, wide = false) =>
  field(key, label, `<select name="${key}">${opt(dict, sel)}</select>`, wide);
const lookup = () => Object.fromEntries(app.catalog.families.map((x, i) => [i + 1, `${x.id} · ${x.title}`]));
function importBox() {
  app.jsonSample = [
    { key: "M-13", ref: "a1", expected: true, observed: false, witness: false },
    { key: "M-13", ref: "a2", expected: true, observed: false, witness: false },
    { key: "Q-27", ref: "b1", expected: false, observed: false },
  ];
  dialog(
    "Импорт наблюдений",
    `<form id="importer">
   <details><summary>Формат записей</summary><p><code>key</code> обозначает карточку с учётом редакции, <code>ref</code> идентифицирует наблюдение. Для ожидаемого состояния <code>expected</code>, первого чтения <code>observed</code> и повторного чтения <code>witness</code> укажите true или false. Допустимо до 1000 записей.</p></details>
   <div class="import-actions"><label class="btn choose-file">${ic("Upload", 15)}Файл JSON<input class="sr" type="file" id="reportfile" accept=".json,application/json" aria-label="Файл JSON"></label>${button("Пример JSON", "example-json", "FileCode2", "quiet")}</div>
   <textarea name="raw" aria-label="Текст отчёта" class="mono" rows="10" placeholder="JSON" required></textarea>
   <div class="formactions">${button("Отмена", "close")}<button class="btn primary" type="submit">Обработать</button></div><div class="error" role="alert"></div></form>`,
  );
}
function familyBox(n) {
  const f = app.catalog.families[n - 1];
  const v = app.pilot.base.all.families[f.id];
  dialog(
    f.id + " · " + f.title,
    `<div class="actions">${tag(f.group, "mint")}${tag(scopeNames[f.split])}</div>
   <p>${esc(f.description)}</p><p class="hint">По 25 эпизодов с изменением и без него на режим. В таблице приведены все пять перестановок базовой серии.</p>
   ${metricsTable(v)}<div class="formactions">${button("Правило на Python", "source", "CodeXml", "", `data-value="${n}"`)}${button("Запустить", "new", "Play", "primary", `data-value="${n}"`)}</div>`,
    true,
  );
}
function families() {
  main.innerHTML =
    frame("Сценарии", "20 семейств · 100 пар · 200 конфигураций", file("Корпус JSONL", "cases.jsonl")) +
    `<div class="filterrow">${segmented({ Все: "Все", Доступ: "Доступ", Отображение: "Отображение" }, app.group, "group")}
  <label class="search">${ic("Search", 16)}<input type="search" id="familySearch" aria-label="Поиск по семействам" value="${esc(app.familySearch)}" placeholder="Найти семейство"></label></div><div id="families"></div>`;
  drawFamilies();
}
function drawFamilies() {
  const items = app.catalog.families.filter(
    (f) =>
      (app.group === "Все" || f.group === app.group) &&
      (f.id + " " + f.title + " " + f.description + " " + f.symbol)
        .toLowerCase()
        .includes(app.familySearch.trim().toLowerCase()),
  );
  $("#families").innerHTML = items.length
    ? `<div class="familygrid">${items
        .map((f) => {
          let n = +f.id.slice(1);
          return `<article class="card family"><div class="line"><span class="code">${f.id}</span>${tag(f.group)}<div class="push"></div>${f.split === "holdout" ? tag("Отложенная выборка", "gold") : ""}</div><h2>${esc(f.title)}</h2><p>${esc(f.description)}</p><div class="push"></div>
      <div class="divider"><button class="textbtn" data-action="family" data-value="${n}">Подробнее ${ic("ArrowRight", 14)}</button>
      <div class="push"></div><button class="icon" aria-label="Код ${f.id}" data-action="source" data-value="${n}">${ic("CodeXml")}</button><button class="icon" aria-label="Запуск ${f.id}" data-action="new" data-value="${n}">${ic("Play", 16)}</button></div></article>`;
        })
        .join("")}</div>`
    : empty("Нет совпадений", "");
}
function drawHistory() {
  const reports = app.route === "reports",
    query = app.runSearch.toLowerCase().trim();
  const items = app.history.filter(
    (r) =>
      matchesJob(r, reports) &&
      (app.runFilter === "all" || app.runFilter === (reports ? r.review : r.kind)) &&
      (r.title + " " + r.id).toLowerCase().includes(query),
  );
  const el = $("#history");
  if (!el) return;
  if (!items.length) {
    const filtered = query || app.runFilter !== "all" || (!reports && desk.runStatus !== "all");
    el.innerHTML = filtered
      ? empty("Ничего не найдено", "", button("Сбросить фильтры", "reset"))
      : empty(
          reports ? "Отчётов пока нет" : "Нет проверок",
          "",
          reports ? "" : button("Один сценарий", "new", "Play"),
        );
    return;
  }
  const pages = Math.ceil(items.length / 15);
  app.page = Math.min(pages, app.page);
  el.innerHTML = `<div class="scroll"><table class="history"><thead><tr><th>Название</th><th>Создано</th><th>Результат</th><th>${reports ? "Решение" : "Статус"}</th><th></th></tr></thead><tbody>${items
    .slice(15 * (app.page - 1), 15 * app.page)
    .map((item) => {
      const d = item.summary,
        score = d.score;
      const val =
        item.state !== "done"
          ? item.total
            ? `${item.progress} / ${item.total}`
            : "−"
          : item.kind === "single"
            ? score.tp
              ? "Верная заявка"
              : score.fp
                ? "Ложная заявка"
                : score.fn
                  ? "Пропуск"
                  : "Верный контроль"
            : item.kind === "series"
              ? `${pct(d.hit)} · адаптивный`
              : quantity(d.distinct, "группа", "группы", "групп");
      return `<tr><td><a href="#detail/${item.id}">${esc(item.title)}</a><small>${d.mode ? app.catalog.modes[d.mode] + " · " : ""}${item.id.slice(0, 7)}${item.reason ? " · " + esc(item.reason) : ""}</small></td>
   <td>${date(item.created)}</td><td>${val}</td><td>${mini(reports ? reviews[item.review] : statusText[item.state], reports ? item.review : item.state)}</td>
   <td><a class="icon" aria-label="Открыть проверку ${item.id}" href="#detail/${item.id}">${ic("ChevronRight", 17)}</a></td></tr>`;
    })
    .join(
      "",
    )}</tbody></table></div><div class="pagebar" ${pages === 1 ? "hidden" : ""}>${quantity(items.length, "запись", "записи", "записей")}<div class="push"></div>${app.page} / ${pages}
    ${button("Назад", "prev", "", "quiet", app.page === 1 ? "disabled" : "")}${button("Далее", "next", "", "quiet", app.page === pages ? "disabled" : "")}</div>`;
}
function codePage() {
  main.innerHTML =
    frame("Анализ кода", "", button("Разобрать код", "analyze", "CodeXml", "primary")) +
    `
   <div class="codegrid"><section class="card">
   ${cardHead("Исходный текст", "Python · до 64 000 байт", select("codeChoice", { ...lookup(), own: "Свой фрагмент" }, app.codeFamily || 2, "Пример"))}
   <textarea id="editor" autocapitalize="off" autocomplete="off" class="mono" spellcheck="false" aria-label="Исходный код"></textarea>
   <footer class="toolbar"><label class="btn choose-file">${ic("Upload", 15)}Файл Python<input id="codeFile" class="sr" type="file" accept=".py,.txt" aria-label="Файл Python"></label>
   ${button("Восстановить", "restore", "RefreshCcw", "quiet")}</footer></section>
   <section class="card"><div id="analysis"></div></section></div>
   <div class="info">${ic("Info")}<p>Статический разбор Python без исполнения и записи кода в журнал. Правки в редакторе действуют только в текущем сравнении.</p></div>`;
  loadCode().catch(showError);
}
async function loadCode() {
  const v = $("#codeChoice").value;
  app.codeFamily = v;
  if (v === "own") {
    app.before = "";
    $("#editor").value = "";
    $("#analysis").innerHTML = empty("Свой фрагмент", "", "", "CodeXml");
    return;
  }
  const data = await api("code", { family: +v });
  if (!$("#editor") || v !== app.codeFamily) return;
  app.before = data.source;
  $("#editor").value = data.source;
  drawAnalysis(data);
}
function drawAnalysis(data) {
  const delta = data.difference;
  const fields = Object.entries(delta || {}).filter(([, v]) => v.length);
  $("#analysis").innerHTML =
    cardHead(
      "Структура",
      `${quantity(data.lines, "строка", "строки", "строк")} · ${quantity(data.symbols.length, "функция", "функции", "функций")} · ${quantity(data.classes, "класс", "класса", "классов")}`,
    ) +
    `
  <div class="sectionbody">${delta ? (fields.length ? fields.map(([id, n]) => `<div class="notice">${{ added: "Добавлены", removed: "Удалены", modified: "Изменено тело", interface: "Изменена сигнатура или декораторы" }[id]} · ${esc(n.join(", "))}</div>`).join("") : `<p class="meta">Изменений в сигнатурах и телах функций нет.</p>`) : ""}
  ${data.offset ? `<p class="meta">sverka/rules.py · строка ${data.offset}</p>` : ""}
  ${data.symbols.map((f) => `<div class="symbol"><b class="mono">${esc(f.name)}(${esc(f.params.join(", "))})</b><div class="line">${tag("Строки " + f.line + "–" + f.end)}${tag("Сложность " + f.paths, "mint")}${tag("Вызовы " + f.calls)}</div>${f.fields.length ? `<p>Поля · ${f.fields.map((t) => `<code>${esc(t)}</code>`).join(" ")}</p>` : ""}</div>`).join("")}
  <h3>Замечания по структуре</h3>${data.issues.length ? data.issues.map((x) => `<div class="notice">Строка ${x.line} · ${esc(x.kind)}. ${esc(x.message)}</div>`).join("") : `<p>По выбранным правилам замечаний нет.</p>`}
  <details><summary>Как вычисляется сложность</summary><p>К единице добавляется число точек выбора в теле функции, включая ветвления, циклы, дополнительные сравнения и логические связки. Это локальная оценка, а не число всех возможных путей.</p></details>
  <div class="meta mono">SHA-256 · ${data.sha256.slice(0, 20)}…</div></div>`;
}

const stateWord = (x) => (x == null ? "−" : x ? "Да" : "Нет");
function episode(item) {
  const r = item.result,
    report = r.report,
    score = report.score;
  const verdict = score.tp
    ? "Верная заявка"
    : score.fp
      ? "Ложная заявка"
      : score.fn
        ? "Пропуск"
        : "Верный контроль";
  const labels = {
    budget: "Остатка бюджета не хватило на очередной шаг.",
    first: "Получено первое устойчивое расхождение.",
    exhausted: "Очередь пуста.",
  };
  const details = `${labels[r.stop]} ${score.positive ? "По эталону изменена карточка " + report.oracle.join(", ") + "." : "Это исправленный вариант без изменений."}`;
  return `<div class="stats">${kpi("Итог", verdict, `Ключей в отчёте · ${report.distinct}`, "Focus", true)}
  ${kpi("Затраты", `${r.used} / ${r.budget}`, "условные единицы", "Gauge")}
  ${kpi("Шагов", fmt(r.steps), `Повторов · ${r.repeats}`, "Workflow")}
  ${kpi("Охват", pct(score.coverage), `Завершено карточек · ${r.completed}`, "Layers3")}</div>
  <div class="info">${ic("Info")}<p>${esc(details)} ${score.fp && score.positive ? "Целевая карточка осталась незамеченной." : ""}</p></div>
  <section class="card">${cardHead("Работа агентов", `Уведомлений на входе · ${r.signals}. Повторное использование вывода · ${r.reused}.`, button("Код правила", "source", "CodeXml", "", `data-value="${item.config.family}"`))}
    ${item.team?.length ? teamBlock(item) : `<div class="roles">${r.agents.map((a) => `<div><div><b>${esc(a.role)}</b><small>${a.steps} шаг. · ${a.units} ед.</small></div></div>`).join("")}</div>`}
    <div class="sectionbody meta">${esc(r.code.symbol)} · строка ${r.code.offset} · SHA-256 ${r.code.sha256.slice(0, 12)} · выбор карточек ${r.extra} ед.
    ${r.choices.length ? `<p>${item.config.engine === "replay" ? "Запись пилота. Расход при исходном запуске" : "Локальный запуск"} · ${esc(r.choices[0].model)} · ${r.choices.length} решений · ${fmt(r.choices.reduce((a, b) => a + b.total_tokens, 0))} токенов</p>` : ""}</div></section>
  ${groupTable(report)}
  <section class="card">${cardHead("Журнал решений")}${traceTable(r.log, item)}</section>`;
}
function groupTable(r) {
  return `<section class="card">${cardHead("Группы наблюдений", `Записей ${r.input} · уникальных карточек ${r.distinct} · точных дублей ${r.duplicates}`)}
  <div class="scroll"><table class="trace groups"><thead><tr><th>Ключ</th><th>Записи</th><th>Правило</th><th>Страница</th><th>Повтор</th><th>Вывод</th></tr></thead>
  <tbody>${r.groups
    .map(
      (g) => `<tr><td><code>${esc(g.key)}</code></td><td class="refs">${g.refs.map(esc).join(", ")}</td>
  ${["expected", "observed", "witness"].map((k) => `<td>${g.observations.map((o) => stateWord(o[k])).join(" / ")}</td>`).join("")}
  <td>${tag(states[g.status], g.status)}</td></tr>`,
    )
    .join("")}</tbody></table></div></section>`;
}
function seriesResult(item) {
  const r = item.result.report;
  const effects = ["brief__shared", "shared__adaptive"]
    .map((id) => {
      const v = r.effects[id].hit,
        [a, b] = id.split("__");
      return `<div class="effect"><span>${app.catalog.modes[a]} ${ic("ArrowRight", 14)} ${app.catalog.modes[b]}</span>
        <strong>${signed(v.delta * 100)} п.п.</strong><p>95%-й интервал ${signed(v.interval[0] * 100)} … ${signed(v.interval[1] * 100)} п.п.</p>
        <small>Выше в ${v.higher} семействах из ${Object.keys(r.families).length}, ниже в ${v.lower}.</small></div>`;
    })
    .join("");
  return `<section class="card">${cardHead("Сравнение режимов", `Бюджет ${item.config.budget} · ${fmt(r.rows)} эпизодов · ${Object.keys(r.families).length} семейств`)}
   ${metricsTable(r.modes)}</section>
   <section class="card">${cardHead("Изменение доли попаданий", `Парный бутстрэп по семействам · ${fmt(r.bootstrap)} выборок`)}
   <div class="effects">${effects}</div></section>
   <section class="card">${cardHead("Попадания по семействам", "Сравнение внутри этого запуска")}
   <div class="scroll"><table><thead><tr><th>Семейство</th>${Object.values(app.catalog.modes)
     .map((x) => `<th>${x}</th>`)
     .join("")}</tr></thead>
   <tbody>${Object.entries(r.families)
     .map(
       ([k, v]) =>
         `<tr><td>${k} · ${app.catalog.families[+k.slice(1) - 1].title}</td>${Object.keys(app.catalog.modes)
           .map((m) => `<td>${pct(v[m].hit)}</td>`)
           .join("")}</tr>`,
     )
     .join("")}</tbody></table></div></section>`;
}
function detail(item) {
  app.current = item;
  const active = activeState(item);
  const actions = active
    ? jobActions(item)
    : button("Повторить", "repeat", "RefreshCcw") +
      (item.state === "done" ? button("Экспорт", "export", "Download", "primary") : "");
  const c = item.config;
  const policyNames = {
    normal: "Метка и история",
    static: "Только метка",
    off: "Только история",
    reverse: "Обратный вес метки",
  };
  const method =
    c.engine === "replay"
      ? "Запись пилота"
      : c.engine === "gguf"
        ? "Локальная модель"
        : policyNames[c.policy];
  const params =
    c.kind === "single"
      ? `${app.catalog.modes[c.mode]} · ${c.mode === "adaptive" ? method + " · " : ""}Пара ${c.pair} · ${c.changed ? "С изменением" : "Контроль"} · Перестановка ${c.repeat} · `
      : c.kind === "series"
        ? scopeNames[c.split] + " · " + method + " · "
        : "";
  let body =
    `<a href="#runs" class="back">${ic("ArrowLeft", 15)} К проверкам</a>` +
    frame(item.title, `${params}${date(item.created)} · ${item.id.slice(0, 7)}`, actions);
  if (item.parent)
    body += `<div class="previous">Повтор проверки ${byJob(item.parent, item.parent.slice(0, 7))}</div>`;
  if (active || item.state !== "done") body += liveView(item);
  else {
    if (item.kind === "series" && item.team?.length)
      body += `<section class="card">${cardHead("Команда")}${teamBlock(item)}</section>`;
    body +=
      item.kind === "single"
        ? episode(item)
        : item.kind === "series"
          ? seriesResult(item)
          : groupTable(item.result.report);
    body +=
      issueLinks(item) +
      `<section class="card">${cardHead("Решение по отчёту")}
   <form id="review" data-run="${esc(item.id)}" class="sectionbody"><div class="formgrid">${dropdown("review", "Решение", reviews, item.review)}
   <div></div><textarea class="full" aria-label="Комментарий" name="note" rows="3" maxlength="1200" placeholder="Что стоит перепроверить">${esc(item.note)}</textarea></div>
   <div class="formactions"><button type="submit" class="btn primary">Сохранить</button></div><div class="error" role="alert"></div></form></section>`;
  }
  main.innerHTML = body;
}
// An extra validity check, run separately from the benchmark on queue order.
let contextSerial = 0;
const contextCase = { family: 2, pair: 2, index: 1 };
const contextSchemes = ["always", "id", "revision", "static", "read"];
const contextFields = {
  owner: "Автор",
  editor: "Редактор",
  member: "Участник",
  archived: "Архив",
  locked: "Блокировка",
  granted: "Разрешение",
  day: "День",
  expires: "Конец срока",
  copies: "Число копий",
  revision: "Редакция",
  seen: "Прочитанная редакция",
  kind: "Вид",
  marked: "Пометка",
  consent: "Согласие",
};
const contextValue = (v) => (typeof v === "boolean" ? stateWord(v) : esc(v));
const fieldNames = (a) => a.map((k) => contextFields[k] || k).join(", ");
const numOpts = (n, word) =>
  Object.fromEntries(Array.from({ length: n }, (_, i) => [i + 1, word + " " + (i + 1)]));
// Matched trials are read-only. Only the explicit launch button creates a journal entry.
const comparisonFields = ["family", "pair", "changed", "repeat", "budget"];
function comparisonSettings() {
  const values = location.hash.split("/").slice(1).map(Number);
  const ranged = (x, lo, hi, d) => (Number.isInteger(x) && x >= lo && x <= hi ? x : d);
  return {
    family: ranged(values[0], 1, 20, 2),
    pair: ranged(values[1], 1, 5, 2),
    changed: values[2] !== 0,
    repeat: ranged(values[3], 0, 4, 0),
    budget: [36, 60, 96].includes(values[4]) ? values[4] : 60,
  };
}
function comparisonPage() {
  const cfg = comparisonSettings();
  app.comparison = null;
  main.innerHTML =
    frame("Сравнение режимов", "", button("Исходные параметры", "example", "RefreshCcw")) +
    `<section class="card"><div class="toolbar" id="compareOpts">
    ${select("cmpfamily", lookup(), cfg.family, "Семейство")}
    ${select("cmppair", numOpts(5, "Пара"), cfg.pair, "Пара")}
    ${select("cmpchanged", { 1: "С изменением", 0: "Контрольный" }, Number(cfg.changed), "Вариант")}
    ${select("cmprepeat", Object.fromEntries([0, 1, 2, 3, 4].map((i) => [i, "Перестановка " + i])), cfg.repeat, "Перестановка")}
    ${select("cmpbudget", { 36: "Бюджет 36", 60: "Бюджет 60", 96: "Бюджет 96" }, cfg.budget, "Бюджет")}
    </div></section><div id="compared" aria-live="polite"><div class="blank">Режимы выполняются по очереди…</div></div>`;
  const root = $("#compared");
  api("compare", cfg)
    .then((study) => {
      if (root !== $("#compared")) return;
      app.comparison = study;
      showComparison(root, study, cfg);
    })
    .catch((error) => {
      if (root === $("#compared"))
        root.innerHTML = empty(
          "Сравнение не завершено",
          error.message,
          button("Повторить", "refreshcompare", "RefreshCcw"),
        );
    });
}
const trialName = (t) => (t.config.engine === "replay" ? "Запись Mistral" : app.catalog.modes[t.config.mode]);
function showComparison(root, data, cfg) {
  const desc = app.catalog.families[cfg.family - 1],
    target = data.oracle[0];
  const legend = {
    regular: "Проверка",
    again: "Повтор действия",
    memory: "Из памяти",
    target: "Искомая карточка",
    wrong: "Ложная заявка",
  };
  const lines = [2, 3, 4, 0, 1, 5]
    .filter((n) => data.trials[n])
    .map((n) => {
      const t = data.trials[n],
        score = t.score;
      const label = score.fp ? "Ложная заявка" : score.tp ? "Попадание" : score.fn ? "Пропуск" : "Без заявки";
      const blocks = t.log
        .map((e, j) => {
          const category =
            e.key === target
              ? "target"
              : e.result === "finding"
                ? "wrong"
                : e.result === "reuse"
                  ? "memory"
                  : e.repeat
                    ? "again"
                    : "regular";
          const tip = `${trialName(t)} · шаг ${e.step} · ${e.action} · ${e.key} · ${e.cost} ед. · ${legend[category]}`;
          return `<button class="block ${category}" data-action="trialstep" data-trial="${n}" data-value="${j}" data-key="${esc(e.key)}" style="width:${(100 * e.cost) / cfg.budget}%" aria-label="${esc(tip)}" title="${esc(tip)}" aria-pressed="false"></button>`;
        })
        .join("");
      return `<div class="trialrow" data-arm="${n}">
     <button type="button" class="trialname" data-action="trialstep" data-trial="${n}" data-value="${t.steps - 1}">${esc(trialName(t))}<small>${quantity(t.steps, "шаг", "шага", "шагов")} · ${quantity(t.repeats, "повтор", "повтора", "повторов")}</small></button>
     <div class="trail">${blocks}</div><b class="cost">${t.used}<small> / ${cfg.budget}</small></b><span class="outcome">${tag(label, score.fp ? "conflict" : score.fn ? "gold" : "mint")}</span></div>`;
    })
    .join("");
  const keyline = target
    ? "Изменённая карточка " + target + "."
    : "Контрольный вариант. Эталонных изменений нет.";
  root.innerHTML = `<section class="card">
   ${cardHead("Расход бюджета", desc.description + " " + keyline, button("Данные · JSON", "exportcompare", "Download"))}
   <div class="chartkey">${Object.entries(legend)
     .map(([k, v]) => `<span><i class="${k}"></i>${v}</span>`)
     .join("")}</div>
   <div class="comparison">${lines}</div>
   <div id="picked"></div>
  </section>
  <div class="info">${ic("Info")}<p>${data.trials.length === 6 ? "Последняя строка воспроизводит сохранённый выбор модели." : "Запись Mistral доступна для перестановки 0 и бюджета 60."}</p></div>`;
  const chosen = data.trials[4];
  pickStep(4, chosen.steps - 1);
}
function pickStep(n, j) {
  const trial = app.comparison.trials[n],
    e = trial.log[j];
  if (!e) return;
  app.chosen = [n, j];
  $$(".trialrow").forEach((row) => row.classList.toggle("selected", +row.dataset.arm === n));
  $$(".block").forEach((b) => {
    b.setAttribute("aria-pressed", String(+b.dataset.trial === n && +b.dataset.value === j));
    b.classList.toggle("same", b.dataset.key === e.key);
  });
  const result = e.result ? states[e.result] : "В работе";
  const detail =
    e.stage === "inspect"
      ? `Метка «${e.cue}», источник «${e.origin}». ${e.note}.`
      : [
          ["expected", "По правилу"],
          ["observed", "На странице"],
          ["witness", "При повторе"],
        ]
          .filter(([k]) => e[k] != null)
          .map(([k, name]) => name + " · " + stateWord(e[k]))
          .join(" / ");
  const control = (inc, ico, name, disabled) =>
    button("", "movestep", ico, "", `data-value="${inc}" aria-label="${name}" ${disabled ? "disabled" : ""}`);
  $("#picked").innerHTML =
    `<div class="picktop"><div class="actions">${control(-1, "ChevronLeft", "Предыдущий шаг", j === 0)}<span class="mono">${e.step} / ${trial.steps}</span>${control(1, "ChevronRight", "Следующий шаг", j + 1 === trial.steps)}</div><b>${esc(trialName(trial))}</b><span class="push"></span>${button("Запустить с журналом", "starttrial", "Play", "primary")}</div>
    <div class="pickedinfo"><div><code>${esc(e.key)}</code> ${esc(e.role)} · ${esc(e.action)}</div><div>${tag(result, e.result)} <b>${e.cost} ед.</b> · остаток ${trial.config.budget - e.used}</div></div><p>${esc(detail)}${e.result === "reuse" ? " Использован предыдущий вывод по этой карточке." : ""}</p>`;
}
function exportComparison() {
  const data = app.comparison,
    cfg = data.trials[0].config;
  const body = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
  const node = document.createElement("a");
  node.href = URL.createObjectURL(body);
  node.download = `compare-${data.case}-${cfg.repeat}-${cfg.budget}.json`;
  node.click();
  setTimeout(() => URL.revokeObjectURL(node.href), 3000);
}
function contextPage() {
  main.innerHTML =
    frame("Обновление контекста", "", file("Результаты · CSV", "context.csv")) +
    '<div id="contextMain" aria-live="polite"><div class="blank">Сопоставление состояний…</div></div>';
  loadContext().catch(showError);
}
async function loadContext() {
  const generation = ++contextSerial,
    node = $("#contextMain");
  const choice = { ...contextCase };
  const { summary, report, rule } = await api("context", choice);
  if (generation !== contextSerial || !node || node !== $("#contextMain")) return;
  const all = summary.modes,
    local = report.counts,
    desc = app.catalog.families[choice.family - 1],
    saved = all.always.calls - all.read.calls;
  const scoreRows = contextSchemes
    .map((k) => {
      const row = all[k];
      const part = (100 * row.calls) / row.states;
      return `<tr class="${k === "read" ? "chosen" : ""}"><td>${esc(summary.schemes[k])}</td><td><div class="usage"><span class="meter"><b style="width:${part}%"></b></span>${fmt(row.calls)}</div></td><td>${fmt(row.errors)}</td><td>${fmt(row.affected)}</td></tr>`;
    })
    .join("");
  const detail = report.steps
    .map((s) => {
      let action = s.n === 0 ? "Исходное состояние" : s.field ? contextFields[s.field] : "Повтор сообщения";
      const changed = s.field ? `${contextValue(s.before)} → ${contextValue(s.after)}` : "";
      const cells = contextSchemes
        .map((k) => {
          const d = s.decisions[k];
          const bad = d.value !== s.expected;
          return `<td>${tag((bad ? "Ошибка" : d.computed ? "Расчёт" : "Из памяти") + " · " + stateWord(d.value), bad ? "conflict" : d.computed ? "mint" : "plain")}</td>`;
        })
        .join("");
      return `<tr><td class="mono">${String(s.n).padStart(2, "0")}</td><td>${esc(action)}<small>${changed}</small></td><td><b>${stateWord(s.expected)}</b></td>${cells}<td class="cmask">${esc(fieldNames(s.fields))}</td></tr>`;
    })
    .join("");
  node.innerHTML = `
 <div class="stats">
 ${kpi("Состояния", fmt(all.read.states), fmt(summary.histories) + " историй по " + summary.per_card + " состояний", "Layers3", true)}
 ${kpi("Вызовы правила", fmt(all.read.calls), "по прочитанным полям", "Workflow")}
 ${kpi("Повторное использование", pct(saved / all.read.states), fmt(saved) + " решений из памяти", "History")}
 ${kpi("Ошибки", fmt(all.read.errors), "при учёте прочитанных полей", "CheckCheck")}
 </div>
 <section class="card">${cardHead("Когда пересчитывать результат", "Вся серия. Число вызовов не учитывает затраты на наблюдение за полями.", file("Истории · JSONL", "histories.jsonl"))}
 <div class="scroll"><table class="context-total"><thead><tr><th>Правило пересчёта</th><th>Вызовы</th><th>Ошибочные решения</th><th>Истории с ошибкой</th></tr></thead><tbody>${scoreRows}</tbody></table></div></section>
 <section class="card">
 ${cardHead("Разбор одной истории", "", button("Код правила", "source", "CodeXml", "", 'data-value="' + choice.family + '"'))}
 <div class="toolbar" id="contextOptions">${select("ctxfamily", lookup(), choice.family, "Семейство")}${select("ctxpair", numOpts(5, "Пара"), choice.pair, "Пара")}${select("ctxindex", numOpts(6 + choice.pair, "Карточка"), choice.index, "Карточка")}<span class="push"></span><code>${esc(report.key)}</code></div>
 <div class="context-note"><b>${esc(desc.title)}.</b> ${esc(desc.description)}
 <p>В исходном тексте встречаются поля «${esc(fieldNames(rule.fields))}». При первом расчёте прочитаны поля «${esc(fieldNames(report.steps[0].fields))}». При изменении прочитанного поля правило выполняется заново, и список обновляется.</p>
 <details><summary>Исходные значения</summary><div class="ctxattrs">${Object.entries(report.initial)
   .map(([k, v]) => tag(contextFields[k] + " · " + (typeof v === "boolean" ? stateWord(v) : v)))
   .join("")}</div></details></div>
 <div class="scroll"><table class="trace context-trace"><thead><tr><th>Шаг</th><th>Событие</th><th>Эталон</th>${["Всегда", "Номер", "Редакция", "Все поля", "Прочитанные"].map((s, i) => `<th>${s}<small>${local[contextSchemes[i]].calls} расч. · ${local[contextSchemes[i]].errors} ош.</small></th>`).join("")}<th>Поля последнего расчёта</th></tr></thead>
 <tbody>${detail}</tbody></table></div>
 </section>`;
}

function filesDialog() {
  const group = (title, files) =>
    `<section><h3>${esc(title)}</h3><div class="downloads">${files.map(([label, filename]) => file(label + " <small>" + filename.split(".").pop().toUpperCase() + "</small>", filename)).join("")}</div></section>`;
  const series = group("Основная серия", [
    ["Сводный отчёт", "results.md"],
    ["Результаты эпизодов", "episodes.csv"],
    ["Метрики и интервалы", "summary.json"],
    ["Чувствительность к бюджету и меткам", "sensitivity.csv"],
    ["Причины пропусков", "by_stage.csv"],
    ["Разбор по эпизодам", "causes.csv"],
  ]);
  const corpus = group("Задания и разметка", [
    ["Протокол", "protocol.md"],
    ["Каталог семейств", "catalog.json"],
    ["Карточки", "cases.jsonl"],
    ["Эталонные ответы", "oracle.jsonl"],
    ["Проверка разметки", "audit.json"],
    ["Контрольные суммы", "manifest.json"],
  ]);
  const extra = group("Перенос меток и обновление контекста", [
    ["Влияние меток", "ablation.csv"],
    ["Наблюдения по меткам", "rotations.csv"],
    ["Сводка по контексту", "context.json"],
    ["Истории карточек", "histories.jsonl"],
    ["Результаты по историям", "context.csv"],
  ]);
  const llm = app.pilot.model
    ? group("Пилот Mistral", [
        ["Метрики модели", "mistral.json"],
        ["Сравнение трёх режимов", "mistral.csv"],
        ["Решения модели", "choices.jsonl"],
      ])
    : "";
  dialog("Файлы экспериментов", `<div class="filegroups">${series}${corpus}${extra}${llm}</div>`, true);
}

function help(method) {
  dialog(
    method ? "Методика сравнения" : "Метрики",
    method
      ? `
   <h3>Одна карточка, несколько записей</h3><p>Для карточки известны условия показа. Система вычисляет ожидаемое состояние, читает страницу учебного приложения и повторяет наблюдение при расхождении. Первая устойчивая заявка завершает эпизод. Затем независимая по отношению к агентам функция сверяет ключ с разметкой.</p>
   <h3>Два сравнения</h3><p>Сначала при одинаковом порядке сравниваются краткая передача и общая память. Затем при общей памяти меняется только порядок разбора. Одиночный исполнитель и четыре независимые очереди служат ориентирами.</p>
   <h3>Ограничение</h3><p>Генератор чаще изменяет карточки с сильной меткой. Если отключить её вес, доля попаданий адаптивного режима по всему корпусу меняется с 68,6% до 55,2%. Если по очереди передать каждой карточке метки всех остальных, среднее по всем сдвигам составит 51,9%. При фиксированной очереди оно останется равным 58,4%. Это дополнительная проверка на учебных данных.</p>
   <div class="actions">${file("Протокол", "protocol.md")}${file("Чувствительность", "sensitivity.csv")}${file("Перенос меток", "ablation.csv")}</div>`
      : `
<p>Доля попаданий считается на вариантах с изменением. Ложные срабатывания считаются на исправленных вариантах. На круговой диаграмме показаны все эпизоды, включая ложные заявки при наличии другого, пропущенного изменения.</p>
   <p>Охват показывает долю карточек с завершённым разбором. Затраты выражены в условных единицах, отдельно от времени и токенов. Повтором считается повторное выполнение той же операции для той же карточки.</p>
   <div class="actions">${button("Методика", "method", "BookOpen")}</div>`,
  );
}
function showError(e) {
  notify(e.message || "Не удалось выполнить действие");
}
async function openJob(cfg) {
  const data = await api("runs", { ...cfg, project: desk.project });
  if (dlg.open) dlg.close();
  location.hash = "detail/" + data.id;
}
async function handleClick(el) {
  const a = el.dataset.action,
    v = el.dataset.value;
  if (await platformClick(el)) return;
  if (["scope", "engine", "focus", "study"].includes(a)) {
    if (a === "study") {
      app.study = v;
      main.querySelector(".study").outerHTML = sensitivityStudy(app.pilot);
      main.querySelector('.study [aria-pressed="true"]').focus({ preventScroll: true });
      return;
    }
    if (a === "scope") app.scope = v;
    if (a === "engine") {
      app.engine = v;
      app.focusMode = v === "base" ? "adaptive" : "gguf";
    }
    if (a === "focus") app.focusMode = v;
    dash();
    return;
  }
  switch (a) {
    case "trialstep":
      pickStep(+el.dataset.trial, +v);
      break;
    case "movestep": {
      const [n, j] = app.chosen;
      pickStep(n, j + Number(v));
      const next = $("#picked [data-value='" + v + "']");
      if (next && !next.disabled) next.focus({ preventScroll: true });
      else $("#picked [data-action=movestep]:not(:disabled)")?.focus({ preventScroll: true });
      break;
    }
    case "exportcompare":
      exportComparison();
      break;
    case "example":
      if (location.hash === "#compare") comparisonPage();
      else location.hash = "compare";
      break;
    case "refreshcompare":
      comparisonPage();
      break;
    case "starttrial":
      el.disabled = true;
      try {
        await openJob(app.comparison.trials[app.chosen[0]].config);
      } finally {
        el.disabled = false;
      }
      break;
    case "new":
      startDialog("single", +v || 2);
      break;
    case "kind":
      startDialog(
        v,
        +$("#launch [name=family]")?.value || 2,
        dlg.open ? $("#launch")?.dataset.pinned || "" : "",
      );
      break;
    case "group":
      app.group = v;
      families();
      break;
    case "family":
      familyBox(+v);
      break;
    case "source":
      if (dlg.open) dlg.close();
      app.codeFamily = +v;
      location.hash = "code";
      break;
    case "close":
      dlg.close();
      break;
    case "menu":
      document.body.classList.toggle("menuopen");
      if (document.body.classList.contains("menuopen")) $("#rail a.active")?.focus({ preventScroll: true });
      break;
    case "help":
    case "method":
      help(a === "method");
      break;
    case "services":
      app.health = await api("health");
      shell();
      dialog(
        "Сервисы · " + app.catalog.version,
        Object.entries(serviceNames)
          .map(
            ([id, title]) =>
              `<div class="service"><div>${esc(title)}<small>${esc(id)}</small></div>${app.health[id]?.ok ? tag("Работает", "done") : tag("Нет связи", "error")}</div>`,
          )
          .join("") +
          `<p>Локальная LLM · ${app.health.agents?.gguf ? (app.health.agents.loaded ? "загружена" : "доступна по запросу") : "не подключена"}. </p>` +
          button("Проверить", "services", "RefreshCcw"),
      );
      break;
    case "files":
      filesDialog();
      break;
    case "example-json":
      $("#importer textarea").value = JSON.stringify(app.jsonSample, null, 2);
      el.disabled = true;
      break;
    case "repeat": {
      const source = app.current.id;
      el.disabled = true;
      try {
        const next = await api("runs/" + source + "/repeat", {});
        if (location.hash === "#detail/" + source) {
          main.replaceChildren();
          location.hash = "detail/" + next.id;
        }
      } finally {
        el.disabled = false;
      }
      break;
    }
    case "prev":
      app.page--;
      drawHistory();
      break;
    case "next":
      app.page++;
      drawHistory();
      break;
    case "reset":
      app.runFilter = "all";
      desk.runStatus = "all";
      app.runSearch = "";
      runList();
      break;
    case "refresh":
      await view();
      break;
    case "import":
      importBox();
      break;
    case "export": {
      const url = "/api/runs/" + app.current.id + "/";
      dialog(
        "Экспорт отчёта",
        `<div class="downloads">${link("Отчёт · Markdown", url + "md")}${link("Все данные · JSON", url + "json")}${link("Таблица · CSV", url + "csv")}${button("Печать / PDF", "print", "FileText")}</div>`,
      );
      break;
    }
    case "print":
      dlg.close();
      window.print();
      break;
    case "restore":
      await loadCode();
      break;
    case "analyze": {
      const source = $("#editor").value;
      try {
        drawAnalysis(await api("code", app.before ? { source, before: app.before } : { source }));
      } catch (e) {
        $("#analysis").innerHTML = empty("Не удалось разобрать код", e.message, "", "CircleAlert");
      }
      break;
    }
  }
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-action]");
  if (el) {
    e.preventDefault();
    handleClick(el).catch(showError);
  }
  if (dlg.open && e.target.closest('#dialog a[href^="#"]')) dlg.close();
  if (e.target.closest("#rail a")) document.body.classList.remove("menuopen");
});
document.addEventListener("input", (e) => {
  platformInput(e.target);
  if (e.target.closest("#importer textarea"))
    $("#importer [data-action=example-json]").disabled = !!e.target.value;
  if (e.target.id === "familySearch") {
    app.familySearch = e.target.value;
    drawFamilies();
  }
  if (e.target.id === "runSearch") {
    app.runSearch = e.target.value;
    app.page = 1;
    drawHistory();
  }
  if (e.target.closest("#launch")) updateEstimate();
});
document.addEventListener("change", async (e) => {
  const el = e.target;
  platformChange(el);
  if (el.closest("#compareOpts")) {
    location.hash = "compare/" + comparisonFields.map((k) => $("#cmp" + k).value).join("/");
    return;
  }
  if (el.id === "metric" || el.id === "matrix") {
    app[el.id] = el.value;
    dash();
  }
  if (el.id === "runFilter") {
    app.runFilter = el.value;
    app.page = 1;
    drawHistory();
  }
  if (el.id === "codeChoice") await loadCode().catch(showError);
  if (["ctxpair", "ctxindex", "ctxfamily"].includes(el.id)) {
    const field = el.id.slice(3);
    contextCase[field] = Number(el.value);
    if (field !== "index") contextCase.index = 1;
    await loadContext().catch(showError);
    document.getElementById(el.id)?.focus({ preventScroll: true });
  }
  if (["codeFile", "reportfile"].includes(el.id) && el.files[0]) {
    const f = el.files[0];
    if (f.size > (el.id === "codeFile" ? 64000 : 380000)) {
      notify("Слишком большой файл");
      el.value = "";
      return;
    }
    if (el.id === "codeFile") {
      $("#codeChoice").value = "own";
      app.codeFamily = "own";
      app.before = "";
      $("#editor").value = await f.text();
      await handleClick($("[data-action=analyze]"));
    } else {
      $("#importer textarea").value = await f.text();
      $("#importer [data-action=example-json]").disabled = !!$("#importer textarea").value;
    }
    el.value = "";
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target,
    v = Object.fromEntries(new FormData(form)),
    go = form.querySelector("[type=submit]");
  go.disabled = true;
  try {
    if (await platformSubmit(form, v)) return;
    if (form.id === "launch") await openJob(launchData(form, v));
    if (form.id === "importer") {
      const records = JSON.parse(v.raw);
      await openJob({ kind: "import", records });
    }
    if (form.id === "review") {
      const report = app.current;
      if (form.dataset.run !== report?.id || location.hash !== "#detail/" + report.id) return;
      const data = await api("runs/" + report.id + "/review", { ...v, version: report.version });
      if (app.current !== report) return;
      report.version = data.version;
      report.review = v.review;
      report.note = v.note;
      notify("Решение сохранено");
    }
  } catch (err) {
    form.querySelector(".error").textContent = err instanceof SyntaxError ? "Некорректный JSON" : err.message;
  } finally {
    go.disabled = false;
  }
});
dlg.addEventListener("close", () => {
  if (!dlg.open) dlg.replaceChildren();
});
window.addEventListener("hashchange", view);
Promise.all([api("catalog"), api("pilot"), api("health")])
  .then(([catalog, pilot, health]) => {
    catalog.modes = Object.fromEntries(
      ["solo", "parallel", "brief", "shared", "adaptive"].map((k) => [k, catalog.modes[k]]),
    );
    Object.assign(app, { catalog, pilot, health });
    view();
    setInterval(async () => {
      if (document.hidden || !app.platform || dlg.open) return;
      const before = Object.values(app.health).filter((s) => s.ok).length;
      app.health = await api("health").catch(() => ({}));
      if (before !== Object.values(app.health).filter((s) => s.ok).length) shell();
    }, 20000);
  })
  .catch((e) => {
    main.innerHTML = empty("Нет связи с платформой", e.message, "", "CircleAlert");
  });
