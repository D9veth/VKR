"use strict";

// Launch, team composition, evidence, decisions and project logs.
function startDialog(kind = "single", family = 2, pinned = "") {
  const single = kind === "single",
    worker = account(pinned),
    gg = app.health.agents?.gguf;
  const mode = worker?.role === "general" ? "solo" : "adaptive";
  const controls = single
    ? dropdown("family", "Сценарий", lookup(), family, true) +
      dropdown("mode", "Режим", app.catalog.modes, mode, true) +
      dropdown("changed", "Вариант", { 1: "С изменением", 0: "Контрольный" }, "1") +
      input("pair", "Пара", 2, 1, 100) +
      dropdown(
        "engine",
        "Выбор карточки",
        {
          rules: "По правилам",
          ...(app.pilot.model ? { replay: "Запись Mistral" } : {}),
          ...(gg ? { gguf: "Локальная Mistral" } : {}),
        },
        "rules",
      ) +
      input("budget", "Бюджет", app.catalog.budget, 1, 500)
    : dropdown("split", "Набор семейств", scopeNames, "all", true) +
      input("pairs", "Пар на семейство", 5, 1, 10) +
      input("repeats", "Перестановок", 5, 1, 5) +
      input("budget", "Бюджет на эпизод", app.catalog.budget, 1, 500) +
      input("seed", "Начальное значение", app.catalog.seed, 0, 2147483647);
  dialog(
    "Новая проверка",
    `<div class="launch-strip">${segmented({ single: "Один сценарий", series: "Серия" }, kind, "kind")}<div class="work-at">${ic("Folder", 15)}${clip(currentProject().name)}</div></div>
    <form id="launch" data-kind="${kind}" data-pinned="${pinned}">
    <div class="launch-grid">
      <div><div class="formgrid">${controls}</div>
        <details class="params"><summary>Параметры эксперимента</summary><div class="formgrid">
        ${single ? input("repeat", "Перестановка", 0, 0, 999) + input("seed", "Начальное значение", app.catalog.seed, 0, 2147483647) : ""}
        ${dropdown("policy", "Приоритет записей", { normal: "Метка и история", off: "Только история", reverse: "Обратный вес метки", static: "Только метка" }, "normal", true)}</div></details><div class="hint" id="estimate"></div>
      </div>
      <section class="team-setup"><h3>Состав команды</h3><div id="teamFields"></div><small id="teamWarning"></small>
      ${single ? `<label class="step-option"><input type="checkbox" name="stepwise" ${pinned ? "checked" : ""}>По шагам</label>` : ""}</section>
    </div>${formFooter("Запустить", "Play")}</form>`,
    true,
  );
  dlg.classList.add("launching");
  updateEstimate();
}
function teamFields(form) {
  const mode = form.elements.mode?.value || "series",
    pinned = account(form.dataset.pinned);
  const el = $("#teamFields");
  if (el.dataset.mode !== mode) {
    const specialists = ["inspect", "plan", "observe", "verify"],
      general = [1, 2, 3, 4].map((i) => "general" + i);
    const slots =
      mode === "series"
        ? [...specialists, ...general]
        : mode === "solo"
          ? general.slice(0, 1)
          : mode === "parallel"
            ? general
            : specialists;
    el.dataset.mode = mode;
    el.innerHTML = slots
      .map((slot) => {
        const role = slot.startsWith("general") ? "general" : slot,
          workers = app.platform.agents.filter((a) => a.role === role && a.state === "enabled");
        const value = pinned?.role === role && (role !== "general" || slot === "general1") ? pinned.id : "";
        const names = Object.fromEntries(workers.map((a) => [a.id, a.name + (a.active ? " · занят" : "")]));
        return `<label class="team-slot">${mark(role, 25)}<span>${esc(mode === "solo" ? "Универсальный" : app.platform.slots[slot])}</span>
        <select name="slot-${slot}" aria-label="${esc(app.platform.slots[slot])}" data-role="${role}">${opt({ "": "Автовыбор", ...names }, value)}</select></label>`;
      })
      .join("");
  }
  const slots = $$("#teamFields select"),
    ids = slots.map((el) => el.value).filter(Boolean);
  for (const s of slots)
    for (const o of s.options) o.disabled = !!o.value && o.value !== s.value && ids.includes(o.value);
  const delayed =
    ids.some((id) => account(id)?.status !== "available") ||
    roleOrder.some(
      (role) =>
        slots.filter((s) => s.dataset.role === role).length >
        app.platform.agents.filter((a) => a.role === role && a.status === "available").length,
    );
  $("#teamWarning").textContent = delayed
    ? "Проверка будет ожидать свободных исполнителей."
    : pinned && !ids.includes(pinned.id)
      ? "Состав команды изменён."
      : "";
}
function updateEstimate() {
  const form = $("#launch");
  if (!form) return;
  teamFields(form);
  const v = Object.fromEntries(new FormData(form));
  if (form.dataset.kind === "single") {
    const adaptive = v.mode === "adaptive";
    if (!adaptive || v.policy !== "normal") form.elements.engine.value = "rules";
    form.elements.engine.disabled = !adaptive || v.policy !== "normal";
    form.elements.policy.disabled = !adaptive;
    if (!adaptive) form.elements.policy.value = "normal";
    const engine = form.elements.engine.value,
      replay = engine === "replay";
    for (const name of ["repeat", "budget", "seed"]) form.elements[name].readOnly = replay;
    form.elements.pair.max = replay ? 5 : 100;
    if (replay) {
      form.elements.repeat.value = "0";
      form.elements.seed.value = app.catalog.seed;
      form.elements.budget.value = app.catalog.budget;
    }
    $("#estimate").textContent = replay
      ? "Запись пилота без запуска модели · пары 1–5"
      : engine === "gguf"
        ? "Локальная модель · расход токенов в отчёте"
        : "";
  } else {
    const n = { all: 20, dev: 12, holdout: 8 }[v.split] * 2 * +v.pairs;
    $("#estimate").textContent = `${fmt(n)} конфигураций · 5 режимов · ${fmt(n * 5 * v.repeats)} эпизодов`;
  }
}
function launchData(form, v) {
  for (const k of ["family", "pair", "pairs", "repeat", "repeats", "seed", "budget"])
    if (k in v) v[k] = +v[k];
  if ("changed" in v) v.changed = v.changed === "1";
  v.stepwise = !!v.stepwise;
  v.selection = {};
  for (const [name, value] of Object.entries(v))
    if (name.startsWith("slot-")) {
      if (value) v.selection[name.slice(5)] = value;
      delete v[name];
    }
  return { kind: form.dataset.kind, ...v };
}
function teamBlock(item) {
  if (!item.team?.length) return "";
  return `<div class="team-roster">${item.team
    .map((a) => {
      const role = app.platform.slots[a.slot];
      const next = item.position?.role === role && activeState(item);
      return `<a href="#agents/${a.id}" class="team-member ${next ? "next" : ""}">${mark(a.role)}<div>
      <b>${clip(a.name)}</b><small>${esc(role)}</small><small>${quantity(a.steps, "шаг", "шага", "шагов")} · ${fmt(a.units)} ед.</small></div>${next ? ic("ArrowRight", 15) : ""}</a>`;
    })
    .join("")}</div>`;
}
function workerCell(step, item) {
  const a = item.team?.find((w) => app.platform.slots[w.slot] === step.role);
  return a
    ? `<a href="#agents/${a.id}" class="actorlink">${esc(a.name)}</a><small>${esc(step.role)}</small>`
    : esc(step.role);
}
function jobActions(item) {
  let actions = "";
  const act = (label, key, icon, primary = false) =>
    button(label, "job-action", icon, primary ? "primary" : "", `data-value="${key}" data-id="${item.id}"`);
  if (item.state === "cancelling") return "";
  if (!item.started && item.kind !== "import") actions += button("Изменить состав", "change-team", "Boxes");
  if (item.state === "paused") {
    if (item.kind === "single") actions += act("Следующий шаг", "step", "Step", true);
    actions += act("Продолжить", "resume", "Play", item.kind !== "single");
  } else if (item.kind !== "import" && !item.hold && !item.stepwise)
    actions += act("Пауза", "pause", "Pause");
  return actions + act("Отменить", "cancel", "Square");
}
function liveView(item) {
  const { position, team } = item,
    active = activeState(item);
  const single = item.kind === "single";
  const log = item.live || [],
    last = log.at(-1),
    budget = item.config.budget;
  const next = team.find((a) => app.platform.slots[a.slot] === position?.role);
  const nextText =
    active && next && position.action && item.state !== "cancelling"
      ? `<div class="next-op"><span>Далее</span>${mark(next.role, 20)}<b>${esc(next.name)}</b>${ic("ArrowRight", 14)}${esc(position.action)}</div>`
      : "";
  const counts = single
    ? `<div><span>Выполнено шагов</span><strong>${fmt(log.length)}</strong></div>
    <div><span>Затраты</span><strong>${fmt(item.progress)} / ${fmt(budget)}</strong></div>
    <div><span>Остаток бюджета</span><strong>${fmt(budget - item.progress)} ед.</strong></div>
    <div><span>Карточка</span><strong class="mono">${esc(last?.key || "—")}</strong></div>`
    : item.kind === "series"
      ? `<div><span>Эпизоды</span><strong>${fmt(item.progress)} / ${fmt(item.total) || "…"}</strong></div>`
      : "";
  const request = Object.entries(item.selection || {})
    .map(
      ([slot, id]) =>
        `<a href="#agents/${id}">${esc(app.platform.slots[slot])} · ${esc(account(id)?.name)}</a>`,
    )
    .join("");
  return `<section class="card process">
    <div class="process-line">${mini(item.hold ? "Остановка после шага" : statusText[item.state], item.state)}${nextText}</div>
    ${item.reason || item.error ? `<p class="reason">${esc(item.reason || item.error)}</p>` : ""}
    ${counts ? `<div class="process-counts">${counts}</div>` : ""}
    ${item.total && active ? `<progress value="${item.progress}" max="${item.total}" aria-label="${single ? "Затраты" : "Готово"}"></progress>` : ""}
    ${team.length ? teamBlock(item) + handoff(item) : request ? `<div class="request">${request}</div>` : ""}</section>
    ${log.length ? `<section class="card">${cardHead("Действия команды")}${traceTable(log, item, true)}</section>` : ""}
    ${item.events.length && !log.length ? `<section class="card">${cardHead("События")}${eventTable(item.events, true)}</section>` : ""}`;
}
function traceTable(log, item, reverse = false) {
  const rows = reverse ? log.slice().reverse() : log;
  return `<div class="scroll"><table class="trace action-log">
    <thead><tr><th>№</th><th>Агент</th><th>Действие</th><th>Карточка</th><th>Результат</th><th>Шаг / всего</th></tr></thead><tbody>
    ${rows
      .map((e) => {
        const note = {
          inspect: `${e.cue}, ${e.origin.toLowerCase()} · ${e.note}`,
          plan: `По правилу · ${stateWord(e.expected)}`,
          observe: `На странице · ${stateWord(e.observed)}`,
          verify: `Повтор · ${stateWord(e.witness)}`,
        }[e.stage];
        return `<tr><td class="mono"><button class="step-number" data-action="step-info" data-value="${e.step}" aria-label="Подробности шага ${e.step}">${String(e.step).padStart(2, "0")}</button></td><td>${workerCell(e, item)}</td><td>${esc(e.action)}<small>${esc(note)}</small></td>
        <td><code>${esc(e.key)}</code><small>${esc(e.ref)}</small></td><td>${e.result ? tag(states[e.result], e.result) : ""} ${e.repeat ? tag("Повтор", "gold") : ""}</td><td>${e.cost} / ${e.used}</td></tr>`;
      })
      .join("")}</tbody></table></div>`;
}

function issueLinks(item) {
  if (!item.issues?.length) return "";
  return `<section class="card">${cardHead("Замечания", "", `<a class="textbtn" href="#issues">Все замечания ${ic("ArrowRight", 14)}</a>`)}
    <div class="observation-links">${item.issues
      .map(
        (i) => `<a href="#issues/${i.id}"><code>${esc(i.card)}</code>${tag(states[i.status], i.status)}
        <span class="push"></span>${mini(reviews[i.review], i.review)}${ic("ChevronRight", 15)}</a>`,
      )
      .join("")}</div></section>`;
}
async function olderIssues() {
  const rev = serial;
  const rows = await api("issues" + projectQuery() + "&before=" + desk.issueCursor);
  if (rev !== serial) return;
  const seen = new Set(desk.issues.map((i) => i.id));
  desk.issues = desk.issues.concat(rows.filter((i) => !seen.has(i.id)));
  desk.issueCursor = rows.length === 1000 ? rows.at(-1).seq : null;
  $("#main .title-line h1 span").textContent = fmt(desk.issues.length);
  drawIssues();
}
function issuesPage(id) {
  const found = desk.issues.find((i) => i.id === id);
  if (found) {
    desk.issueFilter = found.review;
    desk.issueSearch = "";
  }
  main.innerHTML =
    countHead("Замечания", desk.issues.length, button("Импорт JSON", "import", "Upload")) +
    `<div class="issue-list"><div id="issueTabs"></div><div class="issue-tools">${finder("issueSearch", "Карточка или проверка", desk.issueSearch)}${iconBtn("Обновить", "refresh", "RefreshCcw")}</div><div id="observations"></div></div>`;
  drawIssues();
  if (found) issueDialog(found);
}
function drawIssues() {
  const tabsData = [
    ["all", "Все"],
    ["open", "Без решения"],
    ["check", "Перепроверить"],
    ["accepted", "Приняты"],
    ["rejected", "Отклонены"],
  ];
  $("#issueTabs").innerHTML = tabs(
    "issue-filter",
    tabsData.map(([id, text]) => [
      id,
      text,
      desk.issues.filter((i) => id === "all" || i.review === id).length,
    ]),
    desk.issueFilter,
  );
  const items = desk.issues.filter(
    (i) =>
      (desk.issueFilter === "all" || i.review === desk.issueFilter) &&
      [i.card, i.title, i.job, i.note]
        .join(" ")
        .toLowerCase()
        .includes(desk.issueSearch.trim().toLowerCase()),
  );
  $("#observations").innerHTML = items.length
    ? `<div class="scroll"><table class="wide-data"><thead><tr><th>Карточка</th><th>Вывод</th><th>Проверка</th><th>Записей</th><th>Решение</th><th></th></tr></thead><tbody>
    ${items
      .map(
        (
          i,
        ) => `<tr><td><button class="mono textbtn" data-action="issue" data-value="${i.id}">${esc(i.card)}</button></td><td>${tag(states[i.status], i.status)}</td><td>${byJob(i.job, i.title)}<small>${date(i.created)} · ${i.job.slice(0, 7)}</small></td>
    <td>${fmt(i.evidence.refs.length)}</td><td>${mini(reviews[i.review], i.review)}</td><td>${iconBtn("Разобрать " + i.card, "issue", "ChevronRight", i.id)}</td></tr>`,
      )
      .join("")}</tbody></table></div>`
    : empty(
        desk.issues.length ? "В этом списке нет замечаний" : "Нет замечаний",
        "",
        desk.issues.length ? button("Показать все", "issue-filter", "", "", 'data-value="all"') : "",
        "CheckCheck",
      );
  if (desk.issueCursor)
    $("#observations").insertAdjacentHTML(
      "beforeend",
      `<div class="more-events">${button("Более ранние замечания", "older-issues", "History")}</div>`,
    );
}
function issueDialog(i) {
  if (!i) return;
  history.replaceState(null, "", "#issues/" + i.id);
  dialog(
    "Карточка " + i.card,
    `<div class="issue-ref">${tag(states[i.status], i.status)}${byJob(i.job, i.title)}</div>
  <div class="scroll"><table class="evidence"><thead><tr><th>Запись</th><th>Правило</th><th>Страница</th><th>Повтор</th></tr></thead><tbody>
    ${i.evidence.observations.map((o) => `<tr><td><code>${esc(o.ref)}</code></td><td>${stateWord(o.expected)}</td><td>${stateWord(o.observed)}</td><td>${stateWord(o.witness)}</td></tr>`).join("")}</tbody></table></div>
  <form id="issueForm" data-id="${i.id}" data-version="${i.version}">${dropdown("review", "Решение по замечанию", reviews, i.review, true)}
    ${field("note", "Комментарий", `<textarea name="note" rows="3" maxlength="1200">${esc(i.note)}</textarea>`, true)}
    ${formFooter("Сохранить")}</form>`,
  );
  dlg.addEventListener(
    "close",
    () => {
      if (location.hash === "#issues/" + i.id) history.replaceState(null, "", "#issues");
    },
    { once: true },
  );
}

function eventTable(rows, compact = false) {
  if (!rows.length) return empty("Нет событий", "", "", "History");
  return `<div class="scroll"><table class="events ${compact ? "compact" : ""}"><thead><tr><th>Время</th><th>Событие</th><th>Агент</th>${compact ? "" : "<th>Проверка</th>"}</tr></thead>
  <tbody>${rows
    .map((e) => {
      const d = e.data;
      const when = new Date(e.created);
      return `<tr><td title="${esc(e.created)}"><time class="mono">${when.toLocaleTimeString("ru-RU")}</time><small>${when.toLocaleDateString("ru-RU", { month: "short", day: "numeric" })}</small></td>
        <td>${esc(e.message)}${e.kind === "step_result" ? `<small>Шаг ${d.step} · ${esc(d.ref)} · ${d.cost} ед.${d.result ? " · " + esc(states[d.result]) : ""}</small>` : ""}</td>
        <td>${e.worker ? `<a class="actorlink" href="#agents/${e.worker}">${esc(e.agent)}</a>` : "—"}</td>
        ${compact ? "" : `<td>${e.job ? byJob(e.job, e.title) : "—"}<small>${esc(e.workspace || "")}${e.job ? " · " + e.job.slice(0, 7) : ""}</small></td>`}</tr>`;
    })
    .join("")}</tbody></table></div>`;
}
const eventKinds = {
  step_result: "Действия",
  assignment: "Назначения",
  review: "Решения",
  agent: "Агенты",
  done: "Готовые отчёты",
  error: "Ошибки",
};
function eventsPage() {
  main.innerHTML =
    frame("Журнал событий", "", button("Обновить", "event-refresh", "RefreshCcw")) +
    `<div class="event-options">${select("eventScope", { project: currentProject().name, all: "Вся платформа" }, desk.eventScope, "Область журнала")}
      ${select("eventAgent", { "": "Все агенты", ...Object.fromEntries(app.platform.agents.map((a) => [a.id, a.name])) }, desk.eventAgent, "Агент")}
      ${select("eventType", { "": "Все события", ...eventKinds }, desk.eventType, "Тип события")}</div><div id="logbook"></div>`;
  return loadEvents();
}
async function loadEvents(append = false) {
  const target = $("#logbook"),
    gen = ++desk.stamp;
  const query = new URLSearchParams();
  if (desk.eventScope === "project") query.set("project", desk.project);
  if (desk.eventAgent) query.set("worker", desk.eventAgent);
  if (desk.eventType) query.set("kind", desk.eventType);
  if (append && desk.events.length) query.set("before", desk.events.at(-1).seq);
  const rows = await api("events?" + query);
  if (desk.stamp !== gen || !target?.isConnected) return;
  const next = append ? desk.events.concat(rows) : rows;
  if (!append && target.childElementCount && JSON.stringify(desk.events) === JSON.stringify(next)) return;
  desk.events = next;
  desk.appended = append;
  target.innerHTML =
    eventTable(desk.events) +
    (rows.length >= 150
      ? `<div class="more-events">${button("Более ранние события", "more-events", "History")}</div>`
      : "");
}
function historyHead() {
  const reports = app.route === "reports",
    list = app.history;
  const n = reports ? list.filter((i) => i.state === "done").length : list.length;
  const header = $("#runHeading");
  if (!header) return;
  header.innerHTML = countHead(
    reports ? "Отчёты" : "Проверки",
    n,
    reports
      ? button("Импорт JSON", "import", "Upload")
      : button("Запустить серию", "kind", "Layers3", "", 'data-value="series"'),
  );
  if (!reports)
    header.innerHTML += tabs(
      "run-status",
      [
        ["all", "Все", n],
        ["active", "В работе", list.filter(activeState).length],
        ["done", "Завершены", list.filter((i) => i.state === "done").length],
        ["stopped", "Остановлены", list.filter((i) => !activeState(i) && i.state !== "done").length],
      ],
      desk.runStatus,
    );
}
function matchesJob(r, reports) {
  if (reports) return r.state === "done";
  return (
    desk.runStatus === "all" ||
    (desk.runStatus === "active" && activeState(r)) ||
    (desk.runStatus === "done" && r.state === "done") ||
    (desk.runStatus === "stopped" && !activeState(r) && r.state !== "done")
  );
}
function runList() {
  const reports = app.route === "reports";
  main.innerHTML = `<section class="jobs"><div id="runHeading"></div><div class="job-tools">
    ${finder("runSearch", "Название или номер", app.runSearch)}
    ${select("runFilter", reports ? { all: "Все решения", ...reviews } : { all: "Все типы", single: "Один сценарий", series: "Серия", import: "Импорт" }, app.runFilter, "Фильтр")}
    <div class="push"></div>${iconBtn("Обновить", "refresh", "RefreshCcw")}</div><div id="history"></div></section>`;
  historyHead();
  drawHistory();
}

function reassignDialog(item) {
  dialog(
    "Состав команды",
    `<form id="setTeam" data-id="${item.id}" data-revision="${item.team_revision}" data-kind="${item.kind}">
      ${item.kind === "single" ? `<input type="hidden" name="mode" value="${esc(item.config.mode)}">` : ""}
      <div id="teamFields"></div><small id="teamWarning"></small>${formFooter("Сохранить")}</form>`,
  );
  const form = $("#setTeam");
  teamFields(form);
  for (const [slot, id] of Object.entries(item.selection)) {
    const el = form.elements["slot-" + slot],
      a = account(id);
    if (!Array.from(el.options).some((o) => o.value === id)) el.add(new Option(a.name + " · на паузе", id));
    el.value = id;
  }
  teamFields(form);
}
function handoff(item) {
  const p = item.position;
  if (!p?.incoming || !p.role || !activeState(item) || item.state === "cancelling") return "";
  const d = p.incoming;
  const recipient = item.team.find((a) => app.platform.slots[a.slot] === p.role);
  const fields = d.key
    ? [
        ["Карточка", d.key],
        ["Редакция", d.revision],
        ["Тип", d.kind],
        ["Правило", d.expected],
        ["Страница", d.observed],
      ]
    : [
        ["Записей в очереди", p.remaining],
        ["Карточек в памяти", p.known],
      ];
  return `<div class="transfer"><span>Входные данные <b>${esc(recipient?.name)}</b></span>
    ${fields
      .filter(([, v]) => v != null)
      .map(([k, v]) => `<span>${k} <strong>${typeof v === "boolean" ? stateWord(v) : esc(v)}</strong></span>`)
      .join("")}</div>`;
}
function actionDialog(number) {
  const item = app.current;
  const steps = item.result?.log || item.live,
    step = steps[number - 1];
  if (!step) return;
  const actor = item.team?.find((w) => app.platform.slots[w.slot] === step.role);
  const prev = steps
    .slice(0, number - 1)
    .reverse()
    .find((s) => s.ref === step.ref && (item.config.mode !== "parallel" || s.role === step.role));
  const later = steps
    .slice(number)
    .find((s) => s.ref === step.ref && (item.config.mode !== "parallel" || s.role === step.role));
  const who = (e) => e && (item.team?.find((w) => app.platform.slots[w.slot] === e.role)?.name || e.role);
  const before = step.stage === "inspect" ? undefined : prev;
  const after = step.result ? null : later;
  const pair = (key, val) =>
    val == null
      ? ""
      : `<div><dt>${esc(key)}</dt><dd>${esc(typeof val === "boolean" ? stateWord(val) : val)}</dd></div>`;
  const overhead = item.config.mode === "adaptive" && step.stage === "inspect";
  const reused = step.result === "reuse";
  dialog(
    "Шаг " + step.step + " · " + step.action,
    `<div class="detail-action">
    <div class="role-from">${mark(actor?.role || step.stage)}<strong>${esc(who(step))}</strong>${esc(step.role)}</div>
    <dl class="props">
      ${pair("Источник", step.origin + " · " + step.cue + " · " + step.bundle)}
      ${pair("Сообщение", step.ref)}${pair("Карточка", step.key)}${pair("Редакция", step.revision)}
      ${pair("Предыдущий исполнитель", who(before))}
      ${pair("По правилу", step.expected)}${pair("На странице", step.observed)}${pair("При повторе", step.witness)}
      ${pair("Результат", states[step.result])}${reused ? pair("Сохранённый вывод", states[step.previous]) : ""}
      ${pair("Следующий исполнитель", who(after) || (item.position?.ticket === step.ref && activeState(item) ? item.position.role : null))}
      ${pair("Стоимость шага", overhead ? "2 за чтение + 1 за выбор" : step.cost + " ед.")}
      ${pair("Остаток бюджета", item.config.budget - step.used + " ед.")}
    </dl>
    ${step.note ? `<p>${esc(step.note)}</p>` : ""}
    <div class="step-picker">${iconBtn("Предыдущий шаг", "step-info", "ChevronLeft", number - 1, number === 1 ? "disabled" : "")}
      ${number} / ${steps.length}${iconBtn("Следующий шаг", "step-info", "ChevronRight", number + 1, number === steps.length ? "disabled" : "")}</div>
    </div>`,
  );
}
