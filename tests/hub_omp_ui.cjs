const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Use an isolated DEV instance.");
  const browser = await chromium.launch({
    channel: "msedge",
    headless: false,
    args: ["--window-size=1920,1080", "--window-position=0,0"],
  });
  try {
    const page = await browser.newPage({ viewport: null });
    const errors = [],
      jobs = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("dialog", (dialog) => dialog.accept());
    page.on("request", (req) => {
      if (req.method() === "POST" && /\/confirm$|\/api\/jobs$|\/continue$/.test(req.url()))
        jobs.push(req.url());
    });
    await page.route("**/api/hub/ask", (route) =>
      route.continue({
        postData: JSON.stringify({ ...route.request().postDataJSON(), use_llm: false }),
      }),
    );
    await page.goto(base);
    await loadInterface(page);
    const english = () =>
      page.evaluate(() => {
        if (state.lang !== "en") toggleLanguage();
      });
    const card = page.locator(".hub-plan").last();
    const last = () => page.evaluate(() => state.hub.messages.findLast((message) => message.plan?.standard));
    const button = (name) => card.getByRole("button", { name, exact: true });
    async function draft(query, mode) {
      await page.locator("#hubInput").fill(query);
      await page.locator("#hubInput").press("Enter");
      await button(mode).click();
      await button("Elastic scattering").click();
    }
    async function shot(name) {
      const directory = process.env.NRV_UI_SCREENSHOTS;
      if (directory) {
        await card.locator(".hub-research").scrollIntoViewIfNeeded();
        await page.screenshot({ path: path.join(directory, name + ".png") });
      }
    }

    await english();
    const viewport = await page.evaluate(() => ({
      width: innerWidth,
      height: innerHeight,
      zoom: visualViewport.scale,
    }));
    assert.equal(viewport.zoom, 1);
    await draft("O-16 + Fe-56 at 60 MeV", "Automatic");
    await button("Confirm and run").waitFor();
    const plan = (await last()).plan;
    const catalog = plan.steps.find((step) => step.action === "potential").output.shortlist;
    assert.equal(catalog.length, 8);
    assert.ok(catalog.every((row) => row.screening_level === 4));
    await card
      .locator('[data-hub-action="plan-step"]')
      .filter({ hasText: /Select potential/i })
      .click();
    const previewButton = card
      .locator('[data-hub-action="research-omp-preview"][aria-pressed="false"]')
      .first();
    const preview = card.locator(".hub-omp-inline");
    const previewChart = preview.locator("[data-omp-chart]");
    await previewChart.locator("svg").waitFor();
    assert.equal(await previewChart.locator("svg path").count(), 2);
    assert.equal(
      await previewChart.locator("svg path").filter({ hasText: "Imaginary" }).getAttribute("stroke"),
      "#2563b6",
    );
    assert.equal(await card.getByRole("button", { name: "Graph", exact: true }).count(), 0);
    assert.equal(await card.getByRole("link", { name: "Graph link" }).count(), 0);
    assert.doesNotMatch(await preview.innerText(), /in the lab frame|Within declared scope|Trial analogue/);
    assert.doesNotMatch(
      await card.locator(".hub-plan-step-body:has(.hub-omp-view)").innerText(),
      /Starting OMP -/,
    );
    const candidates = card.locator(".hub-omp-options");
    assert.match(await candidates.innerText(), /Trial analogue/);
    assert.ok((await candidates.boundingBox()).x < (await preview.boundingBox()).x);
    assert.equal(
      await card
        .locator('[data-hub-action="research-omp-preview"][aria-pressed="true"]')
        .getAttribute("data-candidate-id"),
      plan.steps.find((step) => step.action === "potential").output.id,
    );
    const newCandidate = await previewButton.getAttribute("data-candidate-id");
    const requested = page.waitForResponse(
      (response) =>
        response.ok() &&
        decodeURIComponent(new URL(response.url()).pathname).endsWith("/evaluate/" + newCandidate),
    );
    await previewButton.click();
    await requested;
    await previewChart.locator("svg").waitFor();
    assert.equal(
      await candidates.locator('[aria-pressed="true"]').getAttribute("data-candidate-id"),
      newCandidate,
    );
    assert.match(
      await preview.getByRole("link", { name: "RIPL-4" }).getAttribute("href"),
      /IAEA-NDS\/RIPL-4/,
    );
    assert.equal(jobs.length, 0);
    if (process.env.NRV_UI_SCREENSHOTS) {
      await card
        .locator(".hub-omp-view")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "00-potential-preview.png") });
    }
    await preview.locator("[data-omp-chart]").click();
    const zoom = page.locator("#chartModal");
    await zoom.locator("#chartModalContent svg").waitFor();
    await zoom.locator('button[data-click="closeModal:chartModal"]').click();
    assert.equal(await preview.locator("[data-omp-chart] svg").isVisible(), true);
    await button("Confirm and run").click();
    const list = card.locator("[data-research-selection]");
    await list.waitFor({ timeout: 180000 });
    const result = await last();
    assert.ok(result.ompComparisons[0].checked > 1 && result.ompComparisons[0].curves > 1);
    assert.ok(result.standardVariants.every((row) => !row.has_curve || row.scope.screening_level === 4));
    await card
      .getByText(/Trial analogue/)
      .first()
      .waitFor();
    await card.getByText(/starting OMP was selected/).waitFor();
    const checks = card.locator("[data-research-curve]");
    await checks.nth(1).check();
    const graph = card.locator(".hub-research .chart");
    await graph
      .locator("svg text")
      .filter({ hasText: /^OMP 2$/ })
      .waitFor();
    assert.equal(await card.locator("[data-research-curve]:checked").count(), 2);
    const alternative = await checks.nth(1).getAttribute("data-research-curve");
    await list.selectOption(alternative);
    const before = jobs.length;
    await shot("01-analogues");
    await page.reload();
    await loadInterface(page);
    await english();
    assert.equal(await list.inputValue(), alternative);
    const opened = page.waitForResponse((resp) => {
      const params = new URL(resp.url()).searchParams;
      return params.get("variant") === alternative && !params.has("curve_only");
    });
    await button("Open in calculator").click();
    const { calculation } = await (await opened).json();
    await page.locator("#optical.active").waitFor();
    for (const [field, value] of Object.entries({
      wsProjectile: calculation.input.projectile,
      wsTarget: calculation.input.target,
      wsEnergy: 60,
      solverMode: calculation.input.solver_mode,
      v0: await page.evaluate((value) => nrvNumberValue(value), calculation.input.v0),
    })) {
      assert.equal(await page.locator("#" + field).inputValue(), String(value));
    }
    assert.equal(jobs.length, before);
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    await page.locator("#hubNewChat").click();
    await draft("O-16 + Fe-56 at 60 MeV", "Semi-automatic");
    await button("Continue without data").click();
    await button("Run baseline").waitFor();
    const preference = card.locator('[data-hub-action="research-omp-choice"]').first();
    const chosen = await preference.getAttribute("data-candidate-id");
    await preference.click();
    await page.waitForFunction(
      (id) =>
        state.hub.messages
          .findLast((message) => message.plan?.standard)
          ?.plan.steps.find((step) => step.action === "potential")?.output?.id === id,
      chosen,
    );
    await button("Run baseline").click();
    await card.getByText(/One explicitly selected OMP was calculated/).waitFor({ timeout: 180000 });
    assert.equal((await last()).ompComparisons[0].curves, 1);
    await shot("02-one");
    if (process.env.NRV_UI_OMP_FAILURE === "1") {
      await page.locator("#hubNewChat").click();
      await draft("p + Ni-60 at 35 MeV", "Automatic");
      await button("Confirm and run").click();
      await card.getByText(/No curves were obtained/).waitFor({ timeout: 180000 });
      assert.equal(await card.locator("[data-research-selection]").count(), 0);
      await card.getByText("OMPs without curves", { exact: true }).click();
      await card
        .getByText(/entry became unavailable/)
        .first()
        .waitFor();
      await shot("03-failed");
    }
    assert.deepEqual(errors, []);
    console.log("Optical potential screening UI passed", viewport, result.ompComparisons[0]);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
