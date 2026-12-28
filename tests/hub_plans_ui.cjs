const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Use an isolated instance seeded with RIPL-4.");
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    if (process.env.NRV_UI_LIVE_LLM !== "1") {
      await page.route("**/api/hub/ask", (route) =>
        route.continue({
          postData: JSON.stringify({ ...route.request().postDataJSON(), use_llm: false }),
        }),
      );
    }
    await page.goto(base);
    await loadInterface(page);
    const input = page.locator("#hubInput");
    await input.waitFor();
    const expectedEngine = process.env.NRV_UI_FIT_ENGINE || "nrv_legacy";
    if (expectedEngine === "nrv_ai") {
      await page.evaluate(() => showPage("optical"));
      await page.locator(".es-extras > summary").click();
      await page.locator("#fitEngine").selectOption(expectedEngine);
      await page.evaluate(() => showPage("hub"));
    }
    assert.equal(await page.locator('#workbench,[data-page="workbench"]').count(), 0);
    assert.equal(await page.locator("main .page.active").getAttribute("id"), "hub");
    const ask = async (query) => {
      const result = page.waitForResponse(
        (r) => r.url().endsWith("/api/hub/ask") && r.request().postDataJSON().query === query,
        { timeout: 100000 },
      );
      await input.fill(query);
      await input.press("Enter");
      const response = await result;
      assert.equal(response.status(), 200, await response.text());
      await page.waitForFunction(() => !document.querySelector("#hubSend").disabled);
      return (await response.json()).plan;
    };
    const screenshot = (name) =>
      process.env.NRV_UI_SCREENSHOTS &&
      page.screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, name + ".png") });
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
    });
    const initialReaction = await ask(
      "Сделай мне упругое рассеяние H1 на He56 при 30.3 МэВ. Подбери потенциал.",
    );
    const revisedReaction = await ask("H1 на Fe56");
    assert.equal(revisedReaction.revises, initialReaction.id);
    assert.deepEqual(revisedReaction.energies, [30.3]);
    const reactionCard = page.locator(".hub-plan").last();
    assert.match(await reactionCard.locator(".hub-plan-origin").innerText(), /⁵⁶Fe/);
    await page.setViewportSize({ width: 390, height: 844 });
    await reactionCard.getByRole("button", { name: "Изменить реакцию" }).click();
    const editor = reactionCard.locator(".hub-plan-editor");
    assert.equal(await editor.getByLabel("Мишень").inputValue(), "Fe-56");
    await editor.getByLabel("Мишень").fill("unknown");
    await editor.getByRole("button", { name: "Обновить план" }).click();
    await editor.getByRole("alert").filter({ hasText: "Проверьте обозначения" }).waitFor();
    await editor.getByLabel("Мишень").fill("Ni60");
    await editor.getByLabel("Энергия, МэВ").fill("30,8");
    assert.ok(await page.locator(".hub-messages").evaluate((node) => node.scrollWidth <= node.clientWidth));
    const update = page.waitForResponse((response) => response.url().endsWith("/reaction") && response.ok());
    await editor.getByRole("button", { name: "Обновить план" }).click();
    const edited = (await (await update).json()).plan;
    assert.equal(edited.target, "Ni-60");
    assert.equal(edited.job_id, null);
    assert.deepEqual(edited.energies, [30.8]);
    await reactionCard.locator(".hub-plan-origin").filter({ hasText: "⁶⁰Ni" }).waitFor();
    await reactionCard.getByRole("button", { name: "Подтвердить и запустить" }).waitFor();
    await page.setViewportSize({ width: 1440, height: 900 });
    const unsupported = await ask("Посчитай неупругое рассеяние p + Ca-40 при 150 МэВ");
    assert.equal(unsupported.ready, false);
    assert.equal(await page.locator('[data-hub-action="confirm-plan"]').count(), 0);
    await screenshot("hub-plan-unsupported");
    const prior = await ask(
      "Запусти мне упругое рассеяние при 150 МэВ для протона и кальция 40. Проведи самостоятельно подбор потенциала на основе физики.",
    );
    assert.equal(prior.ready, true, JSON.stringify(prior.issues));
    const plan = await ask("Передумал. Давай энергию 136 МэВ");
    assert.equal(plan.ready, true, JSON.stringify(plan.issues));
    assert.deepEqual(plan.energies, [136]);
    assert.equal(plan.job_id, null);
    const diagram = page.locator(".hub-plan-diagram").last();
    assert.match(await diagram.locator(".hub-plan-origin").innerText(), /⁴⁰Ca[\s\S]*136 МэВ[\s\S]*LAB/);
    assert.match(await page.locator(".hub-plan-revision").last().innerText(), /150 \/ 136 МэВ/);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.locator(".hub-messages").evaluate((node) => node.scrollWidth <= node.clientWidth));
    await page.locator('[data-hub-action="confirm-plan"]').last().scrollIntoViewIfNeeded();
    await screenshot("hub-plan-mobile");
    await page.setViewportSize({ width: 1440, height: 900 });
    await screenshot("hub-plan-confirm");
    const confirmation = page.waitForResponse((r) => r.url().includes(`/hub/plans/${plan.id}/confirm`));
    await page.locator('[data-hub-action="confirm-plan"]').last().click();
    const response = await confirmation;
    assert.equal(response.status(), 200, await response.text());
    const confirmed = await response.json();
    assert.equal(await page.locator(".page.active").getAttribute("id"), "hub");
    await page.locator(".hub-plan").last().locator(".hub-research .chart svg").waitFor({ timeout: 60000 });
    await screenshot("hub-plan-inline");
    await page.locator(".hub-plan").last().locator('[data-hub-action="research-calculator"]').click();
    await page.locator("#optical.active").waitFor();
    assert.equal(Number(await page.locator("#wsEnergy").inputValue()), 136);
    assert.equal(await page.locator("#solverMode").inputValue(), "nrv_original");
    let job;
    for (let i = 0; i < 100; i++) {
      job = await (await page.request.get(base + "/api/jobs/" + confirmed.job_id)).json();
      if (["completed", "failed", "cancelled"].includes(job.status)) break;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    assert.equal(job.status, "completed", job.error);
    assert.equal(job.result.steps[0].result.backend_id, "nrv_original");
    assert.equal(job.result.steps[0].result.input.energy_mev, 136);
    assert.ok(job.result.steps[0].result.omp_screen.some((candidate) => candidate.status === "completed"));
    await page.waitForFunction(() => state.opticalResult?.input?.energy_mev === 136);
    await screenshot("hub-plan-result");
    const calculated = job.result.steps[0].result;
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    const afterRun = await ask("Давай энергию 137 МэВ");
    assert.ok(afterRun.ready, JSON.stringify(afterRun.issues));
    assert.equal(afterRun.steps.find((step) => step.action === "calculate").input.energy_mev, 137);
    assert.ok(await page.locator('[data-hub-action="confirm-plan"]').last().isVisible());
    const liveExfor = process.env.NRV_UI_LIVE_EXFOR === "1";
    const fixtureEnergy = liveExfor ? 140 : 135;
    const imported = await page.request.post(base + "/api/kb/datasets", {
      data: {
        source: "manual",
        frame: {
          title: "Isolated fit fixture",
          projectile: "p",
          target: "Ca-40",
          energy_mev: fixtureEnergy,
          energy_frame: "lab",
          angle_frame: "cm",
          observable: "absolute_mb_sr",
          y_unit: "mb/sr",
          points: calculated.series.angles_deg.slice(10, 24).map((angle, i) => ({
            angle_deg: angle,
            value: calculated.series.total_mb_sr[i + 10],
            uncertainty: calculated.series.total_mb_sr[i + 10] * 0.04,
          })),
        },
      },
    });
    assert.ok(imported.ok(), await imported.text());
    const dataset = (await imported.json()).record;
    await page.evaluate((id) => {
      showPage("hub");
      hubBackHome();
      state.hub.explicitContext = { dataset_id: id };
      if (state.lang !== "en") toggleLanguage();
    }, dataset.id);
    const fit = await ask(`Fit elastic p + Ca-40 at ${fixtureEnergy} MeV with current potential`);
    assert.ok(fit.ready, JSON.stringify(fit.issues));
    assert.equal(fit.steps.find((step) => step.action === "fit").input.fit_engine, expectedEngine);
    assert.match(
      await page.locator(".hub-plan").last().innerText(),
      expectedEngine === "nrv_legacy" ? /NRV Legacy/ : /NRV-AI/,
    );
    await screenshot("hub-plan-fit-confirm");
    const fitting = page.waitForResponse((r) => r.url().includes(`/hub/plans/${fit.id}/confirm`));
    await page.locator('[data-hub-action="confirm-plan"]').last().click();
    const fitResponse = await fitting;
    assert.ok(fitResponse.ok(), await fitResponse.text());
    const fitId = (await fitResponse.json()).job_id;
    let fitted;
    for (let i = 0; i < 120; i++) {
      fitted = await (await page.request.get(base + "/api/jobs/" + fitId)).json();
      if (["completed", "failed", "cancelled"].includes(fitted.status)) break;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    assert.equal(fitted.status, "completed", fitted.error);
    assert.equal(fitted.result.steps[0].result.fit_engine, expectedEngine);
    assert.ok(fitted.result.steps[0].result.fit.native_trials.length > 0);
    await page.waitForFunction(() => !state.activeOpticalJob);
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    const runPlan = async (plan, { verifyOptical } = {}) => {
      const response = page.waitForResponse((r) => r.url().includes(`/hub/plans/${plan.id}/confirm`));
      const button = page.locator('[data-hub-action="confirm-plan"]').last();
      await button.click();
      const started = await response;
      assert.equal(started.status(), 200, await started.text());
      const { job_id } = await started.json();
      if (verifyOptical) {
        await page.locator("#hub.active").waitFor();
        assert.equal(
          await page.locator("#wsDataset").inputValue(),
          plan.steps.find((step) => step.action === "fit").input.dataset_frame_id,
        );
        await page.locator(".hub-plan").last().locator('[data-hub-action="research-cancel"]').waitFor();
        assert.ok(await page.locator(".hub-research-progress").last().isVisible());
      }
      let job;
      const stages = new Set();
      for (let i = 0; i < 480; i++) {
        job = await (await page.request.get(`${base}/api/jobs/${job_id}?summary=true`)).json();
        stages.add(job.stage);
        if (["completed", "failed", "cancelled"].includes(job.status)) break;
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      assert.equal(job.status, "completed", job.error);
      job = await (await page.request.get(`${base}/api/jobs/${job_id}`)).json();
      await page.waitForFunction(() => !state.activeOpticalJob);
      if (verifyOptical) {
        const variants = page.locator(".hub-plan").last().locator("[data-research-selection]");
        const selected = await page.evaluate(() =>
          state.hub.messages.findLast((m) => m.plan).standardVariants.find((v) => v.action === "fit"),
        );
        await variants.selectOption(selected.id);
        await page.locator(".hub-plan").last().locator('[data-hub-action="research-calculator"]').click();
        await page.locator('[data-es-mode="professional"]').click();
        await page.locator("#optical.active").waitFor();
        assert.ok(stages.has("fit"), JSON.stringify([...stages]));
        assert.equal(await page.locator("#agentProgressPercent").innerText(), "100%");
        await verifyOptical(job.result.steps);
      }
      await page.evaluate(() => {
        showPage("hub");
        hubBackHome();
      });
      return job.result.steps;
    };
    const catalog = await ask(
      "Подбери оптический потенциал для упругого рассеяния p + Ca-40 при 136 МэВ LAB. Без расчёта.",
    );
    assert.equal(catalog.ready, false);
    assert.deepEqual(
      catalog.steps.map((step) => step.action),
      ["potential"],
    );
    const ompOnly = await ask("Сравни ОМП для упругого рассеяния p + Ca-40 при 136 МэВ LAB.");
    assert.ok(ompOnly.ready);
    assert.deepEqual(
      ompOnly.steps.map((step) => step.action),
      ["potential", "omp_screen"],
    );
    assert.ok(await page.locator('[data-hub-action="confirm-plan"]').last().isVisible());
    const screened = await runPlan(ompOnly);
    assert.ok(screened[0].result.omp_screen.some((candidate) => candidate.status === "completed"));
    const data = await ask(
      "Найди экспериментальные данные по упругому рассеянию p + Ca-40 при 136 МэВ LAB. Без расчёта и без фита.",
    );
    assert.ok(data.steps[0].output.selected, JSON.stringify(data.warnings));
    assert.equal(data.ready, false);
    const opening = Date.now();
    const dataCard = page.locator(".hub-plan").last().locator('[data-plan-step="0"]');
    await dataCard.focus();
    await dataCard.press("Enter");
    assert.equal(await dataCard.getAttribute("aria-expanded"), "true");
    assert.ok(await dataCard.evaluate((node) => document.activeElement === node));
    await page.locator('[data-hub-action="plan-dataset"]').first().click();
    await page.locator(".hub-msg details .chart").last().waitFor();
    console.log("Dataset opened in", Date.now() - opening, "ms");
    assert.ok(await page.locator('.hub-plan a[href*="iaea.org/exfor"]').last().isVisible());
    const full = await ask(
      "Найди экспериментальные данные и подбери оптический потенциал для упругого рассеяния p + ⁴⁰Ca при 136 МэВ LAB. Посчитай базовый результат. Если найдёшь подходящие данные, отфитируй с помощью интеллектуального подбора фитирования.",
    );
    assert.ok(full.ready, JSON.stringify(full.issues));
    assert.deepEqual(
      full.steps.map((step) => step.action),
      ["data", "potential", "calculate", "fit"],
    );
    assert.ok(full.steps.find((step) => step.action === "fit").adaptive);
    assert.equal(await page.locator(".hub-plan").last().locator(".hub-plan-arrow.conditional").count(), 1);
    let calculatorFitStatus, calculatorParameters;
    const compound = await runPlan(full, {
      verifyOptical: async (steps) => {
        const fit = steps.find((step) => step.action === "fit").result;
        if (liveExfor) assert.match(full.steps[0].output.selected.source_id, /T0101-002/);
        assert.equal(fit.input.energy_mev, 135);
        assert.equal(fit.fit_engine, expectedEngine);
        assert.equal(Boolean(fit.fit.native_summary_after), expectedEngine === "nrv_legacy");
        assert.equal(await page.locator("#wsEnergy").inputValue(), "135");
        assert.equal(await page.locator("#wsDataset").inputValue(), fit.input.dataset_frame_id);
        assert.equal(
          await page
            .locator("#opticalSummary")
            .getByRole("button", { name: "Compare OMP", exact: true })
            .count(),
          0,
        );
        assert.match(await page.locator(".es-experiment-description").innerText(), /135 MeV/);
        assert.ok(await page.locator(".es-fit-description").isVisible());
        const resultText = page.locator(".es-fit-description");
        calculatorFitStatus = await resultText.locator("p > strong").innerText();
        calculatorParameters = await resultText.locator(".fit-parameter-description dd").allTextContents();
        const button = page.locator(".es-chart-card .panel-head #ompCurvesButton");
        const compareCurves = async (energy) => {
          await button.click();
          await page.locator("#ompComparisonModal:not(.hidden)").waitFor();
          assert.match(await page.locator("#ompComparisonSources").innerText(), new RegExp(energy + " MeV"));
          assert.ok((await page.locator("#ompComparisonSources tbody tr").count()) > 1);
          await page.keyboard.press("Escape");
        };
        const protocol = page.locator('#opticalSummary [data-click="openPhysicalFitProtocol"]');
        const checkProtocol = async (calc) => {
          assert.equal(await page.locator(".es-chart-card .physical-fit-decision").count(), 0);
          assert.equal(await protocol.count(), calc.physical_fit_decision ? 1 : 0);
          if (!calc.physical_fit_decision) return;
          await protocol.click();
          const dialog = page.locator("#physicalFitDialog[open]");
          await dialog.waitFor();
          assert.match(
            await dialog.locator("pre").textContent(),
            new RegExp('"status": "' + calc.physical_fit_decision.status + '"'),
          );
          assert.match(await dialog.innerText(), /Basis for OMP selection/);
          if (calc === fit) await screenshot("elastic-fit-protocol");
          await dialog.getByRole("button", { name: "Close", exact: true }).click();
        };
        await compareCurves(135);
        await checkProtocol(fit);
        await page.evaluate(() => document.querySelector(".es-layout").scrollIntoView({ block: "start" }));
        await screenshot("elastic-fit-desktop");
        await page.setViewportSize({ width: 390, height: 844 });
        const chart = page.locator("#opticalCrossChart");
        await chart.scrollIntoViewIfNeeded();
        const mobileSize = await chart.evaluate((node) => ({
          width: document.documentElement.scrollWidth,
          chartWidth: node.clientWidth,
          height: node.clientHeight,
        }));
        assert.equal(mobileSize.width, 390);
        assert.ok(
          mobileSize.height >= 250 &&
            mobileSize.chartWidth <= mobileSize.width &&
            Math.abs(mobileSize.height - mobileSize.chartWidth) <= 1,
          JSON.stringify(mobileSize),
        );
        await screenshot("elastic-fit-mobile");
        await page.setViewportSize({ width: 1440, height: 900 });
        await page.locator("#opticalResultView select").selectOption("0");
        assert.equal(await page.locator("#wsEnergy").inputValue(), "136");
        assert.equal(await page.locator("#wsDataset").inputValue(), fit.input.dataset_frame_id);
        await compareCurves(136);
        await checkProtocol(steps.find((step) => step.action === "calculate").result);
        await page.locator("#opticalResultView select").selectOption("1");
        assert.equal(await page.locator("#wsEnergy").inputValue(), "135");
        assert.ok(await button.isVisible());
        console.log(
          "EXFOR/calculator:",
          full.steps[0].output.selected.source_id,
          "OMP trials:",
          fit.omp_trials.length,
          "Adaptive fit attempts:",
          fit.adaptive_fit_trials.length,
          "Fit accepted:",
          fit.fit.accepted,
        );
      },
    });
    assert.deepEqual(
      compound.map((step) => step.action),
      ["calculate", "fit"],
    );
    assert.ok(compound[0].result.omp_screen.length);
    assert.ok(compound[1].result.adaptive_fit_trials.length > 1);
    const outcome = page.locator(".hub-plan").last();
    const summary = outcome.locator(".hub-plan-result");
    await summary.waitFor();
    assert.equal(await summary.locator("h4").innerText(), "Research result");
    const parameterList = summary.locator(".fit-parameter-description");
    if (await parameterList.count()) {
      assert.ok((await parameterList.boundingBox()).width <= 368);
      const report = await summary.locator(".fit-outcome-report").boundingBox();
      assert.ok(report.x + report.width <= (await parameterList.boundingBox()).x);
    }
    assert.match(await summary.innerText(), /136\s*(МэВ|MeV)/);
    const fitComment = summary.locator(".hub-plan-fit-comment");
    assert.equal(await fitComment.count(), 1);
    assert.match(await fitComment.innerText(), /Число измеренных точек|Measured points/);
    assert.equal(await fitComment.locator("p > strong").innerText(), calculatorFitStatus);
    assert.deepEqual(
      await fitComment.locator(".fit-parameter-description dd").allTextContents(),
      calculatorParameters,
    );
    await screenshot("chat-fit-outcome");
    if (expectedEngine === "nrv_legacy") {
      assert.match(
        await fitComment.innerText(),
        compound[1].result.fit.accepted
          ? /прошла проверки качества|passed the quality checks/
          : /достаточного для принятия|criteria for accepting the fit/,
      );
    }
    assert.doesNotMatch(
      await outcome.innerText(),
      /OriginalRequest|errors\.pydantic|JOB-HUB-|input_value=|entry-subentry-pointer/,
    );
    assert.ok(compound[1].result.adaptive_trace.some((stage) => stage.id === "fit"));
    const parsed = await ask("Только разбери запрос: найди данные и посчитай p + Ca-40 при 136 МэВ LAB.");
    assert.ok(parsed.options.interpret_only && !parsed.ready);
    const pause = await ask(
      "Найди локальные данные, подбери ОМП и посчитай упругое рассеяние p + Ca-40 при 136 МэВ LAB. Остановись после выбора данных. Используй только локальные данные.",
    );
    assert.ok(pause.ready, JSON.stringify(pause.issues));
    const paused = await runPlan(pause);
    assert.equal(paused[0].status, "paused");
    assert.equal(paused[0].paused_after, "experiment");
    const workflowId = paused[0].workflow_id;
    const beforeReload = await page.evaluate(
      (id) => chatCheckpoints().find(({ checkpoint }) => checkpoint.id === id).message.plan.job_id,
      workflowId,
    );
    await page.reload();
    await loadInterface(page);
    await page.locator('[data-page="trace"]').click();
    await page.locator('#savedWorkflow option[value="' + workflowId + '"]').waitFor({ state: "attached" });
    await page.locator("#savedWorkflow").selectOption(workflowId);
    await page.locator("#resumeWorkflowBtn:enabled").waitFor();
    page.once("dialog", (dialog) => dialog.accept());
    const resumed = page.waitForResponse((r) =>
      r.url().endsWith(`/hub/jobs/${beforeReload}/resume/${workflowId}`),
    );
    await page.locator("#resumeWorkflowBtn").click();
    const resumeResponse = await resumed;
    assert.ok(resumeResponse.ok(), await resumeResponse.text());
    const resumeResult = await resumeResponse.json();
    assert.equal(resumeResult.workflow_id, workflowId);
    await page.waitForFunction(
      () => !state.activeOpticalJob && state.opticalResult?.input?.energy_mev === 136,
    );
    const saved = await (await page.request.get(base + "/api/optical/workflows/" + workflowId)).json();
    assert.ok(saved.last_resume.reused_stages.includes("experiment"));
    const conversation = await page.evaluate(() => state.hub.conversationId);
    const resumePath = base + `/api/hub/jobs/${beforeReload}/resume/${workflowId}`;
    const repeated = await page.request.post(resumePath, { data: { conversation_id: conversation } });
    assert.equal((await repeated.json()).job_id, resumeResult.job_id);
    const foreign = await page.request.post(resumePath, {
      data: { conversation_id: "different-conversation" },
    });
    assert.equal(foreign.status(), 409);
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    const compare = await ask("Compare solvers for elastic p + Ca-40 at 136 MeV LAB.");
    assert.ok(compare.ready, JSON.stringify(compare.issues));
    const compared = await runPlan(compare);
    assert.ok(compared[0].result.solver_comparison.compared);
    assert.ok(compared[0].result.solver_comparison.runs.numerov.optical_model);
    await page.locator('[data-page="optical"]').click();
    await page
      .locator("#opticalResultView")
      .getByRole("button", { name: /Compare solvers|Сравнить решатели/ })
      .click();
    assert.ok(
      await page
        .locator("#solverComparisonPanel")
        .evaluate((panel) => panel.open && !panel.classList.contains("hidden")),
    );
    await page.locator("#solverNumerovChart svg").waitFor();
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    const alpha = await ask("Альфа распада ²³⁸U");
    assert.equal(alpha.steps[0].input.notation, "U-238");
    assert.equal((await ask("Посчитай альфа-распад")).ready, false);
    assert.equal((await ask("Уран 238")).steps[0].input.notation, "U-238");
    assert.equal(await ask("Покажи свойства ядра U-238"), undefined);
    await page.locator('[data-hub-action="nuclide"]').last().waitFor();
    for (const [query, action] of [
      ["Посчитай Q-value упругого рассеяния p + Ca-40 -> p + Ca-40.", "q_value"],
      ["Посчитай кинематику для p + Ca-40 -> p + Ca-40 при 136 МэВ.", "kinematics"],
      ["Найди каналы реакции для p + Ca-40 при 136 МэВ.", "channels"],
      ["Сделай оценку слияния C-12 + C-12.", "fusion"],
    ]) {
      const scientific = await ask(query);
      assert.equal(scientific.steps[0].action, action);
      assert.ok(scientific.steps[0].output.ok);
      assert.ok(await page.locator(".hub-msg").last().locator(".hub-plan-values").isVisible());
    }
    assert.deepEqual(errors, []);
    console.log("Real confirmed NRV1 run:", confirmed.job_id, "and fit:", fitId);
  } finally {
    await browser.close();
  }
}
async function standardResearch() {
  const base = process.env.NRV_UI_TEST_URL;
  assert.ok(base, "Use an isolated DEV instance.");
  const headed = process.env.NRV_UI_HEADED === "1";
  const width = Number(process.env.NRV_UI_WINDOW_WIDTH);
  const args = !headed
    ? []
    : width
      ? [`--window-size=${width},1080`, "--window-position=0,0"]
      : ["--start-maximized"];
  const browser = await chromium.launch({ channel: "msedge", headless: !headed, args });
  try {
    const page = await browser.newPage({ viewport: headed ? null : { width: 1440, height: 900 } });
    const errors = [];
    const submitted = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (request.method() === "POST" && /\/confirm$|\/api\/jobs$/.test(request.url()))
        submitted.push(request.url());
    });
    await page.route("**/api/hub/ask", (route) => {
      const body = route.request().postDataJSON();
      const use_llm =
        process.env.NRV_UI_RESEARCH_LLM === "1" &&
        /почему исх|explain the fit and|объясни проще/i.test(body.query);
      return route.continue({ postData: JSON.stringify({ ...body, use_llm }) });
    });
    if (process.env.NRV_UI_LIVE_EXFOR !== "1") {
      const frame = require("./fixtures/standard_elastic_exfor.json");
      const fixture = await page.request.post(base + "/api/kb/datasets", {
        data: { source: frame.source, frame },
      });
      assert.ok(fixture.ok(), await fixture.text());
      if (process.env.NRV_UI_SEMI === "1") {
        const second = {
          ...frame,
          id: "semi-review-dataset",
          source_id: "T0101-REVIEW",
          energy_mev: 134.5,
          metadata: { ...frame.metadata, actual_energy_mev: 134.5 },
        };
        const response = await page.request.post(base + "/api/kb/datasets", {
          data: { source: frame.source, frame: second },
        });
        assert.ok(response.ok(), await response.text());
      }
    }
    await page.goto(base);
    await loadInterface(page);
    console.log(
      "Standard research viewport",
      await page.evaluate(() => ({
        screen: [screen.width, screen.height],
        page: [innerWidth, innerHeight],
        scale: devicePixelRatio,
        zoom: visualViewport.scale,
      })),
    );
    const lang = (code) =>
      page.evaluate((code) => {
        if (state.lang !== code) toggleLanguage();
      }, code);
    const shot = async (name) => {
      const directory = process.env.NRV_UI_SCREENSHOTS;
      if (directory) await page.screenshot({ path: path.join(directory, name + ".png") });
    };
    const ask = async (query) => {
      const response = page.waitForResponse((r) => r.url().endsWith("/api/hub/ask"), { timeout: 120000 });
      await page.locator("#hubInput").fill(query);
      await page.locator("#hubInput").press("Enter");
      const reply = await response;
      assert.ok(reply.ok(), await reply.text());
      await page.locator("#hubSend:enabled").waitFor();
      return reply.json();
    };
    await lang("ru");
    let draft = (await ask("p + кальций при 136 МэВ")).plan;
    assert.ok(draft.standard && !draft.ready && draft.frame_proposed);
    assert.equal(draft.target, "Ca-40");
    const channels = page.locator('[data-hub-action="research-channel"]');
    assert.equal(await channels.count(), 0);
    const modes = page.locator('[data-hub-action="research-mode"]');
    assert.equal(await modes.count(), 2);
    const semi = process.env.NRV_UI_SEMI === "1";
    await page
      .locator(`[data-hub-action="research-mode"][data-mode="${semi ? "semi_automatic" : "automatic"}"]`)
      .click();
    await channels.first().waitFor();
    assert.equal(await channels.count(), 3);
    await shot("01-draft-ru");
    await lang("en");
    await shot("02-draft-en");
    await lang("ru");
    const answer = page.waitForResponse((r) => r.url().endsWith("/api/hub/ask"), { timeout: 120000 });
    await channels.first().click();
    draft = (await (await answer).json()).plan;
    assert.ok(draft.ready, JSON.stringify(draft.issues));
    if (semi) {
      const card = page.locator(".hub-plan").last();
      const latest = () =>
        page.evaluate(() => state.hub.messages.findLast((message) => message.plan?.standard).plan);
      const confirm = () => card.locator('[data-hub-action="confirm-plan"]');
      assert.deepEqual(
        draft.steps.map((step) => step.action),
        ["data"],
      );
      assert.equal(submitted.length, 0);
      const alternative = card.locator("li").filter({ hasText: "T0101-REVIEW" });
      const datasetView = card.locator(".hub-dataset-view");
      const datasetList = datasetView.locator(".hub-dataset-options");
      const datasetChart = datasetView.locator("[data-dataset-chart]");
      await datasetChart.locator("svg").waitFor();
      assert.ok((await datasetList.boundingBox()).x < (await datasetChart.boundingBox()).x);
      const preview = alternative.locator('[data-hub-action="research-dataset-preview"]');
      assert.equal(await preview.getAttribute("aria-pressed"), "false");
      await preview.press("Enter");
      await datasetChart.locator("svg").waitFor();
      assert.match(await datasetChart.getAttribute("aria-label"), /T0101-REVIEW/);
      assert.equal(await preview.getAttribute("aria-pressed"), "true");
      assert.notEqual((await latest()).steps[0].output.selected.energy_mev, 134.5);
      const savedChoice = page.waitForResponse((response) => response.url().endsWith("/dataset-choice"));
      await alternative.getByRole("button", { name: "Выбрать", exact: true }).click();
      assert.ok((await savedChoice).ok());
      await page.waitForFunction(
        () =>
          state.hub.messages.findLast((message) => message.plan?.standard).plan.steps[0].output.selected
            .energy_mev === 134.5,
      );
      assert.ok(await alternative.getByText("Выбран", { exact: true }).isVisible());
      assert.equal((await latest()).steps[0].output.selected.energy_mev, 134.5);
      assert.equal(submitted.length, 0);
      await datasetChart.locator("svg").waitFor();
      await datasetChart.click();
      await page.locator("#chartModalContent svg").waitFor();
      await page.locator('#chartModal button[data-click="closeModal:chartModal"]').click();
      await shot("semi-01-data");
      await confirm().click();
      await card.getByRole("button", { name: "Запустить расчёт", exact: true }).waitFor();
      const potentialStage = await latest();
      assert.equal(potentialStage.review_stage, "potential");
      assert.equal(potentialStage.steps.find((step) => step.action === "fit").input.energy_mev, 134.5);
      assert.equal(potentialStage.job_id, null);
      await shot("semi-02-omp");
      await confirm().click();
      const next = card.locator('[data-hub-action="research-continue"]');
      await next.waitFor({ timeout: 180000 });
      const baseline = await latest();
      assert.ok(baseline.job_id);
      assert.equal(baseline.review_stage, "baseline");
      assert.equal(await card.getByRole("button", { name: /^Подгонка/ }).count(), 0);
      assert.equal(
        (
          await page.evaluate(
            () => state.hub.messages.findLast((message) => message.plan?.standard).planStepResults,
          )
        ).length,
        1,
      );
      await shot("semi-03-baseline");
      await page.reload();
      await loadInterface(page);
      await next.waitFor();
      assert.equal((await latest()).job_id, baseline.job_id);
      await next.click();
      await page.waitForFunction(
        (previous) =>
          state.hub.messages.findLast((message) => message.plan?.standard).plan.job_id !== previous,
        baseline.job_id,
      );
      await page.waitForFunction(
        () => state.hub.messages.findLast((message) => message.plan?.standard).planStepResults?.length === 2,
        null,
        { timeout: 240000 },
      );
      await card.locator("[data-research-selection]").waitFor({ timeout: 240000 });
      const final = await latest();
      assert.notEqual(final.job_id, baseline.job_id);
      assert.equal(final.review_stage, "complete");
      const outcomes = await page.evaluate(
        () => state.hub.messages.findLast((message) => message.plan?.standard).planStepResults,
      );
      assert.deepEqual(
        outcomes.map((row) => row.action),
        ["calculate", "fit"],
      );
      assert.equal(outcomes.find((row) => row.action === "fit").status, "completed");
      await shot("semi-04-result");
      assert.deepEqual(errors, []);
      console.log("Semi-automatic baseline and approved fit completed", baseline.job_id, final.job_id);
      return;
    }
    const calcStep = draft.steps.find((step) => step.action === "calculate");
    const fitStep = draft.steps.find((step) => step.action === "fit");
    assert.equal(calcStep.input.energy_mev, 136);
    assert.ok(fitStep, "The fixture or EXFOR must supply compatible p + Ca-40 measurements.");
    const latest = page.locator(".hub-plan").last();
    if ((await latest.locator("[data-plan-step]").first().getAttribute("aria-expanded")) !== "true")
      await latest.locator("[data-plan-step]").first().click();
    const dataset = latest.locator(".hub-dataset-inline");
    await dataset.locator("svg").waitFor();
    await dataset.locator("[data-dataset-points] > summary").click();
    assert.ok((await dataset.locator("tbody tr").count()) > 4);
    await dataset.scrollIntoViewIfNeeded();
    await shot("03-experiment-ru");
    await lang("en");
    await shot("04-experiment-en");
    await lang("ru");
    await latest.locator('[data-hub-action="confirm-plan"]').click();
    await page.locator(".hub-research-progress").waitFor();
    assert.equal(await page.locator(".page.active").getAttribute("id"), "hub");
    await page.evaluate(() =>
      document.querySelector(".hub-research-progress")?.scrollIntoView({ block: "nearest" }),
    );
    await shot("05-progress-ru");
    await page.reload();
    await loadInterface(page);
    await page.locator("[data-research-selection]").waitFor({ timeout: 240000 });
    await lang("ru");
    const run = await page.evaluate(() => state.hub.messages.findLast((message) => message.standardVariants));
    const curves = run.standardVariants;
    assert.ok(curves.filter((row) => row.kind === "omp" && row.has_curve).length > 1);
    assert.ok(curves.some((row) => row.kind === "fit" && row.has_curve));
    const jobUrl = base + "/api/hub/plans/" + run.plan.id + "/jobs/" + run.plan.job_id;
    const scope = await page.evaluate(() => state.hub.conversationId);
    const unrelated = await browser.newContext();
    assert.ok(
      [403, 404].includes(
        (
          await unrelated.request.get(jobUrl, {
            params: { conversation_id: scope, revision: run.plan.revision },
          })
        ).status(),
      ),
    );
    await unrelated.close();
    assert.equal((await page.request.get(base + "/api/jobs/" + run.plan.job_id)).status(), 404);
    const recommended =
      curves.find((row) => row.kind === "fit" && row.has_curve && row.recommended) ||
      curves.find((row) => row.kind === "omp" && row.action === "fit" && row.has_curve && row.recommended) ||
      curves.find((row) => row.has_curve && row.recommended);
    assert.ok(recommended);
    const firstCurve = page.locator("[data-research-curve]").first();
    assert.equal(await firstCurve.getAttribute("data-research-curve"), recommended.id);
    assert.equal(
      await page.locator("[data-research-selection] option").first().getAttribute("value"),
      recommended.id,
    );
    assert.equal(
      await firstCurve.evaluate((node) => node.closest("label").querySelector("span").firstChild.textContent),
      recommended.name.replace(/\s+(?:proton|neutron)\s+OMP$/i, ""),
    );
    assert.ok(await firstCurve.isChecked());
    assert.equal(await page.locator("[data-research-curve]:checked").count(), 1);
    assert.equal(await page.locator("[data-research-curve]:disabled").count(), 0);
    assert.ok(
      await page
        .locator('[data-hub-action="research-calculator"]')
        .evaluate((node) => Boolean(node.parentElement.querySelector('[data-hub-action="edit-plan"]'))),
    );
    const graph = page.locator(".hub-research .chart");
    await graph.locator("svg").waitFor();
    const bestLine = graph
      .locator("svg text")
      .and(graph.getByText(recommended.kind === "fit" ? "После подгонки" : "OMP 1", { exact: true }));
    await bestLine.waitFor();
    await firstCurve.uncheck();
    await graph.locator("svg").waitFor();
    await bestLine.waitFor({ state: "hidden" });
    await page.reload();
    await loadInterface(page);
    await lang("ru");
    await firstCurve.waitFor();
    assert.equal(await firstCurve.getAttribute("data-research-curve"), recommended.id);
    assert.equal(await firstCurve.isChecked(), false);
    await graph.locator("svg").waitFor();
    assert.equal(await bestLine.count(), 0);
    await firstCurve.check();
    await bestLine.waitFor();
    const available = page.locator("[data-research-curve]:enabled");
    await available.nth(1).check();
    await page.locator(".hub-research-head").scrollIntoViewIfNeeded();
    await graph.locator("svg").waitFor();
    await shot("06-curves-fit-ru");
    await lang("en");
    await graph.locator("svg").waitFor();
    await shot("07-curves-fit-en");
    const picked = await ask("show first potential");
    assert.equal(picked.variant_reference.job_id, run.plan.job_id);
    assert.equal(
      await page.locator("[data-research-selection]").inputValue(),
      picked.variant_reference.variant_id,
    );
    const open = page.locator('[data-hub-action="research-calculator"]');
    await open.click();
    await page.locator("#optical.active").waitFor();
    assert.equal(await page.locator("#wsEnergy").inputValue(), "136");
    assert.equal(await page.locator("#wsProjectile").inputValue(), "p");
    assert.equal(await page.locator("#wsTarget").inputValue(), "Ca-40");
    const fit =
      curves.find((row) => row.kind === "fit" && row.has_curve && !row.recommended) ||
      curves.find((row) => row.kind === "fit" && row.has_curve);
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    await page.locator("[data-research-selection]").selectOption(fit.id);
    await open.click();
    await page.locator("#optical.active").waitFor();
    assert.equal(await page.locator("#wsEnergy").inputValue(), String(fit.energy));
    assert.equal(await page.locator("#solverMode").inputValue(), "nrv_original");
    assert.equal(await page.locator("#wsProjectile").inputValue(), "p");
    assert.equal(await page.locator("#wsTarget").inputValue(), "Ca-40");
    assert.equal(await page.locator("#wsDataset").inputValue(), fitStep.input.dataset_frame_id);
    await shot("08-calculator-en");
    assert.equal(submitted.length, 1);
    await page.evaluate(() => {
      showPage("hub");
      hubBackHome();
    });
    if (process.env.NRV_UI_RESEARCH_LLM === "1") {
      const journal = await page.request.get(jobUrl + "/journal", {
        params: { revision: run.plan.revision, conversation_id: scope, skill: "experiment" },
      });
      assert.ok(journal.ok(), await journal.text());
      assert.ok((await journal.json()).records.some((row) => row.reason === "exfor_timeout"));
      await page.locator("[data-research-selection]").selectOption(recommended.id);
      await lang("ru");
      const discussion = ask("Почему исходный ОМП и фит выбраны для этих измерений?");
      await page
        .getByRole("status")
        .filter({ hasText: /Сверяю измерения|Сравниваю ОМП|Проверяю попытки/ })
        .waitFor();
      await shot("09-analysis-progress-ru");
      const answer = await discussion;
      assert.ok(
        answer.model_answer && answer.research_memory && !answer.plan,
        JSON.stringify(answer).slice(0, 2000),
      );
      assert.match(answer.answer, /χ²\/N/);
      await page.locator(".hub-thinking").waitFor({ state: "hidden" });
      await shot("10-analysis-ru");
      const table = await ask("Сделай таблицу всех попыток");
      assert.ok(table.research_table.rows.length > 3);
      const rendered = page.locator(".hub-research-table").last();
      assert.equal(await rendered.locator("tbody tr").count(), table.research_table.rows.length);
      assert.ok(await rendered.evaluate((node) => node.scrollWidth <= node.clientWidth + 1));
      await shot("11-analysis-table-ru");
      await page.reload();
      await loadInterface(page);
      const simple = await ask("Объясни проще");
      assert.equal(simple.research_memory.run.job_id, run.plan.job_id);
      assert.deepEqual(simple.research_table.rows, table.research_table.rows);
      await lang("en");
      const english = await ask("Explain the fit and the experimental measurements.");
      assert.ok(english.model_answer && english.research_memory && !english.plan);
      assert.match(english.answer, /Attempt|Fit/);
      assert.match(english.answer, /135 MeV LAB/);
      await shot("12-analysis-en");
      assert.equal(submitted.length, 1);
      await page.locator("[data-research-selection]").selectOption(fit.id);
    }
    const amendment = (await ask("поставь 35 МэВ")).plan;
    assert.equal(amendment.revises, run.plan.id);
    assert.deepEqual(amendment.energies, [35]);
    assert.equal(amendment.target, run.plan.target);
    assert.equal(await page.locator("[data-research-selection]").inputValue(), fit.id);
    assert.deepEqual(errors, []);
    console.log("Standard research completed", run.plan.job_id, curves.length, "variants");
  } finally {
    await browser.close();
  }
}
(process.env.NRV_UI_STANDARD_ONLY === "1" ? standardResearch() : main()).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
