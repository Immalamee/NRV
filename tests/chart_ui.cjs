const { loadInterface } = require("./browser.cjs");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ headless: true, channel: "msedge" }),
    page = await browser.newPage({ viewport: { width: 1440, height: 1080 } });
  const errors = [],
    requests = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => requests.push(r.url()));
  const report = {};
  const url = process.env.NRV_UI_TEST_URL || "http://127.0.0.1:18181";
  {
    await page.goto(url);
    await loadInterface(page);
    await page.waitForFunction(() => typeof openHubSection === "function" && !!state.hub.sections);
    let release;
    const pending = new Promise((resolve) => {
      release = resolve;
    });
    await page.route("**/nuclides/chart-fast?*", async (route) => {
      await pending;
      await route.continue();
    });
    const t = Date.now();
    await page.evaluate(() => openHubSection("nuclide_map"));
    const early = page.locator("[data-click=hubToggleMapFullscreen]");
    await early.click();
    assert.equal(await early.getAttribute("aria-pressed"), "true");
    await early.click();
    release();
    await page.waitForSelector("#chartMini");
    assert.equal(await early.getAttribute("aria-pressed"), "false");
    await page.waitForSelector(".hub-nuclide");
    report.loadMs = Date.now() - t;
    await page.screenshot({ path: `test-results/nuclide-map/map.png` });
  }
  assert.equal(await page.locator(".hub-nuclide").count(), 3244);
  for (const [width, height] of [
    [1895, 899],
    [390, 844],
    [1440, 1080],
  ]) {
    await page.setViewportSize({ width, height });
    const card = await page.locator(".hub-map-card").boundingBox();
    const area = await page.locator("#hubMapViewport").boundingBox();
    const top = width > 800 ? 0 : (await page.locator(".sidebar").boundingBox()).height;
    assert.ok(card.y - top <= 10 && Math.abs(height - card.y - card.height) <= 10);
    assert.ok(area.height >= height - top - (width > 800 ? 85 : 130));
    assert.ok(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight));
  }
  await page.evaluate(() => hubResetMap());
  const palette = {
    stable: "rgb(0, 0, 0)",
    "beta-minus": "rgb(0, 0, 255)",
    "beta-plus": "rgb(255, 0, 0)",
    alpha: "rgb(255, 255, 0)",
    unknown: "rgb(128, 128, 128)",
  };
  for (const [c, color] of Object.entries(palette))
    assert.equal(
      await page
        .locator(".hub-map-legend .nuclide-swatch." + c)
        .evaluate((e) => getComputedStyle(e).backgroundColor),
      color,
    );
  // Площадь сектора должна совпадать с долей ветви распада
  await page.evaluate(() => {
    for (const [a, b] of [
      [0, 1],
      [0, 0.5],
      [0, 0.9],
      [0.9, 1],
      [0, 0.001],
      [0.2, 0.7],
      [0.7, 1],
    ]) {
      const p = decayPolygon(a, b);
      const area =
        Math.abs(
          p.reduce((v, q, i) => {
            const r = p[(i + 1) % p.length];
            return v + q[0] * r[1] - q[1] * r[0];
          }, 0),
        ) / 2;
      if (Math.abs(area - (b - a)) > 1e-8) throw Error("area mismatch");
    }
  });
  assert.ok((await page.locator(".hub-nuclide svg polygon:nth-child(2)").count()) > 0);
  for (const lang of ["ru", "en"]) {
    await page.evaluate((lang) => {
      if (state.lang !== lang) toggleLanguage();
    }, lang);
    assert.equal(
      await page.locator('.chart-switch [data-mode="mass"]').innerText(),
      lang === "ru" ? "Δm, МэВ" : "Δm, MeV",
    );
    assert.equal(
      await page.locator('.chart-switch [data-mode="decay"]').innerText(),
      lang === "ru" ? "Распад" : "Decay",
    );
    assert.equal(await page.locator(".hub-map-legend .nuclide-swatch").count(), 12);
    assert.equal(await page.locator(".hub-map-legend .other").count(), 0);
    await page.screenshot({ path: `test-results/nuclide-map/map-${lang}.png` });
  }
  const scale = await page.evaluate(() => state.hub.map.scale);
  await page.evaluate(() => hubZoomMap(1.2));
  assert.ok((await page.evaluate(() => state.hub.map.scale)) > scale);
  await page.locator("#hubNuclideSearch").fill("Fe-56");
  await page.evaluate(() => hubSearchNuclide());
  await page.waitForSelector("#hubNuclidePanel.open");
  assert.equal(await page.locator("#hubNuclidePanel").getAttribute("data-nuclide"), "Fe-56");
  await page.evaluate(() => closeHubNuclide());
  await page.locator("#hubNuclideSearch").fill("Co-60");
  await page.locator("#hubNuclideSearch").press("Enter");
  await page.waitForFunction(() => !overview.raf);
  await page.locator("#hubNuclidePanel").waitFor();
  await page.locator("#hubNuclidePanel .ncp-close").click();
  const count = requests.length;
  await page.locator('.hub-nuclide[data-nuclide="Co-60"]').hover();
  await page.locator("#hubTooltip").waitFor();
  assert.match(await page.locator("#hubTooltip").innerText(), /β⁻/);
  assert.equal(requests.slice(count).filter((u) => u.includes("/Co-60")).length, 0);
  await page.evaluate(() => hubLeaveNuclide());
  await page.evaluate(() => hubResetMap());
  const view = page.locator("#hubMapViewport");
  const box = await view.boundingBox();
  const old = await page.evaluate(() => state.hub.map.x);
  const point = await page.evaluate(({ x, y, width, height }) => {
    for (let dy = 220; dy < height - 40; dy += 30)
      for (let dx = 260; dx < width - 70; dx += 40) {
        const el = document.elementFromPoint(x + dx, y + dy);
        if (el?.closest("#hubMapViewport") && !el.closest(".hub-nuclide")) return { x: x + dx, y: y + dy };
      }
    return null;
  }, box);
  assert.ok(point, "A drag must start on the map surface outside the overview and legend");
  await page.mouse.move(point.x, point.y);
  await page.mouse.down();
  await page.mouse.move(point.x + 60, point.y + 30);
  await page.mouse.up();
  assert.notEqual(await page.evaluate(() => state.hub.map.x), old);
  const toggle = page.locator("[data-click=hubToggleMapFullscreen]");
  await page.evaluate(() => {
    Element.prototype.requestFullscreen = () => {
      throw Error("Native fullscreen disabled");
    };
  });
  const center = () =>
    page.evaluate(() => {
      const { scale, x, y } = state.hub.map;
      const v = $("hubMapViewport");
      return [(v.clientWidth / 2 - x) / scale, (v.clientHeight / 2 - y) / scale, scale];
    });
  const retained = async ([x, y, scale]) => {
    const [nx, ny, zoom] = await center();
    assert.equal(zoom, scale);
    assert.ok(Math.hypot(nx - x, ny - y) <= 24);
  };
  const fillsWindow = async () => {
    const { width, height } = page.viewportSize();
    const card = await page.locator(".hub-map-card").boundingBox();
    const viewport = await view.boundingBox();
    const legend = await page.locator(".hub-map-legend").boundingBox();
    assert.ok(Math.abs(card.x) + Math.abs(card.y) < 2);
    assert.ok(Math.abs(card.width - width) < 2 && Math.abs(card.height - height) < 2);
    assert.ok(Math.abs(viewport.width - width) < 2 && viewport.height > height / 2);
    assert.ok(Math.abs(viewport.y + viewport.height - legend.y) < 2);
    assert.ok(Math.abs(legend.y + legend.height - height) < 2);
    assert.ok(
      await page.evaluate(() =>
        [...document.querySelectorAll(".hub-map-toolbar button")].every((b) => {
          const r = b.getBoundingClientRect();
          return (
            r.left >= 0 &&
            r.right <= innerWidth &&
            r.bottom <= $("hubMapViewport").getBoundingClientRect().top
          );
        }),
      ),
    );
    assert.equal(await page.evaluate(() => document.fullscreenElement), null);
  };
  const loads = () => requests.filter((u) => u.includes("chart-fast")).length;
  const before = loads();
  await page.evaluate(() => hubZoomMap(2));
  const initial = await center();
  const scroll = await page.evaluate(() => scrollY);
  for (let i = 0; i < 10; i++) {
    await toggle.click();
    assert.equal(await toggle.getAttribute("aria-pressed"), "true");
    await retained(initial);
    await fillsWindow();
    await toggle.click();
    await retained(initial);
    assert.ok(await toggle.evaluate((b) => b === document.activeElement));
    assert.equal(await page.evaluate(() => scrollY), scroll);
  }
  assert.equal(loads(), before);
  await toggle.press("Enter");
  await page.locator("#hubNuclideSearch").fill("Fe-56");
  await page.locator("#hubNuclideSearch").press("Enter");
  await page.waitForSelector('#hubNuclidePanel.open[data-nuclide="Fe-56"]');
  await page.waitForFunction(() => !overview.raf);
  await page.keyboard.press("Escape");
  assert.equal(await toggle.getAttribute("aria-pressed"), "true");
  await page.mouse.move(700, 500);
  await page.mouse.wheel(0, -100);
  await page.waitForTimeout(100);
  const zoomed = await center();
  await page.keyboard.press("Escape");
  assert.equal(await toggle.getAttribute("aria-pressed"), "false");
  await retained(zoomed);
  await toggle.click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(100);
  await fillsWindow();
  await retained(zoomed);
  await page.locator("[data-click=hubResetMap]").click();
  assert.ok((await center())[2] < zoomed[2]);
  await page.evaluate(() => showPage("optical"));
  assert.equal(await toggle.getAttribute("aria-pressed"), "false");
  await page.evaluate(() => openHubSection("nuclide_map"));
  await page.waitForSelector("#chartMini");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  await page.screenshot({ path: "test-results/nuclide-map/map-mobile.png", fullPage: true });
  const lb = await page.locator(".hub-map-legend").boundingBox();
  assert.ok(lb.x >= 0 && lb.x + lb.width <= 390);
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.evaluate(() => {
    openNuclideChooser("target");
    switchNuclideMode("map");
  });
  await page.waitForSelector(".nuclide-cell");
  assert.equal(await page.locator(".nuclide-cell").count(), 3558);
  assert.ok((await page.locator(".nuclide-cell svg polygon:nth-child(2)").count()) > 0);
  assert.ok(
    (await page
      .locator(
        ".nuclide-cell.mass-estimated.alpha,.nuclide-cell.mass-estimated.beta-minus,.nuclide-cell.mass-estimated.beta-plus",
      )
      .count()) > 0,
  );
  await page.screenshot({ path: "test-results/nuclide-map/map-picker.png" });
  assert.equal(await page.evaluate(() => normalizedNuclide({ z: 1, a: 3, stable: "false" }).stable), null);
  assert.equal(
    await page.evaluate(() => decayClass({ decay_category: "alpha", estimated: true }).includes("estimated")),
    true,
  );
  await page.evaluate(() => {
    document.getElementById("nuclideModal")?.classList.add("hidden");
    openHubSection("nuclide_map");
  });
  await page.evaluate(() => {
    const x = state.hub.nuclides.find((x) => x.z === 82 && x.a === 186);
    if (x) {
      const v = $("hubMapViewport"),
        cell = 24;
      state.hub.map = {
        ...state.hub.map,
        scale: 2,
        x: v.clientWidth / 2 - (x.n * cell + 12) * 2,
        y: v.clientHeight / 2 - (parseFloat($("hubMapSurface").style.height) - x.z * cell - 12) * 2,
      };
      hubApplyMapTransform();
    }
  });
  await page.screenshot({ path: "test-results/nuclide-map/detail.png" });
  assert.deepEqual(errors, []);
  report.errors = errors;
  report.checks =
    "palette both views, RU/EN switch, zoom, pan, search/card, fullscreen, offline hover, mobile, estimated mass, string false";
  require("node:fs").writeFileSync(
    "test-results/nuclide-map/browser-results.json",
    JSON.stringify(report, null, 2),
  );
  console.log(report);
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
