/* Optical-model presentation only. Move the original controls, preserving their
   values, listeners, API bindings, result renderers and job lifecycle. */
(() => {
  'use strict';
  const root=document.getElementById('optical');
  if(!root||root.dataset.esTemplate)return;
  root.dataset.esTemplate='1';
  const nodes=new Map([...root.querySelectorAll('[id]')].map(node=>[node.id,node]));
  const find=selector=>root.querySelector(selector);
  const keep={
    files:find('.workspace-file-actions'),file:nodes.get('workspaceFile'),
    omp:find('.elastic-omp-actions'),calculate:find('.elastic-calculate'),
    defaults:find('[onclick="applyIntegrationDefaults()"]'),
    presets:find('.preset-buttons'),fitActions:find('.fit-panel .toolbar.vertical'),
    fitOptions:find('.fit-options'),method:find('.fit-method-note'),
    detail:find('.result-details-button'),charts:find('.optical-top'),
    fitPanel:find('.fit-panel'),parameterPanel:find('.parameter-panel'),
    context:find('.elastic-context'),hint:nodes.get('workspaceHint')
  };
  const el=(tag,cls,html='')=>{const n=document.createElement(tag);n.className=cls;n.innerHTML=html;return n};
  const russian={
    Projectile:'Частица',Target:'Мишень','Energy, MeV':'Энергия, МэВ',Frame:'Система',Auto:'Авто',Dataset:'Набор данных',Form:'Форма',
    'Real form':'Действительная часть','Absorptive form':'Поглощающая часть',
    'Integration parameters':'Параметры интегрирования','Initial angle, °':'Начальный угол, °',
    'Max. angle, °':'Макс. угол, °','Angle step, °':'Шаг по углу, °',
    'Partial waves':'Парциальные волны','R<sub>max</sub>, fm':'R<sub>max</sub>, фм','Radial step, fm':'Шаг по r, фм',
    'Maximal number<br>of fit steps':'Максимальное число<br>шагов подгонки','Stop Δχ²/χ²<br><small>fraction</small>':'Остановка Δχ²/χ²<br><small>доля</small>',
    'Fit settings':'Настройки подгонки','Fitted parameters':'Варьируемые параметры','Real part of Optical Potential':'Действительная часть потенциала',
    'Imaginary part of Optical Potential':'Мнимая часть потенциала','Spin-Orbital Interaction':'Спин-орбитальное взаимодействие',
    'Coulomb Interaction':'Кулоновское взаимодействие','Folding potential':'Фолдинг-потенциал',
    'More controls':'Дополнительные команды','Solver':'Решатель',
    'Parameter drift ≤ (fraction)':'Дрейф параметров ≤ (доля)','Folding — unavailable':'Folding — недоступен',Fit:'Подбор','Auto Fit details':'Детали подбора'
  };
  const mark=(node,text)=>{node.dataset.esEn=text;node.innerHTML=state.lang==='ru'?(russian[text]||text):text;return node};
  const translateLabels=()=>root.querySelectorAll('[data-es-en]').forEach(node=>{const text=node.dataset.esEn,value=state.lang==='ru'?(russian[text]||text):text;if(node.innerHTML!==value)node.innerHTML=value});
  const append=(parent,...children)=>{for(const child of children)if(child)parent.append(child);return parent};
  const heading=(title,key)=>{const n=el('h2','',`<span${key?` data-i18n="${key}"`:''}></span>`);mark(n.firstElementChild,title);return n};
  const panel=(cls,title,key)=>{const n=el('section','panel '+cls);if(title)n.append(heading(title,key));return n};
  const field=(id,title,tip='')=>{
    const n=el('label','es-field',`<span>${title}</span>`),control=nodes.get(id);
    if(!control)throw new Error('Missing existing optical control: '+id);
    mark(n.firstElementChild,title);n.htmlFor=id;if(tip)n.title=tip;n.append(control);return n;
  };
  const output=(id,title,tip)=>{
    const label=el('label','es-field',`<span>${title}</span><output id="${id}">—</output>`);
    mark(label.firstElementChild,title);label.htmlFor=id;label.title=tip;return label;
  };
  const unavailable=(title,tip,checkbox=false)=>{
    const n=el('div',checkbox?'es-fit-option es-unavailable':'es-field es-unavailable');
    n.title=tip;n.innerHTML=checkbox?`<span>${title}</span><span role="img" aria-label="Unavailable" class="es-disabled-check"></span>`:`<span>${title}</span><output aria-disabled="true">—</output>`;
    return n;
  };

  const layout=el('div','es-layout elastic-layout');
  const left=el('div','es-left'),middle=el('div','es-middle');
  const top=el('div','es-top-info'),reaction=panel('es-reaction-panel'),dataset=panel('es-dataset-panel');
  const reactionGrid=el('div','es-reaction');
  append(reactionGrid,
    field('wsProjectile','Projectile'),field('wsTarget','Target'),field('wsEnergy','Energy, MeV'),
    field('projectileRadiusR0','r₀, fm','Projectile reduced radius'),field('targetRadiusR0','r₀, fm','Target reduced radius'),field('wsEnergyFrame','Frame'),
    field('projectileRadiusR','R, fm','Projectile radius; existing NRV geometry readout'),field('targetRadiusR','R, fm','Target radius; existing NRV geometry readout'));
  // Keep the existing isotope chooser commands next to the corresponding field.
  for(const [id,party] of [['wsProjectile','projectile'],['wsTarget','target']]){
    const button=find(`[onclick="openNuclideChooser('${party}')"]`);
    if(button){nodes.get(id).parentElement.classList.add('es-isotope-field');nodes.get(id).parentElement.append(button)}
  }
  reaction.append(reactionGrid);
  const datasetRow=el('div','es-dataset-row');
  append(datasetRow,field('wsDataset','Dataset'),find('[onclick="clearWorkspaceDataset()"]'));
  dataset.append(datasetRow);
  const datasetColumn=el('div','es-dataset-column');
  const solverPanel=panel('es-solver-panel');
  const solverSecondary=el('div','es-solver-secondary');
  append(solverSecondary,nodes.get('yourSolver'),nodes.get('yourSolverStatus'));
  append(solverPanel,field('solverMode','Solver'),solverSecondary);
  append(datasetColumn,dataset,solverPanel);
  append(top,reaction,datasetColumn);left.append(top);

  const forms=el('div','es-form-pair');
  for(const real of [true,false]){
    const p=panel('es-form-panel',real?'Real form':'Absorptive form',real?'real_form':'imag_form');
    const head=el('div','es-form-head');
    const formField=field(real?'realForm':'imagForm','Form');
    const unsupported=document.createElement('option');unsupported.disabled=true;unsupported.value='es-unavailable-folding';mark(unsupported,'Folding — unavailable');unsupported.title='The existing optical engine does not support folding';nodes.get(real?'realForm':'imagForm').append(unsupported);
    append(head,formField,
      output(real?'esRealR0':'esImagR0','r₀, fm','Readout of the volume r₀ parameter below; not an independent input'),
      output(real?'esRealR':'esImagR','R, fm',real?'Volume radius from the matching calculation result; — when unavailable':'No separate absorptive radius is returned by the existing result contract'));
    const grid=el('div','es-potential-fields');
    const defs=real?[
      ['v0','V₀<sup>vol</sup>, MeV'],['surfaceV0','V₀<sup>sur</sup>, MeV'],['coulombR0','r₀<sup>coul</sup>, fm'],
      ['r0','r₀<sup>vol</sup>, fm'],['surfaceRealR0','r₀<sup>sur</sup>, fm'],
      ['a0','a<sup>vol</sup>, fm'],['surfaceRealA','a<sup>sur</sup>, fm']
    ]:[
      ['w0','W₀<sup>vol</sup>, MeV'],['surfaceW0','W₀<sup>sur</sup>, MeV'],
      ['imagR0','r₀<sup>vol</sup>, fm'],['surfaceImagR0','r₀<sup>sur</sup>, fm'],
      ['imagA','a<sup>vol</sup>, fm'],['surfaceImagA','a<sup>sur</sup>, fm']
    ];
    // One Coulomb input in NRV. The template's second copy is an explicit readout.
    const fields=defs.map(([id,title])=>field(id,title));
    if(!real)fields.splice(2,0,output('esImagCoulomb','r₀<sup>coul</sup>, fm','Shared Coulomb parameter; edit it in Real form'));
    fields.splice(5,0,unavailable('N','Folding normalization is not supported by the existing engine'));
    append(grid,...fields);
    const states=el('div','es-component-states');
    append(states,nodes.get(real?'stateRealVolume':'stateImagVolume'),nodes.get(real?'stateRealSurface':'stateImagSurface'));
    append(p,head,grid,states);forms.append(p);
  }
  // This panel retains the existing class used by the interface's selectors.
  keep.parameterPanel.replaceChildren(forms);left.append(keep.parameterPanel);

  const spinOrbit=panel('es-spin-orbit');
  const spinHeader=el('div','es-spin-header');
  const spinFields=el('div','es-compact-params');
  append(spinFields,field('soV0','V₀, MeV'),field('soW0','W₀, MeV'),field('soR0','r₀, fm'),field('soA','a, fm'));
  const spin=el('div','es-spin');
  const spinSelect=nodes.get('projectileSpin');
  spinSelect.hidden=true;
  const spinChoices=el('div','es-spin-choices');
  spinChoices.setAttribute('role','group');
  for(const [value,label] of [['','Auto'],['0','0'],['0.5','1/2']]){
    const button=el('button','small',label);
    button.type='button';
    button.dataset.spinValue=value;
    if(!value)mark(button,'Auto');
    button.addEventListener('click',()=>{
      if(spinSelect.value===value)return;
      spinSelect.value=value;
      for(const type of ['input','change'])spinSelect.dispatchEvent(new Event(type,{bubbles:true}));
    });
    spinChoices.append(button);
  }
  append(spin,spinSelect,spinChoices);
  append(spinHeader,heading('Spin-Orbital Interaction'),spin);
  append(spinOrbit,spinHeader,spinFields);
  const integration=panel('es-integration','Integration parameters','integration'),integrationGrid=el('div','es-integration-grid');
  append(integrationGrid,field('angleMin','Initial angle, °'),field('angleMax','Max. angle, °'),field('angleStep','Angle step, °'),
    field('lcut','L<sub>cut</sub>'),field('lmax','L<sub>max</sub>'),output('esPartialWaves','Partial waves','Actual count from the matching solver result'),
    field('rmax','R<sub>max</sub>, fm'),field('radialStep','Radial step, fm'));
  const integrationFooter=el('div','es-integration-footer');append(integrationFooter,keep.defaults);append(integration,integrationGrid,integrationFooter);
  append(left,spinOrbit,integration);

  const extra=el('details','es-extras panel','<summary>More controls</summary>');
  mark(extra.firstElementChild,'More controls');
  const extraBody=el('div','es-extra-body');
  const autoGrid=nodes.get('autoIntegrationGrid').closest('label');
  append(extraBody,keep.files,keep.file,nodes.get('fitEngine').closest('label'),nodes.get('sourceMode').closest('label'),autoGrid,keep.presets,keep.method,keep.context,keep.hint);
  extra.append(extraBody);

  const actions=panel('es-actions'),controls=el('div','es-top-controls');
  append(controls,keep.omp,keep.calculate);actions.append(controls);
  // Existing progress widget, stage text and percentages are moved intact.
  actions.append(nodes.get('agentProgress'));middle.append(actions);
  const cancel=el('button','small es-cancel');cancel.type='button';cancel.hidden=true;cancel.setAttribute('onclick','cancelOpticalJob()');actions.append(cancel);
  const fit=keep.fitPanel,fitHeader=el('div','es-fit-heading');
  append(fitHeader,heading('Fitted parameters','fitted_parameters'),nodes.get('fitCount'));
  const fittingControls=el('div','es-fit-numbers');
  append(fittingControls,field('fitSteps','Maximal number<br>of fit steps'),field('fitStop','Stop Δχ²/χ²<br><small>fraction</small>'));
  const driftControls=el('div','es-fit-drift');
  append(driftControls,nodes.get('fitLimitDrift').closest('label'),field('fitDrift','Parameter drift ≤ (fraction)'));
  const legacyControls=el('div','es-fit-numbers');
  legacyControls.id='legacyFitControls';
  for(const id of ['legacyFitSteps','legacyFitAccuracy']){
    const label=nodes.get(id).closest('label');
    label.classList.add('es-field');
    legacyControls.append(label);
  }
  fittingControls.id='aiFitControls';
  const fitFooter=el('div','es-fit-footer');
  mark(keep.fitActions.querySelector('[onclick="runOptical(true)"]'),'Fit');
  mark(keep.fitActions.querySelector('[onclick="openAutofitDetails()"]'),'Auto Fit details');
  append(fitFooter,nodes.get('fitAvailability'),keep.fitActions);
  const fitSettings=el('section','es-fit-settings');
  append(fitSettings,heading('Fit settings'),fittingControls,legacyControls,driftControls,keep.fitOptions);
  fit.replaceChildren();append(fit,fitHeader,nodes.get('fitChecks'),fitSettings,fitFooter);middle.append(fit);
  const charts=keep.charts;charts.classList.add('es-chart-col');
  for(const card of charts.children)card.classList.add('es-chart-card');
  const results=panel('es-results');
  results.id='opticalResults';
  append(results,nodes.get('opticalSummary'),nodes.get('opticalResultParameters'));
  if(keep.detail)nodes.get('opticalResultParameters').append(keep.detail);
  append(layout,left,middle,charts,results,extra);
  // The old wrappers are now empty; every operational control is already in layout.
  root.replaceChildren(layout,nodes.get('solverComparisonPanel'));

  const numericFields=[...layout.querySelectorAll('input[type="number"]')].map(input=>{
    const wrapper=el('span','es-number-field');
    const display=el('span','es-number-preview');
    display.setAttribute('aria-hidden','true');
    input.before(wrapper);
    wrapper.append(input,display);
    return {input,display};
  });
  const radiusInputs=new Set(['projectileRadiusR0','targetRadiusR0','r0','imagR0','surfaceRealR0',
    'surfaceImagR0','coulombR0','soR0','rmax']);

  const shortFitLabels={
    v0:'Depth of Real Vol.',surface_v0:'Depth of Real Surf.',r0:'Radius of Real Vol.',surface_real_r0:'Radius of Real Surf.',a:'Diffus. of Real Vol.',surface_real_a:'Diffus. of Real Surf.',
    w0:'Depth of Imag. Vol.',surface_w0:'Depth of Imag. Surf.',imag_r0:'Radius of Imag. Vol.',surface_imag_r0:'Radius of Imag. Surf.',imag_a:'Diffus. of Imag. Vol.',surface_imag_a:'Diffus. of Imag. Surf.',
    spin_orbit_v0:'Real part',spin_orbit_w0:'Imaginary part',spin_orbit_real_r0:'Radius',spin_orbit_real_a:'Diffuseness',coulomb_r0:'Radius of the Coulomb Potential'
  };
  const shortFitRussian={
    v0:'Глубина объёмной',surface_v0:'Глубина поверхностной',r0:'Радиус объёмной',surface_real_r0:'Радиус поверхностной',a:'Диффузность объёмной',surface_real_a:'Диффузность поверхностной',
    w0:'Глубина объёмной',surface_w0:'Глубина поверхностной',imag_r0:'Радиус объёмной',surface_imag_r0:'Радиус поверхностной',imag_a:'Диффузность объёмной',surface_imag_a:'Диффузность поверхностной',
    spin_orbit_v0:'Действительная часть',spin_orbit_w0:'Мнимая часть',spin_orbit_real_r0:'Радиус',spin_orbit_real_a:'Диффузность',coulomb_r0:'Кулоновский радиус'
  };
  function arrangeFitChecks(){
    const target=nodes.get('fitChecks');
    const labels=new Map([...target.querySelectorAll('input')].map(input=>[input.value,input.closest('label')]));
    const groups=[
      ['Real part of Optical Potential',['v0','surface_v0','r0','surface_real_r0','a','surface_real_a']],
      ['Imaginary part of Optical Potential',['w0','surface_w0','imag_r0','surface_imag_r0','imag_a','surface_imag_a']],
      ['Spin-Orbital Interaction',['spin_orbit_v0','spin_orbit_w0','spin_orbit_real_r0','spin_orbit_real_a']],
      ['Coulomb Interaction',['coulomb_r0']]
    ];
    const fragment=document.createDocumentFragment();
    for(const [title,keys] of groups){
      const section=el('section','es-fit-section'+(keys.length===1?' es-fit-inline':''));
      section.append(mark(el('h3',''),title));const grid=el('div','es-fit-grid');
      // Keep canonical DOM order: selectedFitParams() uses that order for the
      // unchanged API/optimizer. CSS positions the surface column visually.
      for(const [key] of FIT_PARAMS.filter(([key])=>keys.includes(key))){const label=labels.get(key);if(!label)continue;label.className='es-fit-option';const span=label.querySelector('span');
        const position=keys.indexOf(key);label.style.gridRow=String(Math.floor(position/2)+1);label.style.gridColumn=String(position%2+1);
        label.title=span.textContent;span.textContent=(state.lang==='ru'?shortFitRussian[key]:shortFitLabels[key])||span.textContent;
        grid.append(label);
      }
      section.append(grid);fragment.append(section);
    }
    const folding=el('section','es-fit-section es-fit-inline');folding.append(mark(el('h3',''),'Folding potential'));
    const grid=el('div','es-fit-grid');append(grid,unavailable('N<sub>Re</sub>','Folding fit is not supported by the current engine',true),unavailable('N<sub>Im</sub>','Folding fit is not supported by the current engine',true));folding.append(grid);fragment.append(folding);
    target.replaceChildren(fragment);
  }
  const originalRenderFitChecks=renderFitChecks;
  renderFitChecks=function(...args){const result=originalRenderFitChecks.apply(this,args);arrangeFitChecks();return result};
  arrangeFitChecks();

  function refreshReadouts(){
    const spinLabel=state.lang==='ru'?'Спин':'Spin';
    spinChoices.setAttribute('aria-label',spinLabel);
    for(const button of spinChoices.children)button.setAttribute('aria-pressed',String(button.dataset.spinValue===spinSelect.value));
    for(const {input,display} of numericFields){
      const formatted=input.value ? opticalNumber(input.valueAsNumber,radiusInputs.has(input.id)?3:2) : '';
      if(display.dataset.value!==formatted)display.dataset.value=formatted;
    }
    const set=(id,value,digits=2)=>{
      const n=document.getElementById(id),display=opticalNumber(value,digits);
      if(n&&n.textContent!==display)n.textContent=display;
    };
    set('esRealR0',nodes.get('r0').value,3);
    set('esImagR0',nodes.get('imagR0').value,3);
    set('esImagCoulomb',nodes.get('coulombR0').value,3);
    const result=state.opticalResult,input=result?.input;
    const matching=input&&String(input.projectile)===nodes.get('wsProjectile').value&&String(input.target)===nodes.get('wsTarget').value&&Number(input.energy_mev)===Number(nodes.get('wsEnergy').value)&&input.energy_frame===nodes.get('wsEnergyFrame').value&&Number(input.r0)===Number(nodes.get('r0').value);
    set('esRealR',matching?result.potential?.radius_fm:undefined,3);
    set('esPartialWaves',matching?result.solver_meta?.s_matrix_diagnostics?.partial_waves:undefined);
    cancel.hidden=!state.activeOpticalJob;const cancelLabel=tr('cancel_run');if(cancel.textContent!==cancelLabel)cancel.textContent=cancelLabel;
    const selector=nodes.get('wsDataset');selector.title=selector.selectedOptions[0]?.textContent||'';
  }
  for(const event of ['input','change','focusout','optical-parameters-updated']){
    root.addEventListener(event,refreshReadouts);
  }
  // Observe rendered summaries/options; this does not alter requests or results.
  let refreshPending=false;
  new MutationObserver(()=>{if(!refreshPending){refreshPending=true;requestAnimationFrame(()=>{refreshPending=false;refreshReadouts()})}}).observe(root,{childList:true,subtree:true});
  refreshReadouts();
  new MutationObserver(()=>{
    translateLabels();
    refreshReadouts();
  }).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  translateLabels();

  updateScientificFitAvailability();
  scheduleScientificRefresh();
})();
