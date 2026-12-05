/* Scientific presentation and interaction. No numerical solver is called here. */
function scientificLabel(value){
  const sup={'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹'};
  return String(value??'').replace(/\b([A-Z][a-z]?)-(\d{1,3})\b/g,(_,s,a)=>[...a].map(c=>sup[c]).join('')+s)
    .replace(/\b(\d{1,3})([A-Z][a-z]?)\b/g,(_,a,s)=>[...a].map(c=>sup[c]).join('')+s)
    .replace(/β[−-]/g,'β⁻').replace(/β\+/g,'β⁺').replace(/T½/g,'T₁/₂')
    .replace(/\bV0\b/g,'V₀').replace(/\br0\b/g,'r₀').replace(/\bR0\b/g,'R₀')
    .replace(/(\d+(?:\/\d+)?)([+-])(?=$|[\s·,;)])/g,(_,j,p)=>j+(p==='+'?'⁺':'⁻'));
}
function formatScientificText(root=document.body){
  if(!root)return;
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);const changes=[];
  while(walker.nextNode()){
    const node=walker.currentNode;
    if(node.parentElement?.closest('script,style,textarea,input,pre,code,[contenteditable],.toast,.hub-nuclide-panel'))continue;
    const value=scientificLabel(node.nodeValue);if(value!==node.nodeValue)changes.push([node,value]);
  }
  changes.forEach(([node,value])=>node.nodeValue=value);
}

// One resize/keyboard/zoom implementation shared by scientific SVGs.
let scientificRefreshPending=false;
const scientificResize=new ResizeObserver(entries=>{
  for(const {target,contentRect} of entries){
    const size=`${Math.round(contentRect.width)}:${Math.round(contentRect.height)}`;
    if(contentRect.width<20||contentRect.height<20){delete target.dataset.renderSize;continue;}
    if(target.dataset.renderSize===size)continue;
    target.dataset.renderSize=size;
    const render=chartRenderers.get(target.id);
    if(render)requestAnimationFrame(()=>{if(target.isConnected&&target.clientWidth>0)render(target.id)});
  }
});
function zoomScientificChart(root,factor){
  const svg=root?.querySelector('svg');if(!svg)return;
  const base=(svg.dataset.originalViewBox||svg.getAttribute('viewBox')||'').split(/[ ,]+/).map(Number);
  if(base.length!==4||base.some(v=>!Number.isFinite(v)))return;
  svg.dataset.originalViewBox=base.join(' ');
  const current=svg.viewBox.baseVal,scale=Math.min(30,Math.max(.5,base[2]/current.width*factor));
  const width=base[2]/scale,height=base[3]/scale;
  svg.setAttribute('viewBox',`${current.x+(current.width-width)/2} ${current.y+(current.height-height)/2} ${width} ${height}`);
}
function refreshScientificCharts(){
  scientificRefreshPending=false;
  document.querySelectorAll('.chart').forEach(root=>{
    if(!root.dataset.scientificBound){
      root.dataset.scientificBound='1';root.tabIndex=0;root.setAttribute('aria-label',chartTitle(root.id));
      scientificResize.observe(root);
      root.addEventListener('keydown',e=>{
        if(e.key==='Enter'&&root.id!=='chartModalContent'){e.preventDefault();root.click()}
        if(e.key==='+'||e.key==='='){e.preventDefault();zoomScientificChart(root,1.25)}
        if(e.key==='-'){e.preventDefault();zoomScientificChart(root,.8)}
        if(e.key==='0')resetScientificChart(root);
      });
      root.addEventListener('wheel',e=>{
        if(!e.ctrlKey&&root.id!=='chartModalContent')return;
        e.preventDefault();zoomScientificChart(root,e.deltaY<0?1.15:1/1.15);
      },{passive:false});
      let drag=null;
      root.addEventListener('pointerdown',e=>{
        if(e.target.closest('button')||e.button!==0)return;
        const svg=root.querySelector('svg');if(!svg)return;
        drag={x:e.clientX,y:e.clientY,v:[svg.viewBox.baseVal.x,svg.viewBox.baseVal.y],moved:false};
      });
      root.addEventListener('pointermove',e=>{
        if(!drag||!(e.buttons&1))return;
        const svg=root.querySelector('svg'),box=root.getBoundingClientRect();if(!svg||!box.width)return;
        const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.abs(dx)+Math.abs(dy)>5)drag.moved=true;
        const v=svg.viewBox.baseVal;svg.setAttribute('viewBox',`${drag.v[0]-dx*v.width/box.width} ${drag.v[1]-dy*v.height/box.height} ${v.width} ${v.height}`);
      });
      root.addEventListener('click',e=>{if(drag?.moved){e.stopImmediatePropagation();e.preventDefault()}drag=null},true);
    }
    const svg=root.querySelector('svg');
    if(svg&&!svg.dataset.originalViewBox)svg.dataset.originalViewBox=svg.getAttribute('viewBox');
  });
  bindChartExpansion();formatScientificText();
  if(document.querySelector('#hub.page.active')&&$('hubStage')?.classList.contains('active')){
    document.querySelector('#tabs [data-page="hub"]')?.classList.remove('active');
  }
}
function resetScientificChart(root){const svg=root?.querySelector('svg');if(svg?.dataset.originalViewBox)svg.setAttribute('viewBox',svg.dataset.originalViewBox)}
function scheduleScientificRefresh(){if(scientificRefreshPending)return;scientificRefreshPending=true;requestAnimationFrame(refreshScientificCharts)}

const scientificCrossSection=drawCrossSection;
drawCrossSection=function(id,angles,experiment,errors,before,after,options={}){
  let omitted=0;
  const clean=(xs,ys)=>{
    if(!ys?.length)return {xs:[],ys:[],indices:[]};
    if(xs.length!==ys.length){omitted+=ys.length;return {xs:[],ys:[],indices:[]}}
    const pairs=xs.map((x,i)=>[x,ys[i],i]).filter(([x,y])=>{
      const valid=x!==null&&y!==null&&Number.isFinite(Number(x))&&Number.isFinite(Number(y))&&Number(y)>0;
      if(!valid)omitted++;return valid;
    });return {xs:pairs.map(p=>p[0]),ys:pairs.map(p=>p[1]),indices:pairs.map(p=>p[2])};
  };
  const originalAngles=angles||[],a=clean(originalAngles,before),b=clean(originalAngles,after);
  // Preserve independent theory/experiment coordinates; invalid theory samples
  // become gaps, never interpolated or replaced by experimental samples.
  const theoryIndices=originalAngles.map((x,i)=>({x,i})).filter(p=>p.x!==null&&Number.isFinite(Number(p.x)));
  const safeSeries=ys=>ys?.length===originalAngles.length?theoryIndices.map(({i})=>Number.isFinite(Number(ys[i]))&&ys[i]!==null&&Number(ys[i])>0?ys[i]:null):[];
  const expXs=options.experimentalAngles||originalAngles,ex=clean(expXs,experiment);
  const duplicates=xs=>{const finite=xs.filter(x=>x!==null&&Number.isFinite(Number(x))).map(Number);return finite.length-new Set(finite).size};
  const duplicateCount=duplicates(originalAngles)+(experiment?.length?duplicates(expXs):0);
  const expErrors=ex.indices.map(i=>errors?.[i]??null);
  scientificCrossSection(id,theoryIndices.map(p=>p.x),ex.ys,expErrors,safeSeries(before),safeSeries(after),{...options,experimentalAngles:ex.xs});
  if(omitted){const warning=document.createElement('span');warning.className='chart-warning';warning.textContent=`${omitted} invalid, mismatched or nonpositive log-scale samples excluded from display. Original calculation retained.`;$(id)?.append(warning)}
  if(duplicateCount){
    const warning=document.createElement('span');warning.className='chart-warning';warning.textContent=`${duplicateCount} duplicate coordinates: markers may overlap; CSV uses one row per original sample.`;$(id)?.append(warning);
    const rows=[];for(const [name,xs,ys,es] of [['experimental',expXs,experiment,errors],['calculated_before',originalAngles,before,[]],['calculated_after',originalAngles,after,[]]])(ys||[]).forEach((y,i)=>rows.push([name,xs[i],y,es?.[i]??'']));
    registerChartExport(id,{title:chartTitle(id),columns:['series','theta_deg',options.yLabel||'value','uncertainty'],rows});
  }
  scheduleScientificRefresh();
};

const scientificPayload=opticalPayload;
opticalPayload=function(fit){
  const required=['wsEnergy','v0','r0','a0','w0','imagR0','imagA','surfaceV0','surfaceW0','surfaceRealR0','surfaceRealA','surfaceImagR0','surfaceImagA','rmax','radialStep','lcut','lmax','angleMin','angleMax','angleStep','fitSteps','fitStop'];
  for(const id of required){
    if(!Number.isFinite(num(id))){$(id)?.focus();throw new Error(`${$(id)?.closest('label')?.textContent.trim()||id}: enter a finite number`)}
  }
  for(const id of ['wsEnergy','rmax','radialStep','angleStep'])if(num(id)<=0)throw new Error(`${id}: value must be greater than zero`);
  return scientificPayload(fit);
};
const scientificTitle=chartTitle;
chartTitle=function(id){
  if(id==='chartModalContent')return scientificTitle(id);
  let context='';
  if(id.startsWith('alpha'))context=state.alphaDecay.last?.process||'';
  else if(id.startsWith('beta'))context=state.betaDecay.last?.nucleus?.notation||'';
  else if(id==='ompComparisonChart'&&$(id)?.dataset.exportTitle)return $(id).dataset.exportTitle;
  else if(id==='experimentChart'&&state.currentExperiment){const frame=state.currentExperiment;context=`${datasetSystem(frame)} · ${frame.energy_mev} MeV · ${frame.angle_frame} · ${frame.source_id||frame.id}`}
  else if(/^hubDataset\d+_\d+$/.test(id)){
    const indices=id.match(/\d+/g),frame=hubDatasets(state.hub.messages[Number(indices[0])])[Number(indices[1])];
    context=frame?`${datasetSystem(frame)} · ${frame.energy_mev} MeV · ${frame.angle_frame} · ${frame.source_id}`:'';
  }else{
    const input=id.startsWith('autofit')?state.autofitTrials[state.selectedAutofitTrial]?.calculation?.input:(id==='opticalPotentialChart'&&state.potentialChartMode==='preview'?null:state.opticalResult?.input);
    context=input?`${input.projectile} + ${input.target} · ${input.energy_mev} MeV · ${input.energy_frame}`:`${val('wsProjectile')} + ${val('wsTarget')} · ${val('wsEnergy')} MeV · ${val('wsEnergyFrame')}`;
  }
  return scientificLabel(`${scientificTitle(id)} · ${context}`);
};

// Exact coordinates and source arrays are retained in the exported table.
drawLinearSeries=function(id,series,xLabel,yLabel,options={}){
  const target=$(id);if(!target)return;
  if(id!=='chartModalContent')chartRenderers.set(id,next=>drawLinearSeries(next,series,xLabel,yLabel,options));
  let invalid=0;const visible=[];
  for(const s of series){
    if(!Array.isArray(s.r)||!Array.isArray(s.y)||s.r.length!==s.y.length){invalid++;continue}
    const points=s.r.map((x,i)=>[x,s.y[i],i]);const valid=points.filter(([x,y])=>x!==null&&y!==null&&Number.isFinite(Number(x))&&Number.isFinite(Number(y))&&(!options.logY||Number(y)>0));
    invalid+=points.length-valid.length;if(valid.length)visible.push({...s,points,valid});
  }
  const xs=[...new Set(visible.flatMap(s=>s.valid.map(p=>Number(p[0]))))].sort((a,b)=>a-b);
  const maps=visible.map(s=>new Map(s.points));
  const errorMaps=visible.map(s=>new Map(s.points.map(([x,y,i])=>[x,s.errors?.[i]])));
  registerChartExport(id,{title:scientificLabel(chartTitle(id)),columns:[xLabel,...visible.flatMap(s=>s.errors?[s.label+' ['+yLabel+']','δ '+s.label+' ['+yLabel+']']:[s.label+' ['+yLabel+']'])],rows:xs.map(x=>[x,...maps.flatMap((m,i)=>visible[i].errors?[m.get(x)??'',errorMaps[i].get(x)??'']:[m.get(x)??''])])});
  if(!visible.length){target.innerHTML=`<div class="empty">${esc(tr('no_data'))}${invalid?' — coordinate arrays missing or inconsistent':''}</div>`;return}
  const {root,w,h,m,font}=svgBase(id),ys=visible.flatMap(s=>s.valid.flatMap(([x,y,i])=>{
    const error=reportedUncertainty(s.errors?.[i]);if(!Number.isFinite(error)||!Number.isFinite(Number(y)+error))return [Number(y)];
    return [Number(y),Number(y)+error,...(!options.logY||Number(y)-error>0?[Number(y)-error]:[])];
  }));
  let lo=Math.min(...xs),hi=Math.max(...xs);if(lo===hi){lo-=.5;hi+=.5}
  const xFormat=options.optical?(v=>opticalNumber(v,options.radiusX?3:2)):tickLabel;
  const yFormat=options.optical?opticalNumber:tickLabel;
  const ticks=options.xTicks||axisTicks(lo,hi,{target:6,angle:Boolean(options.angleX)}),xmin=Math.min(lo,ticks[0]),xmax=Math.max(hi,ticks.at(-1));
  const ordinate=y=>options.logY?Math.log10(Number(y)):Number(y);
  const ymin0=Math.min(...ys.map(ordinate)),ymax0=Math.max(...ys.map(ordinate)),step=niceTickStep(ymax0-ymin0,5);
  const ymin=Math.floor(ymin0/step)*step,ymax=Math.max(ymin+step,Math.ceil(ymax0/step)*step);
  const cols=Math.max(1,Math.floor((w-m.l-m.r)/150)),legendRows=Math.ceil(visible.length/cols),top=m.t+legendRows*20,bottom=h-m.b;
  const X=x=>m.l+(Number(x)-xmin)/(xmax-xmin)*(w-m.l-m.r),Y=y=>top+(ymax-ordinate(y))/(ymax-ymin)*(bottom-top),YT=y=>top+(ymax-y)/(ymax-ymin)*(bottom-top);
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img"><title>${esc(scientificLabel(chartTitle(id)))}</title><rect width="100%" height="100%" fill="white"/>`;
  ticks.forEach(x=>svg+=`<line x1="${X(x)}" y1="${top}" x2="${X(x)}" y2="${bottom}" stroke="#e3e8e5"/><text x="${X(x)}" y="${h-20}" text-anchor="middle" font-size="${font.tick}">${xFormat(x)}</text>`);
  for(let y=ymin;y<=ymax+step*.001;y+=step)svg+=`<line x1="${m.l}" y1="${YT(y)}" x2="${w-m.r}" y2="${YT(y)}" stroke="#e3e8e5"/><text x="${m.l-8}" y="${YT(y)+4}" text-anchor="end" font-size="${font.tick}">${options.logY?yFormat(10**y):yFormat(y)}</text>`;
  visible.forEach((s,index)=>{
    let path='',pen=false;for(const [x,y] of s.points){if(x===null||y===null||!Number.isFinite(Number(x))||!Number.isFinite(Number(y))||(options.logY&&Number(y)<=0)){pen=false;continue}path+=`${pen?'L':'M'}${X(x)} ${Y(y)} `;pen=true}
    if(!s.pointsOnly)svg+=`<path d="${path}" fill="none" stroke="${s.color}" stroke-width="2" ${s.dash?`stroke-dasharray="${s.dash}"`:''}><title>${esc(s.label)}</title></path>`;
    s.valid.forEach(([x,y,index])=>{
      const error=reportedUncertainty(s.errors?.[index]);
      svg+=uncertaintyBarSvg(X(x),Number(y),error,Y,options.logY?10**ymin:-Infinity,s.color);
      const caption=s.pointsOnly||s.errors?uncertaintyCaption(error):"";
      svg+=`<circle cx="${X(x)}" cy="${Y(y)}" r="3" fill="${s.pointsOnly?s.color:'transparent'}"><title>${esc(s.label)}: ${esc(xLabel)} = ${options.optical?xFormat(x):x}; ${esc(yLabel)} = ${options.optical?yFormat(y):fmt(y)}${esc(caption)}</title></circle>`;
    });
    const lx=m.l+(index%cols)*150,ly=m.t+Math.floor(index/cols)*20;
    const symbol=s.pointsOnly?`<circle cx="${lx+10}" cy="${ly}" r="3" fill="${s.color}"/>`:
      `<line x1="${lx}" x2="${lx+20}" y1="${ly}" y2="${ly}" stroke="${s.color}" ${s.dash?`stroke-dasharray="${s.dash}"`:''}/>`;
    svg+=symbol+`<text x="${lx+25}" y="${ly+4}" font-size="${font.legend}">${esc(scientificLabel(s.label))}</text>`;
  });
  svg+=`<text x="${(m.l+w-m.r)/2}" y="${h-4}" text-anchor="middle" font-size="${font.axis}">${esc(xLabel)}</text><text transform="translate(16 ${(top+bottom)/2}) rotate(-90)" text-anchor="middle" font-size="${font.axis}">${esc(yLabel)}</text></svg>`;
  root.innerHTML=svg+(invalid?`<span class="chart-warning">${invalid} invalid/mismatched entries excluded from display; original result retained.</span>`:'');
  scheduleScientificRefresh();
};

const scientificAlphaRender=renderAlphaDecayResult;
renderAlphaDecayResult=function(data){
  scientificAlphaRender(data);
  document.querySelectorAll('#alphaResult .alpha-stat em').forEach(e=>{e.title=e.textContent});
  ['alphaPotentialCanvas','alphaHalfCanvas'].forEach(id=>{
    const old=$(id);if(!old)return;const root=document.createElement('div');root.id=id;root.className='chart decay-chart';old.replaceWith(root);
  });
  const scheme=document.querySelector('#alphaResult .alpha-scheme');
  if(scheme){scheme.classList.add('chart');scheme.id='alphaSchemeChart'}
  const parameters=document.querySelector('#alphaResult .alpha-two .alpha-panel:last-child');
  if(parameters){const details=document.createElement('details');details.className='alpha-panel';details.innerHTML='<summary>Potential / channel parameters</summary>';parameters.querySelector('h3')?.remove();while(parameters.firstChild)details.append(parameters.firstChild);parameters.replaceWith(details)}
  drawAlphaPotential(data);drawAlphaHalfLife(data);scheduleScientificRefresh();
};
drawAlphaPotential=function(data,target='alphaPotentialCanvas'){
  const p=data.potential_profile||{},allX=p.r_fm||[],allY=p.Veff_WKB_MeV||p.Veff_MeV||[],inner=data.wkb?.r1_fm||0;
  const indices=allX.map((x,i)=>i).filter(i=>state.alphaRadialFull||allX[i]>=inner),xs=indices.map(i=>allX[i]),ys=indices.map(i=>allY[i]);
  const low=Math.min(...ys),high=Math.max(...ys);
  const series=[{r:xs,y:ys,label:'V_eff WKB',color:palette.deep},{r:xs,y:xs.map(()=>p.Q_MeV),label:'Qα',color:palette.green,dash:'5 3'}];
  for(const [label,r] of [['r₁',data.wkb?.r1_fm],['r₂',p.r2_fm],['r₃',p.r3_fm]])if(Number.isFinite(r)&&r>0)series.push({r:[r,r],y:[low,high],label:`${label} = ${r.toPrecision(4)} fm`,color:'#9ca68f',dash:'3 3'});
  drawLinearSeries(target,series,'r, fm','V_eff, MeV');
  registerChartExport(target,{title:chartTitle(target),columns:['r, fm','V_eff WKB, MeV','V_eff Numerov matching, MeV','log10 |ψ|²','Qα, MeV'],rows:allX.map((x,i)=>[x,allY[i],p.Veff_MeV?.[i],p.wave_log10?.[i],p.Q_MeV])});
  if(target!=='chartModalContent')chartRenderers.set(target,next=>drawAlphaPotential(data,next));
  if(target!=='alphaPotentialCanvas')return;
  if(inner>0&&!$('alphaRadialFull')){
    const label=document.createElement('label');label.className='check alpha-note';label.innerHTML='<input id="alphaRadialFull" type="checkbox"> Full radial profile (including inner centrifugal singularity)';
    const note=document.createElement('p');note.className='alpha-note';note.textContent=`Default view r ≥ r₁ = ${inner.toPrecision(5)} fm: the physical well and barrier. CSV retains the full original profile.`;
    $('alphaPotentialCanvas')?.before(label,note);$('alphaRadialFull').checked=Boolean(state.alphaRadialFull);$('alphaRadialFull').onchange=()=>{state.alphaRadialFull=$('alphaRadialFull').checked;drawAlphaPotential(data)};
  }
  document.querySelector('#alphaPotentialCanvas')?.closest('.alpha-panel')?.querySelector('.alpha-legend')?.remove();
  if(Array.isArray(p.wave_log10)&&p.wave_log10.length===allX.length){
    let root=$('alphaWaveChart');if(!root){root=document.createElement('div');root.id='alphaWaveChart';root.className='chart decay-chart';$('alphaPotentialCanvas')?.parentElement.after(root)}
    drawLinearSeries('alphaWaveChart',[{r:allX,y:p.wave_log10,label:'Numerov log₁₀ |ψ|²',color:palette.green}],'r, fm','log₁₀ |ψ|²');
  }
};
alphaSchemeHtml=function(data){
  const rows=[...(data.lines||[])].sort((a,b)=>b.E_level_keV-a.E_level_keV);if(!rows.length)return '<div class="muted">No allowed transitions</div>';
  const h=Math.max(350,rows.length*30+140),max=Math.max(...rows.map(r=>r.E_level_keV),1),Y=e=>h-65-e/max*(h-165);
  let last=75;
  const body=rows.map(row=>{const y=Y(row.E_level_keV),labelY=Math.max(last+28,y);last=labelY;
    return `<path d="M140 55 L440 ${y}" stroke="#276152" opacity=".45" fill="none"/><line x1="430" y1="${y}" x2="510" y2="${y}" stroke="#0D3A35"/><path d="M510 ${y} L550 ${labelY}" stroke="#a3afa7" fill="none"/><text x="560" y="${labelY}" font-size="14">E*=${row.E_level_keV} keV · Jπ=${esc(row.jpi||'unknown')}${row.spin_assumed?' (assumed)':''} · l=${row.L} · ${row.intensity_pct.toPrecision(4)}%</text>`;
  }).join('');
  return `<div class="alpha-scheme"><svg viewBox="0 0 1100 ${Math.max(h,last+50)}" role="img"><text x="25" y="35" font-size="22">${esc(scientificLabel(data.nucleus.notation))}</text><text x="25" y="58" font-size="15">${esc(data.spin_parity?.parent||'—')}</text>${body}<text x="430" y="${Math.max(h,last+45)-10}" font-size="22">${esc(scientificLabel(data.daughter.notation))}</text></svg></div>`;
};
alphaLinesTable=function(data){
  const rows=data.lines||[];
  return `<div class="alpha-table-wrap"><table class="alpha-table"><thead><tr><th>E*, keV</th><th>Jπ</th><th>Allowed l</th><th>l used</th><th>Qᵢ, keV</th><th>Eα lab, keV</th><th>Theory I, %</th></tr></thead><tbody>${rows.map(row=>`<tr><td>${row.E_level_keV}</td><td>${esc(row.jpi||'—')}${row.spin_assumed?' (assumed)':''}</td><td>${esc((row.allowed_l||[]).join(', '))}</td><td>${row.L}</td><td>${alphaFmt(row.E_cm_keV,4)}</td><td>${alphaFmt(row.E_lab_keV,4)}</td><td>${alphaSci(row.intensity_pct,3)}</td></tr>`).join('')}</tbody></table></div>${data.exp_lines_keV?.length?`<p class="alpha-note">Experimental Eα, keV: ${data.exp_lines_keV.join(', ')}</p>`:''}`;
};
drawAlphaHalfLife=function(data){
  const c=data.half_life_curve||{},ys=c.log10_years||{},unit=$('alphaUnits')?.value||'auto',display=unit==='auto'?'y':unit;
  const shift=Math.log10(31557000/({s:1,min:60,h:3600,d:86400,y:31557000}[display]));
  const series=[['wkb','WKB',palette.deep],['vs_2','Viola–Seaborg [1,2]',palette.green],['vs_3','Viola–Seaborg [1,3]','#8b6756'],['sob','Sobiczewski','#6371a0']].filter(([key])=>ys[key]?.length).map(([key,label,color])=>({r:c.q_mev,y:ys[key].map(v=>v===null?null:Number(v)+shift),label,color}));
  drawLinearSeries('alphaHalfCanvas',series,'Qα, MeV',`log₁₀(T₁/₂ / ${display})`);
};
const scientificBetaRender=renderBetaResult;
renderBetaResult=function(data){
  scientificBetaRender(data);
  document.querySelectorAll('#betaSchemes .beta-scheme').forEach((root,index)=>{
    const channel=Object.keys(data.channels)[index],rows=data.transitions.filter(r=>r.channel===channel);
    if(!rows.length){root.className='beta-channel-note';root.querySelector('svg')?.remove();const message=document.createElement('p');message.className='muted';message.textContent=data.channels[channel]?.available?'No evaluated daughter levels available.':'This channel is energetically closed or lacks evaluated masses.';root.append(message);return}
    root.classList.add('chart');root.id='betaSchemeChart'+index;
    const svg=root.querySelector('svg');if(svg){const content=root.innerHTML;chartRenderers.set(root.id,next=>{const dest=$(next);if(dest)dest.innerHTML=content})}
  });
  const limits=document.querySelector('#betaResult > .alpha-panel:last-child');
  if(limits){const details=document.createElement('details');details.className='alpha-panel';const title=limits.querySelector('h3');details.innerHTML=`<summary>${esc(title?.textContent||'Model limitations')}</summary>`;title?.remove();while(limits.firstChild)details.append(limits.firstChild);limits.replaceWith(details)}
  scheduleScientificRefresh();
};

function opticalFitTrial(result){
  return {trial_kind:result.fit?'fit':'baseline',candidate_id:'Manual',calculation:result,
    starting_parameters:result.requested_input||result.input,selected_parameters:result.fit?.selected_parameters||result.input?.fit_parameters||[],
    before_quality:result.quality_before,after_quality:result.quality_after,comparison:{accepted:result.fit?.accepted,reason:result.fit?.message}};
}
const scientificOpticalRender=renderOpticalResult;
renderOpticalResult=function(result){
  const input=result.input||{},context=JSON.stringify([input.projectile,input.target,input.energy_mev,input.energy_frame,input.dataset_frame_id]);
  const hubRun=state.hub.opticalRun;
  if(hubRun?.results.includes(result))state.autofitTrials=hubRun.trials;
  else if(state.ompComparisonRun?.result===result)state.autofitTrials=state.ompComparisonRun.trials;
  else if(state.comparisonContext!==context)state.autofitTrials=[];
  state.comparisonContext=context;
  state.ompComparisonResult=result;
  scientificOpticalRender(result);
  if(state.staleOpticalResult!==result)$('opticalStale')?.remove();
  else{
    if($('opticalStale'))$('opticalStale').textContent=alphaText('Параметры изменены; показан предыдущий результат. Нажмите Calculate.','Parameters changed; previous result shown. Click Calculate.');
    state.potentialChartMode='preview';schedulePotentialPreview();
  }
  if(!state.autofitTrials.some(t=>t.calculation===result))state.autofitTrials=[...state.autofitTrials,opticalFitTrial(result)].slice(-24);
  document.querySelectorAll('[onclick="openAutofitDetails()"]').forEach(b=>b.disabled=!state.autofitTrials.length);
  renderHubOpticalTabs(result);
  refreshOmpCurvesButton();
  scheduleScientificRefresh();
};
function ompComparisonTrials(result){
  const active=result?.input;
  if(!active)return [];
  const hubRun=state.hub.opticalRun;
  const source=hubRun?.results.includes(result)?hubRun.trials:
    state.ompComparisonRun?.result===result?state.ompComparisonRun.trials:[...(result.omp_trials||[]),...(result.adaptive_fit_trials||[])];
  const byPotential=new Map();
  const context=['projectile','target','energy_mev','energy_frame'];
  const observable=result.series?.observable||'absolute';
  for(const trial of [...source,{calculation:result}]){
    const calc=trial.calculation;
    if(result.external_result){
      if(trial.trial_kind!=='baseline'||!calc?.external_result||trial.error||
        !context.every(key=>calc.input?.[key]===active[key]))continue;
      byPotential.set(trial.candidate_id,trial);
      continue;
    }
    if(!calc?.series?.calculated_before?.length||trial.error||!context.every(key=>calc.input?.[key]===active[key])||
      (calc.series.observable||'absolute')!==observable)continue;
    const omp=trial.omp_selection||calc.omp_selection||trial.candidate;
    const id=omp?.candidate_id||trial.candidate_id||omp?.name;
    if(!id)continue;
    const present=byPotential.get(id);
    if(!present||calc===result||(!present.calculation.series.calculated_after?.length&&calc.series.calculated_after?.length)){
      byPotential.set(id,{...trial,omp_selection:omp,candidate_id:id});
    }
  }
  return [...byPotential.values()];
}
function refreshOmpCurvesButton(){
  const button=$('ompCurvesButton');
  button.textContent=alphaText('Кривые ОМП','OMP curves');
  button.hidden=ompComparisonTrials(state.ompComparisonResult).length<2;
}
function openOmpComparison(){
  const result=state.ompComparisonResult;
  const trials=ompComparisonTrials(result);
  const includeFit=Boolean(result?.fit);
  if(trials.length<2)return toast(tr('no_trials'));
  let modal=$('ompComparisonModal');
  if(!modal){modal=document.createElement('div');modal.id='ompComparisonModal';modal.className='modal hidden';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-labelledby','ompComparisonTitle');modal.innerHTML='<div class="modal-card wide"><div class="panel-head"><h2 id="ompComparisonTitle"></h2><button class="icon" aria-label="Close comparison" onclick="closeModal(\'ompComparisonModal\')">×</button></div><div class="chart" id="ompComparisonChart"></div><div id="ompComparisonSources"></div></div>';document.body.append(modal);modal.addEventListener('click',e=>{if(e.target===modal)closeModal(modal.id)})}
  modal.querySelector('h2').textContent=alphaText('Кривые ОМП','OMP curves');
  modal.querySelector('button').setAttribute('aria-label',alphaText('Закрыть','Close'));
  modal.classList.remove('hidden');
  const colors=['#0D3A35','#276152','#927344','#656f9c','#9b559e','#558d87'],series=[],rows=[];
  const first=trials[0].calculation,spec=first.series?.observable||'absolute';
  const external=Boolean(result.external_result), normalized=external&&Boolean(result.series?.experimental?.length);
  const formLabel=value=>({volume:alphaText('Объём','Volume'),surface:alphaText('Поверхность','Surface'),superposition:tr('superposition')}[value]||value);
  $('ompComparisonChart').dataset.exportTitle=scientificLabel(`OMP comparison: ${first.input?.projectile} + ${first.input?.target}, ${first.input?.energy_mev} MeV (${first.input?.energy_frame})`);
  for(const [index,trial] of trials.entries()){
    const calc=trial.calculation;
    const name=trial.omp_selection?.name||trial.candidate?.name||trial.candidate_id||'Manual';
    if(external){
      if(normalized&&!trial.comparison_curve)continue;
      const curve=normalized?trial.comparison_curve:calc.series;
      series.push({r:curve.angles,y:curve.calculated,label:name,color:colors[index%colors.length]});
      rows.push([name,trial.quality?.available?opticalNumber(trial.quality.chi2):'—']);
      continue;
    }
    const s=opticalSeriesForDisplay(calc);if((calc.series?.observable||'absolute')!==spec)continue;
    series.push({r:s.angles_deg,y:s.calculated_before,label:alphaText(`Исходная ${index+1}`,`Baseline ${index+1}`),color:colors[index%colors.length],dash:'5 3'});
    if(includeFit&&s.calculated_after?.length)series.push({r:s.angles_deg,y:s.calculated_after,label:alphaText(`Подгонка ${index+1}`,`Fit ${index+1}`),color:colors[index%colors.length]});
    rows.push([index+1,name,formLabel(calc.input?.real_form),formLabel(calc.input?.imaginary_form),typeof calc.fit?.accepted==='boolean'?tr(calc.fit.accepted?'yes':'no'):'—']);
  }
  const s=external?result.series:opticalSeriesForDisplay(result);
  if(s.experimental?.length)series.push({r:external?s.experimental_angles:s.experimental_angles_deg||s.angles_deg,y:s.experimental,errors:s.experimental_uncertainty,label:alphaText('Измерения','Measurements'),pointsOnly:true,color:palette.deep});
  const conditions=[scientificLabel([result.input.projectile,result.input.target].join(' + ')),hubResultEnergy(result.input.energy_mev,result.input.energy_frame)].filter(Boolean).join(', ');
  const headings=external?[alphaText('Кандидат','Candidate'),'χ²']:['№',alphaText('ОМП','OMP'),'V','W',alphaText('Фит принят','Fit accepted')];
  $('ompComparisonSources').innerHTML=`<p>${esc(conditions)}</p><table><thead><tr>${headings.map(label=>`<th>${esc(label)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(value=>`<td>${esc(value??'—')}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
  requestAnimationFrame(()=>drawLinearSeries('ompComparisonChart',series,external?s.angle_label:'θ (CM), °',
    external?s.value_label:opticalObservableLabel(spec),{logY:true,angleX:!external||normalized||result.external_result.angle.unit==='deg'}));
}

function updateScientificFitAvailability(){
  const selected=selectedDatasetForCalculation(),busy=Boolean(state.opticalSubmitting||state.managedAgentSubmitting||state.activeOpticalJob);
  const legacy=!selectedCalculator()&&$('fitEngine')?.value==='nrv_legacy';
  const incompatible=legacy&&$('solverMode')?.value!=='nrv_original';
  const external=Boolean(selectedCalculator()), available=state.calculatorReadiness;
  for(const id of ['fitEngine','legacyFitSteps','legacyFitAccuracy']){
    const control=$(id);
    if(control)control.disabled=busy;
  }
  $('aiFitControls')?.classList.toggle('hidden',legacy);
  $('legacyFitControls')?.classList.toggle('hidden',!legacy);
  const reason=incompatible?tr('legacy_fit_incompatible'):!selected?tr('no_fit_data'):!selectedFitParams().length?'Select at least one fitting parameter':busy?tr('workflow_running'):'';
  document.querySelectorAll('[onclick="runOptical(true)"]').forEach(b=>{b.disabled=Boolean(reason);b.title=reason});
  document.querySelectorAll('[onclick="runOptical(false)"]').forEach(b=>b.disabled=busy);
  document.querySelectorAll('[onclick="runOMPWorkflow(false)"]').forEach(b=>{
    b.disabled=busy||external&&!available?.compare;
    b.title=external?available?.compare_reason||'':'';
  });
  document.querySelectorAll('[onclick="runOMPWorkflow(true)"]').forEach(b=>{
    b.disabled=busy||incompatible||external&&!available?.fit;
    b.title=incompatible?tr('legacy_fit_incompatible'):external?available?.fit_reason||'':'';
  });
  let hint=$('fitAvailability');if(!hint){hint=document.createElement('div');hint.id='fitAvailability';hint.className='muted';document.querySelector('.fit-panel .toolbar.vertical')?.before(hint)}
  if(hint)hint.textContent=reason;
}
const scientificSelectTrial=selectAutofitTrial;
selectAutofitTrial=function(index){
  scientificSelectTrial(index);const fit=state.autofitTrials[index]?.calculation?.fit;
  if(fit){const details=document.createElement('details');details.innerHTML=`<summary>Fit status / solver metadata</summary><pre>${esc(JSON.stringify(fit,null,2))}</pre>`;$('autofitTrialDetail')?.append(details)}
  scheduleScientificRefresh();
};
document.getElementById('optical')?.addEventListener('input',e=>{
  if(!e.target.matches('input:not([type=file]),select'))return;
  state.opticalInputRevision=(state.opticalInputRevision||0)+1;
  if(state.opticalResult){
    state.staleOpticalResult=state.opticalResult;
    let note=$('opticalStale');if(!note){note=document.createElement('div');note.id='opticalStale';note.className='result-stale';document.querySelector('#opticalCrossChart')?.before(note)}
    note.textContent=alphaText('Параметры изменены; показан предыдущий результат. Нажмите Calculate.','Parameters changed; previous result shown. Click Calculate.');
  }
  window.syncOpticalDiagnostics?.();
  updateScientificFitAvailability();
});
for(const id of ['fitEngine','solverMode']) document.getElementById(id)?.addEventListener('change',updateScientificFitAvailability);
document.getElementById('wsDataset')?.addEventListener('change',()=>{state.opticalInputRevision=(state.opticalInputRevision||0)+1;updateScientificFitAvailability()});
document.addEventListener('click',()=>requestAnimationFrame(updateScientificFitAvailability));
const scientificRenderAlphaSection=renderAlphaDecaySection;
renderAlphaDecaySection=function(notation){
  state.alphaRadialFull=false;
  scientificRenderAlphaSection(notation);
  const toolbar=document.querySelector('.alpha-toolbar');if(!toolbar)return;
  const advanced=document.createElement('details');advanced.className='alpha-advanced';advanced.innerHTML=`<summary>${alphaText('Дополнительные параметры','Advanced parameters')}</summary><div class="alpha-toolbar"></div>`;
  const destination=advanced.querySelector('div');['alphaAuto','alphaV0','alphaR0','alphaA','alphaI','alphaP','alphaL'].forEach(id=>{const field=$(id)?.closest('.alpha-field');if(field)destination.append(field)});
  toolbar.append(advanced);
  toolbar.addEventListener('input',e=>{
    if(e.target.id==='alphaUnits')return;
    state.alphaDecay.controller?.abort();state.alphaDecay.sequence++;state.alphaDecay.running=false;$('alphaRun').disabled=false;
    if(state.alphaDecay.last){let note=$('alphaStale');if(!note){note=document.createElement('div');note.id='alphaStale';note.className='result-stale';$('alphaResult').prepend(note)}note.textContent=alphaText('Параметры изменены — требуется новый расчёт.','Parameters changed — calculate again.');}
  });
};

const scientificCloseModal=closeModal;
closeModal=function(id){scientificCloseModal(id);if(id==='chartModal')state.chartFocusOrigin?.focus()};
document.addEventListener('click',e=>{const chart=e.target.closest('.chart');if(chart&&chart.id!=='chartModalContent')state.chartFocusOrigin=chart},true);
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  const visible=[...document.querySelectorAll('.modal:not(.hidden)')];if(visible.length)closeModal(visible.at(-1).id);
},true);
document.querySelectorAll('.modal').forEach(modal=>{
  modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');
  modal.addEventListener('click',e=>{if(e.target===modal)closeModal(modal.id)});
});
const chartHead=document.querySelector('#chartModal .panel-head');
if(chartHead){
  const bar=document.createElement('div');bar.className='toolbar tight chart-tools';
  for(const [label,handler] of [['+',()=>zoomScientificChart($('chartModalContent'),1.3)],['−',()=>zoomScientificChart($('chartModalContent'),1/1.3)],['Reset',()=>resetScientificChart($('chartModalContent'))],['SVG',()=>{state.activeChartExportId='chartModalContent';exportActiveChartSvg()}],['PNG',()=>{state.activeChartExportId='chartModalContent';exportActiveChartPng()}]]){
    const button=document.createElement('button');button.type='button';button.textContent=label;button.setAttribute('aria-label',label==='+'?'Zoom in':label==='−'?'Zoom out':label);button.onclick=handler;bar.append(button);
  }chartHead.append(bar);
}
const observer=new MutationObserver(records=>{
  if(records.some(record=>!record.target.closest?.('.hub-nuclide-panel')))scheduleScientificRefresh();
});observer.observe(document.body,{childList:true,subtree:true});
scheduleScientificRefresh();
const scientificShowPage=showPage;
showPage=function(id){
  if(document.querySelector('#optical.page.active')&&id!=='optical'){
    state.opticalInputRevision=(state.opticalInputRevision||0)+1;
    if(state.activeOpticalJob)cancelOpticalJob();
  }
  scientificShowPage(id);
  if(id==='optical'&&$('opticalCrossChart').dataset.redrawOnShow){
    requestAnimationFrame(()=>{
      if($('opticalCrossChart').dataset.redrawOnShow)chartRenderers.get('opticalCrossChart')?.('opticalCrossChart');
    });
  }
  if(id!=='hub'){document.getElementById('nrvAlphaNavButton')?.classList.remove('active');document.getElementById('nrvBetaNavButton')?.classList.remove('active')}
};
const fitNote=document.querySelector('.fit-panel > p');
if(fitNote){const box=document.createElement('details');box.className='fit-method-note';box.innerHTML='<summary>Method / constraints</summary>';fitNote.before(box);box.append(fitNote)}
const fitAdvanced=document.createElement('details');fitAdvanced.id='fitAdvanced';fitAdvanced.innerHTML='<summary>Advanced fitting parameters</summary><div class="form-row"></div>';
for(const id of ['fitSteps','fitStop','fitDrift']){const label=$(id)?.closest('label');if(label)fitAdvanced.querySelector('div').append(label)}
document.querySelector('.fit-panel .toolbar.vertical')?.before(fitAdvanced);
const integrationDefaults=document.querySelector('.parameter-panel [onclick="applyIntegrationDefaults()"]');
document.querySelector('.parameter-panel details')?.querySelector('summary')?.after(integrationDefaults);
const resultParameters=document.createElement('section');resultParameters.id='opticalResultParameters';
for(const id of ['legacyResultTable','parameterComparison']){const element=$(id);if(element)resultParameters.append(element)}
document.querySelector('.elastic-layout')?.append(resultParameters);
