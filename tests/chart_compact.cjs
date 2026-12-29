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
  await p.evaluate(() => chartMode("decay"));
  await p.waitForFunction(() => !overview.raf);
  for (const [label, expected] of [
    ["Fe-56", [[100, "rgb(0, 0, 0)"]]],
    [
      "Cr-50",
      [
        [50, "rgb(0, 0, 0)"],
        [50, "rgb(255, 0, 0)"],
      ],
    ],
    [
      "K-40",
      [
        [50, "rgb(0, 0, 0)"],
        [5.36, "rgb(255, 0, 0)"],
        [44.64, "rgb(0, 0, 255)"],
      ],
    ],
    ["Co-60", [[100, "rgb(0, 0, 255)"]]],
  ]) {
    await p.evaluate((label) => openHubNuclide(label), label);
    const section = p.locator('#hubNuclidePanel[data-nuclide="' + label + '"] [data-section="decays"]');
    // The map carries the schematic share. The scientific table must never
    // display the map's abundance band as a decay probability.
    const bands = await p
      .locator('.hub-nuclide[data-nuclide="' + label + '"]')
      .first()
      .evaluate((cell) => {
        const polygons = [...cell.querySelectorAll("polygon")];
        if (!polygons.length) return [[100, getComputedStyle(cell).backgroundColor]];
        return polygons.map((poly) => {
          const pts = [...poly.points];
          const area = pts.reduce((a, p, i) => {
            const q = pts[(i + 1) % pts.length];
            return a + p.x * q.y - p.y * q.x;
          }, 0);
          return [Number((Math.abs(area) / 200).toFixed(2)), getComputedStyle(poly).fill];
        });
      });
    if (label === "Fe-56") {
      await p.locator("#hubNuclidePanel .ncp-stable").waitFor();
      assert.equal(await section.locator("tr").count(), 0);
    }
    assert.deepEqual(bands, expected, label);
    if (label === "K-40") {
      await section.locator("tbody tr").first().waitFor();
      const shares = await section.innerText();
      assert.equal(await section.locator("tbody tr").count(), 2);
      assert.match(shares, /β⁺\/EC/);
      assert.match(shares, /89[.,]28(?: ± 0[.,]\d+)?\s*%/);
      assert.match(shares, /10[.,]72(?: ± 0[.,]\d+)?\s*%/);
    }
    await p.keyboard.press("Escape");
  }
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  assert.equal(await p.locator(".hub-map-controls [data-click=hubBackHome]").count(), 1);
  await p.locator(".hub-map-controls [data-click=hubBackHome]").click();
  await p.waitForSelector("#hubHomeView");
  assert.deepEqual(errors, []);
  console.log("compact UI checks passed");
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
