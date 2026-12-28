const { loadInterface } = require("./browser.cjs");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
(async () => {
  const b = await chromium.launch({ channel: "msedge", headless: true });
  const p = await b.newPage({ viewport: { width: 1440, height: 1080 } });
  const errors = [],
    req = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("request", (r) => req.push(r.url()));
  await p.goto(process.env.NRV_UI_TEST_URL || "http://127.0.0.1:18181");
  await loadInterface(p);
  await p.waitForFunction(() => typeof chartMode === "function" && !!state.hub.sections);
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  assert.equal(await p.locator(".chart-switch").count(), 2);
  assert.equal(await p.locator(".hub-nuclide").count(), 3244);
  const report = {};
  await p.evaluate(() => {
    for (const v of [-100, -75, 0, 200, -101, 201]) {
      const m = massInfo({ mass_excess_kev: v * 1000 });
      if (m.value !== v) throw Error("unit");
    }
    if (massInfo({ mass_excess_kev: null }).value !== null) throw Error("null");
    if (massInfo({ mass_excess_kev: 0 }).color !== MASS_COLORS[4]) throw Error("zero");
  });
  const startReq = req.length;
  for (const mode of ["decay", "mass"])
    for (const coord of ["zn", "az"]) {
      const t = Date.now();
      await p.evaluate(
        ([m, c]) => {
          chartMode(m);
          chartCoordinates(c);
        },
        [mode, coord],
      );
      await p.waitForFunction(() => !overview.raf);
      report[mode + "-" + coord] = Date.now() - t;
      if (mode === "mass") {
        assert.match(await p.locator(".hub-map-legend b").innerText(), /МэВ|MeV/);
        const uranium = p.locator('.hub-nuclide[data-nuclide="U-238"]');
        assert.match(await uranium.getAttribute("aria-label"), /47[.,]307732\s+(МэВ|MeV)/);
        assert.match(await uranium.locator(".chart-mass").textContent(), /47[.,]31/);
      }
      assert.equal(await p.evaluate(() => overview.coordinateMode), coord);
      await p.screenshot({ path: `test-results/nuclide-map/${mode}-${coord}.png` });
    }
  await p.locator("#chartZ").fill("26");
  await p.locator("#chartA").fill("56");
  await p.locator("#chartA").press("Enter");
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.selected), "Fe-56");
  assert.equal(await p.locator(".chart-selected").count(), 1);
  assert.equal(await p.locator("#hubNuclidePanel").getAttribute("data-nuclide"), "Fe-56");
  await p.evaluate(() => closeHubNuclide());
  await p.evaluate(() => chartCoordinates("zn"));
  await p.waitForTimeout(100);
  await p.evaluate(() => chartCoordinates("az"));
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.blend), 1);
  const nodes = await p.locator("#hubMapSurface *").count();
  report.switchMs = await p.evaluate(() => {
    const t = performance.now();
    for (let i = 0; i < 50; i++) chartMode(i % 2 ? "mass" : "decay");
    return (performance.now() - t) / 50;
  });
  assert.equal(await p.locator("#hubMapSurface *").count(), nodes);
  report.frames = await p.evaluate(
    () =>
      new Promise((resolve) => {
        const frames = [];
        let prev = performance.now();
        chartCoordinates("zn");
        function measure(t) {
          frames.push(t - prev);
          prev = t;
          if (overview.raf) requestAnimationFrame(measure);
          else resolve(frames);
        }
        requestAnimationFrame(measure);
      }),
  );
  await p.evaluate(() => chartFocus({ x: 100, y: 100 }, 2));
  await p.locator("#hubMapViewport").hover();
  await p.mouse.wheel(0, -100);
  assert.equal(await p.evaluate(() => overview.raf), 0);
  await p.locator("#chartZ").fill("0");
  await p.locator("#chartA").fill("1");
  await p.evaluate(() => chartSearch());
  await p.waitForFunction(() => !overview.raf);
  assert.equal(await p.evaluate(() => overview.selected), "n-1");
  await p.evaluate(() => chartFocus({ x: 2000, y: 2000 }, 1));
  await p.waitForTimeout(100);
  await p.evaluate(() => openHubSection("elastic"));
  await p.waitForTimeout(100);
  assert.equal(await p.evaluate(() => overview.raf), 0);
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  assert.equal(await p.locator(".chart-switch").count(), 2);
  assert.equal(req.slice(startReq).filter((x) => /\/nuclides\/chart|\/input\/resolve/.test(x)).length, 0);
  assert.ok(req.slice(startReq).some((x) => x.includes("/hub/nuclides/Fe-56?view=card")));
  await p.setViewportSize({ width: 390, height: 844 });
  await p.waitForTimeout(200);
  await p.screenshot({ path: "test-results/nuclide-map/mobile.png", fullPage: true });
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await p.emulateMedia({ reducedMotion: "reduce" });
  await p.evaluate(() => chartCoordinates("az"));
  assert.equal(await p.evaluate(() => overview.blend), 1);
  await p.evaluate(() => {
    for (let i = 0; i < 50; i++) {
      chartCoordinates(i % 2 ? "zn" : "az");
      chartFocus({ x: 1000 + i, y: 1000 }, 1);
    }
    if (overview.raf) throw Error("reduced motion did not settle");
  });
  assert.deepEqual(errors, []);
  report.errors = errors;
  fs.writeFileSync("test-results/nuclide-map/results.json", JSON.stringify(report, null, 2));
  console.log(report);
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
