"use strict";

// Geometric role marks also identify the four operations in a team.
function mark(role, n = 26) {
  const paths = {
    inspect:
      '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4.3"/><circle cx="12" cy="12" r="1.25" fill="currentColor" stroke="none"/>',
    plan: '<path d="M12 3 21 8 12 13 3 8Z M3 12l9 5 9-5 M3 16l9 5 9-5"/>',
    observe: '<path d="M2.5 12Q12 -1.5 21.5 12Q12 25.5 2.5 12Z"/><circle cx="12" cy="12" r="3.1"/>',
    verify: '<path d="m3 12 5 5L18 6 M10 15l3 3 8-9"/>',
    general:
      '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>',
  };
  return `<span class="role-mark ${role}" style="--symbol:${n}px"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[role]}</svg></span>`;
}
const statusTab = (worker, filter) =>
  ({
    enabled: worker.state !== "archived",
    free: worker.status === "available",
    busy: !!worker.active && worker.state === "enabled",
    paused: worker.state === "paused",
    archived: worker.state === "archived",
  })[filter];
const roleMap = () => Object.fromEntries(roleOrder.map((r) => [r, app.platform.roles[r]]));
function agentList() {
  const q = desk.search.trim().toLowerCase();
  const data = app.platform.agents.filter(
    (a) =>
      statusTab(a, desk.filter) &&
      (!desk.role || a.role === desk.role) &&
      [a.name, a.id, app.platform.roles[a.role], a.active?.title].join(" ").toLowerCase().includes(q),
  );
  if (desk.order)
    data.sort((a, b) => {
      const val = (x) =>
        desk.order === "role"
          ? app.platform.roles[x.role]
          : desk.order === "status"
            ? busyLabels[x.status]
            : x[desk.order];
      return (
        (desk.desc ? -1 : 1) *
        (typeof val(a) === "number" ? val(a) - val(b) : val(a).localeCompare(val(b), "ru", { numeric: true }))
      );
    });
  return data;
}

function agentsPage(id) {
  const w = account(id);
  if (w) {
    if (desk.selected !== id || !agentList().some((a) => a.id === id)) {
      desk.filter = w.state === "archived" ? "archived" : "enabled";
      desk.search = "";
      desk.role = "";
      desk.inspector = "profile";
    }
    desk.selected = id;
    desk.hideProfile = false;
  } else if (slim.matches) {
    desk.selected = "";
    desk.hideProfile = true;
  } else if (!id) {
    desk.hideProfile = false;
  }
  main.innerHTML = `<div id="agentPage">
    <section class="listpane">
      <div id="agentTitle"></div><div id="workerTabs"></div>
      <div id="agentFilters">${finder("agentSearch", "Поиск агентов", desk.search)}
      ${select("roleFilter", { "": "Все роли", ...roleMap() }, desk.role, "Роль")}<div class="push"></div>
      ${iconBtn("Обновить список", "fetch-workers", "RefreshCcw")}</div>
      <div id="bulk"></div><div id="registry"></div><div id="queue"></div>
    </section>
    <button class="inspector-shade" type="button" aria-label="Закрыть панель" data-action="dismiss"></button>
    <aside id="inspector" aria-label="Профиль агента" tabindex="-1"></aside></div>`;
  drawAgents();
}
function repaintProfile() {
  const pane = $("#agentPage");
  if (!pane) return;
  pane.classList.toggle("inspecting", Boolean(desk.selected));
  const overlay = Boolean(desk.selected) && slim.matches;
  for (const node of [$("#rail"), $("#top"), $(".listpane")]) node.inert = overlay;
  $("#inspector").setAttribute("role", overlay ? "dialog" : "complementary");
  if (overlay) $("#inspector").setAttribute("aria-modal", "true");
  else $("#inspector").removeAttribute("aria-modal");
  if (!desk.selected) {
    $("#inspector").innerHTML = "";
    return;
  }
  profileContent();
  if (desk.worker?.profile.id !== desk.selected) loadWorker().catch(showError);
}
function drawAgents() {
  if (!$("#registry")) return;
  const data = agentList(),
    all = app.platform.agents;
  const count = (group) => all.filter((a) => statusTab(a, group)).length;
  $("#agentTitle").innerHTML = countHead(
    "Агенты",
    count("enabled"),
    button("Добавить агента", "add-worker", "Plus"),
  );
  $("#workerTabs").innerHTML = tabs(
    "worker-filter",
    [
      ["enabled", "Все", count("enabled")],
      ["free", "Свободны", count("free")],
      ["busy", "Заняты", count("busy")],
      ["paused", "На паузе", count("paused")],
      ["archived", "Архив", count("archived")],
    ],
    desk.filter,
  );
  for (const [id] of desk.checked) if (!data.some((a) => a.id === id)) desk.checked.delete(id);
  if (!data.some((a) => a.id === desk.selected)) {
    desk.selected = (!slim.matches && !desk.hideProfile && data[0]?.id) || "";
    desk.worker = null;
    desk.inspector = "profile";
  }
  if (location.hash.startsWith("#agents/") && location.hash !== "#agents/" + desk.selected) {
    const uri = desk.selected ? "#agents/" + desk.selected : "#agents";
    history.replaceState(null, "", uri);
  }
  const header = (id, label) =>
    `<th class="col-${id}" aria-sort="${desk.order === id ? (desk.desc ? "descending" : "ascending") : "none"}"><button type="button" data-action="order" data-value="${id}">${label}${ic(desk.order !== id ? "ArrowUpDown" : desk.desc ? "ArrowDown" : "ArrowUp", 13)}</button></th>`;
  $("#registry").innerHTML = data.length
    ? `<table class="roster"><thead><tr>
    <th class="choose"><input type="checkbox" id="checkAll" aria-label="Выбрать всех в списке"></th>
    ${header("name", "Агент")}${header("role", "Роль")}${header("status", "Состояние")}${header("jobs", "Проверки")}
    <th class="dots"></th></tr></thead>
    <tbody>${data
      .map(
        (a) => `<tr data-worker="${a.id}" class="${a.id === desk.selected ? "picked" : ""}">
      <td class="choose"><input type="checkbox" aria-label="Выбрать ${esc(a.name)}" data-check="${a.id}" ${desk.checked.has(a.id) ? "checked" : ""}></td>
      <td><button class="worker-name" data-action="pick-worker" data-value="${a.id}" aria-expanded="${a.id === desk.selected}">${mark(a.role)}<span>${clip(a.name)}<small>${esc(app.platform.roles[a.role])}</small></span></button></td>
      <td class="col-role">${esc(app.platform.roles[a.role])}</td>
      <td>${mini(busyLabels[a.status], a.status)}${a.active ? `<a href="#detail/${a.active.id}" class="row-active">${esc(a.active.title.split(" · ")[0])} / ${a.active.id.slice(0, 6)}</a>` : ""}</td>
      <td class="col-jobs">${fmt(a.jobs)}</td><td class="dots">${iconBtn("Управление · " + a.name, "agent-menu", "Ellipsis", a.id)}</td></tr>`,
      )
      .join("")}</tbody></table>`
    : empty(
        desk.search || desk.role
          ? "Совпадений нет"
          : {
              archived: "Архив пуст",
              busy: "Все агенты свободны",
              paused: "Нет агентов на паузе",
              free: "Нет свободных агентов",
              enabled: "Нет агентов",
            }[desk.filter],
        "",
        desk.search || desk.role ? button("Сбросить фильтры", "reset-worker") : "",
        "Boxes",
      );
  $("#registry")
    .querySelectorAll("tr[data-worker]")
    .forEach((row) =>
      row.addEventListener("click", (ev) => {
        if (!ev.target.closest("button,a,input,.choose")) selectWorker(row.dataset.worker);
      }),
    );
  paintBulk();
  const queue = app.platform.pending.filter((j) => j.state === "queued");
  $("#queue").innerHTML = queue.length
    ? `<h3>В очереди · ${queue.length}</h3>${queue.map((j) => `<div>${byJob(j.id, j.title)}<span>${esc(j.reason)}</span></div>`).join("")}`
    : "";
  repaintProfile();
}
function paintBulk() {
  const all = $("#checkAll"),
    n = desk.checked.size;
  if (all) {
    all.checked = n === agentList().length;
    all.indeterminate = n > 0 && !all.checked;
  }
  for (const el of $$("[data-check]")) {
    el.checked = desk.checked.has(el.dataset.check);
    el.closest("tr").classList.toggle("checked", el.checked);
  }
  if (!n) {
    $("#bulk").innerHTML = "";
    return;
  }
  const workers = [...desk.checked.keys()].map(account);
  const batchBtn = (title, act, key, icon) =>
    workers.some((w) => w.state === key)
      ? button(title, "batch-worker", icon, "quiet", `data-value="${act}"`)
      : "";
  $("#bulk").innerHTML =
    `<div class="selection"><span>Выбрано ${n}</span><div class="push"></div>${batchBtn("На паузу", "pause", "enabled", "Pause")}${batchBtn("Возобновить", "resume", "paused", "Play")}${batchBtn("Восстановить", "restore", "archived", "Archive")}${iconBtn("Снять выделение", "uncheck", "X")}</div>`;
}
function selectWorker(id, focus = false) {
  if (!account(id)) return;
  desk.selected = id;
  desk.hideProfile = false;
  desk.inspector = "profile";
  desk.worker = null;
  history.replaceState(null, "", "#agents/" + id);
  drawAgents();
  if (focus || slim.matches) $("#inspector").focus({ preventScroll: true });
  if (slim.matches) $("#inspector").scrollTop = 0;
}
function closeProfile() {
  const id = desk.selected;
  desk.hideProfile = true;
  desk.selected = "";
  desk.worker = null;
  history.replaceState(null, "", "#agents");
  drawAgents();
  $('button[data-action="pick-worker"][data-value="' + id + '"]')?.focus({ preventScroll: true });
}
async function loadWorker() {
  const id = desk.selected;
  if (!id || app.route !== "agents") return;
  const req = ++desk.request;
  const data = await api("agents/" + id);
  if (app.route !== "agents" || id !== desk.selected || req !== desk.request || !$("#inspector")) return;
  if (JSON.stringify(data) === JSON.stringify(desk.worker)) return;
  desk.worker = data;
  if (desk.inspector !== "profile") profileContent();
}
function profileContent() {
  const a = account(desk.selected);
  if (!a) return;
  const info = desk.worker?.profile.id === a.id ? desk.worker : null;
  const active = a.active,
    enabled = a.state === "enabled",
    archived = a.state === "archived";
  const nav = tabs(
    "inspector-tab",
    [
      ["profile", "Профиль"],
      ["history", "Проверки", a.jobs],
      ["events", "События"],
    ],
    desk.inspector,
  );
  const roleMode = a.role === "general" ? "Универсальный" : app.platform.roles[a.role];
  let body = "";
  if (desk.inspector === "profile") {
    const ops = app.platform.operations;
    body = `<dl class="props">
      <div><dt>Состояние</dt><dd>${mini(busyLabels[a.status], a.status)}</dd></div>
      <div><dt>Назначения</dt><dd>${enabled ? "Разрешены" : archived ? "В архиве" : "Остановлены"}</dd></div>
      <div><dt>Добавлен</dt><dd>${date(a.created)}</dd></div>
      <div><dt>Идентификатор</dt><dd><span class="mono">${a.id}</span>${iconBtn("Скопировать ID", "copy-id", "Copy", a.id)}</dd></div></dl>
      <div class="profile-section"><h3>${a.role === "general" ? "Доступные действия" : "Роли в проверке"}</h3>
      <ol class="operation-path">${ops
        .map(
          (op) => `<li class="${op.id === a.role || a.role === "general" ? "mine" : ""}">${mark(op.id, 23)}
          <div><strong>${esc(op.role)}</strong><small>${esc(op.action)}</small></div>
          <span class="price">${op.cost} ед.</span></li>`,
        )
        .join(
          "",
        )}</ol>${a.role === "inspect" ? '<div class="extra-cost">Выбор по приоритету <span>+1 ед.</span></div>' : ""}
      </div>
      <div class="profile-section"><h3>За всё время</h3><dl class="props">
        <div><dt>Действия</dt><dd>${fmt(a.steps)}</dd></div><div><dt>Затраты</dt><dd>${fmt(a.units)} ед.</dd></div></dl></div>`;
  } else if (!info) body = '<div class="empty-note">Загрузка…</div>';
  else if (desk.inspector === "history") {
    body =
      info.tasks
        .map(
          (
            t,
          ) => `<a class="past" href="#detail/${t.id}">${clip(t.title)}<small>${esc(t.workspace)} · ${date(t.assigned)}</small>
        <div>${mini(statusText[t.state], t.state)}<span>${quantity(t.steps, "шаг", "шага", "шагов")} · ${fmt(t.units)} ед.</span></div></a>`,
        )
        .join("") || '<div class="empty-note">Назначений пока нет</div>';
  } else {
    body =
      info.events
        .map(
          (e) =>
            `<div class="side-event"><time>${date(e.created)}</time>${e.job ? byJob(e.job, e.message) : esc(e.message)}</div>`,
        )
        .join("") || '<div class="empty-note">Событий пока нет</div>';
  }
  const aside = $("#inspector"),
    pos = aside.scrollTop;
  aside.innerHTML = `<div class="inspector-title">${mark(a.role, 38)}<div><h2>${esc(a.name)}</h2><small>${esc(roleMode)}</small></div>${iconBtn("Управление агентом", "agent-menu", "Ellipsis", a.id)}${iconBtn("Закрыть профиль", "dismiss", "X")}</div>
    <div class="worker-actions">${enabled ? button("Назначить", "assign", "Play", "primary", `data-value="${a.id}"`) : ""}${button(archived ? "Восстановить" : enabled ? "На паузу" : "Возобновить", "worker-command", archived ? "Archive" : enabled ? "Pause" : "Play", enabled ? "" : "primary", `data-value="${archived ? "restore" : enabled ? "pause" : "resume"}" data-id="${a.id}" title="${enabled ? "Приостановить новые назначения" : "Изменить доступность"}"`)}${a.state === "paused" && !active ? button("В архив", "worker-command", "Archive", "", `data-value="archive" data-id="${a.id}"`) : ""}</div>
    ${active ? `<div class="current-task"><div>${esc(active.workspace)} · ${statusText[active.state]}</div>${byJob(active.id, active.title)}<small>${active.position.role ? "Далее · " + esc(active.position.role) + " · " : ""}${fmt(active.progress)} / ${active.total ? fmt(active.total) : "…"}${active.kind === "series" ? " эп." : " ед."}</small>${a.state === "paused" ? "<small>Новые назначения остановлены</small>" : ""}</div>` : ""}
    ${nav}<div class="profile-content">${body}</div>`;
  aside.scrollTop = pos;
}
function workerMenu(id) {
  const a = account(id);
  const cmd = (key, label, icon, value = id) =>
    button(label, key, icon, "quiet", `data-value="${value}" data-id="${id}"`);
  dialog(
    a.name,
    `<div class="commands">${a.state === "enabled" ? cmd("assign", "Назначить проверку", "Play") : ""}
      ${cmd("edit-worker", "Переименовать", "Pencil")}${a.state !== "archived" && !a.active ? cmd("role-edit", "Изменить роль", "ArrowRightLeft") : ""}
      ${
        a.state === "archived"
          ? cmd("worker-command", "Восстановить на паузе", "Archive", "restore")
          : a.state === "enabled"
            ? cmd("worker-command", "Приостановить новые назначения", "Pause", "pause")
            : cmd("worker-command", "Возобновить назначения", "Play", "resume") +
              (!a.active ? cmd("worker-command", "В архив", "Archive", "archive") : "")
      }</div>`,
  );
  dlg.classList.add("narrow");
}
function editWorker(id) {
  const a = account(id);
  dialog(
    a ? "Переименовать агента" : "Новый агент",
    `<form id="workerForm" data-id="${a?.id || ""}" data-revision="${a?.revision || 0}">${named("Имя агента", a?.name)}
      ${a ? "" : dropdown("role", "Роль", roleMap(), desk.role || "inspect", true)}
      ${formFooter(a ? "Сохранить" : "Добавить агента")}</form>`,
  );
  $("#workerForm input").focus();
}
function identity(a) {
  return { id: a.id, revision: a.revision };
}
async function command(action, targets, name, role) {
  if (!targets.length) return;
  await api("agents/actions", {
    action,
    items: targets,
    ...(name ? { name } : {}),
    ...(role ? { role } : {}),
  });
  if (dlg.open) dlg.close();
  desk.checked.clear();
  if (action === "archive" || action === "restore" || action === "rename" || action === "role") {
    desk.filter = action === "archive" ? "archived" : action === "restore" ? "paused" : desk.filter;
    desk.role = "";
    desk.search = "";
    $("#agentSearch").value = "";
    $("#roleFilter").value = "";
    desk.selected = targets[0].id;
    desk.hideProfile = false;
    desk.inspector = "profile";
  }
  await refreshAgents(true);
  notify(
    {
      pause: "Новые назначения приостановлены",
      resume: "Назначения возобновлены",
      archive: "Агент в архиве",
      restore: "Восстановлено на паузе",
      rename: "Имя изменено",
      role: "Роль изменена",
    }[action],
  );
}

let scanRequest = 0;
async function refreshAgents(force = false) {
  const rid = ++scanRequest,
    rev = serial,
    platform = await api("platform");
  if (rev !== serial || rid !== scanRequest || app.route !== "agents" || !$("#registry")) return;
  if (force || JSON.stringify(platform) !== JSON.stringify(app.platform)) {
    app.platform = platform;
    shell();
    drawAgents();
  }
  if (desk.selected) await loadWorker();
}
function roleDialog(a) {
  const roles = roleMap();
  delete roles[a.role];
  dialog(
    "Изменить роль",
    `<form id="roleForm" data-id="${a.id}" data-revision="${a.revision}">
    <div class="role-from">${mark(a.role)}<span>${esc(a.name)} · ${esc(app.platform.roles[a.role])}</span></div>
    ${dropdown("role", "Новая роль", roles, Object.keys(roles)[0], true)}${formFooter("Сохранить")}</form>`,
  );
}
