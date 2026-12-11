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
  const context = await browser.newContext({ viewport: { width: 1440, height: 980 } });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  const data = {};
  const scenarios = process.env.NRV_SCENARIOS?.split(",");
  const filename = path.join(fixtures, "browser-report.json");
  const previous = scenarios ? JSON.parse(await fs.readFile(filename, "utf8").catch(() => "{ }")) : {};
  const evidence = previous.evidence || {};
  const failures = (previous.failures || []).filter((item) => !scenarios?.includes(item.id));
  const report = async (id, fn) => {
    if (scenarios && !scenarios.includes(id)) return;
    delete evidence[id];
    try {
      evidence[id] = await fn();
      console.log(id, JSON.stringify(evidence[id]));
    } catch (error) {
      failures.push({ id, error: String(error.stack) });
      console.error(id, error);
    } finally {
      await fs.writeFile(filename, JSON.stringify({ evidence, failures }, null, 2));
    }
  };
  const shot = (name) => page.screenshot({ path: path.join(fixtures, name + ".png") });
  const save = (name, body) =>
    fs.writeFile(path.join(fixtures, name + ".json"), JSON.stringify(body, null, 2));
  const el = (id) => page.locator("#" + id);
  const solver = el("solverMode");
  const selector = el("wsDataset");
  const chart = el("opticalCrossChart");
  const optical = page.locator('[data-page="optical"]');
  const action = (fit) => page.locator('#optical button[data-click="runOMPWorkflow:' + fit + '"]');
  const job = async (id) => (await page.request.get(base + "/api/jobs/" + id)).json();
  const terminalJob = async (id) => {
    for (let attempt = 0; attempt < 120; attempt++) {
      const current = await job(id);
      if (current.result || ["failed", "cancelled"].includes(current.status)) return current;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    assert.fail("No stored result for " + id);
  };
  const journal = async () => {
    const trials = el("externalTrialDetails");
    await trials.locator(":scope > summary").click();
    await trials.getByText(/External call journal|Журнал внешних вызовов/).click();
  };
  const field = async (id, value) => {
    if ((await el(id).inputValue()) === String(value)) return;
    await el(id).fill(String(value));
    await el(id).press("Tab");
  };
  const reaction = async (p, t, e) => {
    await field("wsProjectile", p);
    await field("wsTarget", t);
    await field("wsEnergy", e);
  };
  const upload = async (filename, id, update = false) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), el("addCalculator").click()]);
    await chooser.setFiles(path.join(fixtures, filename));
    if (update) {
      await el("calculatorImportDetails")
        .getByRole("button", { name: /Update|Обновить/ })
        .click();
      await el("calculatorImportStatus")
        .getByText(/updated|обновлён/i)
        .waitFor();
    } else {
      await page.waitForFunction(() => !document.getElementById("addCalculator").disabled);
    }
    if (id)
      assert.equal(
        await solver.inputValue(),
        "external:" + id,
        await el("calculatorImportStatus").innerText(),
      );
    return el("calculatorImportStatus").innerText();
  };
  const submit = async (fit) => {
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST"),
      action(fit).click(),
    ]);
    assert.ok(response.ok(), await response.text());
    return (await response.json()).id;
  };
  const complete = async (id, name, status = "completed") => {
    await page.waitForFunction(() => !state.opticalSubmitting && !state.activeOpticalJob, null, {
      timeout: 180000,
    });
    const record = await job(id);
    await save(name, record);
    if (record.status !== status) console.error(name, await el("opticalSummary").innerText());
    assert.equal(record.status, status, record.error || record.result?.error || record.message);
    if (status === "completed") {
      assert.equal(record.result.status, "completed", record.result.error);
      assert.ok(record.result.final_calculation.external_result.points.length >= 4);
    }
    return record.result;
  };
  const run = async (fit, name, status) => complete(await submit(fit), name, status);
  const history = async (id) => {
    await page.locator('[data-page="trace"]').click();
    await el("savedWorkflow").selectOption(id);
    await page.waitForFunction((id) => state.workflow?.workflow_id === id, id);
  };
  const noManual = async () => {
    assert.equal(await el("calculatorFields").locator("details").count(), 0);
    for (const field of await el("calculatorFields").locator('input[id^="calculator-option-"]').all()) {
      assert.equal(await field.inputValue(), "");
    }
  };
  const actual = (result) => result.final_calculation.input.external_calculator.options;
  const probes = (result, stage) =>
    result.external_probes.filter((p) => p.status === "completed" && (!stage || p.stage === stage));
  const theoryPoints = async (count) => {
    await page.waitForFunction(
      (n) => document.querySelectorAll("#opticalCrossChart .chart-experimental-point").length === n,
      count,
    );
  };
  const cancel = async (id) => {
    await page
      .locator('.es-cancel:visible, #opticalSummary button[data-click="cancelOpticalJob"]:visible')
      .first()
      .click();
    for (let attempt = 0; attempt < 120; attempt++) {
      if ((await job(id)).status === "cancelled") return;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    assert.fail("Job did not reach cancelled: " + id);
  };
  try {
    for (const name of ["shape", "other", "hard", "scope-b", "different-energy", "fresco", "coh"]) {
      const frame = JSON.parse(await fs.readFile(path.join(fixtures, name + ".json"), "utf8"));
      frame.source_id = "universal-acceptance-" + name;
      const response = await page.request.post(base + "/api/kb/datasets", {
        data: { frame, source: "browser_acceptance" },
      });
      assert.ok(response.ok(), await response.text());
      data[name] = (await response.json()).record;
    }
    await page.goto(base);
    await loadInterface(page);
    await optical.click();
    await selector.locator(`option[value="${data.fresco.id}"]`).waitFor({ state: "attached" });
    await report("T01", async () => {
      await selector.selectOption(data.fresco.id);
      await upload("02_FRESCO.zip", "fresco_elastic_explicit");
      await noManual();
      const compare = await run(false, "T01-original-compare");
      await journal();
      await shot("T01-original-compare");
      const fit = await run(true, "T01-original-fit");
      assert.equal(await selector.inputValue(), data.fresco.id);
      assert.ok(probes(compare, "baseline").length >= 2 && probes(fit, "fit").length > 2);
      await shot("T01-original-fresco");
      return { fit: fit.workflow_id, compare: compare.workflow_id };
    });
    await report("T02", async () => {
      const r = JSON.parse(await fs.readFile(path.join(fixtures, "T01-original-fit.json"))).result;
      const c = r.final_calculation;
      assert.equal(c.quality_after.points, 70);
      assert.ok(c.quality_after.chi2 <= 0.1 * c.quality_before.chi2);
      assert.ok(Math.abs(actual(r).imag_v - 4.5) <= 0.2);
      assert.deepEqual(
        probes(r, "baseline").map((p) => p.options.imag_v),
        [3.5, 3.8],
      );
      assert.equal(c.external_result.value.quantity, "rutherford_ratio");
      const inputs = await Promise.all(
        probes(r, "baseline").map(async (p) => {
          const response = await page.request.get(base + p.artifacts.input);
          assert.ok(response.ok());
          return response.text();
        }),
      );
      assert.notEqual(inputs[0], inputs[1]);
      assert.match(inputs[0], /3\.5/);
      assert.match(inputs[1], /3\.8/);
      await theoryPoints(70);
      await journal();
      await shot("T02-fresco-journal");
      return { seed: c.quality_before.chi2, fit: c.quality_after.chi2, imag_v: actual(r).imag_v, points: 70 };
    });
    await report("T03", async () => {
      await selector.selectOption(data.shape.id);
      await upload("shape_fixture.zip", "shape_fixture");
      await noManual();
      const compare = await run(false, "T03-unknown-shape-compare");
      assert.deepEqual(
        probes(compare, "baseline").map((p) => p.options.shape_factor),
        [0.5, 1],
      );
      const r = await run(true, "T03-unknown-shape");
      assert.ok(Math.abs(actual(r).shape_factor - 1.75) <= 0.01, JSON.stringify(actual(r)));
      assert.ok(probes(r).every((p) => p.options.constant_gain === 2));
      assert.ok(new Set(probes(r, "fit").map((p) => p.native_sha256)).size > 2);
      await theoryPoints(5);
      await shot("T03-unseen-profile");
      return {
        shape_factor: actual(r).shape_factor,
        samples: probes(r).length,
        fit: r.final_calculation.quality_after.chi2,
      };
    });
    await report("T04", async () => {
      await selector.selectOption(data.shape.id);
      await upload("named_fixture.zip", "named_fixture");
      const r = await run(false, "T04-named");
      assert.deepEqual(
        probes(r, "baseline").map((p) => p.options.branch),
        ["normal", "offset"],
      );
      assert.equal(actual(r).branch, "normal");
      await el("calculatorReadiness")
        .getByText(/no numerical|нет подгоняемых параметров/i)
        .waitFor();
      await shot("T04-named-limited");
      await upload("fixed_fixture.zip", "fixed_fixture");
      const fixed = await run(false, "T04-fixed");
      assert.equal(probes(fixed, "baseline").length, 1);
      await el("calculatorReadiness")
        .getByText(/no numerical|нет подгоняемых параметров/i)
        .waitFor();
      return { named: actual(r).branch, fixed: probes(fixed, "baseline").length };
    });
    await report("T05", async () => {
      await selector.selectOption(data.shape.id);
      await upload("scoped_fixture.zip", "scoped_fixture");
      const a = await run(false, "T05-reaction-A");
      await selector.selectOption(data["scope-b"].id);
      const b = await run(true, "T05-reaction-B");
      const fieldFrom = async (p) => {
        const response = await page.request.get(base + p.artifacts.input);
        assert.ok(response.ok());
        return response.json();
      };
      const inputA = await fieldFrom(probes(a, "baseline")[0]);
      const catalog = probes(b, "baseline").find((p) => p.sources.depth.startsWith("catalog:"));
      assert.ok(catalog, "No mapped catalogue baseline");
      const inputB = await fieldFrom(catalog);
      assert.deepEqual(
        [inputA.target_z, inputA.target_a, inputA.energy, inputA.portable, inputA.scoped, inputA.neutrons],
        [23, 51, 7.25, 7, 9, 28],
      );
      assert.deepEqual(
        [inputB.target_z, inputB.target_a, inputB.energy, inputB.portable, inputB.scoped, inputB.neutrons],
        [48, 112, 27.9, 7, 3, 64],
      );
      assert.ok(Math.abs(inputB.cm - (27.9 * 112) / 113) < 1e-10);
      assert.ok(new Set(probes(b, "fit").map((p) => p.options.shape_factor)).size > 1);
      await selector.selectOption("");
      await reaction("p", "Cd-112", 3000);
      const bc = await run(false, "T05-reaction-B-no-catalog");
      assert.ok(probes(bc, "baseline").every((p) => !p.sources.depth.startsWith("catalog:")));
      assert.equal(actual(bc).depth, 42);
      await reaction("p", "O-16", 27.9);
      await el("calculatorReadiness")
        .getByText(/outside.*domain|област/i)
        .waitFor();
      assert.ok(await action(false).isDisabled());
      await shot("T05-outside-domain");
      return { A: inputA, B: inputB, catalog: catalog.sources.depth, fallback: actual(bc).depth };
    });
    await report("T06", async () => {
      await selector.selectOption(data.shape.id);
      await upload("boundary_fixture.zip", "boundary_fixture");
      await el("fitLimitDrift").uncheck();
      const r = await run(true, "T06-expand-and-rank");
      const trials = r.artifacts.fit?.trials || r.autofit_trials;
      assert.equal(r.artifacts.baseline.selected.candidate_id, "offset");
      assert.equal(r.final_choice.candidate_id, "normal");
      assert.ok(trials.length >= 2, JSON.stringify(Object.keys(r.artifacts.fit)));
      assert.ok(r.external_probes.some((p) => p.candidate_id === "broken" && p.status === "failed"));
      assert.ok(Math.abs(actual(r).shape_factor - 1.75) < 0.02);
      assert.ok(trials.some((t) => t.search_windows.length > 1));
      await selector.selectOption(data.hard.id);
      const hard = await run(true, "T06-hard-limit");
      assert.equal(hard.artifacts.experiment.dataset.id, data.hard.id);
      assert.ok(probes(hard).every((p) => p.options.shape_factor <= 2));
      const hardTrials = hard.artifacts.fit?.trials || hard.autofit_trials;
      assert.ok(hardTrials.some((t) => t.parameters_fixed_at_bounds.includes("shape_factor")));
      assert.ok(Math.abs(actual(hard).shape_factor - 2) < 0.01, JSON.stringify(actual(hard)));
      await journal();
      await shot("T06-hard-limit-journal");
      return {
        baseline: r.artifacts.baseline.selected.candidate_id,
        final: r.final_choice.candidate_id,
        value: actual(r).shape_factor,
        hard: actual(hard).shape_factor,
        trials: trials.length,
      };
    });
    await report("T07", async () => {
      await selector.selectOption(data.shape.id);
      await upload("shape_fixture.zip", "shape_fixture");
      await theoryPoints(5);
      await solver.selectOption("nrv_original");
      await theoryPoints(5);
      assert.equal(await chart.locator("polyline").count(), 0);
      await solver.selectOption("external:shape_fixture");
      assert.equal(await selector.inputValue(), data.shape.id);
      await theoryPoints(5);
      const a = await run(false, "T07-selected-compare");
      const b = await run(true, "T07-selected-fit");
      const sa = a.artifacts.experiment,
        sb = b.artifacts.experiment;
      assert.equal(sa.dataset.id, data.shape.id);
      assert.equal(sb.dataset.id, data.shape.id);
      assert.ok(sa.binding?.revision);
      assert.deepEqual(sa.binding, sb.binding);
      assert.notEqual(data.shape.id, data.other.id);
      await history(b.workflow_id);
      await page.getByText("Experimental data selection", { exact: false }).first().waitFor();
      await optical.click();
      await upload("slow-1.zip", "slow_fixture");
      const stopping = await submit(true);
      await cancel(stopping);
      await complete(stopping, "T07-cancel", "cancelled");
      await theoryPoints(5);
      await upload("failure_fixture.zip", "failure_fixture");
      await run(false, "T07-failure", "failed");
      await theoryPoints(5);
      await page.reload();
      await loadInterface(page);
      await optical.click();
      await page.waitForFunction((id) => document.getElementById("wsDataset").value === id, data.shape.id);
      await theoryPoints(5);
      await solver.selectOption("external:fixed_fixture");
      await selector.selectOption(data["different-energy"].id);
      await reaction("p", "Cd-112", 27.9);
      const mismatch = await run(false, "T07-incompatible-selection");
      assert.equal(mismatch.artifacts.experiment.dataset.id, data["different-energy"].id);
      assert.ok(!mismatch.final_calculation.quality_after?.available);
      assert.equal(await selector.inputValue(), data["different-energy"].id);
      assert.equal(await page.locator("#optical .chart-experimental-point").count(), 5);
      await shot("T07-incompatible-visible");
      return {
        dataset: data.shape.id,
        points: 5,
        binding: sa.binding,
        incompatible: data["different-energy"].id,
      };
    });
    await report("T08", async () => {
      const results = [];
      for (const [file, error] of [
        ["missing_source.zip", /constant_gain/],
        ["missing_file.zip", /missing\.json/],
        ["bad_bounds.zip", /shape_factor/],
      ]) {
        const status = await upload(file);
        assert.match((await el("calculatorImportDetails").innerText()) + status, error);
        results.push(status);
      }
      if (await solver.locator('option[value="external:fixed_fixture"]').count())
        await solver.selectOption("external:fixed_fixture");
      else await upload("fixed_fixture.zip", "fixed_fixture");
      await selector.selectOption(data["different-energy"].id);
      await reaction("p", "Cd-112", 27.9);
      const mismatched = await run(false, "T08-mismatch");
      assert.ok(!mismatched.final_calculation.quality_after?.available);
      assert.match(mismatched.artifacts.baseline.comparison_reason, /energ/i);
      await selector.selectOption(data.fresco.id);
      const observable = await run(false, "T08-rutherford-conversion");
      assert.equal(observable.artifacts.baseline.comparison_reason, null);
      assert.equal(observable.artifacts.experiment.dataset.id, data.fresco.id);
      assert.ok(observable.final_calculation.quality_after?.available);
      await selector.selectOption("");
      await reaction("p", "O-16", 3000);
      const none = await run(false, "T08-no-experiment");
      assert.ok(!none.final_calculation.quality_after?.available);
      assert.match(none.artifacts.baseline.comparison_reason, /no .*experiment|no usable published series/i);
      await shot("T08-no-experiment");
      return {
        rejections: results,
        mismatch: mismatched.artifacts.baseline.comparison_reason,
        none: none.artifacts.baseline.comparison_reason,
      };
    });
    await report("T09", async () => {
      await selector.selectOption(data.shape.id);
      await upload("slow-1.zip", "slow_fixture");
      const old = await submit(true);
      await page.waitForFunction(
        async (id) => (await (await fetch("/api/jobs/" + id + "?summary=true")).json()).status === "running",
        old,
      );
      // Во время подгонки установка заблокирована в текущей вкладке
      assert.ok(await el("addCalculator").isDisabled());
      const installer = await page.context().newPage();
      await installer.goto(base);
      await loadInterface(installer);
      await installer.locator('[data-page="optical"]').first().click();
      const [chooser] = await Promise.all([
        installer.waitForEvent("filechooser"),
        installer.locator("#addCalculator").click(),
      ]);
      await chooser.setFiles(path.join(fixtures, "slow-2.zip"));
      await installer
        .locator("#calculatorImportDetails")
        .getByRole("button", { name: /Update|Обновить/ })
        .click();
      await installer
        .locator("#calculatorImportStatus")
        .getByText(/updated|обновлён/i)
        .waitFor();
      await installer.close();
      const a = await complete(old, "T09-old-revision");
      await page.reload();
      await loadInterface(page);
      await optical.click();
      await solver.selectOption("external:slow_fixture");
      await selector.selectOption(data.shape.id);
      const b = await run(false, "T09-new-revision");
      const pinA = a.inputs.external_calculator.profile_revision;
      const pinB = b.inputs.external_calculator.profile_revision;
      assert.notEqual(pinA, pinB);
      assert.ok(a.external_probes.every((p) => p.profile_revision === pinA));
      assert.ok(b.external_probes.every((p) => p.profile_revision === pinB));
      assert.equal(actual(a).offset, 0);
      assert.equal(actual(b).offset, 0.125);
      await history(a.workflow_id);
      assert.equal(
        await page.evaluate(() => state.workflow.inputs.external_calculator.profile_revision),
        pinA,
      );
      await optical.click();
      const stopped = await submit(true);
      await cancel(stopped);
      await complete(stopped, "T09-cancel", "cancelled");
      const retry = await run(false, "T09-retry");
      assert.equal(retry.inputs.external_calculator.profile_revision, pinB);
      await journal();
      await shot("T09-retry-new-revision");
      const pause = async () => {
        const response = await page.request.post(base + "/api/optical/workflow", {
          data: {
            ...a.inputs,
            auto_fit: false,
            stop_after_stage: "baseline",
          },
        });
        assert.ok(response.ok(), await response.text());
        const { id } = await response.json();
        const record = await terminalJob(id);
        assert.equal(record.result?.status, "paused", record.error || record.message);
        return record.result.workflow_id;
      };
      const paused = await pause();
      await history(paused);
      const [resumedResponse] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST"),
        el("resumeWorkflowBtn").click(),
      ]);
      const resumedJob = (await resumedResponse.json()).id;
      await el("traceRunStatus")
        .getByText(/resumed|продолжён/i)
        .waitFor();
      const resumed = await terminalJob(resumedJob);
      await save("T09-resumed", resumed);
      assert.equal(resumed.result.status, "completed");
      assert.ok(resumed.result.external_probes.every((p) => p.profile_revision === pinA));
      const testStore = process.env.NRV_UI_TEST_STORAGE;
      if (testStore) {
        const missing = await pause();
        await history(missing);
        assert.match(pinA, /^[a-f0-9]{64}$/);
        const content = path.resolve(testStore, "calculator_packages", "content");
        const installed = path.join(content, pinA);
        const parked = path.join(content, pinA + ".test-unavailable");
        await fs.rename(installed, parked);
        try {
          await el("resumeWorkflowBtn").click();
          await el("traceRunStatus")
            .getByText(new RegExp("Unavailable installed revision " + pinA))
            .waitFor();
          await shot("T09-unavailable-revision");
        } finally {
          await fs.rename(parked, installed);
        }
      }
      await optical.click();
      return {
        old: pinA,
        updated: pinB,
        cancelled: stopped,
        retry: retry.workflow_id,
        resumed: paused,
        missingChecked: Boolean(testStore),
      };
    });
    await report("T10-CoH3", async () => {
      await selector.selectOption(data.coh.id);
      await upload("01_CoH3.zip", "coh3_neutron");
      const r = await run(false, "T10-coh");
      const c = r.final_calculation;
      assert.equal(c.external_result.points.length, 180);
      assert.equal(c.quality_after.points, 180);
      assert.ok(c.quality_after.chi2 < 1e-8, c.quality_after.chi2);
      await el("calculatorReadiness")
        .getByText(/no numerical|нет подгоняемых параметров/i)
        .waitFor();
      await shot("T10-coh");
      return { points: 180, chi2: c.quality_after.chi2 };
    });
    assert.deepEqual(errors, []);
    assert.deepEqual(failures, []);
  } finally {
    await browser.close();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
