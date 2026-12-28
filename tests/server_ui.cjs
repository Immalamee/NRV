const { chromium } = require("playwright");
const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const out = process.env.NRV_UI_SCREENSHOTS;
const base = process.env.NRV_UI_TEST_URL;
const desktop = process.env.NRV_DESKTOP_URL;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  const errors = [];
  try {
    const open = async (url, width = 1366, height = 768, scale = 1) => {
      const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale });
      const p = await ctx.newPage();
      p.setDefaultTimeout(15000);
      p.on("pageerror", (e) => errors.push(e.stack || e.message));
      p.on("response", (r) => {
        if (r.status() >= 400) console.log(r.status(), new URL(r.url()).pathname);
      });
      await p.goto(url);
      await loadInterface(p);
      await p.evaluate(() => showPage("optical"));
      return p;
    };
    const save = async (p, id, v) => {
      const response = p.waitForResponse(
        (r) => r.request().method() === "PUT" && r.url().endsWith("/workspace"),
      );
      await p.fill("#" + id, v);
      await p.keyboard.press("Tab");
      const res = await response;
      assert.ok(res.ok(), await res.text());
    };
    const shot = async (p, name) => {
      await sleep(350);
      await p.screenshot({ path: path.join(out, name + ".png") });
    };
    const chat = async (cpu) => {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
      const p = await ctx.newPage();
      await p.goto(base);
      await loadInterface(p);
      await p.evaluate(() => {
        if (state.lang !== "en") toggleLanguage();
      });
      const input = p.locator("#hubInput");
      const query = "Explain diffraction briefly in one sentence.";
      await input.fill(query);
      const started = Date.now();
      const response = p.waitForResponse((r) => r.url().endsWith("/hub/ask"), { timeout: 135000 });
      await input.press("Enter");
      const result = await (await response).json();
      await p.waitForFunction(() => !document.querySelector("#hubSend").disabled);
      await shot(p, cpu ? "cpu" : "offline");
      if (cpu) {
        assert.ok(result.model_answer, JSON.stringify(result).slice(0, 300));
        console.log("CPU chat ms", Date.now() - started, result.response_meta);
      } else {
        assert.ok(result.model_warning);
        assert.equal(await input.inputValue(), query);
      }
      await ctx.close();
    };
    if (process.env.NRV_CPU_ONLY) {
      await chat(true);
      return;
    }
    await chat(false);
    const [a, b] = await Promise.all([open(base), open(base)]);
    for (const [p, v] of [
      [a, "31"],
      [b, "42"],
    ]) {
      for (const [key, value] of [
        ["wsProjectile", "H-1"],
        ["wsTarget", "Ca-40"],
        ["wsEnergy", v],
      ])
        if ((await p.inputValue("#" + key)) !== value) await save(p, key, value);
    }
    const verify = async () => {
      for (const [p, v] of [
        [a, "31"],
        [b, "42"],
      ]) {
        await p.reload();
        await loadInterface(p);
        await p.evaluate(() => showPage("optical"));
        assert.equal(await p.inputValue("#wsEnergy"), v);
        await shot(p, "owner-" + v);
      }
    };
    await verify();
    const tab = await a.context().newPage();
    await tab.goto(base);
    await loadInterface(tab);
    assert.equal(await tab.inputValue("#wsEnergy"), "31");
    await tab.close();
    console.log("31/42 and tab passed");
    const launch = async (p) => {
      await p.waitForFunction(() => !state.initialPotentialRequest);
      const started = p.waitForResponse(
        (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
      );
      await p.click('[data-click="runOptical:false"]');
      const r = await started;
      assert.ok(r.ok(), await r.text());
      return (await r.json()).id;
    };
    const [idA, idB] = await Promise.all([launch(a), launch(b)]);
    assert.notEqual(idA, idB);
    await a.locator(".es-cancel").click();
    await Promise.all(
      [a, b].map((p) =>
        p.waitForFunction(() => !state.activeOpticalJob && !state.opticalSubmitting, null, {
          timeout: 60000,
        }),
      ),
    );
    const job = async (p, id) => (await p.request.get(base + "/api/jobs/" + id)).json();
    assert.equal((await job(a, idA)).status, "cancelled");
    const result = await job(b, idB);
    assert.equal(result.status, "completed", result.error);
    assert.equal(result.result.input.energy_mev, 42);
    assert.equal((await a.request.get(base + "/api/jobs/" + idB)).status(), 404);
    if (process.env.NRV_RESTART_FILE) {
      const signal = process.env.NRV_RESTART_FILE;
      fs.writeFileSync(signal, "restart");
      for (let i = 0; i < 200 && !fs.existsSync(signal + ".ok"); i++) await sleep(200);
      assert.ok(fs.existsSync(signal + ".ok"));
      await verify();
    }
    await b.click('[data-page="trace"]');
    await b.waitForFunction(
      (id) => [...document.querySelector("#savedWorkflow").options].some((o) => o.value === id),
      idB,
    );
    await b.selectOption("#savedWorkflow", idB);
    await b.locator("#optical.active").waitFor();
    await b.locator("#opticalCrossChart svg").waitFor();
    await shot(b, "history42");
    const repeat = await launch(b);
    await b.waitForFunction(() => !state.activeOpticalJob && !state.opticalSubmitting);
    assert.deepEqual((await job(b, repeat)).result.series, result.result.series);
    const third = await launch(a);
    await save(a, "wsEnergy", "35");
    await a.waitForFunction(() => !state.activeOpticalJob && !state.opticalSubmitting);
    assert.equal((await job(a, third)).result.input.energy_mev, 31);
    assert.equal(await a.inputValue("#wsEnergy"), "35");
    assert.equal(await a.evaluate(() => state.opticalResult?.input?.energy_mev === 31), false);
    console.log("cancel, history, offline replay, edit while running passed");
    await a.evaluate(() => showPage("experiments"));
    const upload = a.waitForResponse((r) => r.url().endsWith("/datasets/import-table"));
    await a.setInputFiles("#experimentCsvFile", {
      name: "angles.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("theta_deg,dsdo_mb_sr,error_mb_sr\n10,25,1\n20,20,1\n30,15,1\n40,10,1\n50,5,1\n"),
    });
    const uploaded = await upload;
    assert.ok(uploaded.ok(), await uploaded.text());
    const record = (await uploaded.json()).record;
    await a.waitForFunction((id) => state.experimentMatches?.[0]?.id === id, record.id);
    assert.ok(!(await (await b.request.get(base + "/api/kb/datasets")).text()).includes(record.id));
    await shot(a, "import");
    await a.evaluate(() => showPage("optical"));
    await a.click('[data-es-mode="professional"]');
    if (!(await a.isVisible('[data-click="saveWorkspaceFile"]'))) await a.click(".es-extras > summary");
    const downloaded = a.waitForEvent("download");
    await a.click('[data-click="saveWorkspaceFile"]');
    const file = await downloaded;
    const saved = JSON.parse(fs.readFileSync(await file.path(), "utf8"));
    assert.equal(saved.selected_dataset_id, record.id);
    await save(a, "wsEnergy", "37");
    const restored = a.waitForResponse(
      (r) =>
        r.request().method() === "PUT" &&
        r.url().endsWith("/workspace") &&
        r.request().postDataJSON().energy_mev === saved.workspace.energy_mev,
    );
    await a.setInputFiles("#workspaceFile", await file.path());
    assert.ok((await restored).ok());
    await a.waitForFunction(
      (value) => Number(document.querySelector("#wsEnergy").value) === value,
      saved.workspace.energy_mev,
    );
    assert.equal(await b.inputValue("#wsEnergy"), "42");
    await a.context().clearCookies();
    await a.fill("#wsEnergy", "56");
    await a.keyboard.press("Tab");
    await a.waitForURL("**/static/session-ended.html#*");
    await a.locator("main a:visible").waitFor();
    assert.equal(await a.locator("#wsEnergy").count(), 0);
    await shot(a, "expired");
    await a.locator("main a:visible").click();
    await a.waitForURL(base + "/");
    await loadInterface(a);
    assert.notEqual(await a.inputValue("#wsEnergy"), "35");
    assert.equal((await (await a.request.get(base + "/api/jobs")).json()).items.length, 0);
    console.log("CSV, workspace round trip, session expiry passed");
    for (const [url, profile] of [
      [base, "Server"],
      [desktop, "Desktop"],
    ]) {
      if (!url) continue;
      const p = await open(url);
      const ext = path.join(out, profile + "-zoom");
      fs.mkdirSync(ext, { recursive: true });
      fs.writeFileSync(
        path.join(ext, "manifest.json"),
        JSON.stringify({
          name: "Local zoom test",
          version: "1",
          manifest_version: 3,
          permissions: ["tabs"],
          background: { service_worker: "zoom.js" },
        }),
      );
      fs.writeFileSync(
        path.join(ext, "zoom.js"),
        "chrome.tabs.onUpdated.addListener((id,change,tab)=>{if(tab.url?.startsWith(" +
          JSON.stringify(url + "/") +
          ')&&change.status==="complete")chrome.tabs.setZoom(id,1.25)})',
      );
      const zoom = await chromium.launchPersistentContext("", {
        channel: "msedge",
        args: ["--disable-extensions-except=" + ext, "--load-extension=" + ext],
        viewport: { width: 1920, height: 1080 },
      });
      try {
        const z = zoom.pages()[0];
        await z.goto(url);
        await loadInterface(z);
        await z.waitForFunction(() => innerWidth === 1536 && devicePixelRatio === 1.25);
        await z.evaluate(() => showPage("optical"));
        for (const lang of ["ru", "en"]) {
          await z.evaluate((lang) => {
            if (state.lang !== lang) toggleLanguage();
          }, lang);
          await z.click('[data-es-mode="professional"]');
          await shot(z, profile + "125-" + lang);
          assert.ok(await z.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        }
      } finally {
        await zoom.close();
      }
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ]) {
        await p.setViewportSize({ width, height });
        for (const lang of ["ru", "en"]) {
          await p.evaluate((lang) => {
            if (state.lang !== lang) toggleLanguage();
          }, lang);
          await p.click('[data-es-mode="professional"]');
          await p.evaluate(() => scrollTo(0, 0));
          await shot(p, profile + width + lang);
          if (!(await p.isVisible("#solverMode"))) await p.click(".es-extras > summary");
          assert.equal(await p.isVisible("#addCalculator"), profile === "Desktop");
          await p.locator(".es-extras").scrollIntoViewIfNeeded();
          await shot(p, profile + width + lang + "-controls");
          assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        }
      }
      await p.close();
    }
    assert.deepEqual(errors, []);
    console.log("Server browser passed");
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
