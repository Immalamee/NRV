const hubResearchCache=new WeakMap();

function hubResearchState(message){
  if(!hubResearchCache.has(message))hubResearchCache.set(message,{curves:new Map()});
  return hubResearchCache.get(message);
}

function hubResearchUrl(message,options={}){
  const plan=message.plan;
  const params=new URLSearchParams({conversation_id:state.hub.conversationId,revision:plan.revision,...options});
  return '/hub/plans/'+encodeURIComponent(plan.id)+'/jobs/'+encodeURIComponent(plan.job_id)+'?'+params;
}

async function confirmHubResearch(message){
  if(message.plan.job_id||confirmingHubPlans.has(message)||message.planDismissed||message.planSuperseded)return;
  const generation=state.hub.generation;
  confirmingHubPlans.add(message);
  try{
    const stage=message.plan.review_stage;
    const confirmed=await hubPlanRequest(message.plan,'confirm',
      ['data','potential'].includes(stage)?{stage}:{});
    if(generation!==state.hub.generation)return;
    message.plan=confirmed;
    message.planStatus=confirmed.job_id?'queued':'';
    message.planOpenStep=undefined;
    delete message.planError;
    saveHubMessages();
    renderHubMessages();
    if(confirmed.job_id)void watchHubResearch(message);
  }catch(error){
    if(generation===state.hub.generation){message.planError=error.message;renderHubMessages();}
  }finally{confirmingHubPlans.delete(message);}
}

async function updateHubResearchChoice(message,action,changes){
  if(confirmingHubPlans.has(message)||message.planSuperseded||message.planDismissed)return;
  const generation=state.hub.generation;
  confirmingHubPlans.add(message);
  try{
    const {plan}=await hubPlanRequest(message.plan,action,changes);
    if(generation!==state.hub.generation)return;
    const updated=message.plan.job_id?{role:'assistant',content:message.content}:message;
    if(updated!==message){message.planSuperseded=true;state.hub.messages.push(updated);}
    updated.plan=plan;
    updated.planOpenStep=action==='dataset-choice'?String(plan.steps.findIndex(step=>step.action==='data')):undefined;
    if(action==='dataset-choice')updated.standardDatasetKey=changes.dataset_key;
    delete updated.planError;
    saveHubMessages();renderHubMessages({scrollToEnd:updated!==message});
    return updated;
  }catch(error){if(generation===state.hub.generation)toast(error.message);}
  finally{confirmingHubPlans.delete(message);}
}

async function continueHubResearch(message){
  if(message.planStatus!=='review_baseline'||message.planSuperseded||confirmingHubPlans.has(message))return;
  const generation=state.hub.generation;
  confirmingHubPlans.add(message);
  try{
    const next=await hubPlanRequest(message.plan,'continue',{job_id:message.plan.job_id});
    if(generation!==state.hub.generation)return;
    Object.assign(message.plan,next);
    delete message.standardVariants;
    delete message.standardSelection;
    delete message.standardCurves;
    hubResearchState(message).curves.clear();
    message.planStatus='queued';
    delete message.planError;
    saveHubMessages();renderHubMessages();
    void watchHubResearch(message);
  }catch(error){
    if(generation===state.hub.generation){message.planError=error.message;renderHubMessages();}
  }finally{confirmingHubPlans.delete(message);}
}

async function watchHubResearch(message){
  const cache=hubResearchState(message);
  const generation=state.hub.generation, jobId=message.plan.job_id;
  if(cache.watching===jobId)return;
  cache.watching=jobId;
  let unavailable=0;
  try{
    while(generation===state.hub.generation&&message.plan.job_id===jobId){
      const previous=message.planStatus;
      const disconnected=Boolean(message.standardDisconnected);
      try{
        const job=await api(hubResearchUrl(message));
        if(generation!==state.hub.generation)return;
        unavailable=0;
        if(['completed','failed'].includes(job.status)){
          const result=await api(hubResearchUrl(message,{summary:false}));
          if(generation!==state.hub.generation||message.plan.job_id!==jobId)return;
          message.standardVariants=result.variants||[];
          message.planStatus=job.status==='failed'?'failed':result.partial?'partial':result.checkpoint==='baseline'?'review_baseline':'completed';
          const report=result.report||[];
          message.ompComparisons=report.map((row,step)=>({step,action:row.action,energy:row.result?.input?.energy_mev,
            frame:row.result?.input?.energy_frame,...row.result?.omp_comparison})).filter(row=>Number.isInteger(row.checked));
          message.planStepResults=report.map(({action,branch,energy,status})=>({action,branch,energy,status}));
          const dataset=hubPlanDataset(message.plan);
          const frame=dataset?await getHubPlanFrame(message,dataset.dataset_key).catch(()=>null):null;
          if(generation!==state.hub.generation)return;
          message.planOutcomes=report.map(({action,branch,energy,status,result:calc})=>({
            action,branch,energy:calc?.input?.energy_mev??energy,frame:calc?.input?.energy_frame,
            status,potential:calc?.omp_selection?.name,outcome:action==='fit'?opticalOutcome(calc,status):undefined,
            experiment:describeOpticalExperiment(calc,frame),
          }));
          for(const step of result.checkpoint?[]:message.plan.skipped_steps||[]){
            if(step.action==='fit')message.planOutcomes.push({action:'fit',status:'skipped',energy:step.energy,
              frame:message.plan.frame,outcome:{...opticalOutcome(null,'skipped'),
                decision:{status:'fit_skipped',reason:'no_compatible_dataset'}}});
          }
          delete message.standardProgress;
          if(job.status==='failed'&&!message.ompComparisons.length)message.planError=job.error||job.status;
          else delete message.planError;
          saveHubMessages();renderHubMessages();
          return;
        }
        message.planStatus=job.status;
        message.standardProgress={progress:job.progress,stage:job.stage};
        delete message.standardDisconnected;
        if(['failed','cancelled'].includes(job.status)){
          message.planError=job.error||job.status;
          saveHubMessages();renderHubMessages();return;
        }
      }catch(error){
        if(generation!==state.hub.generation)return;
        message.standardDisconnected=true;
        if(error.message.includes('Job is unavailable in this conversation'))unavailable++;
        if(unavailable>=3||error.message.includes('No chat session')){
          message.planError=error.message;message.planStatus='failed';
          saveHubMessages();renderHubMessages();return;
        }
      }
      saveHubMessages();
      const root=hubMessageNodes.get(message)?.node.querySelector('.hub-research-progress');
      if(root&&previous===message.planStatus&&disconnected===Boolean(message.standardDisconnected)){
        root.querySelector('progress').value=message.standardProgress?.progress||0;
        root.querySelector('[data-research-progress-text]').textContent=hubResearchProgressText(message);
      }else renderHubMessages();
      await new Promise(resolve=>setTimeout(resolve,message.standardDisconnected?2200:850));
    }
  }finally{if(cache.watching===jobId)delete cache.watching;}
}

function restoreHubResearch(){
  for(const message of state.hub.messages){
    if(!message.plan?.standard)continue;
    if(message.plan.job_id&&!message.standardVariants&&!['failed','cancelled'].includes(message.planStatus)){
      void watchHubResearch(message);
    }
  }
}

function hubPlanDatasetRows(out){
  const rows=(out.candidates||[]).filter(row=>row.dataset_key);
  return out.selected?.dataset_key&&!rows.some(row=>row.dataset_key===out.selected.dataset_key)?[out.selected,...rows]:rows;
}

function hubPlanDatasetPicker(out,{index,stepKey,editable}){
  const rows=hubPlanDatasetRows(out);
  if(!rows.length)return `<a href="https://www-nds.iaea.org/exfor/" target="_blank" rel="noopener noreferrer">
    ${esc(alphaText('Открыть базу EXFOR','Open EXFOR database'))}</a>`;
  const limitations={
    energy_tolerance:alphaText('За пределами допуска по энергии','Outside the energy tolerance'),
    observable_incompatible:alphaText('Несовместимая наблюдаемая','Incompatible observable'),
    units_incompatible:alphaText('Несовместимые единицы','Incompatible units'),
    frame_incompatible:alphaText('Несовместимая система отсчёта','Incompatible reference frame'),
    unusable_points:alphaText('Набор точек не подходит для подгонки','Point set is unsuitable for fitting'),
  };
  return `<fieldset class="hub-dataset-picker">
    ${editable?`<legend>${esc(alphaText('Набор для подгонки','Dataset for fitting'))}</legend>`:''}
    <div class="hub-dataset-view" data-dataset-step="${esc(stepKey)}">
      <ul class="hub-research-dataset hub-dataset-options">${rows.map(row=>{
        const key=esc(row.dataset_key);
        const title=[row.source==='exfor_api'?'EXFOR':'',row.source_id||row.id].filter(Boolean).join(' ')||
          alphaText('Набор измерений','Measurement dataset');
        const details=[hubResultEnergy(row.energy_mev,row.energy_frame),limitations[row.selection_issue]].filter(Boolean).join('. ');
        const choice=editable&&row.can_select?(row.dataset_key===out.selected?.dataset_key
          ?`<b>${esc(alphaText('Выбран','Selected'))}</b>`
          :`<button type="button" data-hub-action="research-dataset-choice" data-dataset-key="${key}">${esc(alphaText('Выбрать','Select'))}</button>`):'';
        return `<li><button class="hub-candidate-entry" type="button" data-hub-action="research-dataset-preview"
          data-dataset-key="${key}" aria-pressed="false"><span>${esc(title)}</span>${details?`<small>${esc(details)}</small>`:''}</button>${choice}</li>`;
      }).join('')}</ul>
      <section class="hub-dataset-inline">
        <p data-dataset-status class="muted" role="status" hidden></p>
        <div id="hubDatasetPreview${index}_${stepKey}" class="chart" data-dataset-chart hidden></div>
        <footer>
          <a data-dataset-source class="source-link" target="_blank" rel="noopener noreferrer" hidden>EXFOR ↗</a>
          <details data-dataset-points hidden><summary>${esc(alphaText('Точки и погрешности','Points and uncertainties'))}</summary>
            <div class="hub-data-table" tabindex="0"></div>
          </details>
        </footer>
      </section>
    </div>
  </fieldset>`;
}

function bindHubPlanDatasetViews(message,node){
  for(const view of node.querySelectorAll('.hub-dataset-view')){
    const details=view.closest('.hub-dataset-review');
    if(details)details.addEventListener('toggle',()=>{if(details.open)void paintHubPlanDataset(message,view);});
    if(!details||details.open)void paintHubPlanDataset(message,view);
  }
}

function clearHubPlanDatasetCharts(node){
  for(const chart of node.querySelectorAll('[data-dataset-chart]')){
    chartRenderers.delete(chart.id);
    chartExports.delete(chart.id);
  }
}

async function paintHubPlanDataset(message,view,key){
  if(!view?.isConnected)return;
  const output=message.plan.steps[Number(view.dataset.datasetStep)]?.output||{};
  const rows=hubPlanDatasetRows(output);
  const row=rows.find(item=>item.dataset_key===(key||message.standardDatasetKey))||output.selected||rows[0];
  if(!row?.dataset_key)return;
  const chart=view.querySelector('[data-dataset-chart]'),status=view.querySelector('[data-dataset-status]');
  const source=view.querySelector('[data-dataset-source]'),points=view.querySelector('[data-dataset-points]');
  if(view.dataset.previewKey===row.dataset_key&&!chart.hidden)return;
  const request=Symbol();
  const previous=hubResearchState(message);
  (previous.datasetPreviews??=new WeakMap()).set(view,request);
  view.dataset.previewKey=row.dataset_key;
  view.querySelectorAll('[data-hub-action="research-dataset-preview"]').forEach(button=>{
    button.setAttribute('aria-pressed',String(button.dataset.datasetKey===row.dataset_key));
  });
  if(key){message.standardDatasetKey=row.dataset_key;saveHubMessages();}
  status.hidden=false;
  status.textContent=tr('hub_loading');
  chart.hidden=points.hidden=true;
  chart.replaceChildren();
  chartRenderers.delete(chart.id);
  chartExports.delete(chart.id);
  const url=hubExforLink(row.source_url);
  source.hidden=!url;
  if(url)source.href=url;
  const current=()=>view.isConnected&&previous.datasetPreviews.get(view)===request;
  try{
    const frame=await getHubPlanFrame(message,row.dataset_key);
    if(!current())return;
    if(!frame.points?.length)throw new Error('Empty experimental dataset');
    chart.dataset.exportTitle=[frame.source_id||frame.id,hubResultEnergy(frame.energy_mev,frame.energy_frame)].filter(Boolean).join(', ');
    chart.setAttribute('aria-label',chart.dataset.exportTitle);
    chart.hidden=false;
    status.hidden=true;
    drawExperimentOnly(chart.id,frame);
    points.querySelector('.hub-data-table').innerHTML=`<table><thead><tr><th scope="col">θ, °</th>
      <th scope="col">${esc(frame.y_unit)}</th><th scope="col">±</th></tr></thead><tbody>${frame.points.map(point=>
        `<tr><td>${esc(fmt(point.angle_deg??point.angle))}</td><td>${esc(fmt(point.value??point.data))}</td>
          <td>${esc(fmt(pointUncertainty(point)))}</td></tr>`).join('')}</tbody></table>`;
    points.hidden=false;
  }catch(error){
    if(!current())return;
    chart.hidden=true;
    status.hidden=false;
    status.textContent=alphaText('Набор данных недоступен.','Dataset is unavailable.');
  }
}

async function chooseHubResearchDataset(message,choice){
  const fieldset=choice.closest('fieldset');
  fieldset.disabled=true;
  try{
    const updated=await updateHubResearchChoice(message,'dataset-choice',{dataset_key:choice.dataset.datasetKey});
    if(updated){
      hubMessageNodes.get(updated)?.node.querySelector('.hub-dataset-options [aria-pressed="true"]')?.focus({preventScroll:true});
    }
  }finally{fieldset.disabled=false;}
}

const researchOmpColors=['#005fcc','#b52983','#137738','#d04e00','#6033c0','#008585','#ad253b','#665800'];
const researchFitColors={before:'#556376',after:'#df152e'};

function hubResearchRecommended(rows){
  return rows.find(row=>row.kind==='fit'&&row.recommended)
    ||rows.find(row=>row.action==='fit'&&row.kind==='omp'&&row.recommended)
    ||rows.find(row=>row.recommended)
    ||rows[0];
}

function hubResearchSelected(message){
  const rows=(message.standardVariants||[]).filter(row=>row.has_curve);
  return rows.find(row=>row.id===message.standardSelection)||hubResearchRecommended(rows);
}

function hubResearchGroup(message,selected){
  if(!selected)return [];
  const rows=message.standardVariants||[];
  const available=rows.filter(row=>row.has_curve&&row.step===selected.step);
  const recommended=hubResearchRecommended(available);
  return [recommended,...available.filter(row=>row!==recommended&&(row.kind==='omp'||row===selected))];
}

function hubResearchColor(row,index){
  return row.kind==='fit'&&index===0?researchFitColors.after:researchOmpColors[index%researchOmpColors.length];
}

function hubResearchVisible(message,selected,group=hubResearchGroup(message,selected)){
  return message.standardCurves?.[selected?.step]??(group.length?[group[0].id]:[]);
}

function hubResearchProgressText(message){
  const stage={baseline:'calculate',fit:'fit',global_omp:'potential',experiment:'data'}[message.standardProgress?.stage];
  const stageName=stage?alphaText(...hubPlanNames[stage]):hubPlanStatusLabel(message.planStatus);
  return stageName+' '+Math.round(message.standardProgress?.progress||0)+'%';
}

function hubOmpScopeText(scope,measured=false){
  if(!scope?.screening_level)return '';
  const level=scope.screening_level;
  const title=[null,alphaText('В области применимости','Within declared scope'),
    alphaText('Экстраполяция','Extrapolation'),alphaText('Модель класса столкновений','Collision-class model'),
    alphaText('Пробный аналог','Trial analogue')][level];
  const axes={energy_mev:alphaText('энергия','energy'),target_a:alphaText('масса мишени','target mass'),
    target_z:alphaText('заряд мишени','target charge')};
  const values=(scope.outside||[]).map(axis=>axes[axis]).filter(Boolean);
  const ranges=[[scope.energy_range_mev,alphaText('МэВ LAB','MeV LAB')],[scope.mass_range,'A'],[scope.charge_range,'Z']]
    .filter(([range])=>Array.isArray(range)&&range.length===2&&range.every(Number.isFinite))
    .map(([range,unit])=>range.map(opticalNumber).join('–')+' '+unit);
  return [title,level===4&&scope.source_projectile?scope.source_projectile:'',
    values.length?alphaText('за пределами: ','outside: ')+values.join(', '):'',...ranges,
    level!==1?(measured?alphaText('сравнён с измерениями','compared with measurements'):
      alphaText('требуется проверка на данных','requires experimental validation')):''].filter(Boolean).join('. ');
}

function hubOmpReason(code){
  const reasons={no_eligible_omp:['Для этих условий нет доступного ОМП.','No OMP is available for these conditions.'],
    all_omp_failed:['Кривые получить не удалось.','No curves were obtained.'],
    omp_evaluation_failed:['Адаптеры не вернули пригодные параметры.','The adapters returned no usable parameters.'],
    omp_catalog_changed:['Запись стала недоступна к моменту расчёта.','The entry became unavailable before calculation.'],
    screening_limit:['Вне лимита перебора','Outside the screening limit'],source_filter:['Другой источник','Different source'],
    omp_incompatible:['Несовместимые условия','Incompatible conditions'],omp_automatic_disabled:['Автоподбор отключён','Disabled for automatic use'],
    omp_adapter_unavailable:['Адаптер недоступен','Adapter unavailable'],solver_failed:['Ошибка расчёта','Solver error']};
  return reasons[code]?alphaText(...reasons[code]):'';
}

function hubResearchHtml(message,index){
  if(!message.plan.standard)return '';
  const label=(ru,en)=>esc(alphaText(ru,en));
  const active=['queued','running'].includes(message.planStatus);
  if(active)return '<div class="hub-research-progress"><progress max="100" value="'+esc(message.standardProgress?.progress||0)+'"></progress>'+
    '<span data-research-progress-text>'+esc(hubResearchProgressText(message))+'</span>'+
    (message.standardDisconnected?'<span role="status">'+label('Восстанавливаем соединение','Reconnecting')+'</span>':'')+
    '<button type="button" data-hub-action="research-cancel">'+label('Остановить расчёт','Stop calculation')+'</button></div>';
  const rows=message.standardVariants;
  const comparisons=message.ompComparisons||[];
  if(!rows?.length&&!comparisons.length)return '';
  const baseline=(rows||[]).filter(row=>row.kind==='omp');
  const counts=comparisons.map(item=>{
    const energy=hubResultEnergy(item.energy,item.frame);
    const stage=item.action==='fit'?alphaText('ОМП для измерений','OMPs at measurement energy'):
      alphaText('Исходные ОМП','Baseline OMPs');
    const reason=item.curves===1&&item.reason==='single_omp_selected'?
      alphaText('Рассчитан один выбранный ОМП.','One explicitly selected OMP was calculated.'):
      item.curves===1&&item.reason==='only_eligible_omp'?alphaText('Доступен один пригодный ОМП.','Only one eligible OMP is available.'):
      !item.curves?hubOmpReason(item.records?'all_omp_failed':'no_eligible_omp'):'';
    const count=alphaText(`Проверено ОМП — ${item.checked}. Кривых — ${item.curves}.`,
      `OMPs checked — ${item.checked}. Curves — ${item.curves}.`);
    const reused=item.records>item.checked&&baseline.some(row=>row.step===item.step&&row.reused_calculation_from)?
      alphaText(`Записей каталога — ${item.records}.`,`Catalog entries — ${item.records}.`):'';
    return '<p class="hub-omp-count">'+esc([stage+(energy?' — '+energy: '')+'.',count,reason,reused].filter(Boolean).join(' '))+'</p>';
  }).join('');
  const failed=baseline.filter(row=>!row.has_curve);
  const failures=failed.length?'<details><summary>'+label('ОМП без кривых','OMPs without curves')+'</summary><ul>'+
    failed.map(row=>'<li>'+esc([row.name,row.failure_code==='omp_catalog_changed'?hubOmpReason(row.failure_code):
      localizedText(row.reason||'')||hubOmpReason(row.failure_code)].filter(Boolean).join('. '))+'</li>').join('')+
    '</ul></details>':'';
  if(!rows?.some(row=>row.has_curve))return '<section class="hub-research">'+counts+failures+'</section>';
  const available=rows.filter(row=>row.has_curve);
  const recommended=hubResearchRecommended(available);
  const selected=hubResearchSelected(message);
  const group=hubResearchGroup(message,selected);
  const visible=hubResearchVisible(message,selected,group);
  const stateName=status=>({
    accepted:label('Прошла проверки','Verified'),available:label('Рассчитан','Calculated'),
    failed:label('Ошибка','Failed'),rejected:label('Отклонена','Rejected'),
    baseline_retained:label('Исходная кривая лучше','Baseline retained'),
    review:label('Требует проверки','Review required'),not_verified:label('Не прошла финальную проверку','Not finalized'),
  })[status]||esc(status);
  const stats=row=>[Number.isFinite(row.chi2)?'χ²/N '+opticalNumber(row.chi2):'',row.recommended?
    row.starting_only?label('Стартовый ОМП NRV','NRV starting OMP'):label('Рекомендация NRV','NRV recommendation'):stateName(row.status)].filter(Boolean).join(' / ');
  const compactEnergy=row=>Number.isFinite(row.energy)?[opticalNumber(row.energy),alphaText('МэВ','MeV'),
    row.frame==='per_nucleon'?alphaText('на нуклон','per nucleon'):row.frame?.toUpperCase()].filter(Boolean).join(' '):'';
  const option=row=>{
    const name=hubPotentialDisplayName(row.name)||row.name;
    const text=[row.kind==='fit'&&row!==recommended?alphaText('Попытка','Attempt')+' '+row.attempt_id+' — '+name:name,
      compactEnergy(row),row.recommended?alphaText('рекомендация','recommended'):''].filter(Boolean).join(', ');
    return '<option value="'+esc(row.id)+'"'+(row.id===selected?.id?' selected':'')+'>'+esc(text)+'</option>';
  };
  const starting=baseline.find(row=>row.step===selected?.step&&row.recommended);
  const justification=starting&&ompSelectionReason(starting.selection_reason,starting.selection_usable,Number.isFinite(starting.chi2));
  const conditions=selected?[selected.action==='fit'?alphaText('Энергия измерений','Measurement energy'):
    alphaText('Запрошенная энергия','Requested energy'),hubResultEnergy(selected.energy,selected.frame)].filter(Boolean).join(' — '):'';
  return '<section class="hub-research"><div class="hub-research-head"><h4>'+label('Сохранённые варианты','Saved variants')+'</h4>'+
    (selected?'<label>'+label('Рабочий вариант','Working variant')+' <select data-research-selection>'+
      [recommended,...available.filter(row=>row!==recommended)].map(option).join('')+'</select></label>':'')+'</div>'+
    counts+(selected?'<p>'+esc(conditions)+'</p><p><strong>'+stats(selected)+'</strong>'+
      (justification?' '+esc((selected!==starting?alphaText('Исходный ОМП — ','Baseline OMP — ')+starting.name+'. ':'')+justification):'')+'</p>':'')+
    '<div class="hub-research-comparison"><div class="chart" id="hubResearchChart'+index+'"></div>'+
    '<fieldset><legend>'+label('Кривые','Curves')+'</legend>'+group.map((row,i)=>
      '<label><input type="checkbox" data-research-curve="'+esc(row.id)+'"'+(visible.includes(row.id)?' checked':'')+
      '> <i class="hub-research-swatch" aria-hidden="true" style="--curve-color:'+hubResearchColor(row,i)+'"></i>'+
      '<span>'+esc((i>0?(i+1)+'. ':'')+(hubPotentialDisplayName(row.name)||row.name))+'<small>'+
      (row.kind==='fit'?label('Подгонка','Fit')+' / ':'')+stats(row)+'</small>'+
      ([row.source,hubOmpScopeText(row.scope)].filter(Boolean).length?'<small>'+esc([row.source,hubOmpScopeText(row.scope,Number.isFinite(row.chi2))].filter(Boolean).join('. '))+'</small>':'')+
      '</span></label>').join('')+'</fieldset></div>'+failures+
    '<div data-research-parameters></div>'+
    (rows.some(row=>row.kind==='fit'&&!row.has_curve)?'<details><summary>'+label('Неудачные попытки','Failed attempts')+'</summary><ul>'+
      rows.filter(row=>row.kind==='fit'&&!row.has_curve).map(row=>'<li>'+esc(row.attempt_id+' / '+row.name+' / '+(row.reason||row.status))+'</li>').join('')+'</ul></details>':'')+
    '</section>';
}

function loadHubResearchCurve(message,id){
  const cache=hubResearchState(message).curves;
  if(!cache.has(id))cache.set(id,api(hubResearchUrl(message,{variant:id,curve_only:true})).catch(error=>{cache.delete(id);throw error;}));
  return cache.get(id);
}

async function paintHubResearch(message,node,index){
  const root=node.querySelector('.hub-research');
  const selected=hubResearchSelected(message);
  if(!root||!selected)return;
  const chart=root.querySelector('.chart');
  const group=hubResearchGroup(message,selected);
  const visible=hubResearchVisible(message,selected,group);
  const rows=group.filter(row=>visible.includes(row.id));
  try{
    const [reference,curves]=await Promise.all([loadHubResearchCurve(message,selected.id),
      Promise.all(rows.map(row=>loadHubResearchCurve(message,row.id)))]);
    if(!root.isConnected)return;
    const source=opticalSeriesForDisplay(reference);
    const series=rows.flatMap((row,i)=>{
      const saved=curves[i];
      if((saved.series.observable||'absolute')!==(reference.series.observable||'absolute')||
        !['projectile','target','energy_mev','energy_frame','solver_mode','dataset_frame_id'].every(key=>saved.input[key]===reference.input[key]))return [];
      const curve=opticalSeriesForDisplay(saved),number=group.indexOf(row);
      const color=hubResearchColor(row,number);
      if(row.kind==='omp')return [{r:curve.angles_deg,y:curve.calculated_before,label:'OMP '+(number+1),color}];
      const suffix=number?' ('+(number+1)+')':'';
      const before={r:curve.angles_deg,y:curve.calculated_before,label:alphaText('До подгонки','Before fit')+suffix,
        color:number===0?researchFitColors.before:color,dash:'5 3'};
      const after={r:curve.angles_deg,y:curve.calculated_after,label:alphaText('После подгонки','After fit')+suffix,color};
      return [before,after].filter(item=>item.y?.length);
    });
    if(source.experimental?.length)series.push({r:source.experimental_angles_deg||source.angles_deg,y:source.experimental,
      label:alphaText('Измерения','Measurements'),errors:source.experimental_uncertainty,color:'#172d29',pointsOnly:true});
    if(series.length)drawLinearSeries(chart.id,series,'θ (CM), °',opticalObservableLabel(source.observable),{logY:true,angleX:true});
    else chart.innerHTML='<div class="empty">'+esc(alphaText('Выберите кривые','Select curves'))+'</div>';
    const params=root.querySelector('[data-research-parameters]');
    if(selected.kind==='fit'&&!selected.recommended&&reference.parameters){
      params.innerHTML=fitParameterDescription(fitParameterRows({input:reference.input,
        fit:{parameters:reference.parameters,starting_parameters:reference.starting_parameters}}));
    }
  }catch(error){if(root.isConnected)chart.textContent=error.message;}
}

function selectHubResearchVariant(message,id,showCurve=false){
  const row=message.standardVariants?.find(row=>row.id===id&&row.has_curve);
  if(!row)return;
  message.standardSelection=id;
  if(showCurve){
    const visible=hubResearchVisible(message,row);
    (message.standardCurves||={})[row.step]=[...new Set([...visible,id])];
  }
  saveHubMessages();renderHubMessages();
}

function changeHubResearchControl(message,control){
  if(control.matches('[data-research-selection]'))selectHubResearchVariant(message,control.value);
  if(control.matches('[data-research-curve]')){
    const selected=hubResearchSelected(message);
    const visible=new Set(hubResearchVisible(message,selected));
    if(control.checked)visible.add(control.dataset.researchCurve);else visible.delete(control.dataset.researchCurve);
    (message.standardCurves||={})[selected.step]=[...visible];
    saveHubMessages();renderHubMessages();
    hubMessageNodes.get(message)?.node.querySelector('[data-research-curve="'+CSS.escape(control.dataset.researchCurve)+'"]')?.focus({preventScroll:true});
  }
}

async function openHubResearchCalculator(message,button){
  const selected=hubResearchSelected(message), generation=state.hub.generation;
  if(!selected)return;
  button.disabled=true;
  try{
    const {calculation,dataset}=await api(hubResearchUrl(message,{variant:selected.id}));
    if(generation!==state.hub.generation)return;
    setCurrentDatasetLocal(dataset||null,{syncSystem:false,renderCharts:false,preview:false});
    showPage('optical');state.hub.opticalRun=null;
    presentHubOpticalResult(calculation);
    updateScientificFitAvailability();
  }catch(error){if(generation===state.hub.generation)toast(error.message);}
  finally{button.disabled=false;}
}
function hubPlanOmpRows(step){
  const output=step.output||{};
  return output.options?.length?output.options:output.shortlist?.length?output.shortlist:
    output.id?[output]:[];
}

function hubOmpPreviewConditions(plan,step){
  const branch=plan.branches?.[(step.branch??1)-1]||plan;
  const [projectile,target]=step.system||[branch.projectile,branch.target];
  const energy=step.energy??step.input?.energy_mev??(branch.energies?.length===1?branch.energies[0]:null);
  const frame=step.energy!=null?branch.frame:step.input?.energy_frame||branch.frame;
  return {projectile,target,energy,frame:frame||'lab'};
}

function hubOmpPreviewParams(id,{projectile,target,energy,frame}){
  if(!/^(?:builtin|rose|ripl|ripl-analogue):[\w-]+$/.test(id||'')||!projectile||!target||
      !Number.isFinite(Number(energy))||Number(energy)<=0||!['lab','cm','per_nucleon'].includes(frame))return null;
  return new URLSearchParams({projectile,target,energy_mev:energy,energy_frame:frame});
}

function hubPlanOmpOptions(plan,step,stepKey,index,editable){
  const rows=hubPlanOmpRows(step);
  if(!rows.length)return '';
  const conditions=hubOmpPreviewConditions(plan,step);
  const canPreview=rows.some(row=>hubOmpPreviewParams(row.id,conditions));
  const list='<ul class="hub-research-dataset hub-omp-options">'+rows.map(row=>{
    const name=hubPotentialDisplayName(row.name)||row.name||row.id;
    const label='<span>'+esc(name)+'</span><small>'+esc([row.source,hubOmpScopeText(row)].filter(Boolean).join('. '))+'</small>';
    const entry=hubOmpPreviewParams(row.id,conditions)?
      '<button class="hub-candidate-entry" type="button" data-hub-action="research-omp-preview" aria-pressed="false"'+
      ' data-candidate-id="'+esc(row.id)+'">'+label+'</button>':'<div class="hub-candidate-entry">'+label+'</div>';
    const choice=editable&&row.id?(row.id===step.output.id?'<b>'+esc(alphaText('Выбран','Selected'))+'</b>':
      '<button type="button" data-hub-action="research-omp-choice" data-candidate-id="'+esc(row.id)+'">'+
      esc(alphaText('Выбрать','Select'))+'</button>'):'';
    return '<li>'+entry+choice+'</li>';
  }).join('')+'</ul>';
  return canPreview?`<div class="hub-omp-view" data-omp-step="${esc(stepKey)}">${list}
    <section class="hub-omp-inline">
      <p data-omp-status class="muted" role="status" hidden></p>
      <div id="hubOmpPreviewChart${index}" class="chart" data-omp-chart hidden></div>
      <footer>
        <span data-omp-reference class="muted"></span>
        <a data-omp-source class="source-link" target="_blank" rel="noopener noreferrer" hidden></a>
      </footer>
    </section>
  </div>`:list;
}

const hubOmpPreviewRequests=new WeakMap();
function clearHubOmpPreview(host){
  if(!host)return;
  hubOmpPreviewRequests.get(host)?.abort();
  const chartId=host.querySelector('[data-omp-chart]')?.id;
  chartRenderers.delete(chartId);
  chartExports.delete(chartId);
}

function showHubPlanOmpPreview(message,view,id){
  if(!view)return;
  const stepKey=view.dataset.ompStep;
  const plan=message.plan,step=plan?.steps?.[Number(stepKey)];
  if(step?.action!=='potential')return;
  const conditions=hubOmpPreviewConditions(plan,step);
  const choices=hubPlanOmpRows(step).filter(row=>hubOmpPreviewParams(row.id,conditions));
  const cache=hubResearchState(message);
  const picks=cache.ompPreviewPicks??=new Map();
  const selectionKey=JSON.stringify([stepKey,step.output.id]);
  const row=choices.find(row=>row.id===(id||picks.get(selectionKey)))||
    choices.find(row=>row.id===step.output.id)||choices[0];
  if(!row)return;
  picks.set(selectionKey,row.id);
  view.querySelectorAll('[data-hub-action="research-omp-preview"]').forEach(button=>{
    button.setAttribute('aria-pressed',String(button.dataset.candidateId===row.id));
  });
  void paintHubOmpPreview(view.querySelector('.hub-omp-inline'),row,conditions);
}

async function paintHubOmpPreview(host,row,conditions){
  const params=hubOmpPreviewParams(row.id,conditions);
  if(!params)return;
  clearHubOmpPreview(host);
  const controller=new AbortController();
  hubOmpPreviewRequests.set(host,controller);
  const part=name=>host.querySelector('[data-omp-'+name+']');
  const chart=part('chart'),status=part('status'),source=part('source'),reference=part('reference');
  const showSource=entry=>{
    if(!entry.reference_url?.startsWith('https://'))return;
    source.href=entry.reference_url;
    source.textContent=entry.reference_kind==='catalog'?'RIPL-4 ↗':alphaText('Публикация ↗','Publication ↗');
    source.hidden=false;
  };
  reference.textContent=row.reference||'';
  source.hidden=chart.hidden=true;
  showSource(row);
  chart.replaceChildren();
  status.hidden=false;
  status.textContent=tr('hub_loading');
  const current=()=>!controller.signal.aborted&&host.isConnected;
  try{
    const data=await api('/global-omp/evaluate/'+encodeURIComponent(row.id)+'?'+params,{signal:controller.signal});
    if(!current())return;
    const candidate=data.candidate||{};
    reference.textContent=candidate.reference||row.reference||'';
    showSource(candidate);
    if(!data.preview?.r_fm?.length)throw new Error('Empty potential preview');
    chart.dataset.exportTitle=hubPotentialDisplayName(row.name||candidate.name)||row.id;
    chart.setAttribute('aria-label',chart.dataset.exportTitle);
    chart.hidden=false;
    status.hidden=true;
    drawPotentialPreview(chart.id,data.preview);
  }catch(error){
    if(current()){
      status.textContent=alphaText('График потенциала недоступен.','Potential graph is unavailable.');
      chart.hidden=true;
    }
  }
}
