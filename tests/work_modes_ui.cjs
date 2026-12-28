const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");
(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const p = await browser.newPage({ viewport: { width: 1366, height: 768 } });
    const errors = [],
      jobs = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.method() === "POST" && r.url().endsWith("/api/jobs")) jobs.push(r.postDataJSON());
    });
    await p.goto(process.env.NRV_UI_TEST_URL);
    await loadInterface(p);
    await p.waitForFunction(() => state.hub.sections && document.querySelector("#fitChecks input"));
    await p.evaluate(() => openHubSection("elastic"));
    const mode = (m) => p.locator('[data-es-mode="' + m + '"]');
    const extra = p.locator(".es-extras");
    assert.equal(await p.locator("[data-es-mode]").count(), 2);
    assert.equal(await mode("advanced").getAttribute("aria-pressed"), "true");
    await extra.locator("summary").first().click();
    for (const id of ["solverMode", "calculatorImport", "calculatorFields"]) {
      assert.equal(await p.locator("#" + id).count(), 1);
      assert.equal(await extra.locator("#" + id).count(), 1);
    }
    const check = async (pro) => {
      for (const sel of [
        "#solverMode",
        "#addCalculator",
        "#projectileRadiusR0",
        "#targetRadiusR0",
        "#soV0",
        "#coulombR0",
        "#lmax",
        "#lcut",
        "#radialStep",
        "#rmax",
        "#autoIntegrationGrid",
        "#legacyFitSteps",
        "#legacyFitAccuracy",
        ".es-spin-choices",
        '#fitChecks input[value="spin_orbit_v0"]',
        '[data-click="openAutofitDetails"]',
      ])
        assert.equal(await p.locator("#optical " + sel).isVisible(), pro, sel);
      for (const sel of [
        "#wsProjectile",
        "#wsTarget",
        "#wsEnergy",
        "#wsEnergyFrame",
        "#wsDataset",
        "#experimentSeriesPicker",
        "#realForm",
        "#imagForm",
        "#r0",
        "#a0",
        "#v0",
        "#w0",
        "#angleMin",
        "#angleMax",
        "#angleStep",
        "#fitEngine",
        "#opticalCrossChart",
        "#opticalPotentialChart",
        ".workspace-file-actions",
        '[data-click="runOptical:false"]',
      ])
        assert.ok(
          await p
            .locator("#optical " + sel)
            .first()
            .isVisible(),
          sel,
        );
    };
    await check(false);
    await mode("professional").press("Space");
    await check(true);
    const downloadBytes = async (selector) => {
      const [file] = await Promise.all([p.waitForEvent("download"), p.click(selector)]);
      return require("node:fs").readFileSync(await file.path());
    };
    assert.equal((await downloadBytes("#calculatorImport a[download]")).subarray(0, 2).toString(), "PK");
    for (const [id, value] of Object.entries({ wsProjectile: "H-1", wsTarget: "Ca-40", wsEnergy: "30" })) {
      await p.fill("#" + id, value);
      await p.keyboard.press("Tab");
    }
    await p.waitForTimeout(800);
    await p.waitForFunction(() => !state.initialPotentialRequest);
    await p.selectOption("#fitEngine", "smart");
    await p.locator("#fitBounds summary").click();
    await p.fill("#fitLower", "5");
    await p.fill("#fitUpper", "95");
    await p.locator('#fitChecks input[value="v0"]').check();
    await p.fill("#radialStep", "0.087");
    await p.keyboard.press("Tab");
    const snapshot = () => p.evaluate(() => [opticalPayload(true), state.opticalInputRevision]);
    const before = await snapshot();
    assert.equal(before[0].radial_step, 0.087);
    assert.deepEqual(before[0].fit_bounds.v0, [5, 95]);
    assert.ok(before[0].fit_fixed.includes("v0"));
    for (let i = 0; i < 10; i++) {
      await mode(i % 2 ? "professional" : "advanced").click();
      assert.equal(await p.isVisible("#fitBounds"), !!(i % 2));
      assert.deepEqual(await snapshot(), before);
    }
    assert.equal(jobs.length, 0);
    const run = p.locator('#optical [data-click="runOptical:false"]');
    await p.locator("#fitBounds summary").click();
    await p.fill("#radialStep", "");
    await mode("advanced").click();
    await run.click();
    await p.waitForFunction(() => !state.opticalSubmitting);
    assert.equal(await mode("professional").getAttribute("aria-pressed"), "true");
    assert.equal(jobs.length, 0);
    if (await p.isVisible("#opticalErrorClose")) await p.click("#opticalErrorClose");
    await p.fill("#radialStep", "0.087");
    const [download] = await Promise.all([
      p.waitForEvent("download"),
      p.click('[data-click="saveWorkspaceFile"]'),
    ]);
    const path = await download.path();
    const file = JSON.parse(require("fs").readFileSync(path, "utf8"));
    assert.ok(!/professional|advanced/i.test(JSON.stringify(file.optical_parameters)));
    await mode("advanced").click();
    await p.fill("#v0", "104");
    await p.locator("#workspaceFile").setInputFiles(path);
    await p.waitForFunction(() =>
      /Workspace file opened|Рабочий файл открыт/.test(document.querySelector("#toast").textContent),
    );
    assert.notEqual(await p.inputValue("#v0"), "104");
    assert.equal(await mode("advanced").getAttribute("aria-pressed"), "true");
    assert.ok(await p.isHidden("#radialStep"));
    await mode("professional").click();
    if (!(await p.isVisible("#solverMode"))) await extra.locator("summary").first().click();
    await p.selectOption("#solverMode", "numerov");
    await mode("advanced").click();
    assert.equal(await p.inputValue("#solverMode"), "numerov");
    await mode("professional").click();
    await p.selectOption("#solverMode", "nrv_original");
    await p.selectOption("#fitEngine", "nrv_legacy");
    await run.click();
    await p.waitForFunction(() => state.activeOpticalJob);
    await mode("advanced").click();
    await p.waitForFunction(() => !state.activeOpticalJob && !state.opticalSubmitting);
    assert.ok(
      await p.evaluate(() => state.opticalResult != null),
      await p.locator("#opticalSummary").innerText(),
    );
    assert.equal(jobs.length, 1);
    const chart = p.locator("#opticalCrossChart");
    await chart.locator("svg").waitFor();
    const csv = () => downloadBytes('[data-click="downloadCrossSectionData:opticalCrossChart"]');
    const data = await csv();
    assert.ok(data.toString().trim().split("\n").length >= 179);
    await chart.press("+");
    const box = await chart.locator("svg").getAttribute("viewBox");
    await mode("professional").click();
    await p.waitForTimeout(300);
    assert.equal(await chart.locator("svg").getAttribute("viewBox"), box);
    assert.ok(!(await p.isVisible("#opticalStale")));
    assert.deepEqual(await csv(), data);
    let cancelled = 0;
    await p.route("**/api/jobs", (r) => r.fulfill({ json: { id: "mode-cancel" } }));
    await p.route("**/api/jobs/mode-cancel?summary=true", (r) =>
      r.fulfill({ json: { id: "mode-cancel", status: cancelled ? "cancelled" : "running" } }),
    );
    await p.route("**/api/jobs/mode-cancel/cancel", (r) => {
      cancelled++;
      return r.fulfill({ json: { status: "cancelled" } });
    });
    await run.click();
    await p.waitForFunction(() => state.activeOpticalJob === "mode-cancel");
    await mode("advanced").click();
    await p.evaluate(() => showPage("hub"));
    await p.evaluate(() => showPage("optical"));
    assert.equal(cancelled, 0);
    await p.locator(".es-cancel").click();
    await p.waitForFunction(() => !state.activeOpticalJob);
    assert.equal(cancelled, 1);
    assert.equal(jobs.length, 2);
    await mode("professional").click();
    await p.evaluate(() => openHubSection("nuclide_map"));
    await p.locator('.chart-switch [data-mode="mass"]').press("Enter");
    await p.evaluate(() => {
      toggleLanguage();
      openHubSection("elastic");
    });
    assert.equal(await mode("professional").getAttribute("aria-pressed"), "true");
    await p.reload();
    await loadInterface(p);
    await p.evaluate(() => showPage("optical"));
    assert.equal(await mode("professional").getAttribute("aria-pressed"), "true");
    await p.evaluate(() => sessionStorage.setItem("nrv.elastic.mode", "bad"));
    await p.reload();
    await loadInterface(p);
    assert.equal(await mode("advanced").getAttribute("aria-pressed"), "true");
    assert.deepEqual(errors, []);
    console.log("Work modes passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
