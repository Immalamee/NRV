const { loadInterface } = require("./browser.cjs");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright"),
  assert = require("assert/strict");
(async () => {
  const b = await chromium.launch({ channel: "msedge", headless: true });
  const p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  let errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(process.env.NRV_UI_TEST_URL || "http://127.0.0.1:18181");
  await loadInterface(p);
  await p.waitForFunction(() => typeof chartFind === "function" && !!state.hub.sections);
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  assert.equal(
    await p
      .locator(".hub-map-toolbar button")
      .filter({ hasText: /Find nuclide|Найти нуклид/ })
      .count(),
    1,
  );
  assert.equal(await p.locator(".chart-axis").count(), 0);
  assert.equal(await p.locator("#hubMapStatus").innerText(), "");
  assert.ok(!(await p.locator("#hubStageBody").innerText()).includes("Wheel to zoom"));
  assert.ok(await p.locator(".hub-map-toolbar #chartZ").count());
  assert.equal(await p.locator("#chartSearch").count(), 0);
  await p.screenshot({ path: "test-results/nuclide-map/compact-desktop.png" });
  await p.locator("#hubNuclideSearch").fill("U-238");
  await p.locator(".hub-map-toolbar button").first().click();
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.selected), "U-238");
  await p.locator("#chartZ").fill("26");
  await p.locator("#chartA").fill("56");
  await p.locator(".hub-map-toolbar button").first().click();
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.selected), "Fe-56");
  await p.locator("#chartA").fill("57");
  await p.locator("#chartA").press("Enter");
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.selected), "Fe-57");
  for (const mode of ["zn", "az"]) {
    await p.evaluate((m) => chartCoordinates(m), mode);
    await p.waitForFunction(() => !overview.raf);
    await p.evaluate(() => hubResetMap());
    assert.ok(
      await p.evaluate(() => {
        const v = $("hubMapViewport"),
          m = state.hub.map;
        return state.hub.nuclides.every((x) => {
          const q = chartPoint(x, overview.blend);
          return (
            q.x * m.scale + m.x > 0 &&
            q.x * m.scale + m.x < v.clientWidth &&
            q.y * m.scale + m.y > 0 &&
            q.y * m.scale + m.y < v.clientHeight
          );
        });
      }),
    );
  }
  await p.evaluate(() => chartMode("mass"));
  await p.screenshot({ path: "test-results/nuclide-map/compact-mass.png" });
  await p.setViewportSize({ width: 390, height: 844 });
  await p.waitForTimeout(200);
  await p.screenshot({ path: "test-results/nuclide-map/compact-mobile.png", fullPage: true });
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await p.evaluate(() => {
    if (state.lang === "en") toggleLanguage();
  });
  await p.waitForSelector("#chartMini");
  assert.equal(await p.locator(".hub-map-toolbar #chartZ").count(), 1);
  assert.equal(await p.locator(".chart-switch").count(), 2);
  assert.deepEqual(errors, []);
  console.log("compact UI checks passed");
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
