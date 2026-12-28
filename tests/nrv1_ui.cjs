const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Point NRV_UI_TEST_URL at an isolated NRV instance.");
  const browser = await chromium.launch({ headless: true, channel: "msedge" });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1080 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const initialOmp = page.waitForResponse((r) => r.url().includes("/api/global-omp/initial?"));
    await page.goto(base);
    await loadInterface(page);
    await initialOmp;
    await page.waitForFunction(() => !state.initialPotentialRequest);
    await page.waitForFunction(() => !!document.querySelector("#fitChecks input"));
    await page.evaluate(() => showPage("optical"));
    assert.equal(await page.locator("#solverMode").inputValue(), "nrv_original");
    assert.equal(await page.locator("#optical #sourceMode").inputValue(), "auto");
    const profiles = await page.request.get(base + "/api/optical/calculators");
    assert.ok(profiles.ok());
    const { items } = await profiles.json();
    assert.deepEqual(
      await page.locator("#solverMode option").evaluateAll((items) => items.map((x) => x.value)),
      ["nrv_original", "numerov", ...items.map(({ id }) => "external:" + id)],
    );
    const selector = page.locator("#solverMode");
    const extra = page.locator(".es-extras");
    const fitActions = page.locator(".es-fit-settings .es-fit-actions");
    const fittingModule = fitActions.locator("#fitEngine");
    const fitDetails = fitActions.locator('[data-click="openAutofitDetails"]');
    const fitButton = page.locator('#optical .elastic-manual-actions [data-click="runOptical:true"]');
    const potentialSource = extra.locator("#sourceMode");
    assert.equal(await extra.locator("#fitEngine").count(), 0);
    assert.equal(await page.locator("#esRealR0, #esImagR0, #esRealR, #esImagR, #esImagCoulomb").count(), 0);
    assert.ok(await page.locator(".es-form-panel #r0").isEditable());
    assert.ok(await page.locator(".es-form-panel #imagR0").isEditable());
    assert.ok(await page.locator(".es-form-panel #coulombR0").isEditable());
    assert.equal(await extra.locator(".workspace-file-actions button").count(), 3);
    assert.equal(
      await page.locator('#optical .preset-buttons, #optical [data-click="applyWorkspace"]').count(),
      0,
    );
    await page.locator('[data-es-mode="professional"]').click();
    const solverPanel = page.locator(".es-mode-panel");
    const datasetPanel = page.locator(".es-dataset-panel");
    assert.equal(await selector.count(), 1);
    assert.equal(await extra.locator("#solverMode").count(), 1);
    assert.equal(await solverPanel.locator("#yourSolver").count(), 0);
    assert.equal(await page.locator("#calculatorFields").isVisible(), false);
    for (const locale of ["en", "ru"]) {
      await page.evaluate((locale) => {
        if (state.lang !== locale) toggleLanguage();
      }, locale);
      for (const [width, height] of [
        [1920, 1080],
        [1440, 900],
        [1366, 768],
        [1181, 768],
        [390, 844],
      ]) {
        await page.setViewportSize({ width, height });
        const sideBySide = width >= 1181;
        assert.ok(await selector.isHidden());
        const datasetBox = await datasetPanel.boundingBox();
        const solverBox = await solverPanel.boundingBox();
        const actionBox = await page.locator(".es-actions").boundingBox();
        const calculateBox = await page.locator(".elastic-calculate").boundingBox();
        const fitBox = await fitButton.boundingBox();
        assert.ok(calculateBox.y + calculateBox.height <= fitBox.y);
        assert.ok(
          await page
            .locator(".es-actions button")
            .evaluateAll((buttons) =>
              buttons.every((button) => button.scrollWidth <= button.clientWidth + 1),
            ),
        );
        if (width > 660) {
          assert.equal(solverBox.x, datasetBox.x);
          assert.ok(actionBox.x >= solverBox.x + solverBox.width);
          assert.equal(solverBox.y, actionBox.y);
        }
        assert.ok(datasetBox.y >= solverBox.y + solverBox.height);
        assert.ok(datasetBox.y >= actionBox.y + actionBox.height);
        assert.ok(solverBox.x + solverBox.width <= width);
        assert.ok(await solverPanel.evaluate((panel) => panel.scrollWidth <= panel.clientWidth + 1));
        const reactionBox = await page.locator(".es-reaction-panel").boundingBox();
        const contentLeft = await page
          .locator("#optical")
          .evaluate((node) => node.getBoundingClientRect().left);
        assert.ok(Math.abs(reactionBox.x - contentLeft) <= 1);
        const mainLeft = await page.locator("main").evaluate((node) => {
          return node.getBoundingClientRect().left + parseFloat(getComputedStyle(node).paddingLeft);
        });
        assert.ok(Math.abs(contentLeft - mainLeft) <= 1);
        assert.equal(solverBox.y, reactionBox.y);
        if (width > 660)
          assert.ok(Math.abs(datasetBox.y + datasetBox.height - reactionBox.y - reactionBox.height) <= 1);
        const spinCard = page.locator(".es-spin-orbit");
        assert.equal(await spinCard.locator(".es-spin-choices button").count(), 3);
        assert.equal(await page.locator(".panel.es-spin").count(), 0);
        assert.ok(await spinCard.evaluate((card) => card.scrollWidth <= card.clientWidth + 1));
        const integration = page.locator(".es-integration");
        assert.match(
          await integration.locator('label[for="angleMin"] > span[data-es-en]').innerText(),
          /, °$/,
        );
        assert.equal(await integration.locator('label[for="angleMin"] small').count(), 0);
        assert.ok((await integration.locator("#angleMin").boundingBox()).height <= 28);
        const [leftBox, spinBox, integrationBox, chartBox] = await Promise.all(
          [page.locator(".es-left"), spinCard, integration, page.locator(".es-chart-col")].map((card) =>
            card.boundingBox(),
          ),
        );
        for (const box of [spinBox, integrationBox]) {
          assert.ok(Math.abs(box.x - leftBox.x) < 1);
          assert.ok(Math.abs(box.width - leftBox.width) < 1);
        }
        assert.ok((await page.locator(".fit-panel").boundingBox()).width <= 321);
        const [spinStart, spinEnd] = await Promise.all(
          ["#soV0", "#soA"].map((id) => spinCard.locator(id).boundingBox()),
        );
        assert.ok(spinEnd.x - spinStart.x <= 3 * (spinStart.width + 9));
        const [angleStart, angleStep] = await Promise.all(
          ["#angleMin", "#angleStep"].map((id) => integration.locator(id).boundingBox()),
        );
        assert.ok(angleStep.x - angleStart.x < 180);
        const [realFormBox, absorptiveFormBox] = await page.locator(".es-form-panel").evaluateAll((cards) =>
          cards.map((card) => ({
            y: card.getBoundingClientRect().y,
            width: card.getBoundingClientRect().width,
          })),
        );
        assert.ok(Math.abs(realFormBox.width - absorptiveFormBox.width) < 1);
        assert.ok(realFormBox.y >= datasetBox.y + datasetBox.height);
        if (sideBySide) {
          assert.ok(chartBox.x >= actionBox.x + actionBox.width);
          assert.equal(chartBox.y, reactionBox.y);
          const fitPanel = await page.locator(".fit-panel").boundingBox();
          for (const box of [integrationBox, chartBox]) {
            assert.ok(Math.abs(fitPanel.y + fitPanel.height - (box.y + box.height)) <= 1);
          }
        }
        for (const id of ["opticalCrossChart", "opticalPotentialChart"]) {
          const box = await page.locator("#" + id).boundingBox();
          assert.ok(
            sideBySide
              ? Math.abs(box.height - box.width) <= 0.18 * box.width + 1
              : Math.abs(box.width - box.height) <= 1,
            JSON.stringify(box),
          );
        }
        assert.ok(
          await page.locator("#optical").evaluate((root) => root.scrollWidth <= root.clientWidth + 1),
        );
        const fitTicks = await page
          .locator(".es-fit-section")
          .first()
          .locator("input")
          .evaluateAll((inputs) =>
            inputs.map((input) => ({
              x: input.getBoundingClientRect().x,
              gap:
                input.nextElementSibling.getBoundingClientRect().left - input.getBoundingClientRect().right,
            })),
          );
        assert.equal(new Set(fitTicks.map((tick) => tick.x)).size, 2);
        assert.ok(fitTicks.every((tick) => tick.gap >= 0 && tick.gap <= 8));
        const fitColumns = [...new Set(fitTicks.map((tick) => tick.x))].sort((a, b) => a - b);
        assert.ok(fitColumns[1] - fitColumns[0] < 160);
        assert.deepEqual(
          await fittingModule
            .locator("option:enabled")
            .evaluateAll((options) => options.map((o) => o.value).sort()),
          ["nrv_legacy", "smart"],
        );
        assert.ok(await page.locator("#fitLimitDrift").isHidden());
        for (const mode of ["smart", "nrv_legacy"]) {
          await fittingModule.selectOption(mode);
          assert.equal(await page.locator("#fitRule").isVisible(), mode === "smart");
          assert.equal(await page.locator("#fitBounds").isVisible(), mode === "smart");
          assert.ok(await page.locator("#fitCalls").isHidden());
          const [steps, accuracy] = await Promise.all(
            ["#legacyFitSteps", "#legacyFitAccuracy"].map((id) => page.locator(id).boundingBox()),
          );
          assert.ok(steps.width > 0 && Math.abs(steps.width - accuracy.width) < 1);
          assert.ok(Math.abs(steps.y + steps.height - accuracy.y - accuracy.height) <= 1);
        }
        await extra.locator(":scope > summary").click();
        assert.ok(await selector.isVisible());
        await selector.selectOption("numerov");
        const [fitHeading, driftCheck, settingsRow] = await Promise.all(
          [".es-fit-settings-heading h2", "#fitLimitDrift", ".es-fit-controls"].map((id) =>
            page.locator(id).boundingBox(),
          ),
        );
        assert.ok(Math.abs(fitHeading.y + fitHeading.height / 2 - driftCheck.y - driftCheck.height / 2) <= 1);
        assert.ok(fitHeading.height < 20 && settingsRow.height <= 62);
        assert.equal(
          await page
            .locator('label[for="fitDrift"]')
            .evaluate((label) => getComputedStyle(label).borderWidth),
          "0px",
        );
        for (const engine of ["nrv_ai", "nrv_legacy"]) {
          await fittingModule.selectOption(engine);
          const [steps, tolerance, drift] = await Promise.all(
            (engine === "nrv_ai" ? ["#fitSteps", "#fitStop"] : ["#legacyFitSteps", "#legacyFitAccuracy"])
              .concat("#fitDrift")
              .map((id) => page.locator(id).boundingBox()),
          );
          assert.ok(drift.x > tolerance.x + tolerance.width);
          for (const field of [tolerance, drift]) {
            assert.equal(field.width, steps.width);
            assert.equal(field.height, steps.height);
            assert.ok(Math.abs(field.y + field.height - (steps.y + steps.height)) <= 1);
          }
        }
        await selector.selectOption("nrv_original");
        const resetBox = await integration.locator('[data-click="applyIntegrationDefaults"]').boundingBox();
        const radialBox = await integration.locator("#radialStep").boundingBox();
        assert.ok(Math.abs(resetBox.y + resetBox.height - radialBox.y - radialBox.height) < 1);
        const [actionsBox, moduleBox, detailsBox] = await Promise.all(
          [fitActions, fittingModule, fitDetails].map((control) => control.boundingBox()),
        );
        assert.ok(moduleBox.x + moduleBox.width < detailsBox.x);
        assert.ok(Math.abs(detailsBox.x + detailsBox.width - actionsBox.x - actionsBox.width) < 1);
        assert.ok(Math.abs(moduleBox.y + moduleBox.height - detailsBox.y - detailsBox.height) < 1);

        const placement = () =>
          page.evaluate(async () => {
            await document.fonts.ready;
            await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            const position = (selector) => document.querySelector(selector).getBoundingClientRect();
            const top = position(".es-layout").top;
            return [".es-integration", ".fit-panel", ".es-chart-col"].map((selector) => {
              const box = position(selector);
              return [box.top - top, box.height];
            });
          });
        await extra.locator(":scope > summary").click();
        const closed = await placement();
        await extra.locator(":scope > summary").click();
        assert.ok(await potentialSource.isVisible());
        assert.doesNotMatch(await extra.innerText(), /Method \/ constraints|Метод и ограничения/);
        assert.ok(await extra.evaluate((panel) => panel.scrollWidth <= panel.clientWidth));
        const opened = await placement();
        if (sideBySide) assert.deepEqual(opened, closed);
        else assert.equal(opened[2][1], closed[2][1]);
        const expandedDataset = await datasetPanel.boundingBox();
        const expandedSolver = await solverPanel.boundingBox();
        if (width > 660) assert.equal(expandedDataset.x, expandedSolver.x);
        assert.ok(expandedDataset.y >= expandedSolver.y + expandedSolver.height);
        await extra.locator(":scope > summary").click();
      }
    }
    await page.evaluate(() => {
      if (state.lang !== "en") toggleLanguage();
    });
    await page.setViewportSize({ width: 1440, height: 1080 });
    const spinWidth = await page.locator("#soV0").evaluate((input) => {
      const measure = (value) => {
        input.value = value;
        return input.getBoundingClientRect().width;
      };
      const previous = input.value;
      const short = measure("1");
      const long = measure("-123.456");
      input.value = previous;
      return { short, long };
    });
    assert.ok(spinWidth.short >= 60 && spinWidth.long === spinWidth.short, JSON.stringify(spinWidth));
    const energy = page.locator("#wsEnergy");
    const previousEnergy = await energy.inputValue();
    const workspaceUpdated = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/workspace") &&
        response.request().method() === "PUT" &&
        response.request().postDataJSON().energy_mev === 72.124,
    );
    await energy.fill("72.1235");
    assert.equal(await energy.inputValue(), "72.124");
    await energy.press("Tab");
    assert.ok((await workspaceUpdated).ok());
    assert.equal(await energy.inputValue(), "72.124");
    await energy.fill(previousEnergy);
    await energy.press("Tab");

    const depth = page.locator("#v0");
    const previousDepth = await depth.inputValue();
    await depth.fill("-12.1239");
    assert.equal(await depth.inputValue(), "-12.124");
    await depth.press("Tab");
    assert.equal(await page.evaluate(() => opticalPayload().v0), -12.124);
    await depth.fill("");
    await depth.pressSequentially("1.234888");
    assert.equal(await depth.inputValue(), "1.235");
    await depth.fill(previousDepth);
    await depth.press("Tab");

    const previousPotential = await page.evaluate(() => ({ r0: num("r0"), surface_w0: num("surfaceW0") }));
    await page.evaluate(() =>
      applyOpticalPayloadToCalculator({ r0: 0.456789, surface_w0: 0.000123 }, { preview: false }),
    );
    assert.equal(await page.locator("#r0").inputValue(), "0.457");
    assert.equal(await page.locator("#surfaceW0").inputValue(), "0");
    const restored = await page.evaluate(() => opticalPayload());
    assert.equal(restored.r0, 0.457);
    assert.equal(restored.surface_w0, 0);
    await page.evaluate(
      (potential) => applyOpticalPayloadToCalculator(potential, { preview: false }),
      previousPotential,
    );

    await extra.locator(":scope > summary").click();
    await selector.selectOption("numerov");
    await fittingModule.selectOption("nrv_ai");
    const tolerance = page.locator("#fitStop");
    assert.equal(await tolerance.inputValue(), "0.001");
    await tolerance.fill("1.23456e-5");
    assert.equal(await tolerance.inputValue(), "0.001");
    assert.equal(await page.evaluate(() => opticalPayload().fit_relative_tolerance), 0.001);
    await tolerance.fill("0.002");
    await tolerance.press("Tab");
    await page.locator('.es-integration button[data-click="applyIntegrationDefaults"]').click();
    await page.waitForFunction(() => document.getElementById("fitStop").value === "0.001");
    await fittingModule.selectOption("nrv_legacy");
    assert.equal(await page.locator("#optical .es-dataset-track").count(), 0);
    assert.equal(
      await page.locator('.es-spin-orbit .es-spin-choices [aria-pressed="true"]').innerText(),
      "1/2",
    );
    const drift = page.locator(".fit-panel #fitDrift");
    const limitDrift = page.locator(".fit-panel #fitLimitDrift");
    await limitDrift.uncheck();
    assert.ok(await drift.isDisabled());
    await limitDrift.check();
    assert.ok(await drift.isEnabled());
    await drift.fill("0.15");
    assert.equal(await page.evaluate(() => opticalPayload().fit_max_relative_change), 0.15);
    await selector.selectOption("nrv_original");
    assert.equal(await page.locator('#optical button[data-click="runOMPWorkflow:true"]').count(), 1);

    const submitted = page.waitForResponse(
      (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
    );
    await page.locator('button[data-click="runOptical:false"]').click();
    const job = await (await submitted).json();
    await page.waitForFunction(
      () =>
        !state.opticalSubmitting &&
        !state.activeOpticalJob &&
        state.opticalResult?.backend_id === "nrv_original",
    );
    const result = await page.evaluate(() => state.opticalResult);
    assert.ok(result.series.total_mb_sr.length > 30);
    assert.equal(result.solver_meta.native_calls[0].parent_job_id, job.id);
    assert.match(await page.locator("#opticalSummary").innerText(), /NRV1 \(OpticMod\)/);
    assert.equal(await page.locator("#opticalCrossChart").count(), 1);
    assert.equal(await page.locator("#opticalPotentialChart").count(), 1);

    const input = result.input;
    const frame = await page.request.post(new URL("/api/kb/datasets", base).href, {
      data: {
        source: "manual",
        frame: {
          title: "Isolated NRV1 UI verification",
          projectile: input.projectile,
          target: input.target,
          energy_mev: input.energy_mev,
          energy_frame: input.energy_frame,
          observable: "absolute_mb_sr",
          points: result.series.angles_deg.flatMap((angle, i) =>
            i % 2 || angle < 1 || angle > 179
              ? []
              : [
                  {
                    angle_deg: angle,
                    value: result.series.total_mb_sr[i],
                    uncertainty: result.series.total_mb_sr[i] * 0.04,
                  },
                ],
          ),
        },
      },
    });
    assert.ok(frame.ok(), await frame.text());
    const dataset = (await frame.json()).record;
    await page.evaluate(() => refreshDatasetSelector());
    await page.locator("#wsDataset").selectOption(dataset.id);
    await page.locator("#opticalCrossChart .chart-experimental-point").first().waitFor();
    await page.evaluate((dataset) => {
      showPage("hub");
      renderSelectedDatasetCharts(dataset);
      showPage("optical");
    }, dataset);
    await page.waitForFunction(() => {
      const chart = document.getElementById("opticalCrossChart");
      return (
        chart.querySelector(".chart-experimental-point") &&
        chart.querySelector("svg")?.viewBox.baseVal.width === chart.clientWidth
      );
    });
    const points = await page
      .locator("#opticalCrossChart .chart-experimental-point")
      .evaluateAll((nodes) => nodes.map((node) => Number(node.getAttribute("r"))));
    assert.equal(points.length, dataset.points.length);
    assert.deepEqual([...new Set(points)], [3]);
    assert.equal(await page.locator("#wsDataset").inputValue(), dataset.id);
    await datasetPanel.locator('[data-click="clearWorkspaceDataset"]').click();
    assert.equal(await page.locator("#wsDataset").inputValue(), "");
    await page.evaluate(async (dataset) => {
      await refreshDatasetSelector();
      setCurrentDatasetLocal(dataset, { syncSystem: true });
      document.getElementById("fitSteps").value = "8";
      document.getElementById("fitPhysicalBounds").checked = false;
      renderFitChecks(["v0", "r0"]);
      updateScientificFitAvailability();
    }, dataset);
    const fitSubmitted = page.waitForResponse(
      (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
    );
    await page.locator('button[data-click="runOptical:true"]').click();
    const fitResponse = await fitSubmitted;
    const fitPayload = fitResponse.request().postDataJSON().payload;
    assert.equal(fitPayload.fit_engine, "nrv_legacy");
    assert.equal(fitPayload.fit_limit_parameter_drift, false);
    assert.equal(fitPayload.fit_kernel, "smart_fit_rc");
    assert.deepEqual(fitPayload.fit_parameters, ["v0", "r0"]);
    const fitJob = await fitResponse.json();
    await page.waitForFunction(() => state.opticalResult?.smart_fit?.solves > 0, null, {
      timeout: 60000,
    });
    await page.locator("#opticalResults #opticalResultParameters").waitFor();
    assert.equal(await extra.locator("#opticalResultParameters,.result-details-button").count(), 0);
    const fit = await page.evaluate(() => state.opticalResult);
    assert.equal(fit.backend_id, "nrv_original");
    assert.equal(fit.smart_fit.job_id, fitJob.id);
    assert.equal(fit.smart_fit.mode, "Standard");
    assert.equal(fit.smart_fit.q, fit.quality_after.chi2_per_point);
    assert.equal(fit.series.calculated_after.length, 179);

    const engine = fittingModule;
    assert.equal(await engine.inputValue(), "nrv_legacy");
    if (!(await selector.isVisible())) await extra.locator(":scope > summary").click();
    await page.locator("#sourceMode").selectOption("manual");
    const startComparison = async (autoFit) => {
      const submitted = page.waitForResponse(
        (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
      );
      await page.locator(`.es-top-controls [data-click="runOMPWorkflow:${autoFit}"]`).click();
      const response = await submitted;
      assert.ok(response.ok(), await response.text());
      const request = response.request().postDataJSON();
      assert.equal(request.kind, "optical_workflow");
      assert.equal(request.payload.auto_fit, autoFit);
      const smart = (await engine.inputValue()) === "smart";
      assert.equal(request.payload.fit_engine, smart ? "nrv_ai" : "nrv_legacy");
      assert.equal(request.payload.limit_parameter_drift, false);
      if (autoFit) {
        assert.equal(request.payload.fit_kernel, "smart_fit_rc");
        assert.equal(request.payload.fit_strategy, smart ? "smart" : "standard");
      }
      return (await response.json()).id;
    };
    const comparisonJob = await startComparison(false);
    await page.waitForFunction(() => !state.activeOpticalJob && state.workflow?.status === "completed");
    const comparison = await (await page.request.get(`${base}/api/jobs/${comparisonJob}`)).json();
    assert.ok(comparison.result.screening.length);
    const workflowId = comparison.result.workflow_id;
    await page.locator('[data-page="trace"]').click();
    await page.locator(`#savedWorkflow option[value="${workflowId}"]`).waitFor({ state: "attached" });
    await page.locator("#savedWorkflow").selectOption(workflowId);
    await page.waitForFunction((id) => state.workflow?.workflow_id === id, workflowId);
    await page.locator('[data-page="optical"]').click();
    const adaptiveJob = await startComparison(true);
    await page.waitForFunction(
      () => !state.activeOpticalJob && state.workflow?.status === "completed",
      null,
      { timeout: 120000 },
    );
    const adaptive = await (await page.request.get(`${base}/api/jobs/${adaptiveJob}`)).json();
    assert.ok(adaptive.result.result.intermediate_results.fit_trials.length);
    assert.equal(adaptive.result.inputs.fit_engine, "nrv_legacy");
    const legacyTrial = adaptive.result.fit_trials.find(
      (trial) => trial.calculation?.smart_fit?.mode === "Standard",
    );
    assert.ok(legacyTrial, JSON.stringify(adaptive.result.fit_trials.map((trial) => trial.error)));
    const cancelComparison = async () => {
      const id = await startComparison(true);
      await page.locator('.es-top-controls .es-cancel[data-click="cancelOpticalJob"]').click();
      await page.waitForFunction(() => !state.activeOpticalJob);
      await page.waitForFunction(
        async (jobId) => {
          const response = await fetch(`/api/jobs/${jobId}?summary=true`);
          if (!response.ok) return false;
          const job = await response.json();
          if (job.status === "completed" || job.status === "failed") {
            throw new Error(`Expected cancellation, got ${job.status}`);
          }
          return job.status === "cancelled";
        },
        id,
        { polling: 250 },
      );
      const stopped = await (await page.request.get(`${base}/api/jobs/${id}`)).json();
      assert.equal(stopped.result, null);
    };
    await cancelComparison();
    await engine.selectOption("smart");
    const aiFitSubmitted = page.waitForResponse(
      (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
    );
    await page.locator('button[data-click="runOptical:true"]').click();
    const aiFitResponse = await aiFitSubmitted;
    assert.equal(aiFitResponse.request().postDataJSON().payload.fit_engine, "nrv_ai");
    assert.equal(aiFitResponse.request().postDataJSON().payload.fit_strategy, "smart");
    await page.waitForFunction(() => state.opticalResult?.fit_engine === "nrv_ai" && !state.activeOpticalJob);
    const aiAdaptiveJob = await startComparison(true);
    await page.waitForFunction(
      () => !state.activeOpticalJob && state.workflow?.status === "completed",
      null,
      { timeout: 120000 },
    );
    const aiAdaptive = await (await page.request.get(`${base}/api/jobs/${aiAdaptiveJob}`)).json();
    assert.equal(aiAdaptive.result.inputs.fit_engine, "nrv_ai");
    assert.ok(
      aiAdaptive.result.fit_trials.length === 1 &&
        aiAdaptive.result.final_calculation.smart_fit.mode === "Smart" &&
        aiAdaptive.result.final_calculation.smart_fit.solves > 1,
    );
    await cancelComparison();
    const historyRuns = [];
    const countJob = (request) => {
      if (request.method() === "POST" && request.url().endsWith("/api/jobs")) historyRuns.push(request);
    };
    page.on("request", countJob);
    await page.locator('[data-page="trace"]').click();
    for (const saved of [adaptive.result, aiAdaptive.result]) {
      await page.locator("#savedWorkflow").selectOption(saved.workflow_id);
      await page.waitForFunction(
        (id) => state.opticalResult?.smart_fit?.id === id,
        saved.final_calculation.smart_fit.id,
      );
      assert.equal(
        await engine.inputValue(),
        saved.final_calculation.smart_fit.mode === "Smart" ? "smart" : "nrv_legacy",
      );
      assert.deepEqual(
        await page.evaluate(() => state.opticalResult.series.calculated_after),
        saved.final_calculation.series.calculated_after,
      );
    }
    await page.locator('[data-page="optical"]').click();
    assert.equal(historyRuns.length, 0);
    page.off("request", countJob);

    await selector.selectOption("numerov");
    assert.ok(await page.locator('button[data-click="runOptical:true"]').isEnabled());
    const numerovRequest = page.waitForResponse(
      (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
    );
    await page.locator('button[data-click="runOptical:false"]').click();
    const numerovResponse = await numerovRequest;
    assert.equal(numerovResponse.request().postDataJSON().payload.solver_mode, "numerov");
    const numerovJob = (await numerovResponse.json()).id;
    await page.waitForFunction(
      () => state.opticalResult?.input?.solver_mode === "numerov" && !state.activeOpticalJob,
    );
    await engine.selectOption("nrv_legacy");
    assert.ok(await page.locator('button[data-click="runOptical:true"]').isDisabled());
    assert.ok(await page.locator('button[data-click="runOMPWorkflow:true"]').isDisabled());
    assert.ok(await page.locator('button[data-click="runOMPWorkflow:false"]').isEnabled());
    await engine.selectOption("nrv_ai");
    await page.reload();
    await loadInterface(page);
    await page.waitForFunction(() => document.querySelector("#solverMode")?.value === "numerov");
    assert.equal(await engine.inputValue(), "nrv_ai");
    await page.evaluate(() => localStorage.setItem("nrv.solver.solverMode", "fast"));
    const initialAfterReload = page.waitForResponse((r) => r.url().includes("/api/global-omp/initial?"));
    await page.reload();
    await loadInterface(page);
    await initialAfterReload;
    await page.waitForFunction(() => !state.initialPotentialRequest);
    await page.waitForFunction(() => localStorage.getItem("nrv.solver.solverMode") === "nrv_original");
    await page.evaluate(() => showPage("optical"));
    assert.equal(await selector.inputValue(), "nrv_original");
    for (const mode of ["numerov", "fast"]) {
      const snapshot = {
        workspace: {
          projectile: input.projectile,
          target: input.target,
          energy_mev: input.energy_mev,
          energy_frame: input.energy_frame,
        },
        optical_parameters: { solver_mode: mode, v0: 104 },
      };
      await page.locator("#workspaceFile").setInputFiles({
        name: "workspace.json",
        mimeType: "application/json",
        buffer: Buffer.from(JSON.stringify(snapshot)),
      });
      await page.waitForFunction((mode) => {
        const toast = document.querySelector("#toast")?.textContent || "";
        return (
          toast.includes("Workspace") &&
          document.querySelector("#solverMode")?.value === (mode === "fast" ? "nrv_original" : mode) &&
          (mode !== "fast" || toast.includes("Fast screening"))
        );
      }, mode);
      assert.equal(await selector.inputValue(), mode === "fast" ? "nrv_original" : mode);
      assert.equal(await page.locator("#v0").inputValue(), "104");
    }
    assert.match(await page.locator("#toast").innerText(), /Fast screening.*NRV1/i);
    const archiveResponse = await page.request.post(`${base}/api/optical/workflow`, {
      data: {
        projectile: input.projectile,
        target: input.target,
        energy_mev: input.energy_mev,
        energy_frame: input.energy_frame,
        solver_mode: "fast",
        source_mode: "manual",
        auto_fit: false,
      },
    });
    assert.ok(archiveResponse.ok(), await archiveResponse.text());
    const archive = await archiveResponse.json();
    await page.locator('[data-page="trace"]').click();
    await page
      .locator(`#savedWorkflow option[value="${archive.workflow_id}"]`)
      .waitFor({ state: "attached" });
    await page.locator("#savedWorkflow").selectOption(archive.workflow_id);
    await page.waitForFunction((id) => state.workflow?.workflow_id === id, archive.workflow_id);
    assert.equal(await page.evaluate(() => state.workflow.inputs.solver_mode), "fast");
    await page.evaluate(() => {
      consumeWorkflow(state.workflow);
      showPage("optical");
    });
    assert.match(await page.locator("#opticalSummary").innerText(), /Fast screening/i);
    assert.equal(await selector.inputValue(), "nrv_original");
    const postArchive = page.waitForResponse(
      (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
    );
    await page.locator('button[data-click="runOptical:false"]').click();
    const postArchiveResponse = await postArchive;
    assert.equal(postArchiveResponse.request().postDataJSON().payload.solver_mode, "nrv_original");
    const postArchiveJob = (await postArchiveResponse.json()).id;
    await page.waitForFunction(
      () => state.opticalResult?.backend_id === "nrv_original" && !state.activeOpticalJob,
    );
    let postExternalJob;
    const acceptance = process.env.NRV_NATIVE_ACCEPTANCE;
    if (acceptance) {
      await page.locator("#wsDataset").selectOption(dataset.id);
      const [chooser] = await Promise.all([
        page.waitForEvent("filechooser"),
        page.locator("#addCalculator").click(),
      ]);
      await chooser.setFiles(path.join(acceptance, "01_CoH3.zip"));
      await page.waitForFunction(
        () => document.getElementById("solverMode").value === "external:coh3_neutron",
      );
      assert.equal(await page.locator("#wsDataset").inputValue(), dataset.id);
      await selector.selectOption("nrv_original");
      assert.equal(await page.locator("#wsDataset").inputValue(), dataset.id);
      await page.waitForFunction(
        (n) => document.querySelectorAll("#opticalCrossChart .chart-experimental-point").length === n,
        dataset.points.length,
      );
      const compared = page.waitForResponse(
        (r) => r.url().endsWith("/api/jobs") && r.request().method() === "POST",
      );
      await page.locator('.es-top-controls [data-click="runOMPWorkflow:false"]').click();
      const returned = await compared;
      assert.ok(returned.ok(), await returned.text());
      assert.equal(returned.request().postDataJSON().payload.dataset_id, dataset.id);
      postExternalJob = (await returned.json()).id;
      await page.waitForFunction(() => !state.opticalSubmitting && !state.activeOpticalJob);
      const comparison = await (await page.request.get(`${base}/api/jobs/${postExternalJob}`)).json();
      assert.equal(comparison.status, "completed", comparison.error);
      assert.equal(comparison.result.dataset.id, dataset.id);
      assert.equal(comparison.result.final_calculation.backend_id, "nrv_original");
      await page.screenshot({ path: path.join(acceptance, "T10-opticmod-return.png") });
      await fs.writeFile(
        path.join(acceptance, "T10-opticmod-return.json"),
        JSON.stringify(comparison, null, 2),
      );
    }
    await page.locator("#wsDataset").selectOption("");
    if (!(await extra.evaluate((node) => node.open))) await extra.locator(":scope > summary").click();
    await potentialSource.selectOption("manual");
    await page.locator("#autoIntegrationGrid").uncheck();
    for (const [id, value] of Object.entries({
      wsProjectile: "p",
      wsTarget: "Pb-208",
      wsEnergy: "0.1",
      rmax: "20",
      radialStep: "0.11",
      angleMin: "1",
      angleMax: "179",
      angleStep: "1",
    })) {
      await page.locator("#" + id).fill(value);
      await page.locator("#" + id).press("Tab");
    }
    await page.locator(".elastic-calculate").click();
    const failure = page.locator("#opticalError");
    await failure.waitFor();
    assert.match(await failure.locator("#opticalErrorCode").innerText(), /0002.*Ecm.*Rmax/s);
    assert.match(
      await failure.locator("#opticalErrorReason").innerText(),
      /center-of-mass collision energy/i,
    );
    await page.waitForTimeout(3800);
    assert.ok(await failure.isVisible());
    await failure.locator("#opticalErrorClose").click();
    assert.equal(await failure.isVisible(), false);
    assert.deepEqual(errors, []);
    console.log(
      JSON.stringify({
        job: job.id,
        fitJob: fitJob.id,
        adaptiveJob,
        aiAdaptiveJob,
        numerovJob,
        postArchiveJob,
        postExternalJob,
        archive: archive.workflow_id,
        solves: fit.smart_fit.solves,
        points: result.series.total_mb_sr.length,
        pageErrors: errors,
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
