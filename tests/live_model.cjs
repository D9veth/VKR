"use strict";
// This check deliberately requires an explicit test port and a local model.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const port = Number(process.argv[2]);
if (!Number.isInteger(port) || port < 1024 || port > 65531) throw new Error("Укажите порт временного стенда");
const base = "http://127.0.0.1:" + port;
(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {}),
  });
  try {
    const p = await browser.newPage({ viewport: { width: 1366, height: 900 } });
    p.setDefaultTimeout(180000);
    const health = await (await p.request.get(base + "/api/health")).json();
    assert.equal(health.agents.gguf, true);
    await p.goto(base + "/#overview");
    await p.waitForSelector(".matrix");
    const outcomes = [];
    for (const engine of ["gguf", "replay"]) {
      await p.locator("button[data-action=new]").first().click();
      await p.selectOption("#launch [name=engine]", engine);
      await p.click("#launch [type=submit]");
      await p.waitForSelector("#review");
      const id = p.url().split("/").pop();
      const item = await (await p.request.get(base + "/api/runs/" + id)).json();
      const r = item.result;
      assert.equal(item.config.engine, engine);
      assert.ok(r.choices.length && r.choices.every((c) => c.total_tokens > 0));
      assert.equal(r.case, "294767c93a9b");
      assert.equal(r.mode, "adaptive");
      const msg = await (await p.request.get(base + "/api/runs/" + id + "/md")).text();
      assert.match(msg, engine === "gguf" ? /Локальный запуск модели/ : /Повтор записи пилота/);
      const refs = r.log.filter((s) => s.stage === "inspect").map((s) => s.ref);
      outcomes.push({
        engine,
        refs,
        used: r.used,
        claim: r.report.score.tp,
        tokens: r.choices.reduce((s, x) => x.total_tokens + s, 0),
      });
      await p.click('a[href="#overview"]');
      await p.waitForSelector(".matrix");
    }
    console.log(JSON.stringify(outcomes));
    console.log(
      "Same choices in fresh run and recording:",
      JSON.stringify(outcomes[0].refs) === JSON.stringify(outcomes[1].refs),
    );
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
