/* NRV Knowledge Graph — deterministic, provenance-bearing projection of NRV records. */
(function(root){
"use strict";
const GROUPS={
 publication:{label:"Publications",color:"#B4C4EF",outline:"#657BAE",center:[-447,-235,-40],radius:154},
 article:{label:"Article extractions",color:"#EFB7AD",outline:"#AA6C62",center:[-435,4,90],radius:147},
 frame:{label:"Knowledge frames",color:"#CDBDEB",outline:"#8B72B4",center:[-411,235,-50],radius:143},
 rule:{label:"Rules",color:"#E6B7D6",outline:"#A36E96",center:[-96,255,40],radius:136},
 model:{label:"Model cards",color:"#A5D9C1",outline:"#548E72",center:[-72,-241,25],radius:150},
 reaction:{label:"Reaction systems",color:"#F3D990",outline:"#A3843F",center:[38,28,55],radius:99},
 dataset:{label:"Datasets",color:"#A8D4EF",outline:"#5185AA",center:[256,160,95],radius:101},
 nuclide:{label:"Nuclides",color:"#98D1D1",outline:"#4C8588",center:[239,-207,-30],radius:113},
 potential:{label:"Optical potentials",color:"#EDC3A0",outline:"#AF7B53",center:[468,14,-45],radius:164},
 source:{label:"Data sources",color:"#B7C2C7",outline:"#677780",center:[36,-78,-140],radius:74},
 parameter:{label:"Potential components",color:"#CFDCA1",outline:"#7C8C4B",center:[465,252,25],radius:48},
 run:{label:"Research runs",color:"#C0B5D9",outline:"#786691",center:[253,320,85],radius:65},
};
const SOURCE={
 kb:"https://github.com/Immalamee/NRV/blob/DEV/docs/data-sources.md",
 exfor:"https://www-nds.iaea.org/exfor/",
 ripl:"https://github.com/IAEA-NDS/RIPL-4",
 ensdf:"https://www.nndc.bnl.gov/ensdf/",
 repo:"https://github.com/Immalamee/NRV/tree/DEV"
};
const ELEMENTS="n H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split(" ");
const arr=x=>Array.isArray(x)?x:[], obj=x=>x&&typeof x==="object"&&!Array.isArray(x)?x:{}, text=x=>x==null?"":String(x);
const short=(x,n=92)=>text(x).length>n?text(x).slice(0,n-1)+"…":text(x);
const valid=x=>x!==null&&x!==undefined&&x!==""&&Number.isFinite(Number(x));
function particle(x){
 if(x&&typeof x==="object"){
   if(valid(x.z)&&valid(x.a)){const z=+x.z,a=+x.a;if(z>=0&&a>=z&&a>0)return {z,a,label:z===0&&a===1?"n":ELEMENTS[z]+"-"+a,raw:x.normalized||x.raw||""};}
   x=x.normalized||x.raw||x.compact;
 }
 let s=text(x).trim().replace(/\s+/g,"");
 const alias={p:[1,1],proton:[1,1],d:[1,2],t:[1,3],n:[0,1],neutron:[0,1],a:[2,4],alpha:[2,4],he3:[2,3]};
 let a=alias[s.toLowerCase()];if(a)return {z:a[0],a:a[1],label:a[0]===0?"n":ELEMENTS[a[0]]+"-"+a[1],raw:s};
 let m=s.match(/^(\d+)([A-Za-z]{1,3})$/)||s.match(/^([A-Za-z]{1,3})-?(\d+)$/);
 if(!m)return null;let first=/^\d+$/.test(m[1]),mass=Number(first?m[1]:m[2]),symbol=first?m[2]:m[1];symbol=symbol.slice(0,1).toUpperCase()+symbol.slice(1).toLowerCase();let z=ELEMENTS.indexOf(symbol);return z>=1&&mass>=z?{z,a:mass,label:symbol+"-"+mass,raw:s}:null;
}
function buildGraph(data){
 const nodes=[],edges=[],byId=new Map(),eKeys=new Set(),counts={};
 function node(id,type,label,details={},url=""){
   if(!id||!GROUPS[type])return null;if(byId.has(id))return byId.get(id);
   const item={id,type,label:text(label||id),details,url:text(url),degree:0};nodes.push(item);byId.set(id,item);counts[type]=(counts[type]||0)+1;return item;
 }
 function edge(a,b,relation,basis,derived=false){
   if(!a||!b||a===b||!byId.has(a)||!byId.has(b))return;
   const key=a+"|"+b+"|"+relation;if(eKeys.has(key))return;eKeys.add(key);edges.push({a,b,relation,basis,derived});byId.get(a).degree++;byId.get(b).degree++;
 }
 const source=(id,label,description,url)=>node("source:"+id,"source",label,{Description:description},url).id;
 const exfor=source("EXFOR","EXFOR","Experimental nuclear reaction data",SOURCE.exfor);
 const ripl=source("RIPL4","RIPL-4","Optical-model parameter index; index scope is not a validation result.",SOURCE.ripl);
 const ensdf=source("ENSDF","ENSDF","Evaluated nuclear structure data in NRV reference bundle",SOURCE.ensdf);
 const kb=source("KB","NRV knowledge base","Local article extraction, bibliographic records, frames and rules. Automatically extracted items require scientific review.",SOURCE.kb);
 const demo=source("DEMO","NRV examples","Demonstration datasets — not experimental evidence.",SOURCE.repo);
 const legacy=source("legacy","NRV legacy","Bundled legacy NRV example",SOURCE.repo);
 const otherSource=s=>source("dataset-"+s,s,"Dataset origin recorded by NRV",SOURCE.repo);
 const nuclide=(x)=>{const p=particle(x);if(!p)return null;let id="nuclide:"+p.z+":"+p.a;node(id,"nuclide",p.label,{"Z":p.z,"A":p.a,"N":p.a-p.z,"N − Z":p.a-2*p.z},"");return id};
 function series(p,t){
   let a=particle(p),b=particle(t);if(!a||!b)return null;
   let id="reaction:"+a.z+":"+a.a+":"+b.z+":"+b.a;
   node(id,"reaction",a.label+" + "+b.label,{Projectile:a.label,Target:b.label,"Interpretation":"Entrance channel; channel-specific details are on linked records."});
   edge(id,nuclide(p),"projectile","Explicit projectile field");edge(id,nuclide(t),"target","Explicit target field");return id;
 }
 const modelFamily=m=>{if(typeof m!=="string"||!m.trim())return null;let id="model-family:"+m.trim().toLowerCase();node(id,"model",m.replace(/_/g," "),{Kind:"Model family / extracted model name"});return id};
 const datasetNode=new Map();
 for(const x of arr(data.articles)){
   if(!x.id)continue;const id="article:"+x.id;let pub=obj(x.publication);
   node(id,"article",x.title||pub.title||x.id,{ID:x.id,Task:x.task_type,Confidence:x.confidence,Mode:x.mode,"Review status":x.review_status,"Evidence":"Article-agent extraction; scientific review required."},pub.url|| (pub.doi?"https://doi.org/"+pub.doi:""));
   edge(kb,id,"contains extraction","Local article record");
   for(const m of arr(x.models)){let f=modelFamily(m);edge(id,f,"mentions model","Extracted models[] field");}
   for(const rr of arr(x.reactions)){const p=series(rr.projectile,rr.target);edge(id,p,"extracts reaction","Article reactions[] (automatic extraction; verify)");}
   for(const c of arr(x.model_cards)){
     if(!c.id)continue;let mid="model-card:"+c.id;
     node(mid,"model",c.name||c.id,{ID:c.id,Family:c.model_family,Projectiles:c.projectiles,"Target scope":c.target_scope,"Energy range (MeV)":c.energy_range_mev,"Reaction":c.reaction_type,Confidence:c.confidence,Completeness:c.completeness,Limitations:c.limitations},pub.url);
     edge(id,mid,"extracts model card","Article model_cards[]");edge(mid,modelFamily(c.model_family),"model family","Model card model_family");
     for(const p of arr(c.projectiles))edge(mid,nuclide(p),"projectile scope","Model card projectiles[] (candidate, not validated)");
   }
 }
 for(const x of arr(data.publications)){
   if(!x.id)continue;let id="publication:"+x.id;
   node(id,"publication",x.title||x.id,{ID:x.id,Authors:x.authors,Year:x.year,Journal:x.journal,DOI:x.doi,"Article ID":x.source_article_id},x.url||(x.doi?"https://doi.org/"+x.doi:""));
   const art="article:"+x.source_article_id;edge(art,id,"bibliographic source","Exact source_article_id");if(!byId.has(art))edge(kb,id,"contains citation","Local publication record");
 }
 for(const x of arr(data.frames)){
   if(!x.id)continue;let id="frame:"+x.id;node(id,"frame",short(x.summary||x.id,100),{ID:x.id,Summary:short(x.summary,550),Applicability:x.applicability,Limitations:x.limitations,Source:x.source,"Article ID":x.source_article_id});
   edge("article:"+x.source_article_id,id,"generates frame","Exact source_article_id");for(const m of arr(x.nrv_modules))edge(id,modelFamily(m),"references model","Frame nrv_modules[]");
 }
 for(const x of arr(data.rules)){
   if(!x.id)continue;let id="rule:"+x.id;const e=obj(x.evidence),a=obj(x.applicability);
   node(id,"rule",x.rule_type?x.rule_type.replace(/_/g," "):x.id,{ID:x.id,Condition:short(x.if,700),Action:short(x.then,700),Confidence:x.confidence,"Stored status":x.status||x.governance_status||"seed",Applicability:a,Limitations:x.limitations,"Evidence mode":e.source_mode,"Evidence DOI":e.doi,Source:x.source,"Interpretation":"Candidate rule; extraction confidence is not a physical validation metric."},e.url||(e.doi?"https://doi.org/"+e.doi:""));
   let article="article:"+(x.source_article_id||e.article_id);edge(article,id,"extracts rule","Exact source_article_id / evidence.article_id");if(!byId.has(article))edge(kb,id,"contains rule","Local rule record");
   edge(id,modelFamily(a.model_family),"model scope","Rule applicability.model_family");
   for(const p of arr(a.projectiles))edge(id,nuclide(p),"projectile scope","Rule applicability.projectiles[]");
 }
 for(const x of arr(data.ensdf)){
   const n=nuclide(x.notation);if(n){edge(ensdf,n,"has evaluated levels","Bundled ENSDF "+x.file);let item=byId.get(n);item.details["ENSDF levels in snapshot"]=x.levels;}
 }
 const potentials=[];
 for(const x of arr(data.potentials)){
   if(!valid(x.library_id))continue;let id="potential:"+x.library_id,p=particle(x.projectile); if(byId.has(id))continue;
   node(id,"potential","RIPL "+x.library_id+" · "+x.first_author,{"Library ID":x.library_id,Author:x.first_author,Projectile:x.projectile,Model:x.model,"Z range":x.z_min+"–"+x.z_max,"A range":x.a_min+"–"+x.a_max,"Energy range (MeV)":x.energy_min_mev+"–"+x.energy_max_mev,Dispersive:x.dispersive,Relativistic:x.relativistic,"Reference no.":x.reference_no,"Bundled parameter components":x.components,"Coulomb ranges":x.coulomb_ranges,"Interpretation":"RIPL index metadata; scope match is not fit quality or solver compatibility."},SOURCE.ripl);
   edge(ripl,id,"indexes potential","RIPL-4 om-index.txt");edge(id,nuclide(x.projectile),"projectile scope","RIPL-4 incident particle field");potentials.push({id,p,x});
   const compNames={real_volume:"Real volume",imag_volume:"Imaginary volume",real_surface:"Real surface",imag_surface:"Imaginary surface",real_spin_orbit:"Real spin–orbit",imag_spin_orbit:"Imaginary spin–orbit"};
   for(const [name,c] of Object.entries(obj(x.components))){if(!compNames[name])continue;let pid="parameter:"+name;node(pid,"parameter",compNames[name],{Component:name,Source:"RIPL-4 om-parameter-u.dat",Interpretation:"Registered potential term; coefficients are not fitted physical observations."},SOURCE.ripl);edge(id,pid,"has potential component","Parameter block contains "+c.energy_ranges+" energy range(s), representation: "+c.representation);}
   if(x.coulomb_ranges>0){let pid="parameter:coulomb";node(pid,"parameter","Coulomb radius",{Source:"RIPL-4 om-parameter-u.dat",Interpretation:"Registered Coulomb coefficient ranges"},SOURCE.ripl);edge(id,pid,"has Coulomb term","Parameter block contains "+x.coulomb_ranges+" Coulomb range(s).");}
 }
 // Prefer the latest duplicate record (API reads newest first; snapshots read append order).
 const unique=new Map();for(const x of arr(data.datasets)){if(x.id)unique.set(x.id,x);}
 for(const x of unique.values()){
   const id="dataset:"+x.id,p=particle(x.projectile),t=particle(x.target),q=obj(x.quality),s=text(x.source),isEx=s.startsWith("exfor"),isDemo=!!(q.demo_only||s.includes("demo")),e=valid(x.energy_mev)?+x.energy_mev:null;
   const label=(p&&t?p.label+" + "+t.label:(x.reaction||x.title||x.id))+(e!==null?" · "+e+" MeV":"");
   const url=x.source_url||obj(x.provenance).source_url||obj(x.metadata).source_url|| (isEx?SOURCE.exfor:"");
   node(id,"dataset",label,{ID:x.id,"Source ID":x.source_id,Source:s,Title:x.title,Reaction:x.reaction,Channel:x.reaction_type,"Energy (MeV)":e,"Energy frame":x.energy_frame,Observable:x.observable,Points:x.points_count??arr(x.points).length,"Experimental":q.experimental===true&&!isDemo,"Demo only":isDemo,"Uncertainty available":q.has_uncertainty,Reference:x.reference,Authors:x.authors},url);
   const src=isDemo?demo:isEx?exfor:s.startsWith("legacy")?legacy:otherSource(s||"unspecified");
   edge(src,id,"provides dataset","Dataset source / quality fields");let system=series(x.projectile,x.target);edge(system,id,"has dataset","Exact projectile and target");datasetNode.set(x.id,id);
   // Deliberately only non-demo EXFOR records; compare lab energy to RIPL index bounds.
   if(!isEx||isDemo||!p||!t||e===null||x.energy_frame!=="lab"||!text(x.reaction_type).toLowerCase().includes("elastic"))continue;
   for(const v of potentials){let m=v.x;if(v.p&&p.z===v.p.z&&p.a===v.p.a&&t.z>=m.z_min&&t.z<=m.z_max&&t.a>=m.a_min&&t.a<=m.a_max&&e>=m.energy_min_mev-1e-9&&e<=m.energy_max_mev+1e-9)
      edge(id,v.id,"RIPL scope match","Exact projectile; Z="+t.z+" and A="+t.a+" in indexed bounds; E_lab="+e+" MeV in "+m.energy_min_mev+"–"+m.energy_max_mev+" MeV. Candidate only, no claim of fit accuracy.",true);
   }
 }
 for(const x of arr(data.runs)){
   if(!x.id)continue;let id="run:"+x.id;node(id,"run",x.name||x.id,{ID:x.id,Kind:x.kind,Status:x.status,Created:x.created_at,Dataset:x.dataset_id});
   const d=x.dataset_id||x.dataset_frame_id||obj(x.input).dataset_id; if(d)edge(datasetNode.get(d),id,"used by run","Recorded dataset identifier");
 }
 return {nodes,edges,byId,counts,derived:edges.filter(e=>e.derived).length};
}
function example(graph){
 const focus=graph.byId.get("dataset:DS-6112f22fb16888")||graph.nodes.find(n=>n.type==="dataset"&&n.details["Source ID"]==="O0142-004-0")||graph.nodes.find(n=>n.type==="dataset"&&n.details.Experimental);
 if(!focus)return {ids:[],relations:[],title:"No experimental dataset loaded"};
 let one=graph.edges.filter(e=>e.a===focus.id||e.b===focus.id);let matching=one.filter(e=>e.derived);let context=one.filter(e=>!e.derived);
 // Display two representative registry matches (ordered ID), but the inspector reports complete count.
 matching.sort((a,b)=>a.b.localeCompare(b.b,undefined,{numeric:true}));
 let chosen=[...context,...matching.slice(0,3)];let sys=context.map(e=>graph.byId.get(e.a===focus.id?e.b:e.a)).find(n=>n?.type==="reaction");
 if(sys)chosen.push(...graph.edges.filter(e=>e.a===sys.id&&["target","projectile"].includes(e.relation)));
 let ids=[...new Set([focus.id,...chosen.flatMap(e=>[e.a,e.b])])];return {ids,relations:chosen,focus:focus.id,matchCount:matching.length,title:focus.label};
}
const api={GROUPS,buildGraph,example,particle};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.NRVGraphCore=api;
})(typeof window!=="undefined"?window:globalThis);
