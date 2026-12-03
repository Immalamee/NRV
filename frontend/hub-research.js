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
  try{
    while(generation===state.hub.generation&&message.plan.job_id===jobId){
      const previous=message.planStatus;
      const disconnected=Boolean(message.standardDisconnected);
      try{
        const job=await api(hubResearchUrl(message));
        if(generation!==state.hub.generation)return;
        if(job.status==='completed'){
          const result=await api(hubResearchUrl(message,{summary:false}));
          if(generation!==state.hub.generation||message.plan.job_id!==jobId)return;
          message.standardVariants=result.variants;
          message.planStatus=result.partial?'partial':result.checkpoint==='baseline'?'review_baseline':'completed';
          message.planStepResults=result.report.map(({action,branch,energy,status})=>({action,branch,energy,status}));
          const dataset=hubPlanDataset(message.plan);
          const frame=dataset?await getHubPlanFrame(message,dataset.dataset_key).catch(()=>null):null;
          if(generation!==state.hub.generation)return;
          message.planOutcomes=result.report.map(({action,branch,energy,status,result:calc})=>({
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
          delete message.planError;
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
        if(error.message.includes('Job is unavailable in this conversation')||error.message.includes('No chat session')){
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
    if(message.standardDatasetKey)void showHubResearchDataset(message,message.standardDatasetKey).catch(()=>{});
  }
}

async function showHubResearchDataset(message,key){
  const generation=state.hub.generation;
  const cache=hubResearchState(message), planId=message.plan.id, preview=Symbol();
  cache.preview=preview;
  const frame=await getHubPlanFrame(message,key);
  if(generation!==state.hub.generation||message.plan.id!==planId||cache.preview!==preview)return;
  cache.frame=frame;
  message.standardDatasetKey=key;
  const entry=hubMessageNodes.get(message);
  if(entry)entry.signature=null;
  saveHubMessages();renderHubMessages();
}

async function chooseHubResearchDataset(message,choice){
  const fieldset=choice.closest('fieldset');
  const previous=hubPlanDataset(message.plan)?.dataset_key;
  fieldset.disabled=true;
  try{
    const updated=await updateHubResearchChoice(message,'dataset-choice',{dataset_key:choice.dataset.datasetKey});
    if(updated){
      hubMessageNodes.get(updated)?.node.querySelector('.hub-dataset-choice input:checked')?.focus({preventScroll:true});
    }else if(fieldset.isConnected){
      for(const radio of fieldset.querySelectorAll('input[type="radio"]')){
        radio.checked=radio.dataset.datasetKey===previous&&!radio.disabled;
      }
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

function hubResearchHtml(message,index){
  if(!message.plan.standard)return '';
  const label=(ru,en)=>esc(alphaText(ru,en));
  const active=['queued','running'].includes(message.planStatus);
  if(active)return '<div class="hub-research-progress"><progress max="100" value="'+esc(message.standardProgress?.progress||0)+'"></progress>'+
    '<span data-research-progress-text>'+esc(hubResearchProgressText(message))+'</span>'+
    (message.standardDisconnected?'<span role="status">'+label('Восстанавливаем соединение','Reconnecting')+'</span>':'')+
    '<button type="button" data-hub-action="research-cancel">'+label('Остановить расчёт','Stop calculation')+'</button></div>';
  const rows=message.standardVariants;
  if(!rows?.length)return '';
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
  const stats=row=>[Number.isFinite(row.chi2)?'χ²/N '+opticalNumber(row.chi2):'',row.recommended?label('Рекомендация','Recommended'):stateName(row.status)].filter(Boolean).join(' / ');
  const compactEnergy=row=>Number.isFinite(row.energy)?[opticalNumber(row.energy),alphaText('МэВ','MeV'),
    row.frame==='per_nucleon'?alphaText('на нуклон','per nucleon'):row.frame?.toUpperCase()].filter(Boolean).join(' '):'';
  const option=row=>{
    const name=hubPotentialDisplayName(row.name)||row.name;
    const text=[row.kind==='fit'&&row!==recommended?alphaText('Попытка','Attempt')+' '+row.attempt_id+' — '+name:name,
      compactEnergy(row),row.recommended?alphaText('рекомендация','recommended'):''].filter(Boolean).join(', ');
    return '<option value="'+esc(row.id)+'"'+(row.id===selected?.id?' selected':'')+'>'+esc(text)+'</option>';
  };
  const justification=selected&&ompSelectionReason(selected.selection_reason,selected.selection_usable,Number.isFinite(selected.chi2));
  const conditions=selected?[selected.action==='fit'?alphaText('Энергия измерений','Measurement energy'):
    alphaText('Запрошенная энергия','Requested energy'),hubResultEnergy(selected.energy,selected.frame)].filter(Boolean).join(' — '):'';
  return '<section class="hub-research"><div class="hub-research-head"><h4>'+label('Сохранённые варианты','Saved variants')+'</h4>'+
    (selected?'<label>'+label('Рабочий вариант','Working variant')+' <select data-research-selection>'+
      [recommended,...available.filter(row=>row!==recommended)].map(option).join('')+'</select></label>':'')+'</div>'+
    (selected?'<p>'+esc(conditions)+'</p><p><strong>'+stats(selected)+'</strong>'+
      (justification||(!selected.recommended&&selected.reason)?' '+esc(justification||localizedText(selected.reason)):'')+'</p>':'')+
    '<div class="hub-research-comparison"><div class="chart" id="hubResearchChart'+index+'"></div>'+
    '<fieldset><legend>'+label('Кривые','Curves')+'</legend>'+group.map((row,i)=>
      '<label><input type="checkbox" data-research-curve="'+esc(row.id)+'"'+(visible.includes(row.id)?' checked':'')+
      '> <i class="hub-research-swatch" aria-hidden="true" style="--curve-color:'+hubResearchColor(row,i)+'"></i>'+
      '<span>'+esc((i>0?(i+1)+'. ':'')+(hubPotentialDisplayName(row.name)||row.name))+'<small>'+
      (row.kind==='fit'?label('Подгонка','Fit')+' / ':'')+stats(row)+'</small></span></label>').join('')+'</fieldset></div>'+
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
        !['projectile','target','energy_mev','energy_frame'].every(key=>saved.input[key]===reference.input[key]))return [];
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
