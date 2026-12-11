const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const { NRV_UI_TEST_URL: base, NRV_EXFOR_TEST_DIR: artifacts } = process.env;
  assert.ok(base && artifacts);
  const browser = await chromium.launch({ channel: "msedge" });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  const el = (id) => page.locator("#" + id);
  const get = async (endpoint) => (await page.request.get(base + endpoint)).json();
  const save = (name, data) => fs.writeFile(path.join(artifacts, name), JSON.stringify(data, null, 2));
  async function post(url, data) {
    const response = await page.request.post(base + url, { data });
    assert.ok(response.ok(), await response.text());
    return response.json();
  }
  async function settled(id, expected = "completed") {
    const limit = Date.now() + 180000;
    while (Date.now() < limit) {
      const job = await get("/api/jobs/" + id);
      if (["completed", "failed", "cancelled"].includes(job.status)) {
        assert.equal(job.status, expected, job.error || job.message);
        return job;
      }
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    assert.fail("Deadline exceeded waiting for " + id);
  }
  const field = async (id, value) => {
    await el(id).fill(value);
    await el(id).press("Tab");
  };
  async function upload(file, calculator) {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), el("addCalculator").click()]);
    await chooser.setFiles(path.join(artifacts, file));
    await page.waitForFunction(
      (calculator) => document.getElementById("solverMode").value === "external:" + calculator,
      calculator,
    );
  }
  async function run(id, fit) {
    const [submission] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST"),
      page.locator(`#optical [data-click="runOMPWorkflow:${fit}"]`).click({ timeout: 30000 }),
    ]);
    assert.ok(submission.ok(), await submission.text());
    const jobId = (await submission.json()).id;
    await page.waitForFunction(() => !state.opticalSubmitting && !state.activeOpticalJob, null, {
      timeout: 240000,
    });
    const job = await get("/api/jobs/" + jobId);
    await save(id + ".json", job);
    assert.equal(job.status, "completed", job.error || job.message);
    const experiment = job.result.artifacts.experiment;
    assert.equal(experiment.exfor.status, "selected", JSON.stringify(experiment.exfor));
    assert.equal(experiment.exfor.query.cache, false);
    assert.equal(experiment.dataset.source, "exfor_api");
    assert.match(experiment.exfor.selected.raw_sha256, /^[a-f0-9]{64}$/);
    assert.ok(experiment.dataset.points.every((point) => point.id));
    await page.locator("#optical .chart-experimental-point").first().waitFor();
    await page.locator(".calculator-experiment a", { hasText: "EXFOR" }).waitFor();
    await page.screenshot({ path: path.join(artifacts, id + ".png") });
    console.log(id, jobId, experiment.exfor.selected);
    return job.result;
  }
  try {
    await page.goto(base);
    await loadInterface(page);
    await page.locator('[data-page="optical"]').click();
    await field("wsProjectile", "n");
    await field("wsTarget", "V-51");
    await field("wsEnergy", "1.03");
    await upload("angular.zip", "legendre_angular_demo");
    assert.equal(await el("wsDataset").inputValue(), "");
    const identity = { projectile: "n", target: "V-51", energy_mev: 1.03, energy_frame: "lab" };
    const selection = { calculator_id: "legendre_angular_demo", options: {} };
    const ready = await post("/api/optical/calculators/readiness", {
      ...identity,
      external_calculator: selection,
    });
    assert.ok(ready.single && ready.compare && ready.fit);
    assert.equal(ready.experiment_status, "search_pending");
    const first = await run("E01", false);
    assert.equal(first.inputs.external_calculator.profile_revision, ready.revision);
    assert.equal(await el("wsDataset").inputValue(), "");
    const automaticId = first.artifacts.experiment.dataset.id;
    await page.locator(".elastic-calculate").click();
    await page.waitForFunction(
      (id) => !state.opticalSubmitting && state.opticalResult?.input?.dataset_frame_id === id,
      automaticId,
    );
    assert.equal(await el("wsDataset").inputValue(), "");
    assert.equal(await page.locator("#opticalCrossChart .chart-experimental-point").count(), 10);
    const control = await page.request.post(base + "/api/kb/datasets", {
      data: {
        source: "manual",
        frame: {
          id: "control-not-published",
          projectile: "n",
          target: "V-51",
          reaction_type: "elastic",
          energy_mev: 10.07,
          energy_frame: "lab",
          angle_frame: "cm",
          y_unit: "mb/sr",
          observable: "differential_cross_section",
          points: [10, 30, 50, 80, 110, 150].map((angle_deg) => ({
            angle_deg,
            value: 999999,
            uncertainty: 1,
          })),
        },
      },
    });
    assert.ok(control.ok(), await control.text());
    await field("wsEnergy", "10.07");
    await page.waitForFunction(() => state.opticalResult === null);
    const second = await run("E02", false);
    assert.notEqual(
      second.artifacts.experiment.dataset.source_id,
      first.artifacts.experiment.dataset.source_id,
    );
    assert.equal(second.artifacts.experiment.exfor.query.energy_mev, 10.07);
    assert.notEqual(second.artifacts.experiment.dataset.id, (await control.json()).record.id);
    await field("wsEnergy", "1.03");
    const fitted = await run("F01", true);
    const probes = fitted.external_probes;
    assert.ok(
      probes.filter((probe) => probe.stage === "sensitivity" && probe.status === "completed").length >= 2,
    );
    const accepted = fitted.artifacts.fit.accepted;
    assert.equal(fitted.final_calculation.external_analysis.fit_applied, true);
    assert.equal(accepted.comparison.accepted, true);
    assert.equal(accepted.jacobian_rank, 2);
    assert.ok(
      Object.values(fitted.final_calculation.external_analysis.sensitivity).some(
        (row) => row.degenerate_offset?.status === "dependent",
      ),
    );
    assert.ok(accepted.after_quality.chi2 < accepted.before_quality.chi2);
    assert.equal(accepted.after_quality.points, accepted.before_quality.points);
    const final = probes.find((probe) => probe.stage === "final" && probe.status === "completed");
    assert.ok(final);
    assert.ok(
      probes
        .filter((probe) => probe.status === "completed")
        .every(
          ({ options }) =>
            options.anisotropy <= options.anisotropy_limit &&
            Math.abs(options.anisotropy_limit - options.scale * options.limit_factor) <= 0.0000051,
        ),
    );
    const external = fitted.final_calculation.external_result;
    assert.equal(external.additional_tables[0].rows.length, 7);
    assert.ok(
      external.additional_tables[0].rows.every(
        (row) => Math.abs(row[1] - external.input.options.scale) < 1e-8,
      ),
    );
    assert.deepEqual(external.input.native_arguments, [{ ref: "input_path" }, "1.03"]);
    const baselineId = fitted.artifacts.baseline.selected.calculation.external_result.run_id;
    const baseline = probes.find((probe) => probe.stage === "baseline" && probe.run_id === baselineId);
    for (const [name, probe] of [
      ["baseline", baseline],
      ["final", final],
    ]) {
      const request = await get(probe.artifacts.request);
      assert.deepEqual(request.native_arguments, [{ ref: "input_path" }, "1.03"]);
      const native = await get(probe.artifacts.input);
      assert.equal(native.model.scale, probe.options.scale);
      assert.deepEqual(native.reaction, [51, 1.03]);
      await save("F01-native-" + name + ".json", native);
    }
    const seriesId = fitted.artifacts.experiment.dataset.id;
    await page.locator(".calculator-experiment button", { hasText: /Pin dataset|Закрепить серию/ }).click();
    await page.waitForFunction((id) => document.getElementById("wsDataset").value === id, seriesId);
    await page.locator(".elastic-calculate").click();
    await page.waitForFunction(
      () => !state.opticalSubmitting && state.opticalResult?.series.experimental?.length,
    );
    assert.equal(await page.locator("#opticalCrossChart .chart-experimental-point").count(), 10);
    assert.ok(await page.locator("#opticalCrossChart polyline").count());
    assert.equal(await page.locator("#externalExperimentPanel").count(), 0);
    await page.reload();
    await loadInterface(page);
    await page.locator('[data-page="optical"]').click();
    await page.waitForFunction((id) => document.getElementById("wsDataset").value === id, seriesId);
    await el("solverMode").selectOption({ index: 0 });
    assert.equal(await el("wsDataset").inputValue(), seriesId);
    await el("solverMode").selectOption("external:legendre_angular_demo");
    await field("wsEnergy", "10.07");
    await el("calculatorReadiness")
      .getByText(/Different LAB energies|энергии LAB/i)
      .first()
      .waitFor();
    assert.equal(await el("wsDataset").inputValue(), seriesId);
    await page.locator(".elastic-calculate").click();
    await el("externalPlotToggle").waitFor();
    assert.equal(await page.locator("#opticalCrossChart .chart-experimental-point").count(), 10);
    assert.equal(await page.locator("#externalExperimentPanel").count(), 0);
    await field("wsEnergy", "1.03");
    const [submission] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST"),
      page.locator('#optical [data-click="runOMPWorkflow:true"]').click(),
    ]);
    const cancelId = (await submission.json()).id;
    await page
      .locator('.es-cancel:visible, #opticalSummary button[data-click="cancelOpticalJob"]:visible')
      .first()
      .click();
    await page.waitForFunction(() => !state.activeOpticalJob);
    const cancelled = await settled(cancelId, "cancelled");
    assert.equal(await el("wsDataset").inputValue(), seriesId);
    await save("E06.json", { seriesId, cancellation: cancelled });
    await el("wsDataset").selectOption("");
    await upload("stress.zip", "legendre_angular_stress");
    const stressed = await run("F02-F03", true);
    const journal = stressed.external_probes;
    assert.ok(journal.some((p) => p.status === "failed" && p.candidate_id === "native_error"));
    assert.ok(journal.some((p) => p.status === "failed" && /row|point/i.test(p.reason)));
    assert.ok(journal.some((p) => p.status === "skipped" && /dormant.*rounding/.test(p.reason)));
    assert.ok(journal.filter((p) => p.status === "completed").every((p) => p.options.scale <= 80));
    assert.ok(
      stressed.artifacts.fit.trials.some((trial) => trial.parameters_fixed_at_bounds?.includes("scale")),
    );
    assert.ok(journal.some((p) => p.stage === "final" && p.status === "completed"));
    assert.ok(!stressed.artifacts.fit.accepted?.free_parameters.includes("dormant"));
    await upload("short.zip", "legendre_angular_short");
    const short = await run("F03-short-coverage", true);
    assert.equal(short.final_calculation.external_analysis.fit_applied, false);
    assert.equal(short.final_calculation.external_analysis.available_comparison, false);
    assert.equal(short.final_calculation.series.calculated.length, 12);
    assert.equal(short.final_calculation.series.experimental.length, 10);
    await page.setViewportSize({ width: 800, height: 900 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await page.screenshot({ path: path.join(artifacts, "R03-800.png") });
    const workflow = { ...identity, auto_fit: false, external_calculator: selection };
    const pause = await post("/api/jobs", {
      kind: "optical_workflow",
      payload: { ...workflow, stop_after_stage: "baseline" },
    });
    const paused = await settled(pause.id);
    assert.equal(paused.result.status, "paused");
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), el("addCalculator").click()]);
    await chooser.setFiles(path.join(artifacts, "angular-r2.zip"));
    await el("calculatorImportDetails")
      .getByRole("button", { name: /Update|Обновить/ })
      .click();
    await el("calculatorImportStatus")
      .getByText(/updated|обновлён/i)
      .waitFor();
    const [resume, fresh] = await Promise.all([
      post("/api/optical/workflows/" + paused.result.workflow_id + "/resume", workflow),
      post("/api/jobs", { kind: "optical_workflow", payload: workflow }),
    ]);
    const [old, next] = await Promise.all([settled(resume.id), settled(fresh.id)]);
    assert.equal(old.result.inputs.external_calculator.profile_revision, ready.revision);
    assert.notEqual(next.result.inputs.external_calculator.profile_revision, ready.revision);
    assert.equal(
      old.result.artifacts.experiment.binding.revision,
      paused.result.artifacts.experiment.binding.revision,
    );
    assert.equal(
      old.result.artifacts.experiment.exfor.selected.retrieved_at,
      paused.result.artifacts.experiment.exfor.selected.retrieved_at,
    );
    assert.equal(old.result.final_calculation.external_result.tested_version, "1");
    assert.equal(next.result.final_calculation.external_result.tested_version, "2");
    assert.notEqual(
      old.result.final_calculation.external_result.run_id,
      next.result.final_calculation.external_result.run_id,
    );
    await save("R01.json", { paused, old, updated: next });
    await save("R03.json", {
      ready,
      successfulJob: first.workflow_id,
      revision: first.inputs.external_calculator.profile_revision,
    });
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
