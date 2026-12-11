const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const {
    NRV_UI_TEST_URL: base,
    NRV_AGENT_FIXTURES: dir,
    NRV_CASES: batch = "contract",
    NRV_FIXTURE_PREFIX: prefix = "nova",
    NRV_REBUILT_PACK: pack,
    NRV_UI_TEST_STORAGE: store,
  } = process.env;
  assert.ok(base && dir);
  const browser = await chromium.launch({ channel: "msedge" });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  const filter = process.env.NRV_TEST_FILTER?.split(",");
  page.on("pageerror", (err) => errors.push(err.message));
  const el = (id) => page.locator("#" + id);
  const nav = (panel) => page.locator(`[data-page="${panel}"]`).click();
  const choice = el("wsDataset"),
    solver = el("solverMode"),
    readiness = el("calculatorReadiness");
  const command = (fit) => page.locator(`#optical [data-click="runOMPWorkflow:${fit}"]`);
  const file = (name) => (path.isAbsolute(name) ? name : path.join(dir, name));
  const report = filter
    ? JSON.parse(await fs.readFile(file("browser-" + batch + ".json"), "utf8").catch(() => "{ }"))
    : {};
  const expected = JSON.parse(await fs.readFile(file("expected.json"), "utf8"));
  const save = (name, data) => fs.writeFile(file(name + ".json"), JSON.stringify(data, null, 2));
  const shot = (name) => page.screenshot({ path: file(name + ".png") });
  const get = async (endpoint) => (await page.request.get(base + endpoint)).json();
  const opt = (result) => result.final_calculation.input.external_calculator.options;
  const probes = (result, stage) =>
    result.external_probes.filter((p) => p.status === "completed" && (!stage || p.stage === stage));
  async function check(id, scenario) {
    if (filter && !filter.includes(id)) return;
    try {
      report[id] = { status: "passed", ...(await scenario()) };
    } catch (error) {
      report[id] = { status: "failed", error: String(error.stack) };
      console.error(id, error);
    }
    await save("browser-" + batch, report);
    console.log(id, JSON.stringify(report[id]));
  }
  async function chooseFile(button, filename) {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), button.click()]);
    await chooser.setFiles(file(filename));
  }
  async function upload(name, id, update = false) {
    await chooseFile(el("addCalculator"), name);
    if (update) {
      await el("calculatorImportDetails")
        .getByRole("button", { name: /Update|Обновить/ })
        .click();
      await el("calculatorImportStatus")
        .getByText(/updated|обновлён/i)
        .waitFor();
    }
    await page.waitForFunction(() => !document.getElementById("addCalculator").disabled);
    if (id)
      assert.equal(
        await solver.inputValue(),
        "external:" + prefix + "_" + id,
        await el("calculatorImportStatus").innerText(),
      );
    return {
      status: await el("calculatorImportStatus").innerText(),
      items: await el("calculatorImportReport").locator(":scope > li").allTextContents(),
    };
  }
  async function dataset(name) {
    await nav("experiments");
    const response = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/datasets/import-table"),
    );
    await chooseFile(page.locator('button[data-i18n="import_csv"]'), name + ".csv");
    const imported = await response;
    if (!imported.ok()) assert.fail(await imported.text());
    const { record } = await imported.json();
    await nav("optical");
    await page.waitForFunction((id) => document.getElementById("wsDataset").value === id, record.id);
    return record;
  }
  async function field(id, value) {
    if ((await el(id).inputValue()) === String(value)) return;
    await el(id).fill(String(value));
    await el(id).press("Tab");
  }
  async function chooseReaction(target, energy) {
    await field("wsProjectile", "p");
    await field("wsTarget", target);
    await field("wsEnergy", energy);
  }
  async function submit(fit) {
    await page.waitForFunction(
      (fit) => !document.querySelector(`#optical [data-click="runOMPWorkflow:${fit}"]`).disabled,
      fit,
    );
    const [started] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST"),
      command(fit).click(),
    ]);
    if (!started.ok()) assert.fail(await started.text());
    return (await started.json()).id;
  }
  async function finish(id, name, want = "completed") {
    await page.waitForFunction(() => !state.opticalSubmitting && !state.activeOpticalJob, null, {
      timeout: batch === "bundle" ? 840000 : 210000,
    });
    let job;
    for (let i = 0; i < 100; i++) {
      job = await get("/api/jobs/" + id);
      if (["failed", "cancelled"].includes(job.status) || (job.status === "completed" && job.result)) break;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    await save(name, job);
    assert.equal(job.status, want, job.error || job.message);
    return job.result || job;
  }
  const run = async (fit, name, want) => finish(await submit(fit), name, want);
  async function native(probe, role = "input") {
    const response = await page.request.get(base + probe.artifacts[role]);
    assert.ok(response.ok());
    return response.text();
  }
  async function points(n) {
    await page.waitForFunction(
      (n) => document.querySelectorAll("#optical .chart-experimental-point").length === n,
      n,
    );
  }
  async function fitUnavailable(wanted) {
    await readiness.getByText(wanted).first().waitFor();
    assert.ok(await command(true).isDisabled());
  }
  async function showJournal() {
    await page.locator("#externalTrialDetails > summary").click();
    await el("externalTrialDetails")
      .getByText(/External call journal|Журнал внешних вызовов/)
      .click();
  }
  async function history(id) {
    await nav("trace");
    await el("savedWorkflow").selectOption(id);
    await page.waitForFunction((id) => state.workflow?.workflow_id === id, id);
  }
  async function waitStage(id, name) {
    for (let i = 0; i < 500; i++) {
      const current = await get("/api/jobs/" + id + "?summary=true");
      if (current.stage === name) return current;
      assert.ok(!["failed", "cancelled", "completed"].includes(current.status), JSON.stringify(current));
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    assert.fail("Timed out waiting for " + name + " on " + id);
  }
  async function cancel() {
    await page
      .locator('.es-cancel:visible, #opticalSummary button[data-click="cancelOpticalJob"]:visible')
      .first()
      .click();
  }
  try {
    await page.goto(base);
    await loadInterface(page);
    await nav("optical");
    if (batch === "contract") {
      await check("T01", async () => {
        const data = await dataset("numeric");
        await upload("numeric.zip", "numeric");
        assert.equal(await page.locator("#calculatorFields details").count(), 0);
        const first = await run(false, "T01-compare");
        assert.equal(probes(first, "baseline").length, 2);
        await el("ompCurvesButton").click();
        await el("ompComparisonModal").getByText("primary", { exact: true }).first().waitFor();
        await shot("T01-start-curves");
        await el("ompComparisonModal")
          .getByRole("button", { name: /Close|Закрыть/ })
          .click();
        const fitted = await run(true, "T01-fit");
        assert.ok(
          Math.abs(opt(fitted).surface_gain - expected.surface_gain) <= expected.tolerance,
          JSON.stringify(opt(fitted)),
        );
        assert.equal(fitted.artifacts.experiment.dataset.id, data.id);
        assert.equal(fitted.final_calculation.quality_after.points, 7);
        const samples = probes(fitted, "fit").slice(0, 4);
        assert.ok(samples.length > 2);
        const input = await Promise.all(samples.map((p) => native(p).then(JSON.parse)));
        const output = await Promise.all(samples.map((p) => native(p, "stderr").then(JSON.parse)));
        assert.deepEqual(input, output);
        assert.ok(new Set(input.map((x) => x.surface_gain)).size > 2);
        assert.ok(
          input.every(
            (x) => x.fixed_gain === 2 && x.enabled === false && x.tag === "" && !("label_note" in x),
          ),
        );
        await save("T01-native-input", input);
        await showJournal();
        await shot("T01-fit-journal");
        return {
          gain: opt(fitted).surface_gain,
          points: data.points.length,
          chi2: fitted.final_calculation.quality_after.chi2,
        };
      });
      await check("T02", async () => {
        await dataset("numeric");
        await upload("named.zip", "named");
        await fitUnavailable(/no numerical fitting parameters/i);
        const r = await run(false, "T02-named");
        const inputs = await Promise.all(probes(r, "baseline").map((p) => native(p)));
        assert.ok(inputs[0].includes("/package/sets/red.dat"));
        assert.ok(inputs[1].includes("/package/sets/blue.dat"));
        assert.equal(opt(r).potential_path, "sets/blue.dat");
        await upload("fixed.zip", "fixed");
        await fitUnavailable(/no numerical fitting parameters/i);
        const f = await run(false, "T02-fixed");
        assert.equal(probes(f, "baseline").length, 1);
        await shot("T02-fixed");
        return { selected: opt(r).potential_path, fixed: probes(f, "baseline").length };
      });
      await check("T03", async () => {
        await dataset("numeric");
        await upload("scoped.zip", "scoped");
        const a = await run(false, "T03-reaction-A");
        const p = probes(a, "baseline").find((row) => row.sources.depth.startsWith("catalog:"));
        assert.ok(p);
        const initial = JSON.parse(await native(p));
        assert.deepEqual(
          [
            initial.mass,
            initial.energy,
            initial.neutrons,
            initial.portable,
            initial.scoped,
            initial.only_default,
          ],
          [51, 7.25, 28, 7, 9, 17],
        );
        await choice.selectOption("");
        await chooseReaction("Cd-112", 3000);
        const b = await run(false, "T03-reaction-B");
        const fallback = JSON.parse(await native(probes(b, "baseline")[0]));
        assert.deepEqual(
          [
            fallback.mass,
            fallback.energy,
            fallback.neutrons,
            fallback.portable,
            fallback.scoped,
            fallback.only_default,
            fallback.depth,
          ],
          [112, 3000, 64, 7, 3, 17, 42],
        );
        assert.ok(probes(b, "baseline").every((row) => !row.sources.depth.startsWith("catalog:")));
        await chooseReaction("O-16", 27.9);
        await readiness.getByText(/outside.*domain/i).waitFor();
        assert.ok(await command(false).isDisabled());
        await shot("T03-outside-scope");
        return { initial, fallback, catalog: p.sources.depth };
      });
      await check("T04", async () => {
        for (const [name, expected] of [
          ["missing", /missing_alpha.*missing_beta/],
          ["missing_file", /absent-seed\.json/],
          ["bad_bounds", /surface_gain/],
        ]) {
          const r = await upload(name + ".zip");
          assert.match(r.items[0], /Could not add|отклонён/i);
          assert.match(await el("calculatorImportDetails").innerText(), expected);
        }
        await upload("manual.zip", "manual");
        assert.match(await el("calculatorImportStatus").innerText(), /manual mode/i);
        await readiness.getByText(/missing_alpha.*missing_beta/).waitFor();
        const r = await upload("mixed.zip");
        assert.equal(
          r.items.filter((item) => /: (Added|Already added)/i.test(item)).length,
          1,
          JSON.stringify(r.items),
        );
        assert.equal(
          r.items.filter((item) => /: (Could not add|Пакет отклонён)/i.test(item)).length,
          1,
          JSON.stringify(r.items),
        );
        await solver.selectOption("external:" + prefix + "_bundle_valid");
        await run(false, "T04-valid-from-bundle");
        await chooseReaction("V-51", 7.25);
        await upload("conditional.zip", "conditional");
        await run(false, "T04-conditional-valid");
        await chooseReaction("O-16", 7.25);
        await readiness.getByText(/Missing required option: marker/).waitFor();
        assert.ok(await command(false).isDisabled());
        await shot("T04-missing-conditional");
        return { mixed: r.items };
      });
      await check("T05", async () => {
        await dataset("numeric");
        await upload("grid.zip", "grid");
        const first = await run(false, "T05-default-grid");
        assert.deepEqual(
          first.final_calculation.external_result.points.map((p) => p.angle),
          [15, 30, 45, 60, 75, 90, 105, 120, 135],
        );
        await field("calculator-angle-step", 30);
        const next = await run(false, "T05-alternate-grid");
        assert.deepEqual(
          next.final_calculation.external_result.points.map((p) => p.angle),
          [15, 45, 75, 105, 135],
        );
        await field("calculator-angle-start", 5);
        await readiness.getByText(/edges excluded/).waitFor();
        assert.ok(await command(false).isDisabled());
        await field("calculator-angle-start", 15);
        for (const [mode, expected] of [
          ["shifted", /differs from the declared grid/],
          ["short", /Unexpected output row count/],
        ]) {
          await el("calculator-option-mode").selectOption(JSON.stringify(mode));
          assert.match((await run(false, "T05-" + mode, "failed")).error, expected);
        }
        await upload("fixed.zip", "fixed");
        assert.equal(await page.locator('[id^="calculator-angle-"]').count(), 0);
        await shot("T05-fixed-controls");
        return { default: 9, changed: 5, invalid: ["bounds", "shift", "partial"] };
      });
      await check("T06", async () => {
        const frame = await dataset("lab");
        await upload("lab.zip", "lab");
        const compare = await run(false, "T06-lab-compare");
        const fitted = await run(true, "T06-lab-fit");
        assert.ok(Math.abs(opt(fitted).stretch - 3.7) < 0.015);
        const audit = fitted.artifacts.baseline.comparison_audit;
        assert.deepEqual(compare.artifacts.baseline.comparison_audit.point_ids, audit.point_ids);
        assert.equal(audit.frame, "cm");
        assert.equal(audit.points.length, 7);
        assert.ok(Math.abs(audit.points[0].uncertainty - 0.05) < 1e-10);
        assert.ok(fitted.final_calculation.quality_after.chi2 < 1e-4);
        const raw = fitted.final_calculation.external_result;
        const rho = 0.25,
          lab = (raw.points[0].angle * Math.PI) / 180,
          cm = lab + Math.asin(rho * Math.sin(lab));
        const factor = Math.abs(1 + rho * Math.cos(cm)) / (1 + 2 * rho * Math.cos(cm) + rho * rho) ** 1.5;
        assert.ok(
          Math.abs(fitted.final_calculation.series.calculated[0] - raw.points[0].value * factor) < 1e-9,
        );
        for (const [name, reason] of [
          ["ratio", /Incompatible observable/],
          ["energy", /Different LAB energies/],
        ]) {
          const selected = await dataset(name);
          if (name === "energy") await field("wsEnergy", 11);
          await fitUnavailable(reason);
          const flow = await run(false, "T06-" + name);
          assert.equal(await choice.inputValue(), selected.id);
          assert.ok(!flow.final_calculation.quality_after?.available);
          assert.match(flow.artifacts.baseline.comparison_reason, reason);
          await points(7);
          await el("externalPlotToggle").click();
          await points(0);
          await el("externalPlotToggle").click();
          await points(7);
        }
        await dataset("partial");
        const partial = await run(false, "T06-partial");
        assert.equal(partial.artifacts.baseline.comparison_audit.point_ids.length, 4);
        assert.equal(partial.artifacts.baseline.comparison_audit.excluded.length, 2);
        await showJournal();
        await shot("T06-partial");
        return { experiment: frame.id, fit: opt(fitted).stretch, count: audit.points.length, excluded: 2 };
      });
      await check("T07", async () => {
        await dataset("boundary");
        await upload("boundary.zip", "boundary");
        const r = await run(true, "T07-multi-start");
        assert.equal(r.artifacts.baseline.selected.candidate_id, "offset");
        assert.equal(r.final_choice.candidate_id, "normal");
        assert.ok(Math.abs(opt(r).shape - expected.boundary_goal) < 0.02);
        assert.ok(r.fit_trials.length >= 2 && r.fit_trials.some((t) => t.search_windows?.length > 1));
        assert.ok(r.external_probes.some((p) => p.status === "failed" && p.candidate_id === "broken"));
        assert.ok(r.external_probes.some((p) => p.status === "skipped" && /blur.*rounding/.test(p.reason)));
        await dataset("hard");
        const h = await run(true, "T07-hard-limit");
        assert.ok(h.external_probes.every((p) => p.options.shape <= 2));
        assert.ok(
          opt(h).shape >= 1.99 && h.final_calculation.external_analysis.bound_parameters.includes("shape"),
        );
        await showJournal();
        await shot("T07-hard-limit");
        return { winner: r.final_choice.candidate_id, hard: opt(h).shape, trials: r.fit_trials.length };
      });
      await check("T08", async () => {
        const other = await dataset("other");
        const selected = await dataset("numeric");
        assert.notEqual(other.id, selected.id);
        await upload("numeric.zip", "numeric");
        await solver.selectOption("nrv_original");
        await points(7);
        await solver.selectOption("external:" + prefix + "_numeric");
        const first = await run(false, "T08-selected-compare");
        const next = await run(true, "T08-selected-fit");
        assert.deepEqual(first.artifacts.experiment.binding, next.artifacts.experiment.binding);
        await upload("slow_1.zip", "slow");
        const stopped = await submit(true);
        await cancel();
        await finish(stopped, "T08-cancel", "cancelled");
        await points(7);
        await upload("broken.zip", "broken");
        await run(false, "T08-failure", "failed");
        await points(7);
        await page.reload();
        await loadInterface(page);
        await nav("optical");
        await page.waitForFunction((id) => document.getElementById("wsDataset").value === id, selected.id);
        await points(7);
        await solver.selectOption("external:" + prefix + "_slow");
        const late = await submit(true);
        await waitStage(late, "baseline");
        await choice.selectOption(other.id);
        await finish(late, "T08-stale", "cancelled");
        assert.equal(await choice.inputValue(), other.id);
        await points(7);
        assert.equal(await el("opticalCrossChart").locator("polyline").count(), 0);
        await shot("T08-after-change");
        return { selected: selected.id, binding: first.artifacts.experiment.binding, after: other.id };
      });
    } else if (batch === "versions") {
      await check("T09", async () => {
        const selected = await dataset("numeric");
        await upload("slow_1.zip", "slow");
        const start = await submit(true);
        await waitStage(start, "baseline");
        await upload("slow_2.zip", "slow", true);
        const previous = await finish(start, "T09-previous");
        const updated = await run(false, "T09-updated");
        const a = previous.inputs.external_calculator.profile_revision,
          b = updated.inputs.external_calculator.profile_revision;
        assert.notEqual(a, b);
        assert.equal(opt(previous).revision_offset, 0);
        assert.equal(opt(updated).revision_offset, 0.2);
        assert.ok(
          previous.external_probes.every((p) => p.profile_revision === a) &&
            updated.external_probes.every((p) => p.profile_revision === b),
        );
        const stop = async () => {
          const id = await submit(true);
          const seen = await waitStage(id, "fit");
          await cancel();
          await finish(id, "T09-cancelled-" + id, "cancelled");
          for (let attempt = 0; attempt < 80; attempt++) {
            const entry = await get("/api/optical/workflows/" + seen.result_preview.workflow_id);
            if (entry.status === "cancelled") return entry.workflow_id;
            await new Promise((resolve) => setTimeout(resolve, 250));
          }
          assert.fail("Cancelled workflow is unavailable in history");
        };
        const paused = await stop();
        await history(paused);
        const response = page.waitForResponse(
          (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
        );
        await el("resumeWorkflowBtn").click();
        const resumed = await (await response).json();
        await el("traceRunStatus")
          .getByText(/resumed|продолжён/i)
          .waitFor({ timeout: 150000 });
        const record = await get("/api/jobs/" + resumed.id);
        assert.equal(record.result.status, "completed");
        assert.equal(record.result.artifacts.experiment.dataset.id, selected.id);
        assert.ok(record.result.external_probes.every((p) => p.profile_revision === b));
        await save("T09-resumed", record);
        if (store) {
          await nav("optical");
          const missing = await stop();
          await history(missing);
          assert.match(b, /^[a-f0-9]{64}$/);
          const content = path.resolve(store, "calculator_packages", "content");
          const installed = path.join(content, b),
            parked = path.join(content, b + ".unavailable-for-test");
          await fs.rename(installed, parked);
          try {
            await el("resumeWorkflowBtn").click();
            await el("traceRunStatus")
              .getByText(new RegExp("Unavailable installed revision " + b))
              .waitFor();
            await shot("T09-missing-revision");
          } finally {
            await fs.rename(parked, installed);
          }
        }
        return { old: a, updated: b, resumed: record.id, missingChecked: Boolean(store) };
      });
    } else if (batch === "bundle") {
      await check("T10-import", async () => {
        const r = await upload(pack);
        await el("calculatorImportDetails").locator(":scope > summary").click();
        await shot("T10-bundle-import");
        assert.equal(
          r.items.filter((x) => /: (Added|Already added)/i.test(x)).length,
          6,
          JSON.stringify(r.items),
        );
        assert.match(
          r.items.find((x) => x.includes("TALYS")),
          /structure/i,
        );
        return { items: r.items };
      });
      const cases = [
        ["coh3_neutron", "01_n_23_51_1", false, 180],
        ["fresco_elastic_explicit", "02_p_48_112_27.9", true, 91],
        ["demo_json_csv", "03_p_23_51_2.5", true, 4],
        ["frescox_elastic_explicit", "04_p_48_112_27.9", true, 91],
        ["fresco_studio_core_elastic", "05_p_48_112_27.9", true, 91],
        ["jitr_gaussian_elastic", "06_n_20_48_12", true, 11],
        ["coh3_neutron", "01_n_23_51_2", false, 180],
      ];
      for (const [id, name, fit, count] of cases)
        await check("T10-" + name, async () => {
          await dataset("pack-" + name);
          await solver.selectOption("external:" + id);
          const a = await run(false, "T10-" + name + "-compare");
          assert.equal(a.final_calculation.external_result.points.length, count);
          if (!fit) {
            await fitUnavailable(/no numerical fitting parameters/i);
            return { points: count, chi2: a.final_calculation.quality_after.chi2 };
          }
          const b = await run(true, "T10-" + name + "-fit");
          assert.equal(b.final_calculation.external_result.points.length, count);
          assert.ok(
            b.final_calculation.quality_after?.available,
            JSON.stringify(b.final_calculation.external_analysis),
          );
          return { points: count, chi2: b.final_calculation.quality_after.chi2, options: opt(b) };
        });
    }
    assert.deepEqual(errors, []);
    assert.ok(Object.values(report).every((r) => r.status === "passed"));
  } finally {
    await browser.close();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
