const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  const fixtures = process.env.NRV_AGENT_FIXTURES;
  assert.ok(base && fixtures);
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 980 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const registerDataset = async (filename) => {
      const frame = JSON.parse(await fs.readFile(path.join(fixtures, filename), "utf8"));
      const response = await page.request.post(base + "/api/kb/datasets", {
        data: { frame, source: "browser_acceptance" },
      });
      assert.ok(response.ok(), await response.text());
      return (await response.json()).record.id;
    };
    const numericExp = await registerDataset("independent_observation.json");
    const frescoExp = await registerDataset("fresco_observation.json");
    const cohExp = await registerDataset("coh_observation.json");
    await page.goto(base);
    await loadInterface(page);
    await page.waitForFunction(() => !!document.querySelector("#fitChecks input"));
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
      showPage("optical");
    });
    const solver = page.locator("#solverMode");
    assert.equal(await solver.locator('option[value^="external:"]').count(), 0);
    const chart = page.locator("#opticalCrossChart");

    async function run(id, zip, dataset, fit = true) {
      await page.locator("#wsDataset").selectOption(dataset);
      const old = await page.evaluate(() => state.workflow?.workflow_id || null);
      const [chooser] = await Promise.all([
        page.waitForEvent("filechooser"),
        page.locator("#addCalculator").click(),
      ]);
      await chooser.setFiles(path.join(fixtures, zip));
      await page.waitForFunction(
        (id) => document.getElementById("solverMode").value === "external:" + id,
        id,
      );
      assert.equal(await page.locator("#wsDataset").inputValue(), dataset);
      const [request] = await Promise.all([
        page.waitForRequest(
          (r) =>
            r.method() === "POST" &&
            r.url().endsWith("/api/jobs") &&
            r.postDataJSON().kind === "optical_workflow",
        ),
        page.locator(`#optical [data-click="runOMPWorkflow:${fit}"]`).click(),
      ]);
      const payload = request.postDataJSON().payload;
      assert.equal(payload.external_calculator.calculator_id, id);
      assert.equal(payload.dataset_id, dataset);
      await page.waitForFunction(
        ({ id, old }) =>
          state.workflow?.workflow_id !== old &&
          state.opticalResult?.external_result?.calculator_id === id &&
          state.workflow?.status === "completed",
        { id, old },
        { timeout: 150_000 },
      );
      const workflow = await page.evaluate(() => state.workflow);
      assert.ok(workflow.external_probes.every((probe) => probe.calculator_id === id));
      assert.ok(
        workflow.external_probes.every(
          (probe) => probe.profile_revision === workflow.inputs.external_calculator.profile_revision,
        ),
      );
      await fs.writeFile(
        path.join(fixtures, id + "-browser-workflow.json"),
        JSON.stringify(workflow, null, 2),
      );
      await fs.writeFile(
        path.join(fixtures, id + "-probes.json"),
        JSON.stringify(workflow.external_probes, null, 2),
      );
      return workflow;
    }

    async function checkNativeInputs(result, key, requiredStages) {
      const probes = result.external_probes;
      for (const stage of requiredStages) {
        assert.ok(
          probes.some((p) => p.status === "completed" && p.stage === stage),
          "Missing actual solver launch: " + stage,
        );
      }
      const baseline = probes.filter((p) => p.stage === "baseline" && p.status === "completed");
      assert.equal(baseline.length, 2);
      assert.notEqual(baseline[0].options[key], baseline[1].options[key]);
      const values = new Set(probes.filter((p) => p.status === "completed").map((p) => p.options[key]));
      if (requiredStages.includes("fit")) assert.ok(values.size >= 5);
      const inputFiles = await Promise.all(
        baseline.map(async (probe) => {
          const response = await page.request.get(base + probe.artifacts.input);
          assert.ok(response.ok());
          return response.text();
        }),
      );
      assert.notEqual(inputFiles[0], inputFiles[1]);
      return probes;
    }

    const numeric = await run("unseen_azimuth_v2", "unseen_azimuth_v2.zip", numericExp);
    await checkNativeInputs(numeric, "surface_coupling", ["baseline", "sensitivity", "fit", "final"]);
    const n = numeric.final_calculation;
    assert.ok(n.external_analysis.fit_applied);
    assert.ok(Math.abs(n.input.external_calculator.options.surface_coupling - 4.36) < 1e-4);
    assert.ok(n.quality_after.chi2 < n.quality_before.chi2 / 100);
    assert.equal(await chart.locator(".chart-experimental-point").count(), 33);
    assert.equal(await chart.locator("polyline").count(), 2);
    await page.screenshot({ path: path.join(fixtures, "external-numeric-fit.png") });

    const named = await run("unseen_glass_catalog", "unseen_glass_catalog.zip", numericExp, false);
    await checkNativeInputs(named, "material_id", ["baseline", "final"]);
    assert.equal(named.final_calculation.input.external_calculator.options.material_id, "glass");
    assert.equal(named.final_calculation.external_analysis.fit_applied, false);
    await page
      .locator("#calculatorReadiness")
      .getByText(/В профиле нет подгоняемых параметров/i)
      .waitFor();
    await page.screenshot({ path: path.join(fixtures, "external-named-comparison.png") });

    const fresco = await run("fresco_elastic_explicit", "fresco-agent-control.zip", frescoExp);
    const f = fresco.final_calculation;
    const probes = await checkNativeInputs(fresco, "imag_v", ["baseline", "sensitivity", "fit", "final"]);
    assert.ok(f.external_analysis.fit_applied);
    assert.ok(Math.abs(f.input.external_calculator.options.imag_v - 4.5) <= 0.2);
    assert.equal(f.quality_after.points, 70);
    assert.ok(f.quality_after.chi2 < f.quality_before.chi2 / 10);
    assert.equal(f.external_result.value.quantity, "rutherford_ratio");
    assert.ok(probes.every((p) => p.observable?.quantity === "rutherford_ratio" || p.status === "failed"));
    await chart.getByText("θ (CM), deg", { exact: true }).waitFor();
    await chart.getByText("σ/σᵣ", { exact: true }).waitFor();
    await page.screenshot({ path: path.join(fixtures, "external-fresco-fit.png") });

    const coh = await run("coh3_neutron", "legacy-coh-control.zip", cohExp, false);
    assert.equal(coh.final_calculation.external_result.points.length, 180);
    assert.equal(coh.final_calculation.external_analysis.fit_applied, false);
    assert.ok(coh.final_calculation.external_analysis.available_comparison);
    assert.deepEqual(errors, []);
    console.log(
      JSON.stringify({
        numeric: n.quality_after.chi2,
        named: named.final_choice.candidate_id,
        fresco: f.quality_after.chi2,
        frescoParameter: f.input.external_calculator.options.imag_v,
        cohPoints: 180,
      }),
    );
  } finally {
    await browser.close();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
