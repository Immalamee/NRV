const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const url = process.env.NRV_UI_TEST_URL;
  const fixtures = process.env.NRV_CALCULATOR_UI_FIXTURES;
  const archive = process.env.NRV_CALCULATOR_TEST_PACK;
  assert.ok(url && fixtures && archive, "Configure the isolated NRV URL and both fixture paths.");
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    await page.goto(url);
    await loadInterface(page);
    await page.waitForFunction(() => !!document.querySelector("#fitChecks input"));
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
      showPage("optical");
    });
    const solver = page.locator("#solverMode");
    const add = page.locator("#addCalculator");
    const status = page.locator("#calculatorImportStatus");
    const details = page.locator("#calculatorImportDetails");
    assert.equal(await add.innerText(), "Добавить калькулятор");
    const chart = page.locator("#opticalCrossChart");

    async function importZip(filename, expected) {
      const file = path.isAbsolute(filename) ? filename : path.join(fixtures, filename);
      const [chooser] = await Promise.all([page.waitForEvent("filechooser"), add.click()]);
      await chooser.setFiles(file);
      await status.getByText(expected).waitFor();
    }
    const fillReaction = async (energy) => {
      await page.locator("#wsProjectile").fill("n");
      await page.locator("#wsTarget").fill("V-51");
      await page.locator("#wsEnergy").fill(energy);
      await page.locator("#wsEnergyFrame").selectOption("lab");
    };
    const calculate = async (id) => {
      await page.locator(".elastic-calculate").click();
      await page.waitForFunction((id) => state.opticalResult?.external_result?.calculator_id === id, id);
      return page.evaluate(() =>
        state.opticalResult.external_result.points.map((point) => [point.angle, point.value]),
      );
    };
    await fillReaction("1");
    await importZip("01_CoH3.zip", /Добавлено.*CoH3/);
    assert.equal(await solver.inputValue(), "external:coh3_neutron");
    assert.equal(await page.locator("#wsTarget").inputValue(), "V-51");
    assert.deepEqual(
      await calculate("coh3_neutron"),
      JSON.parse(await fs.readFile(path.join(fixtures, "coh-reference.json"))),
    );
    await chart.getByText("θ (CM), deg", { exact: true }).waitFor();
    await chart.getByText("dσ/dΩ, mb/sr", { exact: true }).waitFor();
    await page.screenshot({ path: path.join(fixtures, "01-coh3-calculated.png") });

    await importZip("03_JSON_CSV.zip", /Добавлено.*JSON/);
    assert.equal(await solver.inputValue(), "external:demo_json_csv");
    await page.locator("#calculator-option-radius_volume").waitFor();
    for (const [option, value] of Object.entries({
      radius_volume: "1.2",
      absorption_volume: "8",
      diffuseness_volume: "0.55",
    })) {
      await page.locator("#calculator-option-" + option).fill(value);
    }
    assert.deepEqual(
      await calculate("demo_json_csv"),
      JSON.parse(await fs.readFile(path.join(fixtures, "demo-reference.json"))),
    );
    await chart.getByText("θ (LAB), deg", { exact: true }).waitFor();
    await chart.getByText("dσ/dΩ, b/sr", { exact: true }).waitFor();

    await importZip(archive, /Добавлено: 3.*Требуют внимания: 2.*Уже добавлено: 2/);
    assert.equal(await solver.inputValue(), "external:demo_json_csv");
    assert.equal(await page.locator("#calculator-option-radius_volume").inputValue(), "1.2");
    await details.locator(":scope > summary").click();
    await details.getByText(/TALYS нужна база structure/).waitFor();
    await details.getByText(/отсутствуют зависимости: numpy/).waitFor();
    assert.equal(await page.locator("#opticalStale").count(), 0);
    await page.screenshot({ path: path.join(fixtures, "02-bundle-report.png") });

    await fillReaction("2.5");
    await importZip("independent.zip", /Добавлено.*Independent angular law/);
    assert.equal(await solver.inputValue(), "external:independent_angular_law");
    await page.locator("#calculator-option-depth").fill("7");
    const curve = await calculate("independent_angular_law");
    assert.deepEqual(
      curve.map((row) => row[0]),
      [15, 35, 75],
    );
    assert.ok(Math.abs(curve[1][1] - 15.23406431) < 1e-8);
    await page.screenshot({ path: path.join(fixtures, "03-independent-calculated.png") });

    await importZip("independent-v2.zip", /Установлен другой пакет/);
    await details.getByRole("button", { name: /Обновить калькулятор Independent angular law/ }).click();
    await status.getByText(/Обновлено.*Independent angular law/).waitFor();
    assert.equal(await page.locator("#calculator-option-depth").inputValue(), "7");
    const updated = await calculate("independent_angular_law");
    assert.deepEqual(
      updated,
      curve.map(([angle, value]) => [angle, value * 2]),
    );

    await page.reload();
    await loadInterface(page);
    await page.waitForFunction(
      () => document.getElementById("solverMode").value === "external:independent_angular_law",
    );
    await page.evaluate(() => showPage("optical"));
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await add.isVisible());
    assert.ok(await page.locator("#calculatorImport").evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
    await page.evaluate(() => {
      if (state.lang !== "en") toggleLanguage();
    });
    assert.equal(await add.innerText(), "Add calculator");
    await solver.selectOption("numerov");
    await fillReaction("1");
    await page.locator(".elastic-calculate").click();
    await page.waitForFunction(() => state.opticalResult?.input?.solver_mode === "numerov");
    assert.deepEqual(pageErrors, []);
    console.log(
      "Browser import, CoH3 and JSON/CSV references, bundle report, independent solver, confirmed update, refresh and Numerov passed.",
    );
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
