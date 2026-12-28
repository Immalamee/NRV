const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Point NRV_UI_TEST_URL at NRV DEV with the calculator test pack registered.");
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(base);
    await loadInterface(page);
    await page.waitForFunction(() =>
      document.querySelector('#solverMode option[value="external:coh3_neutron"]'),
    );
    await page.evaluate(() => showPage("optical"));
    await page.click('[data-es-mode="professional"]');
    await page.click(".es-extras > summary");
    const solver = page.locator("#solverMode");
    const chart = page.locator("#opticalCrossChart");
    const calculate = page.locator(".elastic-calculate");
    const placement = () =>
      page.evaluate(() => {
        const box = (selector) => {
          const { x, y, width, height } = document.querySelector(selector).getBoundingClientRect();
          return { x, y: y + scrollY, width, height };
        };
        return {
          buttons: [
            '#optical [data-click="runOMPWorkflow:false"]',
            '#optical [data-click="runOMPWorkflow:true"]',
            "#optical .elastic-calculate",
          ].map(box),
          chart: box("#opticalCrossChart"),
        };
      });
    const builtin = await placement();
    await solver.selectOption("external:coh3_neutron");
    const external = await placement();
    assert.deepEqual(external.buttons, builtin.buttons);
    assert.equal(external.chart.x, builtin.chart.x);
    assert.equal(external.chart.width, builtin.chart.width);
    assert.ok(Math.abs(external.chart.height - builtin.chart.height) < 35);
    await page.locator("#calculatorFields").evaluate((panel) => {
      const spacer = document.createElement("div");
      spacer.id = "layout-height-probe";
      spacer.style.height = "1000px";
      panel.append(spacer);
    });
    assert.deepEqual(await placement(), external);
    await page.locator("#layout-height-probe").evaluate((spacer) => spacer.remove());
    await page.locator("#wsProjectile").fill("n");
    await page.locator("#wsTarget").fill("V-51");
    await page.locator("#wsEnergy").fill("1");
    await page.locator("#wsEnergyFrame").selectOption("lab");
    await calculate.click();
    await chart.getByText("θ (CM), deg", { exact: true }).waitFor();
    await chart.getByText("dσ/dΩ, mb/sr", { exact: true }).waitFor();
    assert.equal(await chart.locator("circle title").count(), 180);
    const captured = await page.evaluate(() => state.opticalResult.external_result);
    assert.equal(captured.points.length, 180);
    assert.match(captured.artifacts.output, /^\/api\/modules\/runs\//);
    const artifact = await page.request.get(base + captured.artifacts.output);
    assert.ok(artifact.ok());

    await solver.selectOption("external:demo_json_csv");
    const options = { radius_volume: "1.2", absorption_volume: "8", diffuseness_volume: "0.55" };
    await page.click(".es-extras > summary");
    await page.click('[data-es-mode="advanced"]');
    const invalid = page.locator("#calculatorFields :is(input, select):invalid").first();
    await calculate.click();
    await invalid.waitFor();
    assert.equal(await page.locator('[data-es-mode="professional"]').getAttribute("aria-pressed"), "true");
    assert.ok(await invalid.evaluate((el) => document.activeElement === el));
    assert.equal(
      await page.locator("#opticalSummary").innerText(),
      await invalid.evaluate((el) => el.validationMessage),
    );
    assert.equal(await chart.locator("polyline").count(), 0);
    assert.equal(await page.locator("#calculatorFields details").count(), 0);
    for (const [name, value] of Object.entries(options)) {
      await page.locator("#calculator-option-" + name).fill(value);
    }
    await calculate.click();
    await chart.getByText("θ (LAB), deg", { exact: true }).waitFor();
    await chart.getByText("dσ/dΩ, b/sr", { exact: true }).waitFor();
    assert.equal(await chart.locator("circle title").count(), 4);
    await page.locator("#opticalResults .result-details-button").click();
    assert.equal(await page.locator("#resultModalContent tbody tr").count(), 4);
    await page.evaluate(() => closeModal("resultModal"));
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await solver.isVisible());
    assert.ok(await calculate.isVisible());
    assert.ok(await page.locator("#calculatorFields").evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
    await solver.selectOption("numerov");
    assert.equal(await page.locator("#calculatorFields").isVisible(), false);
    await calculate.click();
    await page.waitForFunction(() => state.opticalResult?.input?.solver_mode === "numerov");
    assert.deepEqual(errors, []);
    console.log("CoH3, JSON/CSV, invalid input and Numerov passed through the browser.");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
