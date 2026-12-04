const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Use an isolated DEV instance.");
  const browser = await chromium.launch({channel: "msedge", headless: false,
    args: ["--window-size=1920,1080", "--window-position=0,0"]});
  try {
    const page = await browser.newPage({viewport: null});
    const errors = [], jobs = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("dialog", dialog => dialog.accept());
    page.on("request", req => {
      if (req.method() === "POST" && /\/confirm$|\/api\/jobs$|\/continue$/.test(req.url())) jobs.push(req.url());
    });
    await page.route("**/api/hub/ask", route => route.continue({
      postData: JSON.stringify({...route.request().postDataJSON(), use_llm: false}),
    }));
    await page.goto(base);
    const english = () => page.evaluate(() => { if (state.lang !== "en") toggleLanguage(); });
    const card = page.locator(".hub-plan").last();
    const last = () => page.evaluate(() => state.hub.messages.findLast(message => message.plan?.standard));
    const button = name => card.getByRole("button", {name, exact: true});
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
        await page.screenshot({path: path.join(directory, name + ".png")});
      }
    }

    await english();
    const viewport = await page.evaluate(() => ({width: innerWidth, height: innerHeight, zoom: visualViewport.scale}));
    assert.equal(viewport.zoom, 1);
    await draft("O-16 + Fe-56 at 60 MeV", "Automatic");
    await button("Confirm and run").waitFor();
    const plan = (await last()).plan;
    const catalog = plan.steps.find(step => step.action === "potential").output.shortlist;
    assert.equal(catalog.length, 8);
    assert.ok(catalog.every(row => row.screening_level === 4));
    await button("Confirm and run").click();
    const list = card.locator("[data-research-selection]");
    await list.waitFor({timeout: 180000});
    const result = await last();
    assert.ok(result.ompComparisons[0].checked > 1 && result.ompComparisons[0].curves > 1);
    assert.ok(result.standardVariants.every(row => !row.has_curve || row.scope.screening_level === 4));
    await card.getByText(/Trial analogue/).first().waitFor();
    await card.getByText(/starting OMP was selected/).waitFor();
    const checks = card.locator("[data-research-curve]");
    await checks.nth(1).check();
    const graph = card.locator(".hub-research .chart");
    await graph.locator("svg text").filter({hasText: /^OMP 2$/}).waitFor();
    assert.equal(await card.locator("[data-research-curve]:checked").count(), 2);
    const alternative = await checks.nth(1).getAttribute("data-research-curve");
    await list.selectOption(alternative);
    const before = jobs.length;
    await shot("01-analogues");
    await page.reload();
    await english();
    assert.equal(await list.inputValue(), alternative);
    const opened = page.waitForResponse(resp => {
      const params = new URL(resp.url()).searchParams;
      return params.get("variant") === alternative && !params.has("curve_only");
    });
    await button("Open in calculator").click();
    const {calculation} = await (await opened).json();
    await page.locator("#optical.active").waitFor();
    for (const [field, value] of Object.entries({wsProjectile: calculation.input.projectile,
      wsTarget: calculation.input.target, wsEnergy: 60, solverMode: calculation.input.solver_mode,
      v0: calculation.input.v0})) {
      assert.equal(await page.locator("#" + field).inputValue(), String(value));
    }
    assert.equal(jobs.length, before);
    await page.evaluate(() => { showPage("hub"); hubBackHome(); });
    await page.locator("#hubNewChat").click();
    await draft("O-16 + Fe-56 at 60 MeV", "Semi-automatic");
    await button("Continue without data").click();
    await button("Run baseline").waitFor();
    const preference = card.locator('[data-hub-action="research-omp-choice"]').first();
    const chosen = await preference.getAttribute("data-candidate-id");
    await preference.click();
    await page.waitForFunction(id => state.hub.messages.findLast(message => message.plan?.standard)?.plan
      .steps.find(step => step.action === "potential")?.output?.id === id, chosen);
    await button("Run baseline").click();
    await card.getByText(/One explicitly selected OMP was calculated/).waitFor({timeout: 180000});
    assert.equal((await last()).ompComparisons[0].curves, 1);
    await shot("02-one");
    if (process.env.NRV_UI_OMP_FAILURE === "1") {
      await page.locator("#hubNewChat").click();
      await draft("p + Ni-60 at 35 MeV", "Automatic");
      await button("Confirm and run").click();
      await card.getByText(/No curves were obtained/).waitFor({timeout: 180000});
      assert.equal(await card.locator("[data-research-selection]").count(), 0);
      await card.getByText("OMPs without curves", {exact: true}).click();
      await card.getByText(/entry became unavailable/).first().waitFor();
      await shot("03-failed");
    }
    assert.deepEqual(errors, []);
    console.log("Optical potential screening UI passed", viewport, result.ompComparisons[0]);
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
