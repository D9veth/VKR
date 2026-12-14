"use strict";

const desk = {
  project: localStorage.getItem("sverka.work") || "catalog",
  selected: "",
  inspector: "profile",
  hideProfile: false,
  filter: "enabled",
  role: "",
  search: "",
  checked: new Map(),
  order: "",
  desc: false,
  issueFilter: "open",
  issueSearch: "",
  eventScope: "all",
  eventAgent: "",
  eventType: "",
  runStatus: "all",
  worker: null,
  stamp: 0,
  request: 0,
};
const slim = matchMedia("(max-width: 1090px)");
const roleOrder = ["inspect", "plan", "observe", "verify", "general"];
const busyLabels = {
  available: "Свободен",
  busy: "Занят",
  held: "Закреплён",
  paused: "На паузе",
  draining: "На паузе",
  archived: "В архиве",
};
const iconBtn = (label, action, icon, data = "", more = "") =>
  `<button type="button" class="icon" aria-label="${esc(label)}" title="${esc(label)}" data-action="${action}" data-value="${esc(data)}" ${more}>${ic(icon, 16)}</button>`;
const mini = (label, type) => `<span class="mini ${type}"><i></i>${esc(label)}</span>`;
const clip = (name) => `<span class="truncate" title="${esc(name)}">${esc(name)}</span>`;
const currentProject = () =>
  app.platform.projects.find((p) => p.id === desk.project) || app.platform.projects[0];
const account = (id) => app.platform.agents.find((w) => w.id === id);
const byJob = (id, text) =>
  `<a class="joblink" href="#detail/${id}">${esc(text)}${ic("ArrowUpRight", 13)}</a>`;
const projectQuery = () => "?project=" + encodeURIComponent(desk.project);
const queueState = (r) => r.state === "queued" || r.state === "running" || r.state === "cancelling";
const activeState = (r) => queueState(r) || r.state === "paused";
const tabs = (action, items, selected) =>
  `<div class="line-tabs">${items.map(([id, text, count]) => `<button type="button" data-action="${action}" data-value="${esc(id)}" aria-pressed="${selected === id}">${esc(text)}${count == null ? "" : `<span>${fmt(count)}</span>`}</button>`).join("")}</div>`;
const finder = (id, label, val = "") =>
  `<label class="search">${ic("Search", 15)}<input type="search" id="${id}" aria-label="${esc(label)}" value="${esc(val)}" placeholder="${esc(label)}"></label>`;
const countHead = (title, n, cmd = "") =>
  `<div class="title-line"><h1>${esc(title)} <span>${fmt(n)}</span></h1><div class="actions">${cmd}</div></div>`;

function changeProject(id) {
  if (desk.project === id) return;
  desk.project = id;
  localStorage.setItem("sverka.work", id);
  desk.issueSearch = "";
  desk.issueFilter = "open";
  desk.eventAgent = "";
  desk.eventType = "";
  desk.runStatus = "all";
  app.runSearch = "";
  app.page = 1;
  app.runFilter = "all";
}

function shell() {
  const active = app.route === "detail" ? "runs" : app.route,
    name = nav.find((n) => n[0] === active)?.[1] || "Агенты";
  const up = Object.values(app.health).filter((x) => x.ok).length;
  const project = currentProject();
  const links = (items) =>
    items
      .map(
        ([route, label, icon]) =>
          `<a href="#${route}" class="nav ${active === route ? "active" : ""}" ${active === route ? 'aria-current="page"' : ""}>${ic(icon, 17)}${label}${route === "runs" && project.active ? `<small>${project.active}</small>` : route === "issues" && project.open ? `<small>${project.open}</small>` : ""}</a>`,
      )
      .join("");
  $("#rail").innerHTML =
    `<a href="#agents" class="brand"><img src="/favicon.svg" width="27" height="27" alt="">Сверка</a>
    <nav aria-label="Рабочая область"><div class="side-label">Рабочая область</div>${links(nav.slice(0, 6))}</nav>
    <nav aria-label="Бенчмарк"><div class="side-label">Бенчмарк</div>${links(nav.slice(6))}
    <button class="nav" data-action="files">${ic("FileDown", 17)}Файлы серии</button></nav>
    <div class="push"></div>
    <button class="nav" data-action="method">${ic("BookOpen", 17)}Методика</button>
    <button class="nav srv" data-action="services">${ic("Server", 17)}Сервисы<span class="push"></span><span class="statusdot ${up === 5 ? "" : "warn"}"></span>${up}/5</button>`;
  $("#top").innerHTML =
    `<button class="icon menu" aria-label="Меню" data-action="menu">${ic("Menu", 21)}</button>
    <button class="project-button" data-action="projects" aria-label="Проекты, выбран ${esc(project.name)}">${ic("Folder", 17)}${clip(project.name)}${ic("ChevronDown", 13)}</button>
    <span class="slash">/</span><span class="crumb-name">${name}</span><div class="push"></div>
    <button type="button" class="quick-find" data-action="find" aria-label="Поиск по платформе">${ic("Search", 16)}<span>Поиск</span><kbd>${/Mac/.test(navigator.platform) ? "⌘ K" : "Ctrl K"}</kbd></button>${primary()}`;
  document.title = `${name} · ${project.name} · Сверка`;
}

function projectsDialog() {
  dialog(
    "Проекты",
    `<div class="project-list">${app.platform.projects
      .map(
        (p) => `<div class="project-option"><button data-action="switch-project" data-value="${p.id}">
  ${ic("Folder", 17)}<span>${clip(p.name)}<small>${p.description ? esc(p.description) + " · " : ""}Проверок ${fmt(p.total)}</small></span>${desk.project === p.id ? ic("Check", 16) : ""}</button>${iconBtn("Изменить проект", "edit-project", "Pencil", p.id)}</div>`,
      )
      .join(
        "",
      )}</div><div class="formactions">${button("Создать проект", "edit-project", "Plus", "primary")}</div>`,
  );
}

function formFooter(text, icon = "") {
  return `<div class="error" role="alert"></div><div class="formactions">${button("Отмена", "close")}<button class="btn primary" type="submit">${icon ? ic(icon, 15) : ""}${esc(text)}</button></div>`;
}
const named = (title, value = "") =>
  field(
    "name",
    title,
    `<input type="text" name="name" required autocomplete="off" maxlength="48" autofocus value="${esc(value)}">`,
    true,
  );

function editProject(id) {
  const p = app.platform.projects.find((p) => p.id === id);
  dialog(
    p ? "Настройки проекта" : "Новый проект",
    `<form id="projectForm" data-id="${p?.id || ""}" data-revision="${p?.revision || 0}">
    ${named("Название", p?.name)}${field("description", "Описание", `<textarea rows="3" maxlength="320" name="description">${esc(p?.description)}</textarea>`, true)}
    <p class="form-meta">Журнал и отчёты проекта хранятся отдельно. Агенты общие для всех проектов.</p>
    ${formFooter(p ? "Сохранить" : "Создать проект")}</form>`,
  );
  $("#projectForm input").focus();
}

function palette() {
  dialog(
    "Поиск",
    `${finder("globalSearch", "Агент, проверка, раздел")}<div id="found" class="results-list"></div>`,
  );
  dlg.classList.add("palette");
  searchResults("");
  $("#globalSearch").focus();
}
function searchResults(q) {
  const matches = (...parts) => parts.join(" ").toLowerCase().includes(q.trim().toLowerCase());
  const rows = [
    ...app.platform.agents
      .filter((a) => matches(a.name, a.id, app.platform.roles[a.role]))
      .map((a) => ["agents/" + a.id, a.name, app.platform.roles[a.role], "Boxes"]),
    ...app.history
      .filter((r) => matches(r.id, r.title, r.kind))
      .map((r) => ["detail/" + r.id, r.title, r.id.slice(0, 7), "History"])
      .slice(0, 12),
    ...nav.filter((x) => matches(x[1])).map(([url, name, ic]) => [url, name, "Раздел", ic]),
  ];
  $("#found").innerHTML =
    rows
      .map(
        ([url, name, kind, icon]) =>
          `<a href="#${url}">${ic(icon, 16)}${clip(name)}<small>${esc(kind)}</small></a>`,
      )
      .join("") || '<div class="empty-note">Совпадений нет</div>';
}
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k" && app.platform) {
    event.preventDefault();
    if (!dlg.open) palette();
    else if ($("#globalSearch")) dlg.close();
    return;
  }
  if (dlg.open) {
    if ($("#globalSearch") && ["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) {
      const results = $$("#found a"),
        idx = results.indexOf(document.activeElement);
      if (event.key === "Enter" && document.activeElement.id === "globalSearch") {
        event.preventDefault();
        results[0]?.click();
      }
      if (event.key !== "Enter") {
        event.preventDefault();
        (results[idx + (event.key === "ArrowDown" ? 1 : -1)] || $("#globalSearch")).focus();
      }
    }
    return;
  }
  if (event.key === "Escape") {
    if (document.body.classList.contains("menuopen")) document.body.classList.remove("menuopen");
    else if (desk.checked.size && app.route === "agents") {
      desk.checked.clear();
      drawAgents();
    } else if (app.route === "agents" && desk.selected) closeProfile();
  }
});

async function view() {
  clearTimeout(timer);
  const n = ++serial;
  const [route, id] = location.hash.slice(1).split("/");
  const current = nav.some((x) => x[0] === route) || route === "detail" ? route : "agents";
  if (app.route !== current) {
    app.page = 1;
    app.runSearch = "";
    app.runFilter = "all";
    desk.runStatus = "all";
    desk.checked.clear();
    desk.worker = null;
  }
  if (current === "agents" && id && !/^[a-f0-9]{14}$/.test(id)) return location.replace("#agents");
  // Detach the old report before an asynchronous navigation can accept another edit.
  if (app.route === "detail" && (current !== "detail" || app.current?.id !== id)) {
    app.current = null;
    main.replaceChildren();
    main.setAttribute("aria-busy", "true");
  }
  app.route = current;
  $("#rail").inert = $("#top").inert = false;
  document.body.classList.remove("menuopen");
  if (dlg.open) dlg.close();
  window.scrollTo(0, 0);
  const schedule = (fn, delay) => {
    if (serial === n)
      timer = setTimeout(async () => {
        if (n !== serial) return;
        try {
          if (!document.hidden && !dlg.open) await fn();
        } catch (e) {
          if (serial === n) {
            showError(e);
            delay = Math.max(5000, delay);
          }
        }
        schedule(fn, delay);
      }, delay);
  };
  try {
    if (current === "detail" && !/^[a-f0-9]{14}$/.test(id)) throw Error("Проверка не найдена");
    const [platform, job, observation] = await Promise.all([
      api("platform"),
      current === "detail" ? api("runs/" + id) : null,
      current === "issues" && /^[a-f0-9]{14}$/.test(id) ? api("issues/" + id) : null,
    ]);
    if (n !== serial) return;
    app.platform = platform;
    changeProject(job?.project || observation?.project || currentProject().id);
    const [history, issues] = await Promise.all([
      api("runs" + projectQuery()),
      current === "issues" ? api("issues" + projectQuery()) : null,
    ]);
    if (n !== serial) return;
    app.history = history;
    shell();
    main.removeAttribute("aria-busy");
    main.dataset.page = current;
    if (current === "agents") {
      agentsPage(id);
      schedule(() => refreshAgents(), 3500);
    }
    if (current === "overview") dash();
    if (current === "families") families();
    if (current === "compare") comparisonPage();
    if (current === "context") contextPage();
    if (current === "code") codePage();
    if (current === "issues") {
      desk.issueCursor = issues.length === 1000 ? issues.at(-1).seq : null;
      desk.issues = issues;
      if (observation && !issues.some((i) => i.id === observation.id)) desk.issues.push(observation);
      issuesPage(id);
    }
    if (current === "events") {
      await eventsPage();
      schedule(() => {
        if (!desk.appended && window.scrollY < 50) return loadEvents();
      }, 4000);
    }
    if (current === "runs" || current === "reports") {
      runList();
      schedule(
        async () => {
          const [h, p] = await Promise.all([api("runs" + projectQuery()), api("platform")]);
          if (n === serial && JSON.stringify(app.history) !== JSON.stringify(h)) {
            app.history = h;
            app.platform = p;
            shell();
            historyHead();
            drawHistory();
          }
        },
        app.history.some(queueState) ? 900 : 4000,
      );
    }
    if (current === "detail") {
      detail(job);
      const load = async () => {
        if (n !== serial) return;
        try {
          const next = await api("runs/" + id);
          if (n !== serial) return;
          if (JSON.stringify(next) !== JSON.stringify(app.current)) {
            detail(next);
            if (!activeState(next)) {
              const data = await api("platform");
              if (n !== serial) return;
              app.platform = data;
              shell();
            }
          }
        } catch (e) {
          if (n === serial) showError(e);
        }
        if (n === serial && activeState(app.current))
          timer = setTimeout(load, app.current.state === "paused" ? 2400 : 450);
      };
      if (activeState(job)) timer = setTimeout(load, job.state === "paused" ? 2400 : 280);
    }
  } catch (e) {
    if (n === serial) main.removeAttribute("aria-busy");
    if (n === serial)
      main.innerHTML = empty(
        "Не удалось открыть страницу",
        e.message,
        button("Обновить", "refresh", "RefreshCcw"),
        "CircleAlert",
      );
  }
}

async function platformClick(el) {
  const { action: a, value: v, id } = el.dataset;
  switch (a) {
    case "projects":
      projectsDialog();
      break;
    case "switch-project":
      changeProject(v);
      dlg.close();
      if (["detail", "issues"].includes(app.route) && location.hash.includes("/"))
        location.hash = app.route === "detail" ? "runs" : "issues";
      else await view();
      break;
    case "edit-project":
      editProject(v);
      break;
    case "find":
      palette();
      break;
    case "pick-worker":
      selectWorker(v, el.matches(":focus-visible"));
      break;
    case "dismiss":
      closeProfile();
      break;
    case "worker-filter":
      desk.filter = v;
      desk.checked.clear();
      desk.hideProfile = false;
      drawAgents();
      break;
    case "reset-worker":
      desk.role = "";
      desk.search = "";
      $("#agentSearch").value = "";
      $("#roleFilter").value = "";
      drawAgents();
      break;
    case "inspector-tab":
      desk.inspector = v;
      profileContent();
      await loadWorker();
      break;
    case "order":
      desk.desc = desk.order === v ? !desk.desc : false;
      desk.order = v;
      drawAgents();
      break;
    case "agent-menu":
      workerMenu(v);
      break;
    case "add-worker":
      editWorker();
      break;
    case "edit-worker":
      editWorker(v);
      break;
    case "copy-id":
      await navigator.clipboard.writeText(v);
      notify("ID скопирован");
      break;
    case "worker-command":
      await command(v, [identity(account(id))]);
      break;
    case "batch-worker": {
      const state = { pause: "enabled", resume: "paused", restore: "archived" }[v];
      await command(v, [...desk.checked.values()].filter((w) => w.state === state).map(identity));
      break;
    }
    case "role-edit":
      roleDialog(account(v));
      break;
    case "step-info":
      actionDialog(+v);
      break;
    case "change-team":
      reassignDialog(app.current);
      break;
    case "assign":
      startDialog("single", 2, v);
      break;
    case "uncheck":
      desk.checked.clear();
      paintBulk();
      break;
    case "fetch-workers":
      await refreshAgents(true);
      break;
    case "job-action": {
      clearTimeout(timer);
      el.disabled = true;
      try {
        await api("runs/" + id + "/" + v, {});
      } finally {
        if (app.route === "detail" && app.current?.id === id) await view();
      }
      break;
    }
    case "issue-filter":
      desk.issueFilter = v;
      if (v === "all") {
        desk.issueSearch = "";
        $("#issueSearch").value = "";
      }
      drawIssues();
      break;
    case "older-issues":
      await olderIssues();
      break;
    case "issue":
      issueDialog(desk.issues.find((i) => i.id === v));
      break;
    case "event-refresh":
      await loadEvents();
      break;
    case "more-events":
      await loadEvents(true);
      break;
    case "run-status":
      desk.runStatus = v;
      app.page = 1;
      historyHead();
      drawHistory();
      break;
    default:
      return false;
  }
  return true;
}
async function platformSubmit(form, v) {
  const id = form.dataset.id;
  if (form.id === "projectForm") {
    const p = await api(
      "projects" + (id ? "/" + id : ""),
      id ? { ...v, revision: +form.dataset.revision } : v,
    );
    changeProject(p.id);
    dlg.close();
    if (app.route === "detail") location.hash = "runs";
    else await view();
    notify(id ? "Изменения сохранены" : "Проект создан");
  } else if (form.id === "workerForm") {
    if (id) await command("rename", [{ id, revision: +form.dataset.revision }], v.name);
    else {
      const data = await api("agents", v);
      desk.role = "";
      desk.search = "";
      desk.filter = "enabled";
      desk.hideProfile = false;
      desk.checked.clear();
      desk.selected = data.id;
      desk.inspector = "profile";
      dlg.close();
      history.replaceState(null, "", "#agents/" + data.id);
      if ($("#agentSearch")) {
        $("#agentSearch").value = "";
        $("#roleFilter").value = "";
      }
      await refreshAgents(true);
      $('[data-worker="' + data.id + '"]')?.scrollIntoView({ block: "nearest" });
      notify("Агент добавлен");
    }
  } else if (form.id === "roleForm") {
    await command("role", [{ id, revision: +form.dataset.revision }], null, v.role);
  } else if (form.id === "setTeam") {
    const { selection } = launchData(form, v);
    await api("runs/" + id + "/team", { selection, team_revision: +form.dataset.revision });
    dlg.close();
    await view();
    notify("Назначения изменены");
  } else if (form.id === "issueForm") {
    await api("issues/" + id + "/review", { ...v, version: +form.dataset.version });
    dlg.close();
    history.replaceState(null, "", "#issues");
    await view();
    notify("Решение сохранено");
  } else return false;
  return true;
}
function platformInput(el) {
  if (el.id === "agentSearch") {
    desk.search = el.value;
    drawAgents();
  }
  if (el.id === "issueSearch") {
    desk.issueSearch = el.value;
    drawIssues();
  }
  if (el.id === "globalSearch") searchResults(el.value);
}
function platformChange(el) {
  if (el.closest("#setTeam")) teamFields($("#setTeam"));
  if (el.id === "roleFilter") {
    desk.role = el.value;
    drawAgents();
  }
  if (el.id === "checkAll" || el.dataset.check) {
    const workers = el.dataset.check ? [account(el.dataset.check)] : agentList();
    for (const a of workers)
      if (el.checked) desk.checked.set(a.id, a);
      else desk.checked.delete(a.id);
    paintBulk();
  }
  if (["eventAgent", "eventScope", "eventType"].includes(el.id)) {
    desk[el.id] = el.value;
    loadEvents().catch(showError);
  }
}
slim.addEventListener("change", () => {
  if (app?.route === "agents" && $("#agentPage")) {
    if (slim.matches && !location.hash.startsWith("#agents/")) {
      desk.selected = "";
      desk.hideProfile = true;
    }
    if (!slim.matches && !desk.selected) desk.hideProfile = false;
    drawAgents();
  }
});
