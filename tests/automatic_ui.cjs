const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const p = await browser.newPage({ viewport: { width: 1366, height: 768 } });
    const errors = [],
      starts = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.method() === "POST" && /\/confirm$|\/api\/jobs$/.test(r.url())) starts.push(r.url());
    });
    await p.route("**/api/hub/ask", (r) =>
      r.continue({ postData: JSON.stringify({ ...r.request().postDataJSON(), use_llm: false }) }),
    );
    await p.goto(process.env.NRV_UI_TEST_URL);
    await loadInterface(p);
    const card = p.locator(".hub-plan").last();
    const input = p.locator("#hubInput");
    const response = (path) =>
      p
        .waitForResponse((r) => r.url().endsWith(path), { timeout: 100000 })
        .then(async (r) => {
          assert.ok(r.ok(), await r.text());
          const body = await r.json();
          return body.plan ?? body;
        });
    const draft = response("/hub/ask");
    await input.fill("Посчитай упругое рассеяние p + Ca-40 при 30 МэВ");
    await input.press("Enter");
    let plan = await draft;
    assert.deepEqual(plan.energies, [30]);
    const expected = { target: "Ca-40", projectile: plan.projectile, energies: [30], frame: "lab" };
    for (const [field, value] of [
      ["energies", "35"],
      ["target", "Ca-48"],
      ["projectile", "He-4"],
      ["frame", "cm"],
    ]) {
      await card.locator('[data-hub-action="edit-plan"]').click();
      const editor = card.locator(".hub-plan-editor");
      const control = editor.locator('[name="' + field + '"]');
      if (field === "frame") await control.selectOption(value);
      else await control.fill(value);
      const update = response("/reaction");
      await editor.locator("[type=submit]").click();
      const next = await update;
      assert.equal(next.revision, plan.revision + 1);
      expected[field] = field === "energies" ? [Number(value)] : field === "projectile" ? "alpha" : value;
      for (const key of Object.keys(expected)) assert.deepEqual(next[key], expected[key], key);
      assert.equal(next.job_id, null);
      for (const step of next.steps.filter((s) => s.input?.solver_mode)) {
        assert.equal(step.input.target, expected.target);
        assert.equal(step.input.projectile, expected.projectile);
        assert.equal(step.input.dataset_frame_id ?? null, null);
      }
      plan = next;
    }
    assert.ok(plan.ready, JSON.stringify(plan.issues));
    await p.evaluate(() => openHubSection("elastic"));
    await p.click("[data-es-mode=professional]");
    const back = () =>
      p.evaluate(() => {
        showPage("hub");
        hubBackHome();
      });
    await back();
    assert.deepEqual(starts, []);
    // Delay the real job result until a later draft has been created.
    let releaseResult;
    const pending = new Promise((resolve) => {
      releaseResult = resolve;
    });
    await p.route("**/api/jobs/JOB-HUB-*", async (route) => {
      await pending;
      await route.continue();
    });
    const confirmed = response("/confirm");
    await card.locator('[data-hub-action="confirm-plan"]').evaluate((el) => {
      el.click();
      el.click();
    });
    const job = await confirmed;
    assert.equal(job.revision, plan.revision);
    assert.equal(job.id, plan.id);
    await card.locator(".hub-research-progress").waitFor();
    await p.reload();
    await loadInterface(p);
    await card.locator(".hub-research-progress").waitFor();
    await p.waitForFunction((id) => state.activeOpticalJob === id, job.job_id);
    const newer = response("/hub/ask");
    await input.fill("Посчитай упругое рассеяние p + Ca-40 при 31 МэВ");
    await input.press("Enter");
    const fresh = await newer;
    assert.deepEqual(fresh.energies, [31]);
    releaseResult();
    const previous = p.locator(".hub-plan").first();
    const graph = previous.locator(".hub-research .chart svg");
    await graph.waitFor({ timeout: 60000 });
    assert.equal(await graph.count(), 1);
    assert.equal(await p.evaluate(() => state.hub.messages.findLast((m) => m.plan).plan.id), fresh.id);
    assert.ok(await card.locator('[data-hub-action="confirm-plan"]').isVisible());
    assert.equal(await p.evaluate(() => state.opticalResult?.input?.energy_mev === 35), false);
    await previous.locator('[data-hub-action="research-calculator"]').click();
    await p.locator("#optical.active").waitFor();
    assert.equal(await p.getAttribute("#optical", "data-elastic-mode"), "professional");
    for (const [field, value] of Object.entries({
      wsEnergy: "35",
      wsTarget: "Ca-48",
      wsProjectile: plan.projectile,
      wsEnergyFrame: "cm",
    }))
      assert.equal(await p.inputValue("#" + field), value);
    await back();
    await graph.waitFor();
    assert.equal(starts.length, 1);
    // Exercise the direct job route with the real curve already returned by the solver.
    const result = await p.evaluate(() => state.opticalResult);
    await p.route("**/api/hub/ask", (r) =>
      r.fulfill({ json: { answer: "Direct result", job_id: "direct-fixture" } }),
    );
    await p.route("**/api/jobs/direct-fixture*", (r) => r.fulfill({ json: { status: "completed", result } }));
    await input.fill("direct result");
    await input.press("Enter");
    const direct = p.locator(".hub-msg.assistant").last();
    await direct.locator(".chart svg").waitFor();
    await direct.locator('[data-hub-action="research-calculator"]').click();
    await p.locator("#optical.active").waitFor();
    assert.deepEqual(
      await p.evaluate(() => state.opticalResult.series),
      JSON.parse(JSON.stringify(result.series)),
    );
    await back();
    await p.reload();
    await loadInterface(p);
    await direct.locator(".chart svg").waitFor();
    await graph.waitFor();
    assert.equal(starts.length, 1);
    assert.deepEqual(errors, []);
    console.log("Automatic revisions and single launch passed", job.job_id);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
