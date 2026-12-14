"use strict";
// This integration suite creates projects, workers and jobs. Run it against a disposable journal.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const port = Number(process.argv[2] || 8890);
const base = "http://127.0.0.1:" + port;
const label = "Проверки " + Date.now(),
  worker = "worker-" + Date.now(),
  renamed = worker + "-a";

(async () => {
  const opt = { headless: true };
  if (process.env.CHROME_BIN) opt.executablePath = process.env.CHROME_BIN;
  const browser = await chromium.launch(opt);
  const p = await browser.newPage({ viewport: { width: 1366, height: 850 }, locale: "ru-RU" });
  const errors = [];
  p.setDefaultTimeout(7500);
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("request", (r) => {
    if (!r.url().startsWith(base + "/")) errors.push(r.url());
  });
  p.on("response", (r) => {
    if (r.status() >= 400) errors.push([r.status(), r.url()]);
  });
  const get = async (path) => (await p.request.get(base + "/api/" + path)).json();
  const button = (a, value) => '[data-action="' + a + '"]' + (value ? '[data-value="' + value + '"]' : "");
  const click = async (selector) => p.locator(selector).first().click();
  const act = async (a, v) => click(button(a, v));
  const wait = async (s) => p.waitForSelector(s);
  const submit = async (s) => click(s + " [type=submit]");
  const text = async (s) => p.locator(s).first().innerText();
  const watchText = async (s, word) =>
    p.waitForFunction(
      ([selector, token]) => document.querySelector(selector)?.innerText.includes(token),
      [s, word],
    );
  const hasModal = async () => p.waitForFunction(() => !document.querySelector("dialog").open);
  const navigate = async (hash) => {
    await click('#rail a[href="#' + hash + '"]');
    await wait('main[data-page="' + hash + '"]');
  };
  const go = async (hash, s) => {
    await p.goto(base + "/#" + hash);
    await wait(s);
  };
  const paused = async (n) =>
    p.waitForFunction(
      (n) =>
        document.querySelectorAll("table.trace tbody tr").length === n &&
        !!document.querySelector("main [data-action=job-action][data-value=step]"),
      n,
    );
  const currentID = () => p.url().split("/").at(-1);
  const row = () => p.locator(".roster tr[data-worker]").filter({ hasText: worker });
  const space = async () => {
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(overflow <= 1, p.url() + " horizontal overflow " + overflow);
  };
  try {
    await p.goto(base + "/");
    await wait(".roster");
    assert.equal(await p.locator("main").getAttribute("data-page"), "agents");
    assert.ok((await p.locator(".roster tbody tr").count()) >= 8);
    await act("projects");
    await click("#dialog .formactions [data-action=edit-project]");
    await p.fill("#projectForm input", label);
    await p.fill("#projectForm textarea", "Изолированный журнал");
    await submit("#projectForm");
    await watchText(".project-button", label);
    const project = (await get("platform")).projects.find((x) => x.name === label);
    assert.equal(project.total, 0);
    await act("add-worker");
    await p.fill("#workerForm input", worker);
    await p.selectOption("#workerForm select", "general");
    await submit("#workerForm");
    await watchText(".inspector-title", worker);
    const wid = await row().getAttribute("data-worker");
    assert.ok(wid);
    await act("assign");
    await wait("#launch");
    assert.equal(await p.inputValue("#launch [name=mode]"), "solo");
    assert.equal(await p.inputValue("#launch [name=slot-general1]"), wid);
    assert.ok(await p.isChecked("#launch [name=stepwise]"));
    await submit("#launch");
    await paused(1);
    const first = currentID();
    await p.reload();
    await paused(1);
    await act("job-action", "step");
    await paused(2);
    await watchText(".transfer", "Правило");
    await act("step-info", "2");
    await wait(".detail-action");
    assert.match(await text(".detail-action"), /Остаток бюджета/);
    await p.keyboard.press("Escape");
    await click(".team-member");
    await watchText(".inspector-title", worker);
    await watchText(".current-task", "На паузе");
    await act("assign");
    await watchText("#teamWarning", "ожидать");
    await p.uncheck("#launch [name=stepwise]");
    await submit("#launch");
    await watchText(".reason", worker);
    const second = currentID();
    assert.notEqual(first, second);
    await act("change-team");
    await wait("#setTeam");
    await p.selectOption("#setTeam select", "");
    await submit("#setTeam");
    await wait("#review");
    assert.notEqual((await get("runs/" + second)).team[0].id, wid);
    await go("detail/" + first, ".transfer");
    await act("job-action", "resume");
    await wait("#review");
    await click(".team-member");
    await watchText(".inspector-title", worker);
    await act("inspector-tab", "history");
    await wait(".past");
    assert.match(await text(".past"), /Читальный зал/);
    await act("inspector-tab", "events");
    await wait(".side-event");
    await click("#inspector [data-action=agent-menu]");
    await act("edit-worker");
    await p.fill("#workerForm input", renamed);
    await submit("#workerForm");
    await watchText(".inspector-title", renamed);
    assert.equal((await get("runs/" + first)).team[0].name, worker);
    await click("#inspector [data-action=agent-menu]");
    await act("role-edit");
    await p.selectOption("#roleForm select", "observe");
    await submit("#roleForm");
    await watchText(".inspector-title", "Наблюдение");
    await p.fill("#agentSearch", renamed);
    assert.equal(await p.locator(".roster tbody tr").count(), 1);
    await p.check("#checkAll");
    await act("batch-worker", "pause");
    await watchText(".roster", "На паузе");
    await act("worker-command", "archive");
    await watchText(".roster", "В архиве");
    await act("worker-command", "restore");
    await watchText(".roster", "На паузе");
    await act("worker-command", "resume");
    await act("worker-filter", "enabled");
    await p.fill("#agentSearch", renamed);
    await watchText(".roster", "Свободен");
    await act("worker-command", "pause");
    await watchText(".roster", "На паузе");
    await act("worker-command", "archive");
    await watchText(".roster", "В архиве");
    await p.keyboard.press("Control+k");
    await p.fill("#globalSearch", "intake-01");
    await p.keyboard.press("Enter");
    await watchText(".inspector-title", "intake-01");
    await act("assign");
    await submit("#launch");
    await paused(1);
    const id = currentID();
    for (let i = 2; i <= 9; i++) {
      await act("job-action", "step");
      await paused(i);
    }
    assert.match(await text(".transfer"), /Страница Да/);
    await act("job-action", "step");
    await wait("#review");
    const reference = await get("runs/" + id);
    assert.equal(reference.result.used, 33);
    assert.equal(reference.result.report.score.tp, 1);
    await click(".observation-links a");
    await wait("#issueForm");
    await p.fill("#issueForm textarea", "Наблюдение воспроизведено");
    await p.selectOption("#issueForm select", "accepted");
    await submit("#issueForm");
    await hasModal();
    await p.waitForFunction(() => document.querySelector("#toast")?.textContent === "Решение сохранено");
    const reviewed = await get("runs/" + id);
    assert.equal(reviewed.issues[0].review, "accepted");
    assert.equal(reviewed.review, "open");
    assert.deepEqual(reviewed.result, reference.result);
    await navigate("events");
    await p.selectOption("#eventScope", "project");
    await p.selectOption("#eventType", "review");
    await watchText("#logbook", "D33B65E");
    await navigate("runs");
    await wait(".history");
    assert.equal(await p.locator(".history tbody tr").count(), 3);
    await act("projects");
    await act("switch-project", "catalog");
    await watchText(".project-button", "Картотека");
    assert.ok(!(await text("#history")).includes(id.slice(0, 7)));
    await navigate("agents");
    await act("worker-filter", "enabled");
    await p.fill("#agentSearch", "");
    await p.selectOption("#roleFilter", "general");
    await click(".worker-name");
    await act("assign");
    await submit("#launch");
    await paused(1);
    const stopped = currentID();
    await act("job-action", "cancel");
    await watchText(".process", "Отменён");
    assert.equal((await get("runs/" + stopped)).state, "cancelled");
    await p.setViewportSize({ width: 375, height: 812 });
    await go("agents", ".roster");
    await space();
    await click(".worker-name");
    await wait("#inspector");
    await act("assign");
    await wait("#launch");
    await space();
    assert.ok(
      await p.evaluate(
        () => document.querySelector("dialog").scrollWidth <= document.querySelector("dialog").clientWidth,
      ),
    );
    await p.keyboard.press("Escape");
    await click("#inspector [data-action=dismiss]");
    await click("#top [data-action=menu]");
    await navigate("events");
    await wait("#logbook");
    await space();
    await go("overview", ".matrix");
    assert.doesNotMatch(await text("#main"), /нажмите|выберите .*чтобы/i);
    assert.deepEqual(errors, []);
    console.log(
      "OK · project scope, agent lifecycle, pinned slot, queue reassignment, step, resume, cancellation, input and evidence, independent decisions, events, mobile",
    );
  } catch (e) {
    console.error(
      "Page state",
      p.url(),
      await p
        .locator("dialog[open], main")
        .allInnerTexts()
        .then((s) => s.join(" ").slice(-720)),
    );
    throw e;
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
