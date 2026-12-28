const assert = require("node:assert/strict");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");
const { loadInterface } = require("./browser.cjs");

// Run against an isolated instance seeded by tests/series_ui_data.py.
(async () => {
  const url = process.env.NRV_UI_TEST_URL;
  assert.ok(url);
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(url);
    await loadInterface(page);
    await page.evaluate(async () => {
      showPage("optical");
      await refreshDatasetSelector();
    });
    // The browser receives exact coordinates and IDs. Only the server rounds comparison keys.
    for (const axis of ["X", "Y"]) {
      for (const [i, value] of [2.000049, 2.00005, 2.000051].entries()) {
        const response = await page.request.post(url + "/api/datasets/validate-series", {
          data: {
            projectile: "p",
            target: "V-51",
            energy_frame: "lab",
            energy_mev: 7.25,
            dataset_ids: [axis, axis + i],
            stitch_series: true,
          },
        });
        const { preview, duplicates } = await response.json();
        assert.deepEqual(duplicates, i === 0 ? { [axis + i]: axis } : {});
        if (i > 0) {
          if (axis === "X") assert.equal(preview.points[1].angle_deg, value);
          else assert.equal(preview.points[0].value, (2 + value) / 2);
        }
      }
    }
    const primary = page.locator("#wsDataset");
    await primary.selectOption("A");
    const picker = page.locator("#experimentSeriesPicker");
    await picker.click();
    const choose = (id) => page.locator('#experimentSeriesChoices input[value="' + id + '"]').click();
    const chart = page.locator("#opticalCrossChart");
    const preview = async (count) => {
      await page.evaluate(async () => {
        window.validatedPreview = (await import("/static/experiments/series.js")).validatedPreview;
      });
      await page.waitForFunction((n) => validatedPreview()?.display_series.length === n, count);
      return page.evaluate(() => validatedPreview());
    };
    await choose("Ap");
    assert.equal((await preview(1)).points.length, 2);
    await choose("B");
    const ab = await preview(2);
    assert.deepEqual(
      ab.points.map((p) => p.value),
      [5, 5, 3],
    );
    assert.equal(ab.points[1].contributors.length, 2);
    await choose("B");
    await choose("Ap");
    await page.route("**/datasets/validate-series", async (route) => {
      if (route.request().postDataJSON().dataset_ids.length === 2)
        await new Promise((resolve) => setTimeout(resolve, 400));
      await route.continue();
    });
    await choose("C");
    await choose("B");
    await page.keyboard.press("Escape");
    const acb = await preview(3);
    await page.waitForTimeout(500);
    assert.deepEqual(await preview(3), acb);
    assert.equal(acb.points[1].value, 4);
    assert.equal(acb.points[1].contributors.length, 3);
    assert.equal(await chart.locator(".chart-experimental-point").count(), 3);
    for (const id of ["A", "B", "C"]) assert.ok((await chart.textContent()).includes("Exp-" + id));
    const colors = () =>
      chart
        .locator(".chart-experimental-point")
        .evaluateAll((nodes) =>
          nodes.map((n) => [n.dataset.series, n.getAttribute("stroke"), n.getAttribute("fill")]),
        );
    const palette = await colors();
    await page.click('[data-es-mode="professional"]');
    assert.deepEqual(await colors(), palette);
    assert.deepEqual(await preview(3), acb);
    await page.click(".es-extras > summary");
    await page.selectOption("#solverMode", "nrv_original");
    await page.selectOption("#solverMode", "numerov");
    assert.deepEqual(await preview(3), acb);
    await page.click('[data-es-mode="advanced"]');
    assert.deepEqual(await preview(3), acb);
    assert.deepEqual(await colors(), palette);
    const submitted = page.waitForRequest((r) => r.url().endsWith("/api/jobs") && r.method() === "POST");
    await page.locator('[data-click="runOptical:false"]').click();
    const { payload } = (await submitted).postDataJSON();
    assert.deepEqual(payload.dataset_series_ids, ["A", "C", "B"]);
    assert.equal(payload.stitch_series, true);
    await page.waitForFunction(() => !!state.opticalResult);
    assert.deepEqual(await page.evaluate(() => state.opticalResult.experimental_measurements), acb.points);
    await page.evaluate(async () => {
      const series = await import("/static/experiments/series.js");
      state.stitchSeries = false;
      series.refreshSeriesSelection();
    });
    await page.waitForFunction(
      () => document.querySelectorAll("#opticalCrossChart .chart-experimental-point").length === 6,
    );
    assert.equal(await chart.locator(".chart-experimental-point").count(), 6);
    await page.evaluate(async () => {
      const series = await import("/static/experiments/series.js");
      state.stitchSeries = true;
      series.refreshSeriesSelection();
    });
    assert.deepEqual(await preview(3), acb);
    assert.deepEqual(errors, []);
    console.log("Preview and solver agree", payload.dataset_series_ids, acb.points[1]);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
