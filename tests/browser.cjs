"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const base = "http://127.0.0.1:" + Number(process.argv[2] || 8765);
(async () => {
  const options = { headless: true };
  if (process.env.CHROME_BIN) options.executablePath = process.env.CHROME_BIN;
  const browser = await chromium.launch(options);
  const events = [];
  try {
    const p = await browser.newPage({ viewport: { width: 1366, height: 900 }, acceptDownloads: true });
    p.setDefaultTimeout(45000);
    p.on("pageerror", (e) => events.push(e.message));
    p.on("request", (req) => {
      if (!req.url().startsWith(base + "/")) events.push(req.url());
    });
    const click = async (s) => p.locator(s).first().click();
    const wait = async (s) => p.waitForSelector(s);
    const value = async (s) => p.locator(s).first().innerText();
    const start = async () => {
      await click("button[data-action=new]");
      await wait("#launch");
    };
    const download = async (s) => {
      const [download] = await Promise.all([p.waitForEvent("download"), click(s)]);
      assert.equal(await download.failure(), null);
      return fs.readFile(await download.path(), "utf8");
    };
    const readiness = await p.request.get(base + "/ready");
    assert.equal(readiness.status(), 200);
    assert.deepEqual(await readiness.json(), { service: "web", ok: true, database: "PostgreSQL" });
    const services = await (await p.request.get(base + "/api/health")).json();
    assert.deepEqual(Object.keys(services).sort(), ["agents", "reports", "source", "stand", "web"]);
    assert.ok(Object.values(services).every((service) => service.ok));
    await p.goto(base + "/#overview");
    await wait(".matrix");
    assert.equal(await p.locator(".matrix button").count(), 100);
    assert.equal(await value(".hero strong"), "68,6%");
    assert.deepEqual(await p.locator(".outcome tbody tr:nth-child(2) td").allTextContents(), ["42", "76", "118"]);
    assert.deepEqual(await p.locator(".study tbody tr:last-child td").allTextContents(), ["", "68,6%", "51,9%", "−16,7"]);
    await click('[data-action="study"][data-value="budget"]');
    assert.deepEqual(await p.locator(".study tbody td").allTextContents(), [
      "", "33,2%", "49,0%", "+15,8", "", "58,4%", "68,6%", "+10,2", "", "85,2%", "87,0%", "+1,8",
    ]);
    assert.match(await download('.study a[download]'), /^cap,cue,split,mode/);
    await click('[data-action="study"][data-value="labels"]');
    await click("[data-action=scope][data-value=holdout]");
    assert.equal(await value(".hero strong"), "69,0%");
    assert.equal(await p.locator('[data-study="labels"]').count(), 0);
    assert.deepEqual(await p.locator(".study tbody tr:first-child td").allTextContents(), ["", "32,0%", "50,0%", "+18,0"]);
    await click("[data-action=engine][data-value=model]");
    assert.equal(await p.locator(".study").count(), 0);
    await click("[data-action=scope][data-value=all]");
    assert.equal(await value(".hero strong"), "57,0%");
    await click("[data-action=engine][data-value=base]");
    await click("[data-action=focus][data-value=solo]");
    await p.selectOption("#metric", "fpr");
    assert.equal(await value(".hero strong"), "58,4%");
    await click("[data-action=files]");
    const summary = JSON.parse(await download('#dialog [href="/api/files/summary.json"]'));
    assert.equal(summary.all.rows, 5000);
    assert.match(await download('#dialog [href="/api/files/ablation.csv"]'), /rotated,both/);
    assert.match(await download('#dialog [href="/api/files/by_stage.csv"]'), /adaptive,343,42,72/);
    await p.keyboard.press("Escape");
    await click('[data-action=family][data-value="2"]');
    await click("#dialog [data-action=new]");
    await click("#launch [type=submit]");
    await wait("#review");
    assert.equal(await value(".hero strong"), "Верная заявка");
    await p.fill("#review textarea", "Проверка отображения");
    await p.selectOption("#review select", "accepted");
    await click("#review [type=submit]");
    await wait("#toast.shown");
    await p.reload();
    await wait("#review");
    assert.equal(await p.inputValue("#review textarea"), "Проверка отображения");
    await click("[data-action=export]");
    const one = JSON.parse(await download('a[href$="/json"]'));
    const csv = await download('a[href$="/csv"]');
    const md = await download('a[href$="/md"]');
    assert.equal(one.result.steps, 10);
    assert.equal(one.review, "accepted");
    assert.match(md, /Проверка отображения/);
    assert.match(csv, /D33B65E/);
    await p.keyboard.press("Escape");
    await click("[data-action=repeat]");
    await p.waitForFunction((old) => /^#detail\/[a-f0-9]{14}$/.test(location.hash) && !location.hash.includes(old), one.id);
    const repeatId = p.url().split("/").pop();
    await wait(`#review[data-run="${repeatId}"]`);
    const repeated = await (await p.request.get(base + "/api/runs/" + repeatId)).json();
    assert.equal(repeated.parent, one.id);
    assert.equal(repeated.review, "open");
    assert.equal(repeated.note, "");
    assert.equal(await p.inputValue("#review textarea"), "");
    await click("[data-action=source]");
    await wait(".symbol");
    assert.match(await value(".symbol"), /reading_room/);
    await p.fill("#editor", "def f(a, b):\n    return a");
    await click("[data-action=analyze]");
    await p.waitForSelector(".notice");
    assert.match(await value("#analysis"), /параметры/i);
    await click('a[href="#families"]');
    await wait(".family");
    await p.fill("#familySearch", "F09");
    assert.equal(await p.locator(".family").count(), 1);
    const before = (await (await p.request.get(base + "/api/runs")).json()).length;
    await click('a[href="#compare"]');
    await wait(".trialrow");
    assert.equal(await p.locator(".trialrow").count(), 6);
    assert.match(await value("#picked"), /D33B65E/);
    const trials = JSON.parse(await download('[data-action="exportcompare"]'));
    assert.equal(trials.trials[4].used, 33);
    assert.equal(trials.trials[4].fingerprint, one.result.report.fingerprint);
    await click('.trialrow[data-arm="3"] .memory');
    assert.match(await value("#picked"), /C9643F7/);
    assert.ok((await p.locator(".trialrow .block.same").count()) > 5);
    await click('#picked [data-value="-1"]');
    assert.match(await value("#picked"), /13 \/ 20/);
    await p.selectOption("#cmpchanged", "0");
    await p.waitForFunction(() =>
      document.querySelector("#compared .cardhead")?.innerText.includes("Контрольный вариант"),
    );
    await p.selectOption("#cmpbudget", "36");
    await p.waitForFunction(() => document.querySelectorAll(".trialrow").length === 5);
    assert.equal((await (await p.request.get(base + "/api/runs")).json()).length, before);
    await click('[data-action="example"]');
    await wait('.trialrow[data-arm="5"]');
    await click('[data-action="starttrial"]');
    await wait("#review");
    assert.equal(await value(".hero strong"), "Верная заявка");
    await click('a[href="#context"]');
    await wait(".context-trace");
    assert.equal(await p.locator(".context-trace tbody tr").count(), 16);
    assert.equal(await p.locator(".context-total tbody tr").count(), 5);
    assert.match(await value("#contextOptions code"), /5C07C98/);
    assert.match(await value(".context-trace"), /Ошибка/);
    await p.selectOption("#ctxfamily", "16");
    await p.waitForFunction(() => document.querySelector("#contextOptions code")?.textContent === "0149583");
    await p.selectOption("#ctxpair", "1");
    await p.waitForFunction(() => document.querySelectorAll("#ctxindex option").length === 7);
    await click('a[href="#reports"]');
    await wait("[data-action=import]");
    await click("[data-action=import]");
    await click("#importer [data-action=example-json]");
    await click("#importer [type=submit]");
    await wait("#review");
    assert.equal(await p.locator("table.trace tbody tr").count(), 2);
    await click('a[href="#runs"]');
    await wait(".history");
    await start();
    await p.selectOption("#launch [name=engine]", "replay");
    assert.match(await value("#estimate"), /без запуска модели/);
    await click("#launch [type=submit]");
    await wait("#review");
    assert.match(await value("main"), /Расход при исходном запуске/);
    const saved = await (await p.request.get(base + "/api/runs/" + p.url().split("/").pop())).json();
    assert.equal(saved.result.used, 13);
    assert.equal(saved.result.log[0].key, "D33B65E");
    assert.equal(saved.result.report.score.tp, 1);
    await click('a[href="#runs"]');
    await wait(".history");
    await start();
    await click("#dialog [data-action=kind][data-value=series]");
    await click("#launch [type=submit]");
    await wait(".effects");
    const id = p.url().split("/").pop();
    const result = await (await p.request.get(base + "/api/runs/" + id)).json();
    assert.equal(result.result.report.hash, summary.all.hash);
    await click('a[href="#overview"]');
    await wait(".matrix");
    for (const width of [1440, 1024, 960, 800, 768, 660, 390, 320, 375]) {
      await p.setViewportSize({ width, height: 812 });
      assert.ok(await p.evaluate(() => document.body.scrollWidth <= innerWidth), `Page overflows at ${width}px`);
      const overflow = await p.locator(".outcome th, .outcome td, .study th, .study td, .study .scroll, .axis, .plot").evaluateAll(
        (nodes) => nodes.filter((n) => n.clientWidth && n.scrollWidth > n.clientWidth + 1).map((n) => n.innerText),
      );
      assert.deepEqual(overflow, [], `Clipped chart at ${width}px`);
    }
    await click("[data-action=menu]");
    await click('a[href="#families"]');
    await wait(".family");
    assert.equal(await p.inputValue("#familySearch"), "F09");
    await p.fill("#familySearch", "");
    assert.equal(await p.locator(".family").count(), 20);
    await click("[data-action=new]");
    await wait("#launch");
    assert.ok(
      await p.evaluate(
        () => document.querySelector("dialog").scrollWidth <= document.querySelector("dialog").clientWidth,
      ),
    );
    await p.keyboard.press("Escape");
    await click("[data-action=menu]");
    await click('a[href="#context"]');
    await wait(".context-trace");
    assert.ok(await p.evaluate(() => document.body.scrollWidth <= innerWidth));
    await click("[data-action=menu]");
    await click('a[href="#compare"]');
    await wait(".trialrow");
    assert.ok(await p.evaluate(() => document.body.scrollWidth <= innerWidth));
    assert.deepEqual(events, []);
    console.log(
      "OK · dashboard, corpus, five modes, cross-service HTTP, trace, review, repeat, downloads, search, source, imports, replay, context history, matched timelines, mobile",
    );
    console.log("Web and CLI agree on all 5000 rows:", summary.all.hash);
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
