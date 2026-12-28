const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const url = process.env.NRV_UI_TEST_URL,
    dir = process.env.NRV_AGENT_FIXTURES;
  assert.ok(url && dir);
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1024 } });
    const errors = [];
    page.on("pageerror", (error) => {
      console.log(String(error));
      errors.push(String(error));
    });
    page.on("console", (msg) => {
      if (msg.type() !== "error") return;
      if (msg.location().url.includes("/optical/calculators/import") && msg.text().includes("422")) return;
      errors.push(msg.text());
    });
    const engine = page.locator("#fitEngine");
    await page.goto(url);
    await loadInterface(page);
    await page.waitForFunction(() => document.querySelector("#fitChecks input"));
    await page.locator('[data-page="optical"]').first().click();
    assert.deepEqual(await engine.locator("option[value=smart]").allTextContents(), ["Smart Fit"]);
    assert.notEqual(await engine.inputValue(), "smart");
    const snap = async (name) => page.screenshot({ path: path.join(dir, name + ".png") });
    const solver = page.locator("#solverMode");
    assert.equal(await page.locator("#fitLimitDrift").isChecked(), false);
    assert.ok(await page.locator("#fitDrift").isDisabled());
    await engine.selectOption("smart");
    await page.locator('[data-es-mode="professional"]').click();
    assert.ok(await page.locator("#fitBounds").isVisible());
    assert.ok(await page.locator("#fitCalls").isHidden());
    await page.locator("#legacyFitSteps").fill("40");
    await engine.focus();
    await page.waitForTimeout(600);
    await snap("smart-en");
    const frame = JSON.parse(await fs.readFile(path.join(dir, "independent_observation.json"), "utf8"));
    const response = await page.request.post(url + "/api/kb/datasets", { data: { frame, source: "manual" } });
    assert.ok(response.ok());
    const id = (await response.json()).record.id;
    await page.reload();
    await loadInterface(page);
    await page.waitForFunction(() => document.querySelector("#fitChecks input"));
    await page.locator('[data-page="optical"]').first().click();
    assert.equal(await engine.inputValue(), "smart");
    await page.locator("#wsDataset").selectOption(id);
    await page.locator(".es-extras > summary").click();
    const [chooser] = await Promise.all([
      page.waitForEvent("filechooser"),
      page.locator("#addCalculator").click(),
    ]);
    await chooser.setFiles(path.join(dir, "unseen_azimuth_v2.zip"));
    await page.waitForFunction(
      () => document.getElementById("solverMode").value === "external:unseen_azimuth_v2",
    );
    assert.ok(await page.locator("#fitLimitDrift").isChecked());
    const external = await solver.inputValue();
    const status = page.locator("#calculatorImportStatus");
    await page.locator("#calculatorFields").waitFor();
    if (process.env.NRV_UI_SCREENSHOTS)
      await page
        .locator(".es-extras")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "import-ok.png") });
    const rejected = page.waitForResponse((r) => r.url().includes("/optical/calculators/import"));
    await page
      .locator("#calculatorZip")
      .setInputFiles({ name: "invalid.zip", mimeType: "application/zip", buffer: Buffer.from("invalid") });
    assert.equal((await rejected).status(), 422);
    await page.waitForFunction(() => !document.querySelector("#addCalculator").disabled);
    assert.ok(await status.isVisible());
    assert.match(await status.innerText(), /ZIP|архив/i);
    assert.equal(await solver.inputValue(), external);
    if (process.env.NRV_UI_SCREENSHOTS)
      await page
        .locator(".es-extras")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "import-error.png") });
    await engine.selectOption("nrv_legacy");
    const job = async (auto, strategy) => {
      const action = auto ? "runOMPWorkflow:true" : "runOptical:true";
      const [request] = await Promise.all([
        page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith("/api/jobs")),
        page.locator('#optical [data-click="' + action + '"]').click(),
      ]);
      const data = request.postDataJSON().payload;
      assert.equal(data.fit_strategy, strategy);
      assert.equal(data.fit_engine, strategy === "smart" ? "nrv_ai" : "nrv_legacy");
      assert.equal(await engine.isDisabled(), true);
      const submitted = await (await request.response()).json();
      await page.waitForFunction(
        () => !state.activeOpticalJob && !state.opticalSubmitting && !state.managedAgentSubmitting,
        null,
        { timeout: 150000 },
      );
      const result = await (await page.request.get(url + "/api/jobs/" + submitted.id)).json();
      assert.equal(result.status, "completed", result.error);
      assert.equal(result.result.fit_configuration.fit_strategy, strategy);
      assert.ok(result.result.fit_usage.spent > 0);
      await page.locator("#fitProtocol").waitFor();
      await page.locator("#fitProtocol summary").click();
      const session = result.result.fit_session_id;
      const [dl] = await Promise.all([
        page.waitForEvent("download"),
        page.locator("#fitProtocol button").click(),
      ]);
      assert.ok((await fs.readFile(await dl.path(), "utf8")).includes(session));
      console.log(strategy, auto, session, result.result.fit_usage.spent);
    };
    // При обрыве связи повторный запуск может создать второе задание
    let requests = 0;
    await page.route(
      "**/api/jobs",
      async (route) => {
        requests++;
        await route.abort("connectionfailed");
      },
      { times: 1 },
    );
    await page.locator('#optical [data-click="runOptical:true"]').click();
    await page.waitForFunction(() => !state.opticalSubmitting && !state.activeOpticalJob);
    assert.equal(requests, 1);
    assert.ok(await engine.isEnabled());
    if (await page.locator("#opticalErrorClose").isVisible())
      await page.locator("#opticalErrorClose").click();
    assert.equal(errors.filter((e) => /ERR_CONNECTION_FAILED/.test(e)).length, 1);
    errors.splice(
      errors.findIndex((e) => /ERR_CONNECTION_FAILED/.test(e)),
      1,
    );
    await job(false, "standard");
    await engine.selectOption("smart");
    await job(true, "smart");
    await page.locator("#fitProtocol").scrollIntoViewIfNeeded();
    await snap("verified");
    const saved = await page.evaluate(() => state.workflow);
    await page.reload();
    await loadInterface(page);
    await page.locator('[data-page="trace"]').click();
    await page.locator("#savedWorkflow").selectOption(saved.workflow_id);
    await page.waitForFunction((id) => state.workflow?.workflow_id === id, saved.workflow_id);
    assert.equal(await page.evaluate(() => state.workflow.inputs.fit_strategy), "smart");
    assert.equal(await page.evaluate(() => state.workflow.fit_session_id), saved.fit_session_id);
    await page.locator('[data-page="optical"]').first().click();
    if (!(await solver.isVisible())) await page.locator(".es-extras > summary").click();
    await solver.selectOption("nrv_original");
    assert.equal(await page.locator("#fitLimitDrift").isChecked(), false);
    assert.equal(await page.locator("#calculatorImportStatus").textContent(), "");
    assert.equal(await page.locator("#fitProtocol").count(), 0);
    assert.equal(await engine.count(), 1);
    await engine.selectOption("smart");
    assert.equal(await page.locator("#legacyFitSteps").inputValue(), "40");
    const nativeRequest = page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith("/api/jobs"));
    await page.locator('#optical [data-click="runOptical:true"]').click();
    const native = (await nativeRequest).postDataJSON().payload;
    assert.equal(native.fit_kernel, "smart_fit_rc");
    assert.equal(native.fit_strategy, "smart");
    await page.waitForFunction(
      () => state.opticalResult?.smart_fit?.solves > 0 && !state.activeOpticalJob,
      null,
      { timeout: 150000 },
    );
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
    });
    for (const width of [1440, 768, 360]) {
      await page.setViewportSize({ width, height: 960 });
      await engine.press("Tab");
      await engine.evaluate((node) => node.scrollIntoView({ block: "center" }));
      await snap("ru-" + width);
    }
    await page.setViewportSize({ width: 1440, height: 1024 });
    await page.addStyleTag({ content: "html{zoom:2}" });
    await engine.evaluate((node) => node.scrollIntoView({ block: "center" }));
    await snap("zoom");
    await engine.selectOption("nrv_legacy");
    // Native OpticMod retains the last verified curve when changing fit engine.
    assert.ok((await page.locator("#opticalCrossChart polyline").count()) > 0);
    assert.ok(await page.evaluate(() => state.opticalResult.smart_fit.solves > 0));
    assert.equal(await page.locator("#fitProtocol").count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
