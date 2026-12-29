const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

const base = process.env.NRV_UI_TEST_URL;
const output = process.env.NRV_UI_SCREENSHOTS;
const panel = "#hubNuclidePanel";
const bySection = (name) => `${panel} [data-section="${name}"]`;
const waitFor = (page, fn, arg) => page.waitForFunction(fn, arg, { timeout: 8000 });
const cardUrl = (url) =>
  /\/api\/hub\/nuclides\/[^/]+(?:\/levels)?$/.test(url.pathname) && !url.pathname.endsWith("/chart-fast");

async function get(page, pathname) {
  const response = await page.request.get(base + pathname);
  assert.equal(response.status(), 200, pathname);
  return response.json();
}

async function map(page, lang = "en") {
  await page.goto(base);
  await loadInterface(page);
  await waitFor(page, () => !!state.hub.sections);
  await page.evaluate((lang) => {
    if (state.lang !== lang) toggleLanguage();
    openHubSection("nuclide_map");
  }, lang);
  await page.locator("#chartMini").waitFor({ timeout: 25000 });
}

async function save(page, name) {
  if (output) await page.locator(panel).screenshot({ path: path.join(output, name) });
}

async function smoke(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const local = await get(page, "/api/hub/nuclides/U-238?view=card");
  const live = await get(page, "/api/hub/nuclides/U-238?view=card&live=true");
  const iron = await get(page, "/api/hub/nuclides/Fe-56?view=card");
  const cobalt = await get(page, "/api/hub/nuclides/Co-60?view=card");
  assert.ok(live.levels.rows.length > 10, "Seed or enable ENSDF U-238 for visual QA.");
  const initial = { ...live, levels: { rows: live.levels.rows.slice(0, 11), total: 13, next_offset: 11 } };
  const samplePage = {
    rows: [live.levels.rows[10], ...live.levels.rows.slice(11, 13)],
    total: 13,
    next_offset: null,
  };
  let allowU, allowFe;
  const delayedU = new Promise((resolve) => {
    allowU = resolve;
  });
  const delayedFe = new Promise((resolve) => {
    allowFe = resolve;
  });
  const calls = [];
  let pages = 0;
  let cobaltRetries = 0;
  await page.route(cardUrl, async (route) => {
    const url = new URL(route.request().url());
    const name = url.pathname.split("/")[4];
    const remote = url.searchParams.get("live") === "true";
    calls.push([name, url.search]);
    const send = (json) => route.fulfill({ json }).catch(() => {});
    if (url.searchParams.get("view") === "diagnostic")
      return send({ raw: { sample: "<script>test</script>" } });
    if (url.pathname.endsWith("/levels")) {
      assert.equal(url.searchParams.get("offset"), "11");
      return ++pages === 1 ? route.fulfill({ status: 502, json: {} }) : send(samplePage);
    }
    if (name === "U-238") {
      if (remote) {
        await delayedU;
        return send(initial);
      }
      return send(local);
    }
    if (name === "Fe-56") {
      if (remote) {
        await delayedFe;
        return route.fulfill({ status: 500, json: {} }).catch(() => {});
      }
      return send(iron);
    }
    if (name === "Co-60") {
      if (remote && ++cobaltRetries === 1) return send({ raw: "corrupt" });
      return send(
        remote ? { ...cobalt, external: { available: true, status: "stale-cache", errors: true } } : cobalt,
      );
    }
    return route.continue();
  });
  await map(page, "ru");
  const samples = await page.evaluate(async () => {
    const { inMeV, nuclideUnits } = await import("/static/nuclides/units.js");
    const { quantityText, halfLifeText } = nuclideUnits(() => "en");
    const raw = Object.freeze({ value: 250, unit: "keV", plus: 3, minus: 2 });
    return [
      quantityText(raw),
      quantityText(inMeV(raw)),
      quantityText({ value: 1, unit: "eV", limit: "lt" }),
      quantityText({ value: 0, unit: "keV", interval: { lower: -250, upper: 500, left_closed: true } }),
      quantityText({ value: 4, unit: "MeV", symmetric: 0.005 }),
      halfLifeText("4.468 Gy 0.006"),
    ];
  });
  assert.deepEqual(
    samples.map((v) => v.replaceAll("\u00a0", " ")),
    [
      "0.25 +0.003 −0.002 MeV",
      "0.25 +0.003 −0.002 MeV",
      "<0.000001 MeV",
      "[−0.25 … 0.5) MeV",
      "4 ± 0.005 MeV",
      "(4.468 ± 0.006) × 10⁹ y",
    ],
  );
  const health = await get(page, "/api/health");
  await waitFor(
    page,
    (version) => document.getElementById("health").textContent === "v" + version,
    health.release_version,
  );
  await page.locator("#hubNuclideSearch").fill("238U");
  await page.locator("#hubNuclideSearch").press("Enter");
  await page.getByText("Уран‑238").waitFor();
  await page.getByText("Уточняем данные ENSDF…", { exact: true }).first().waitFor();
  assert.equal(await page.locator(".chart-selected").getAttribute("data-nuclide"), "U-238");
  assert.match(await page.locator(bySection("geometry")).innerText(), /Оценка радиуса/);
  await page.locator(bySection("geometry")).getByText("Зарядовый радиус").waitFor();
  assert.match(await page.locator(bySection("mass")).innerText(), /AME2020/);
  assert.match(await page.locator(bySection("mass")).innerText(), /47,307732 ± 0,001492/);
  const beforeLanguage = calls.length;
  await page.locator('[data-action="language"]').click();
  assert.equal(calls.length, beforeLanguage);
  assert.match(await page.locator(bySection("mass")).innerText(), /47\.307732 ± 0\.001492/);
  assert.match(await page.locator(bySection("status")).innerText(), /Retrieving ENSDF/);
  await page.locator('[data-action="language"]').click();
  await page.setViewportSize({ width: 1440, height: 570 });
  const sources = page.locator("#ncp-sources");
  await sources.locator("summary").click();
  const anchorTop = await sources.evaluate((node) => node.getBoundingClientRect().top);
  allowU();
  await page
    .locator(bySection("levels") + " tbody tr")
    .first()
    .waitFor();
  assert.equal(await sources.evaluate((node) => node.open), true);
  assert.equal(await sources.locator("summary").evaluate((node) => node === document.activeElement), true);
  assert.ok(Math.abs((await sources.evaluate((node) => node.getBoundingClientRect().top)) - anchorTop) < 35);
  await page.setViewportSize({ width: 1440, height: 900 });
  assert.equal(await page.locator(bySection("levels") + " tbody tr").count(), 9);
  assert.doesNotMatch(await page.locator(panel).innerText(), /(?:^|[\s,])(?:к?эВ|k?eV)/u);
  assert.match(await page.locator(bySection("levels")).innerText(), /0,044916 ± 0,000013/);
  assert.match(await page.locator(bySection("q_values")).innerText(), /AME2020/);
  assert.match(
    await page.locator(bySection("q_values")).locator("td[title*='β⁻']").first().getAttribute("title"),
    /−0,1474/,
  );
  await page.locator('[data-action="all-q"]').click();
  assert.match(await page.locator(bySection("q_values")).innerText(), /Энергии отделения/);
  await page.locator('[data-action="all-q"]').click();
  assert.equal(await page.locator(`${panel} pre`).count(), 0);
  await page.locator('[data-action="diagnostics"]').click();
  await page.locator(`${panel} pre`).waitFor();
  assert.equal(await page.locator(`${panel} pre script`).count(), 0);
  await page.locator('[data-action="diagnostics"]').click();
  await sources.locator("summary").click();
  await page.locator('[data-action="diagram"]').click();
  assert.equal(await page.locator(".ncp-diagram svg line").count(), 10);
  assert.equal(await page.locator(".ncp-diagram svg g:has(line):has(path):has(text)").count(), 10);
  assert.match(await page.locator(".ncp-diagram").textContent(), /Eₓ, МэВ/);
  assert.match(await page.locator(".ncp-diagram").textContent(), /0,044916 ± 0,000013/);
  const identityBox = await page.locator(bySection("identity")).boundingBox();
  const levelsBox = await page.locator(bySection("levels")).boundingBox();
  assert.equal(identityBox.y, levelsBox.y);
  assert.ok(Math.abs(identityBox.x + identityBox.width - levelsBox.x) <= 1);
  assert.equal(await page.locator(bySection("geometry") + " .ncp-source").count(), 2);
  await save(page, "3.0.1.1-level-diagram-ru.png");
  await page.locator('[data-action="diagram"]').click();
  await page.locator('[data-action="more"]').click();
  assert.equal(await page.locator(bySection("levels") + " tbody tr").count(), 11);
  await page.locator('[data-action="more"]').click();
  await page.getByText("Не удалось загрузить следующую страницу.").waitFor();
  assert.equal(await page.locator(bySection("levels") + " tbody tr").count(), 11);
  await page.locator('[data-action="more"]').click();
  await page.getByText("13 из 13").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.locator(panel).isVisible(), false);
  assert.equal(
    await page.locator("#hubNuclideSearch").evaluate((node) => node === document.activeElement),
    true,
  );
  const cell = page.locator('.hub-nuclide[data-nuclide="U-238"]');
  await cell.hover();
  await page.locator("#hubTooltip dl").waitFor();
  assert.equal(await cell.getAttribute("title"), null);
  const position = await page.evaluate(() => ({ x: state.hub.map.x, y: state.hub.map.y }));
  const cellBox = await cell.boundingBox();
  await page.mouse.move(cellBox.x + cellBox.width / 2, cellBox.y + cellBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(cellBox.x + cellBox.width / 2 + 80, cellBox.y + cellBox.height / 2 + 30, {
    steps: 5,
  });
  await page.mouse.up();
  assert.equal(await page.locator(panel).isVisible(), false);
  assert.deepEqual(await page.evaluate(() => ({ x: state.hub.map.x, y: state.hub.map.y })), {
    x: position.x + 80,
    y: position.y + 30,
  });
  assert.equal(await cell.evaluate((node) => getComputedStyle(node).outlineColor), "rgb(23, 77, 66)");
  const beforeCached = calls.length;
  await cell.click();
  await page
    .locator(bySection("levels") + " tbody tr")
    .first()
    .waitFor();
  await save(page, "3.0.1.1-U238-ru.png");
  assert.equal(calls.length, beforeCached);
  await page.setViewportSize({ width: 390, height: 844 });
  // matchMedia dispatches its change event on the next rendering frame.
  await page.locator(panel + '[aria-modal="true"]').waitFor({ timeout: 2000 });
  assert.equal(await page.locator(panel).evaluate((node) => node.scrollWidth <= node.clientWidth), true);
  assert.equal(await page.locator(panel).getAttribute("aria-modal"), "true");
  await page.locator('[data-action="language"]').focus();
  await page.keyboard.press("Shift+Tab");
  assert.equal(
    await page.evaluate(() => document.getElementById("hubNuclidePanel").contains(document.activeElement)),
    true,
  );
  await page.locator('[data-action="language"]').click();
  await save(page, "3.0.1.1-U238-mobile-en.png");
  await page.locator(bySection("q_values")).scrollIntoViewIfNeeded();
  assert.equal(
    await page
      .locator(bySection("levels") + " th")
      .first()
      .evaluate((node) => getComputedStyle(node).position),
    "static",
  );
  await save(page, "3.0.1.1-U238-q-mobile-en.png");
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.locator(panel).evaluate((node) => {
    node.scrollTop = 0;
  });
  await save(page, "3.0.1.1-U238-en.png");
  await page.setViewportSize({ width: 720, height: 450 });
  assert.equal(await page.locator(panel).evaluate((node) => node.scrollWidth <= node.clientWidth), true);
  await page.setViewportSize({ width: 1440, height: 900 });
  assert.equal(await page.locator(panel).evaluate((node) => getComputedStyle(node).animationName), "none");

  await page.evaluate(() => openHubNuclide("Fe-56"));
  await page.getByText("Iron‑56").waitFor();
  assert.match(await page.locator(bySection("identity")).innerText(), /Stable/);
  await page.evaluate(() => openHubNuclide("Co-60"));
  await page.getByText("ENSDF temporarily unavailable.").waitFor();
  assert.match(await page.locator(bySection("decays")).innerText(), /β⁻/);
  allowFe();
  assert.match(await page.locator("#hubNuclideTitle").innerText(), /Cobalt/);
  await page.locator('[data-action="retry"]').click();
  await page.getByText("Showing a saved ENSDF snapshot.", { exact: false }).first().waitFor();
  await save(page, "3.0.1.1-Co60-offline-en.png");
  for (const name of ["Fe-56", "U-238"]) {
    await page.evaluate((name) => openHubNuclide(name), name);
    assert.equal(await page.locator(panel).getAttribute("data-nuclide"), name);
  }
  await page.evaluate(() => {
    for (let index = 0; index < 50; index++) openHubNuclide(index % 2 ? "U-238" : "Fe-56");
  });
  assert.equal(await page.locator(panel).count(), 1);
  await page
    .locator(bySection("levels") + " tbody tr")
    .first()
    .waitFor();
  await page.locator('[data-action="alpha"]').click();
  assert.equal(await page.locator("#alphaNotation").inputValue(), "U-238");
  assert.equal(await page.locator(panel).isVisible(), false);
  await page.evaluate(() => openHubNuclide("Co-60"));
  await page.locator('[data-action="beta"]').click();
  assert.equal(await page.locator("#betaNotation").inputValue(), "Co-60");

  await page.evaluate(() => {
    hubBackHome();
    state.hub.messages.push({
      role: "assistant",
      content: "Preview",
      notation: "U-238",
      data: { card_preview: null },
    });
    renderHubMessages();
  });
  await page.locator('#hubMessages [data-hub-action="nuclide"]').last().click();
  assert.equal(await page.locator(panel).getAttribute("data-nuclide"), "U-238");
  await page.locator('[data-action="close"]').click();
  assert.equal(
    await page
      .locator('#hubMessages [data-hub-action="nuclide"]')
      .last()
      .evaluate((node) => node === document.activeElement),
    true,
  );
  assert.deepEqual(errors, []);
  await page.close();
}

async function race(browser) {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await map(page);
  const local = await get(page, "/api/hub/nuclides/U-238?view=card");
  const cobalt = await get(page, "/api/hub/nuclides/Co-60?view=card");
  let releaseA;
  const slowA = new Promise((resolve) => {
    releaseA = resolve;
  });
  let countA = 0;
  const pending = [];
  await page.route(cardUrl, async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("live") === "true") {
      return new Promise((resolve) =>
        pending.push(() =>
          route
            .abort()
            .catch(() => {})
            .finally(resolve),
        ),
      );
    }
    if (url.pathname.endsWith("/U-238")) {
      countA++;
      await slowA;
      return route.fulfill({ json: local }).catch(() => {});
    }
    return route.fulfill({ json: cobalt }).catch(() => {});
  });
  await page.evaluate(() => {
    openHubNuclide("U-238");
    openHubNuclide("Co-60");
    openHubNuclide("238U");
  });
  releaseA();
  await page.getByText("Uranium‑238").waitFor();
  assert.equal(countA, 1);
  await page.getByText("ENSDF temporarily unavailable.").waitFor({ timeout: 17000 });
  assert.equal(await page.locator(panel).getAttribute("data-nuclide"), "U-238");
  pending.forEach((done) => void done());
  await page.evaluate(() => {
    closeHubNuclide();
    openHubNuclide("238U");
    closeHubNuclide();
  });
  assert.equal(await page.locator(panel).isVisible(), false);
  await page.close();
}

async function benchmark(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  await map(page);
  await page.route(
    (url) => cardUrl(url) && url.searchParams.get("live") === "true",
    async (route) => {
      const notation = new URL(route.request().url()).pathname.split("/").pop();
      const json = await get(page, "/api/hub/nuclides/" + notation + "?view=card");
      await route.fulfill({ json }).catch(() => {});
    },
  );
  const measurement = await page.evaluate(async () => {
    const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));
    const painted = async () => {
      await nextFrame();
      await nextFrame();
    };
    const waitUntil = async (predicate) => {
      const deadline = performance.now() + 8000;
      while (!predicate()) {
        if (performance.now() > deadline) throw new Error("Card did not settle during benchmark");
        await nextFrame();
      }
    };
    const labels = state.hub.nuclides
      .filter((item) => item.z >= 24 && Number.isFinite(item.mass_excess_kev))
      .slice(0, 30);
    const cells = new Map(
      [...document.querySelectorAll(".hub-nuclide")].map((node) => [node.dataset.nuclide, node]),
    );
    const timings = [];
    const longTasks = [];
    const observer = new PerformanceObserver((list) =>
      longTasks.push(...list.getEntries().map((entry) => entry.duration)),
    );
    observer.observe({ type: "longtask" });
    let maxOpen = 0;
    for (const { label } of labels) {
      const cell = cells.get(label);
      const t0 = performance.now();
      cell.click();
      maxOpen = Math.max(maxOpen, performance.now() - t0);
      await painted();
      const header = performance.now() - t0;
      await waitUntil(() => document.querySelector('[data-section="geometry"] dd'));
      await painted();
      const local = performance.now() - t0;
      await waitUntil(() =>
        document.querySelector('[data-section="status"]').textContent.includes("No additional ENSDF"),
      );
      closeHubNuclide();
      const t1 = performance.now();
      cell.click();
      await painted();
      timings.push([header, local, performance.now() - t1]);
      closeHubNuclide();
    }
    await painted();
    observer.disconnect();
    return { timings, maxOpen, longTasks };
  });
  const rows = measurement.timings;
  const percentile = (index, proportion) => {
    const values = rows.map((row) => row[index]).sort((a, b) => a - b);
    return Number(values[Math.ceil(proportion * values.length) - 1].toFixed(1));
  };
  const result = Object.fromEntries(
    ["header", "local", "warm"].map((key, i) => [key, { p50: percentile(i, 0.5), p95: percentile(i, 0.95) }]),
  );
  result.maxOpenSyncMs = Number(measurement.maxOpen.toFixed(1));
  result.longTasksMs = measurement.longTasks;
  if (output)
    fs.writeFileSync(path.join(output, "3.0.1.1-card-timings.json"), JSON.stringify(result, null, 2));
  assert.ok(
    result.header.p95 <= 100 && result.local.p95 <= 400 && result.warm.p95 <= 100,
    JSON.stringify(result),
  );
  console.log(result);
  await page.close();
}

(async () => {
  assert.ok(base, "Set NRV_UI_TEST_URL to an isolated DEV instance.");
  if (output) fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    await smoke(browser);
    await race(browser);
    await benchmark(browser);
    console.log("Nuclide card passed browser, race, pagination, visual and latency checks.");
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
