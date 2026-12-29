const { loadInterface } = require("./browser.cjs");
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const out = process.env.NRV_UI_SCREENSHOTS;
const url = process.env.NRV_UI_TEST_URL;
async function run(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("popup", () => errors.push("unexpected popup"));
  await page.goto(url);
  await loadInterface(page);
  await page.waitForFunction(() => !!state.hub.sections);
  await page.evaluate(() => openHubSection("nuclide_map"));
  await page.locator("#chartMini").waitFor();
  const panel = page.locator("#hubNuclidePanel");
  const btn = (key) => panel.locator('[data-action="' + key + '"]');
  const area = (key) => panel.locator('[data-section="' + key + '"]');
  async function check(id) {
    const issues = await panel.evaluate((el) => {
      const issues = [];
      const visible = (x) => x.getClientRects().length > 0;
      for (const node of [el, ...el.querySelectorAll(".ncp-table,td,section,button,dd")]) {
        if (visible(node) && node.scrollWidth > node.clientWidth + 2)
          issues.push([node.tagName, node.innerText.slice(0, 40)]);
      }
      const ids = [...el.querySelectorAll("[id]")].map((x) => x.id);
      if (new Set(ids).size !== ids.length) issues.push("duplicate IDs");
      const headings = [...el.querySelectorAll("h3")].filter(visible).map((x) => x.innerText);
      if (new Set(headings).size !== headings.length) issues.push("repeat heading");
      if (/[•]|\s·|·\s/.test(el.innerText)) issues.push("separator");
      return issues;
    });
    assert.equal(await panel.count(), 1);
    if (issues.length) errors.push([id, issues]);
    if (out) await panel.screenshot({ path: path.join(out, id + ".png") });
  }
  const open = async (n) => {
    const live = page.waitForResponse((r) => r.url().includes("view=card&live=true"));
    await page.evaluate((n) => openHubNuclide(n), n);
    const response = await live;
    assert.ok(response.ok());
    await response.finished();
    await page.waitForTimeout(250);
  };
  for (const name of ["Cd-110", "Tc-99"]) {
    await open(name);
    for (const lang of ["ru", "en"]) {
      await page.evaluate((lang) => {
        if (state.lang !== lang) toggleLanguage();
      }, lang);
      for (const [width, height] of [
        [1440, 900],
        [1024, 768],
        [481, 800],
        [480, 800],
        [390, 844],
        [320, 700],
      ]) {
        await page.setViewportSize({ width, height });
        await panel.evaluate((el) => (el.scrollTop = 0));
        await check(name + "-" + lang + "-" + width);
      }
    }
    if (name === "Cd-110") {
      await btn("density").click();
      await panel.locator(".ncp-density-plot").waitFor();
      await btn("all-q").click();
      assert.equal(await area("q_values").locator("tbody tr").count(), 18);
      assert.equal(await btn("extras").count(), 0);
      await area("extras").getByText("Transitions E3").waitFor();
      await area("extras").evaluate((el) => el.scrollIntoView({ block: "start" }));
      await check("Cd-expanded");
      await area("q_values").evaluate((el) => el.scrollIntoView({ block: "start" }));
      await check("Cd-Q");
      await area("mass").evaluate((el) => el.scrollIntoView({ block: "start" }));
      await check("Cd-mass");
      assert.equal(await btn("extras").count(), 0);
      await area("geometry").locator(".ncp-source").first().click();
      assert.ok(await panel.locator("[data-cite]:focus").count());
      for (const key of ["NRV", "Möller"]) {
        const href = await panel.locator(`[data-cite="${key}"] a`).getAttribute("href");
        const response = await page.request.get(new URL(href, page.url()).href);
        const snapshot = await response.json();
        assert.equal(snapshot.z, 48);
        assert.equal(snapshot.a, 110);
        assert.equal(Number(snapshot.records.moller95[0].mth), -89.97);
        if (key === "NRV") assert.equal(snapshot.records.mq2.length, 6);
        else assert.deepEqual(Object.keys(snapshot.records), ["moller95"]);
      }
      await check("Cd-sources");
      await page.keyboard.press("Escape");
      assert.ok(await panel.isVisible());
    } else {
      assert.match(await area("decays").innerText(), /0\.1426836/);
      await btn("state").first().click();
      assert.equal(await panel.locator(".ncp-state:focus").count(), 1);
      await check("Tc-linked");
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  for (const name of [
    "K-40",
    "H-1",
    "He-4",
    "Pb-208",
    "U-235",
    "Cf-252",
    "Co-60",
    "Be-8",
    "Li-11",
    "C-12",
    "C-14",
    "O-16",
    "Fe-56",
    "Cs-137",
    "U-238",
    "Ni-78",
    "Og-294",
    "Na-22",
  ]) {
    await open(name);
    if (name === "Be-8") assert.match(await area("decays").innerText(), /Γ = 1.513 ± 0.015/);
    if (name === "K-40") assert.equal(await area("decays").locator("tbody tr").count(), 2);
    if (name === "H-1") assert.match(await area("identity").innerText(), /1\/2⁺/);
    if (name === "He-4") assert.match(await area("identity").innerText(), /0⁺/);
    if (name === "K-40") {
      const bands = area("decays").locator(".ncp-branch-bar span");
      assert.deepEqual(
        await bands.evaluateAll((nodes) => nodes.map((x) => parseFloat(x.style.width)).sort((a, b) => a - b)),
        [10.72, 89.28],
      );
    }
    if (name === "Pb-208") {
      await btn("diagram").click();
      await btn("diagram-next").click();
      assert.match(await panel.locator(".ncp-pager").innerText(), /11–20/);
      await btn("diagram-prev").click();
      const plot = panel.locator(".ncp-diagram svg");
      await plot.evaluate((el) => el.scrollIntoView({ block: "center" }));
      const box = await plot.boundingBox();
      const x = box.x + box.width * 0.6;
      await page.mouse.move(x, box.y + box.height * 0.2);
      await page.mouse.down();
      await page.mouse.move(x, box.y + box.height * 0.61, { steps: 10 });
      await check("Pb-drag");
      await page.mouse.up();
      const count = await plot.locator("line").count();
      assert.ok(count > 1 && count < 10);
      await check("Pb-zoom");
      assert.match(await panel.locator(".ncp-diagram figcaption").innerText(), /ΔE/);
      const y = await plot
        .locator("line")
        .nth(2)
        .evaluate((line) => line.getBoundingClientRect().y);
      await page.mouse.move(box.x + 25, y + 4);
      await page.mouse.down();
      await page.mouse.move(box.x + 25, box.y + 2, { steps: 5 });
      await page.mouse.up();
      assert.equal(await plot.locator("line").count(), 3);
      await check("Pb-zoom-again");
      await btn("diagram-first").click();
      assert.equal(await plot.locator("line").count(), 10);
      await plot.press("+");
      assert.equal(await plot.locator("line").count(), 5);
      await plot.press("Escape");
      assert.equal(await plot.locator("line").count(), 10);
    }
    if (name === "U-238") {
      await area("extras").getByText("g-factors").waitFor();
      assert.doesNotMatch(await area("extras").innerText(), /gsband|keV/);
      await area("extras")
        .getByText("g-factors")
        .evaluate((el) => el.scrollIntoView({ block: "center" }));
    }
    if (name === "U-235") {
      assert.equal(await btn("extras").count(), 0);
      await area("extras")
        .getByText(/2\.4251/)
        .waitFor();
      await area("extras").scrollIntoViewIfNeeded();
    }
    if (name === "Cf-252") {
      let i = 0;
      while ((await btn("more-decays").count()) && i++ < 12) {
        await btn("more-decays").click();
        await page.waitForFunction(() => !document.querySelector('[data-action="more-decays"]:disabled'));
      }
      assert.ok(i < 12);
      assert.ok((await area("decays").locator("tbody tr").count()) >= 145);
      assert.equal(await area("decays").locator("table").first().locator("tbody tr").count(), 2);
      assert.equal(await area("decays").locator("table").last().locator("tbody tr").count(), 144);
      assert.equal(await area("decays").locator(".ncp-warning").count(), 0);
    }
    if (["K-40", "Co-60", "Na-22", "Cf-252", "Be-8"].includes(name))
      await area("decays").evaluate((el) => el.scrollIntoView());
    await check(name + "-en-390");
  }
  await page.setViewportSize({ width: 720, height: 450 });
  await page.evaluate(() => {
    document.documentElement.style.zoom = "2";
  });
  await panel.evaluate((el) => (el.scrollTop = 0));
  await check("zoom-200");
  const rect = await panel.boundingBox();
  assert.ok(rect.x >= -1 && rect.x + rect.width <= 721, JSON.stringify(rect));
  assert.deepEqual(errors, []);
  console.log("Reference card passed");
}
(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    await run(browser);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
