const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const { readFile } = require("node:fs/promises");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Use an isolated running NRV instance.");
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(base);
    await loadInterface(page);
    await page.evaluate(() => {
      showPage("optical");
      if (state.lang !== "en") toggleLanguage();
    });
    const dialog = page.locator("#opticalDiagnosticDialog");
    const partial = page.locator("#partialWaveButton");
    const polarization = page.locator("#polarizationButton");
    const chart = dialog.locator("svg");
    const status = dialog.getByRole("status");
    const levels = dialog.locator("#opticalWaveL");
    const downloads = dialog.locator("#opticalDiagnosticDownloads");
    const download = async (format) => {
      const pending = page.waitForEvent("download", { timeout: 10000 });
      await downloads.getByRole("button", { name: format.toUpperCase(), exact: true }).click();
      const file = await pending;
      assert.ok(file.suggestedFilename().endsWith("." + format));
      const data = await readFile(await file.path());
      assert.ok(data.length > 0);
      return data;
    };

    await partial.click();
    assert.match(await status.innerText(), /Calculate the current conditions/);
    assert.equal(await downloads.isVisible(), false);
    await page.keyboard.press("Escape");

    const calculate = async (data) => {
      const response = await page.request.post(base + "/api/optical/calculate?save_run=false", { data });
      assert.ok(response.ok(), await response.text());
      return response.json();
    };
    const show = async (data) =>
      page.evaluate((result) => {
        state.opticalResult = result;
        renderOpticalResult(result);
      }, data);
    const source = {
      projectile: "He-4",
      target: "C-12",
      projectile_spin: 0,
      energy_mev: 25,
      auto_integration_grid: false,
      output_angle_min_deg: 10,
      output_angle_max_deg: 50,
    };
    const pointsForFit = (measured) =>
      measured.series.angles_deg.map((angle, i) => ({
        angle_deg: angle,
        value: measured.series.total_mb_sr[i],
        uncertainty: measured.series.total_mb_sr[i] * 0.03,
      }));
    const waveResult = await calculate({ ...source, v0: 50 });
    await show(waveResult);
    await partial.click();
    await chart.waitFor();
    assert.equal(await levels.inputValue(), "0");
    assert.equal(await chart.locator("path:has(> title)").count(), 2);
    const top = await levels.locator("option").last().getAttribute("value");
    await levels.selectOption(top);
    await dialog.getByRole("button", { name: "Add curve" }).click();
    await page.waitForFunction(
      () => document.querySelectorAll("#opticalDiagnosticChart path:has(> title)").length === 4,
    );
    await dialog.getByRole("button", { name: "Show wave" }).click();
    await page.waitForFunction(
      () => document.querySelectorAll("#opticalDiagnosticChart path:has(> title)").length === 2,
    );
    assert.match(await chart.textContent(), new RegExp("L = " + top + "\\b"));
    const waveCsv = (await download("csv")).toString("utf8");
    assert.match(waveCsv, new RegExp("Re · L = " + top + "\\b"));
    await dialog.locator("#opticalWaveImag").uncheck();
    const waveTsv = (await download("tsv")).toString("utf8");
    assert.match(waveTsv, new RegExp("r, fm\\tRe · L = " + top + "\\b"));
    assert.doesNotMatch(waveTsv, /Im · L/);
    const waveSvg = (await download("svg")).toString("utf8");
    assert.match(waveSvg, /<svg\b/);
    assert.doesNotMatch(waveSvg, /Im · L/);
    assert.equal((await download("png")).subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
    await dialog.locator("#opticalWaveReal").uncheck();
    assert.equal(await downloads.isVisible(), false);
    await page.keyboard.press("Escape");
    assert.ok(await partial.evaluate((button) => button === document.activeElement));

    await polarization.click();
    assert.match(await status.innerText(), /nonzero spin/);
    await page.keyboard.press("Escape");

    const spinZeroFit = await calculate({
      ...source,
      v0: 45,
      fit: true,
      fit_engine: "nrv_legacy",
      fit_parameters: ["v0"],
      fit_enforce_physical_bounds: false,
      experimental_points: pointsForFit(waveResult),
    });
    await show(spinZeroFit);
    await partial.click();
    await chart.waitFor();
    const recalculate = page.waitForResponse(
      (response) => response.url().endsWith("/api/original/partial") && response.ok(),
    );
    await dialog.locator("#opticalWaveStage").selectOption("after");
    const calculatedAfter = await recalculate;
    assert.equal(
      calculatedAfter.request().postDataJSON().potential.real_volume.depth_mev,
      -spinZeroFit.fit.parameters.v0,
    );
    await chart.waitFor();
    await page.keyboard.press("Escape");

    const proton = { ...source, projectile: "p", target: "Ca-40", projectile_spin: 0.5, v0: 50 };
    const measured = await calculate(proton);
    const experimental_points = pointsForFit(measured);
    const fitted = await calculate({
      ...proton,
      v0: 45,
      fit: true,
      fit_engine: "nrv_legacy",
      fit_parameters: ["v0"],
      fit_enforce_physical_bounds: false,
      experimental_points,
    });
    assert.ok(fitted.series.polarization_after.some((value) => Math.abs(value) > 1e-7));
    await show(fitted);

    let solverRequests = 0;
    page.on("request", (request) => {
      if (request.method() === "POST" && /\/api\/(?:original\/partial|jobs)/.test(request.url()))
        solverRequests++;
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
    });
    assert.equal(await polarization.innerText(), "Поляризация");
    assert.ok(
      await polarization.evaluate((button) => {
        const box = button.getBoundingClientRect();
        const card = button.closest("article").getBoundingClientRect();
        const plot = document.querySelector("#opticalPotentialChart").getBoundingClientRect();
        return box.right <= card.right && box.bottom <= plot.top;
      }),
    );
    await polarization.click();
    await chart.waitFor();
    assert.ok(await chart.getByText("180", { exact: true }).count());
    assert.equal(await chart.locator("path:has(> title)").count(), 1);
    await dialog.locator("#opticalPolarizationAfter").check();
    assert.equal(await chart.locator("path:has(> title)").count(), 2);
    const polarizationCsv = (await download("csv")).toString("utf8");
    const polarizationTsv = (await download("tsv")).toString("utf8");
    assert.ok(polarizationCsv.includes('"' + fitted.series.polarization_after[0] + '"'));
    assert.ok(
      polarizationTsv.includes(
        fitted.series.angles_deg[0] +
          "\t" +
          fitted.series.polarization[0] +
          "\t" +
          fitted.series.polarization_after[0],
      ),
    );
    const polarizationSvg = (await download("svg")).toString("utf8");
    assert.match(polarizationSvg, /До подгонки/);
    assert.match(polarizationSvg, /После подгонки/);
    assert.equal((await download("png")).subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
    assert.ok(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth + 1));
    await page.keyboard.press("Escape");
    assert.equal(solverRequests, 0);

    await page.locator("#wsEnergy").fill("31");
    await polarization.click();
    assert.match(await status.innerText(), /текущих условий/);
    assert.equal(await chart.count(), 0);
    assert.deepEqual(errors, []);
    console.log(
      "Native partial waves, polarization before/after, all four export formats, mobile layout and stale result checks passed.",
    );
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
