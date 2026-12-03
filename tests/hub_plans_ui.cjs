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
    page.on("pageerror", error => errors.push(error.message));
    if (process.env.NRV_UI_LIVE_LLM !== "1") {
      await page.route("**/api/hub/ask", route => route.continue({
        postData: JSON.stringify({ ...route.request().postDataJSON(), use_llm: false }),
      }));
    }
    await page.goto(base);
    const input = page.locator("#hubInput");
    await input.waitFor();
    const expectedEngine = process.env.NRV_UI_FIT_ENGINE || "nrv_legacy";
    if (expectedEngine === "nrv_ai") {
      await page.evaluate(() => showPage("optical"));
      await page.locator(".es-extras > summary").click();
      await page.locator("#fitEngine").selectOption(expectedEngine);
      await page.evaluate(() => showPage("hub"));
    }
    assert.equal(await page.locator('#workbench,[data-page="workbench"]').count(),0);
    assert.equal(await page.locator("main .page.active").getAttribute("id"),"hub");
    const ask = async query => {
      const result = page.waitForResponse(r => r.url().endsWith("/api/hub/ask") && r.request().postDataJSON().query === query,
        { timeout: 100000 });
      await input.fill(query);
      await input.press("Enter");
      const response = await result;
      assert.equal(response.status(), 200, await response.text());
      await page.waitForFunction(() => !document.querySelector("#hubSend").disabled);
      return (await response.json()).plan;
    };
    const screenshot = name => process.env.NRV_UI_SCREENSHOTS &&
      page.screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, name + ".png") });
    await page.evaluate(() => { if (state.lang !== "ru") toggleLanguage(); });
    const initialReaction = await ask("Сделай мне упругое рассеяние H1 на He56 при 30.3 МэВ. Подбери потенциал.");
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
    assert.ok(await page.locator(".hub-messages").evaluate(node => node.scrollWidth <= node.clientWidth));
    const update = page.waitForResponse(response => response.url().endsWith("/reaction") && response.ok());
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
    const prior = await ask("Запусти мне упругое рассеяние при 150 МэВ для протона и кальция 40. Проведи самостоятельно подбор потенциала на основе физики.");
    assert.equal(prior.ready, true, JSON.stringify(prior.issues));
    const plan = await ask("Передумал. Давай энергию 136 МэВ");
    assert.equal(plan.ready, true, JSON.stringify(plan.issues));
    assert.deepEqual(plan.energies, [136]);
    assert.equal(plan.job_id, null);
    const diagram=page.locator(".hub-plan-diagram").last();
    assert.match(await diagram.locator(".hub-plan-origin").innerText(),/⁴⁰Ca[\s\S]*136 МэВ[\s\S]*LAB/);
    assert.match(await page.locator(".hub-plan-revision").last().innerText(),/150 → 136 МэВ/);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.locator(".hub-messages").evaluate(node => node.scrollWidth <= node.clientWidth));
    await page.locator('[data-hub-action="confirm-plan"]').last().scrollIntoViewIfNeeded();
    await screenshot("hub-plan-mobile");
    await page.setViewportSize({ width: 1440, height: 900 });
    await screenshot("hub-plan-confirm");
    const confirmation = page.waitForResponse(r => r.url().includes(`/hub/plans/${plan.id}/confirm`));
    await page.locator('[data-hub-action="confirm-plan"]').last().click();
    const response = await confirmation;
    assert.equal(response.status(), 200, await response.text());
    const confirmed = await response.json();
    await page.locator("#optical.active").waitFor();
    assert.equal(Number(await page.locator("#wsEnergy").inputValue()), 136);
    assert.equal(await page.locator("#solverMode").inputValue(), "nrv_original");
    let job;
    for (let i = 0; i < 100; i++) {
      job = await (await page.request.get(base + "/api/jobs/" + confirmed.job_id)).json();
      if (["completed", "failed", "cancelled"].includes(job.status)) break;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    assert.equal(job.status, "completed", job.error);
    assert.equal(job.result.steps[0].result.backend_id, "nrv_original");
    assert.equal(job.result.steps[0].result.input.energy_mev, 136);
    assert.ok(job.result.steps[0].result.omp_screen.some(candidate => candidate.status === "completed"));
    await page.waitForFunction(() => state.opticalResult?.input?.energy_mev === 136);
    await screenshot("hub-plan-result");
    const calculated = job.result.steps[0].result;
    await page.evaluate(() => { showPage("hub"); hubBackHome(); });
    const afterRun = await ask("Давай энергию 137 МэВ");
    assert.ok(afterRun.ready, JSON.stringify(afterRun.issues));
    assert.equal(afterRun.steps.find(step => step.action === "calculate").input.energy_mev, 137);
    assert.ok(await page.locator('[data-hub-action="confirm-plan"]').last().isVisible());
    const liveExfor=process.env.NRV_UI_LIVE_EXFOR==="1";
    const fixtureEnergy=liveExfor?140:135;
    const imported = await page.request.post(base + "/api/kb/datasets", { data: { source: "manual", frame: {
      title: "Isolated fit fixture", projectile: "p", target: "Ca-40", energy_mev: fixtureEnergy, energy_frame: "lab",
      angle_frame: "cm", observable: "absolute_mb_sr", y_unit: "mb/sr",
      points: calculated.series.angles_deg.slice(10,24).map((angle, i) => ({
        angle_deg: angle, value: calculated.series.total_mb_sr[i+10],
        uncertainty: calculated.series.total_mb_sr[i+10] * .04,
      })),
    } } });
    assert.ok(imported.ok(), await imported.text());
    const dataset = (await imported.json()).record;
    await page.evaluate(id => {
      showPage("hub"); hubBackHome(); state.hub.explicitContext={dataset_id:id};
      if(state.lang!=="en")toggleLanguage();
    }, dataset.id);
    const fit = await ask(`Fit elastic p + Ca-40 at ${fixtureEnergy} MeV with current potential`);
    assert.ok(fit.ready, JSON.stringify(fit.issues));
    assert.equal(fit.steps.find(step => step.action === "fit").input.fit_engine, expectedEngine);
    assert.match(await page.locator(".hub-plan").last().innerText(),
      expectedEngine === "nrv_legacy" ? /NRV Legacy/ : /NRV-AI/);
    await screenshot("hub-plan-fit-confirm");
    const fitting = page.waitForResponse(r => r.url().includes(`/hub/plans/${fit.id}/confirm`));
    await page.locator('[data-hub-action="confirm-plan"]').last().click();
    const fitResponse = await fitting;
    assert.ok(fitResponse.ok(), await fitResponse.text());
    const fitId = (await fitResponse.json()).job_id;
    let fitted;
    for(let i=0;i<120;i++){
      fitted=await (await page.request.get(base+"/api/jobs/"+fitId)).json();
      if(["completed","failed","cancelled"].includes(fitted.status))break;
      await new Promise(resolve=>setTimeout(resolve,500));
    }
    assert.equal(fitted.status,"completed",fitted.error);
    assert.equal(fitted.result.steps[0].result.fit_engine, expectedEngine);
    assert.ok(fitted.result.steps[0].result.fit.native_trials.length>0);
    await page.waitForFunction(() => !state.activeOpticalJob);
    await page.evaluate(() => { showPage("hub"); hubBackHome(); });
    const runPlan = async (plan,{verifyOptical}={}) => {
      const response = page.waitForResponse(r => r.url().includes(`/hub/plans/${plan.id}/confirm`));
      const button = page.locator('[data-hub-action="confirm-plan"]').last();
      await button.click();
      const started = await response;
      assert.equal(started.status(), 200, await started.text());
      const { job_id } = await started.json();
      if(verifyOptical){
        await page.locator("#optical.active").waitFor();
        assert.equal(await page.locator("#wsDataset").inputValue(),plan.steps.find(step=>step.action==="fit").input.dataset_frame_id);
        await page.locator('#opticalSummary [onclick="cancelOpticalJob()"]').waitFor();
        assert.ok(await page.locator("#agentProgress").isVisible());
      }
      let job;
      const stages = new Set();
      for (let i = 0; i < 480; i++) {
        job = await (await page.request.get(`${base}/api/jobs/${job_id}?summary=true`)).json();
        stages.add(job.stage);
        if (["completed", "failed", "cancelled"].includes(job.status)) break;
        await new Promise(resolve => setTimeout(resolve, 500));
      }
      assert.equal(job.status, "completed", job.error);
      job = await (await page.request.get(`${base}/api/jobs/${job_id}`)).json();
      await page.waitForFunction(() => !state.activeOpticalJob);
      if(verifyOptical){
        assert.ok(stages.has("fit"),JSON.stringify([...stages]));
        assert.equal(await page.locator("#agentProgressPercent").innerText(),"100%");
        await verifyOptical(job.result.steps);
      }
      await page.evaluate(() => { showPage("hub"); hubBackHome(); });
      return job.result.steps;
    };
    const catalog=await ask("Подбери оптический потенциал для упругого рассеяния p + Ca-40 при 136 МэВ LAB. Без расчёта.");
    assert.equal(catalog.ready,false);
    assert.deepEqual(catalog.steps.map(step=>step.action),["potential"]);
    const ompOnly=await ask("Сравни ОМП для упругого рассеяния p + Ca-40 при 136 МэВ LAB.");
    assert.ok(ompOnly.ready);
    assert.deepEqual(ompOnly.steps.map(step=>step.action),["potential","omp_screen"]);
    assert.ok(await page.locator('[data-hub-action="confirm-plan"]').last().isVisible());
    const screened = await runPlan(ompOnly);
    assert.ok(screened[0].result.omp_screen.some(candidate => candidate.status === "completed"));
    const data=await ask("Найди экспериментальные данные по упругому рассеянию p + Ca-40 при 136 МэВ LAB. Без расчёта и без фита.");
    assert.ok(data.steps[0].output.selected,JSON.stringify(data.warnings));
    assert.equal(data.ready,false);
    const opening=Date.now();
    const dataCard=page.locator(".hub-plan").last().locator('[data-plan-step="0"]');
    await dataCard.focus();
    await dataCard.press("Enter");
    assert.equal(await dataCard.getAttribute("aria-expanded"),"true");
    assert.ok(await dataCard.evaluate(node=>document.activeElement===node));
    await page.locator('[data-hub-action="plan-dataset"]').first().click();
    await page.locator(".hub-msg details .chart").last().waitFor();
    console.log("Dataset opened in", Date.now()-opening, "ms");
    assert.ok(await page.locator('.hub-plan a[href*="iaea.org/exfor"]').last().isVisible());
    const full=await ask("Найди экспериментальные данные и подбери оптический потенциал для упругого рассеяния p + ⁴⁰Ca при 136 МэВ LAB. Посчитай базовый результат. Если найдёшь подходящие данные, отфитируй с помощью интеллектуального подбора фитирования.");
    assert.ok(full.ready,JSON.stringify(full.issues));
    assert.deepEqual(full.steps.map(step=>step.action),["data","potential","calculate","fit"]);
    assert.ok(full.steps.find(step=>step.action==="fit").adaptive);
    assert.equal(await page.locator(".hub-plan").last().locator(".hub-plan-arrow.conditional").count(),1);
    const compound = await runPlan(full,{verifyOptical:async steps=>{
      const fit=steps.find(step=>step.action==="fit").result;
      if(liveExfor)assert.match(full.steps[0].output.selected.source_id,/T0101-002/);
      assert.equal(fit.input.energy_mev,135);
      assert.equal(fit.fit_engine, expectedEngine);
      assert.equal(Boolean(fit.fit.native_summary_after), expectedEngine === "nrv_legacy");
      assert.equal(await page.locator("#wsEnergy").inputValue(),"135");
      assert.equal(await page.locator("#wsDataset").inputValue(),fit.input.dataset_frame_id);
      await page.locator("#opticalSummary").getByRole("button",{name:"Compare OMP",exact:true}).click();
      await page.locator("#ompComparisonModal:not(.hidden)").waitFor();
      assert.match(await page.locator("#ompComparisonSources").innerText(),/135 MeV/);
      assert.ok(await page.locator("#ompComparisonSources tbody tr").count()>1);
      await page.keyboard.press("Escape");
      await page.locator('[data-hub-optical-result="0"]').click();
      assert.equal(await page.locator("#wsEnergy").inputValue(),"136");
      assert.equal(await page.locator("#wsDataset").inputValue(),fit.input.dataset_frame_id);
      await page.locator('[data-hub-optical-result="1"]').click();
      assert.equal(await page.locator("#wsEnergy").inputValue(),"135");
      console.log("EXFOR/calculator:",full.steps[0].output.selected.source_id,"OMP trials:",fit.omp_trials.length,
        "Adaptive fit attempts:",fit.adaptive_fit_trials.length,"Fit accepted:",fit.fit.accepted);
    }});
    assert.deepEqual(compound.map(step => step.action), ["calculate", "fit"]);
    assert.ok(compound[0].result.omp_screen.length);
    assert.ok(compound[1].result.adaptive_fit_trials.length>1);
    const outcome=page.locator(".hub-plan").last();
    const summary=outcome.locator(".hub-plan-result");
    await summary.waitFor();
    assert.match(await summary.innerText(),/136\s*(МэВ|MeV)/);
    const fitComment=summary.locator(".hub-plan-fit-comment");
    assert.equal(await fitComment.count(),1);
    if (expectedEngine === "nrv_legacy") {
      assert.match(await fitComment.locator("p").last().innerText(),
        compound[1].result.fit.accepted
          ? /прошла проверки качества|passed the quality checks/
          : /достаточного для принятия|criteria for accepting the fit/);
    }
    assert.doesNotMatch(await outcome.innerText(),/OriginalRequest|errors\.pydantic|JOB-HUB-|input_value=|entry-subentry-pointer/);
    assert.ok(compound[1].result.adaptive_trace.some(stage=>stage.id==="fit"));
    const parsed=await ask("Только разбери запрос: найди данные и посчитай p + Ca-40 при 136 МэВ LAB.");
    assert.ok(parsed.options.interpret_only&&!parsed.ready);
    const pause=await ask("Найди локальные данные, подбери ОМП и посчитай упругое рассеяние p + Ca-40 при 136 МэВ LAB. Остановись после выбора данных. Используй только локальные данные.");
    assert.ok(pause.ready,JSON.stringify(pause.issues));
    const paused=await runPlan(pause);
    assert.equal(paused[0].status,"paused");
    assert.equal(paused[0].paused_after,"experiment");
    const workflowId=paused[0].workflow_id;
    const beforeReload=await page.evaluate(id=>chatCheckpoints().find(({checkpoint})=>checkpoint.id===id).message.plan.job_id,workflowId);
    await page.reload();
    await page.locator('[data-page="trace"]').click();
    await page.locator('#savedWorkflow option[value="'+workflowId+'"]').waitFor({state:"attached"});
    await page.locator("#savedWorkflow").selectOption(workflowId);
    await page.locator("#resumeWorkflowBtn:enabled").waitFor();
    page.once("dialog",dialog=>dialog.accept());
    const resumed=page.waitForResponse(r=>r.url().endsWith(`/hub/jobs/${beforeReload}/resume/${workflowId}`));
    await page.locator("#resumeWorkflowBtn").click();
    const resumeResponse=await resumed;
    assert.ok(resumeResponse.ok(),await resumeResponse.text());
    const resumeResult=await resumeResponse.json();
    assert.equal(resumeResult.workflow_id,workflowId);
    await page.waitForFunction(()=>!state.activeOpticalJob&&state.opticalResult?.input?.energy_mev===136);
    const saved=await (await page.request.get(base+"/api/optical/workflows/"+workflowId)).json();
    assert.ok(saved.last_resume.reused_stages.includes("experiment"));
    const conversation=await page.evaluate(()=>state.hub.conversationId);
    const resumePath=base+`/api/hub/jobs/${beforeReload}/resume/${workflowId}`;
    const repeated=await page.request.post(resumePath,{data:{conversation_id:conversation}});
    assert.equal((await repeated.json()).job_id,resumeResult.job_id);
    const foreign=await page.request.post(resumePath,{data:{conversation_id:"different-conversation"}});
    assert.equal(foreign.status(),409);
    await page.evaluate(()=>{showPage("hub");hubBackHome();});
    const compare=await ask("Compare solvers for elastic p + Ca-40 at 136 MeV LAB.");
    assert.ok(compare.ready,JSON.stringify(compare.issues));
    const compared=await runPlan(compare);
    assert.ok(compared[0].result.solver_comparison.compared);
    assert.ok(compared[0].result.solver_comparison.runs.numerov.optical_model);
    await page.locator('[data-page="optical"]').click();
    await page.locator("#opticalSummary").getByRole("button",{name:/Compare solvers|Сравнить решатели/}).click();
    assert.ok(await page.locator("#solverComparisonPanel").evaluate(panel=>panel.open&&!panel.classList.contains("hidden")));
    await page.locator("#solverNumerovChart svg").waitFor();
    await page.evaluate(()=>{showPage("hub");hubBackHome();});
    const alpha=await ask("Альфа распада ²³⁸U");
    assert.equal(alpha.steps[0].input.notation,"U-238");
    assert.equal((await ask("Посчитай альфа-распад")).ready, false);
    assert.equal((await ask("Уран 238")).steps[0].input.notation,"U-238");
    assert.equal(await ask("Покажи свойства ядра U-238"),undefined);
    await page.locator('[data-hub-action="nuclide"]').last().waitFor();
    for(const [query,action] of [
      ["Посчитай Q-value упругого рассеяния p + Ca-40 -> p + Ca-40.","q_value"],
      ["Посчитай кинематику для p + Ca-40 -> p + Ca-40 при 136 МэВ.","kinematics"],
      ["Найди каналы реакции для p + Ca-40 при 136 МэВ.","channels"],
      ["Сделай оценку слияния C-12 + C-12.","fusion"],
    ]){
      const scientific=await ask(query);
      assert.equal(scientific.steps[0].action,action);
      assert.ok(scientific.steps[0].output.ok);
      assert.ok(await page.locator(".hub-msg").last().locator(".hub-plan-values").isVisible());
    }
    assert.deepEqual(errors, []);
    console.log("Real confirmed NRV1 run:", confirmed.job_id, "and fit:", fitId);
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
