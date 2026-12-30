(function(){
"use strict";
const $=id=>document.getElementById(id),C=window.NRVGraphCore, groups=C.GROUPS, canvas=$("graph"),ctx=canvas.getContext("2d");
const snap=window.NRV_SNAPSHOT, enabled=new Set(Object.keys(groups));
let graph, example, currentData=snap, positions=new Map(), projected=[], adjacency=new Map(), selected=null, highlighted=new Set(), specialEdges=new Set(), pinned=null, neighborhood=false, hover=null, dragging=null, pending=false, auto=false, mode3=true, showExample=true, loadedLive=false, sourceLabel="Reference snapshot · DEV 3.2.6";
const cam={yaw:-.09,pitch:.10,zoom:1,panX:0,panY:0,target:[0,0,0]};
const key=e=>e.a+"|"+e.b+"|"+e.relation;
const nfmt=n=>new Intl.NumberFormat("en-US").format(n);
const el=(tag,txt,cls)=>{let e=document.createElement(tag);if(txt!==null&&txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e};
function safeUrl(s){try{let u=new URL(s);return (u.protocol==="https:"||u.protocol==="http:")?u.href:""}catch{return ""}}
function hash(s){let h=2166136261;for(let i=0;i<s.length;i++){h^=s.charCodeAt(i);h=Math.imul(h,16777619)}return h>>>0}
function setGraph(data){
 currentData=data;graph=C.buildGraph(data);example=C.example(graph);positions.clear();adjacency=new Map(graph.nodes.map(n=>[n.id,[]]));
 for(const e of graph.edges){adjacency.get(e.a)?.push(e);adjacency.get(e.b)?.push(e)}
 for(const [type,g] of Object.entries(groups)){
  let nodes=graph.nodes.filter(n=>n.type===type).sort((a,b)=>b.degree-a.degree||a.id.localeCompare(b.id));
  nodes.forEach((n,i)=>{const h=hash(n.id), frac=(i+.5)/Math.max(1,nodes.length), phi=i*2.39996323+(h%1000)/1000*.35;
    let r=g.radius*Math.sqrt(frac)*(.90+((h>>>10)%100)/1000), z=(((h>>>16)%997)/997-.5)*g.radius*1.35;
    if(n.type==="source"){r=g.radius*Math.sqrt(frac)*.85;z=(((h>>>12)%997)/997-.5)*120}
    positions.set(n.id,[g.center[0]+Math.cos(phi)*r,g.center[1]+Math.sin(phi)*r*.83,g.center[2]+z]);
  });
 }
 // Put the demonstration chain's concrete nodes in readable positions near their own layers.
 const e=example;
 if(e.focus){
  positions.set(e.focus,[192,70,120]);
  for(const id of e.ids){const n=graph.byId.get(id);if(n?.type==="reaction")positions.set(id,[5,39,110]);if(n?.type==="nuclide")positions.set(id,[n.label==="Ca-40"?213:92,n.label==="Ca-40"?-112:-122,70]);}
  const scope=example.relations.filter(x=>x.derived);scope.forEach((x,i)=>positions.set(x.b,[351+i*67,54+(i-1)*65,125-i*20]));
  if(positions.has("source:EXFOR"))positions.set("source:EXFOR",[-4,119,90]);
 }
 $("nodeCount").textContent=nfmt(graph.nodes.length);$("edgeCount").textContent=nfmt(graph.edges.length);$("derivedCount").textContent=nfmt(graph.derived);
 buildLayers();resetSelection();schedule();
}
function resetCamera(){Object.assign(cam,{yaw:mode3?-.09:0,pitch:mode3?.10:0,zoom:1,panX:0,panY:0,target:[0,0,0]});schedule()}
function resetSelection(){selected=null;pinned=null;neighborhood=false;showExample=true;highlighted=new Set(example.ids);specialEdges=new Set(example.relations.map(key));renderInspector();schedule()}
function clearSelection(){selected=null;pinned=null;neighborhood=false;showExample=false;highlighted=new Set();specialEdges=new Set();renderInspector();schedule()}
function buildLayers(){
 const target=$("layers");target.replaceChildren();for(const [type,g] of Object.entries(groups)){
  if(!graph.counts[type])continue;
  const label=el("label",null,"layer"), check=el("input");check.type="checkbox";check.checked=enabled.has(type);check.addEventListener("change",()=>{check.checked?enabled.add(type):enabled.delete(type);schedule()});
  const sw=el("span",null,"swatch");sw.style.background=g.color;sw.style.color=g.outline;label.append(check,sw,el("span",g.label),el("span",nfmt(graph.counts[type]),"num"));target.append(label);
 }
}
function colorNode(el,n){const g=groups[n.type];el.style.setProperty("--node-color",g.color);el.style.setProperty("--node-outline",g.outline);return el;}
function relationButton(e,from){
 const id=e.a===from?e.b:e.a,n=graph.byId.get(id);
 let b=el("button",null,"neighbor"+(e.derived?" derived":""));b.append(el("b",n.label),el("span",e.relation+(e.derived?" · candidate":"")));colorNode(b,n);b.title=e.basis;b.onclick=()=>selectNode(id);return b;
}
function button(label,fn,cls){let b=el("button",label,cls);b.onclick=fn;return b;}
function format(v){if(v===null||v===undefined||v==="")return "";if(Array.isArray(v))return v.map(x=>typeof x==="object"?JSON.stringify(x):String(x)).join("\n");if(typeof v==="object")return Object.entries(v).filter(([k,x])=>x!==null&&x!=="").map(([k,x])=>k+": "+(typeof x==="object"?JSON.stringify(x):String(x))).join("\n");return String(v);}
function renderInspector(){
 const d=$("detailBody");d.replaceChildren();
 if(!selected){
  if(showExample&&example.focus){
   const f=graph.byId.get(example.focus);
   d.append(el("div","Recorded example","type"),el("h2","Evidence chain"),el("p","Experimental data linked to optical-model candidates by nuclide and energy-range constraints.","intro"));
   let b=el("div",null,"relation-card");b.append(el("strong",f.label),el("small",(f.details["Source ID"]||f.details.ID)+" · "+f.details.Points+" experimental points"));b.onclick=()=>selectNode(f.id);b.style.cursor="pointer";d.append(b);
   let a=el("div",null,"relation-card accent");a.append(el("strong",example.matchCount+" RIPL-4 scope matches"),el("small","Same projectile, target Z/A and lab energy within registry bounds. Highlighted subset: "+Math.min(3,example.matchCount)+"."));d.append(a);
   d.append(el("h3","Connected entities"));
   const fset=el("div",null,"flow");for(const id of example.ids){if(id===f.id)continue;let n=graph.byId.get(id);fset.append(colorNode(button(n.label,()=>selectNode(id),"colored-node"),n))}d.append(fset);
   d.append(el("p","A scope match is a screening candidate, not an experimentally confirmed correlation or successful fit.","intro"));
   d.append(button("Show the full graph",clearSelection));
  }else{
   d.append(el("div","Graph overview","type"),el("h2","Inspect a node"),el("p","Select an entity to view its record and relationships. Pin a node to trace a path to another entity.","intro"),button("Explore evidence chain",()=>{resetSelection();resetCamera()}));
  }return;
 }
 const n=graph.byId.get(selected);if(!n)return;
 let t=el("div",groups[n.type].label,"type");colorNode(t,n);d.append(t,el("h2",n.label),el("div",n.id,"id"));
 const controls=el("div",null,"flow");
 controls.append(button(neighborhood?"Show full graph":"Isolate neighbors",()=>{neighborhood=!neighborhood;schedule();renderInspector()},neighborhood?"active":""),button("Focus",()=>centerOn(n.id)),button(pinned===n.id?"Unpin path start":"Pin path start",()=>{pinned=pinned===n.id?null:n.id;selectNode(n.id)}),button("Clear selection",clearSelection));d.append(controls);
 if(pinned&&pinned!==n.id){let path=findPath(pinned,n.id);let box=el("div",null,"relation-card accent");box.append(el("strong",path?path.length+" relationship hops":"No visible path"),el("small",path?path.map(e=>e.relation).join(" → "):"No connected route under active filters."));d.append(box)}
 let dl=el("dl");for(const [k,v] of Object.entries(n.details)){let str=format(v);if(!str)continue;dl.append(el("dt",k),el("dd",str));}d.append(dl);
 let url=safeUrl(n.url);if(url){let a=el("a","Open source ↗");a.href=url;a.target="_blank";a.rel="noopener noreferrer";d.append(a);}
 const adj=adjacency.get(n.id)||[];let derived=adj.filter(e=>e.derived).length;d.append(el("h3",nfmt(adj.length)+" adjacent relationships"+(derived?" · "+derived+" scope candidates":"")));
 let list=el("div");const sorted=[...adj].sort((a,b)=>Number(b.derived)-Number(a.derived)||a.relation.localeCompare(b.relation));
 let shown=60;function append(){let end=Math.min(shown,sorted.length);list.replaceChildren(...sorted.slice(0,end).map(e=>relationButton(e,n.id)));if(end<sorted.length)list.append(button("Show "+Math.min(100,sorted.length-end)+" more",()=>{shown+=100;append()}))}append();d.append(list);
}
function edgeVisible(e){return enabled.has(graph.byId.get(e.a).type)&&enabled.has(graph.byId.get(e.b).type)&&(e.derived?$("derived").checked:$("direct").checked);}
function findPath(start,end){
 if(start===end)return [];let queue=[start],seen=new Set(queue),prev=new Map();
 for(let i=0;i<queue.length;i++){let id=queue[i];for(let e of adjacency.get(id)||[]){if(!edgeVisible(e))continue;let to=e.a===id?e.b:e.a;if(seen.has(to))continue;seen.add(to);prev.set(to,{from:id,e});if(to===end){let path=[],x=end;while(x!==start){let r=prev.get(x);path.push(r.e);x=r.from}return path.reverse()}queue.push(to)}}return null;
}
function selectNode(id){if(!graph.byId.has(id))return;selected=id;showExample=false;highlighted=new Set([id]);specialEdges=new Set();for(const e of adjacency.get(id)||[]){highlighted.add(e.a);highlighted.add(e.b);specialEdges.add(key(e))}
 if(pinned&&pinned!==id){let path=findPath(pinned,id);if(path){highlighted=new Set([id,pinned]);specialEdges=new Set(path.map(key));for(const e of path){highlighted.add(e.a);highlighted.add(e.b)}}}
 renderInspector();schedule();
}
function centerOn(id){let p=positions.get(id);if(!p)return;cam.target=[...p];cam.zoom=1.65;cam.panX=0;cam.panY=0;schedule()}
function resize(){schedule()}
function schedule(){if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;draw()})}}
function project(pos,w,h){
 let [x,y,z]=pos.map((v,i)=>v-cam.target[i]);let cy=Math.cos(cam.yaw),sy=Math.sin(cam.yaw),cx=Math.cos(cam.pitch),sx=Math.sin(cam.pitch);
 if(mode3){let nx=x*cy+z*sy,nz=z*cy-x*sy,ny=y*cx-nz*sx;z=y*sx+nz*cx;x=nx;y=ny;}else z=0;
 const base=Math.min(w/1445,h/870),persp=mode3?Math.max(.63,Math.min(1.48,1150/(1150-z))):1, s=base*cam.zoom*persp;
 return {x:w*.5+cam.panX+x*s,y:h*.51+cam.panY+y*s,z,s,persp};
}
function drawGraph(g,w,h,exp=false){
 // Flat white plotting field. A scientific network uses only the actual data marks.
 g.fillStyle="#ffffff";g.fillRect(0,0,w,h);
 const pmap=new Map();let pro=[];let isolate=neighborhood&&selected;
 for(const n of graph.nodes){if(!enabled.has(n.type)||(isolate&&!highlighted.has(n.id)))continue;let p=project(positions.get(n.id),w,h);let r=(n.type==="source"?5.5:n.type==="reaction"?3.7:Math.min(4.4,1.65+Math.log2(1+n.degree)*.46))*Math.max(.70,Math.min(1.8,p.s*1.18));if(highlighted.has(n.id))r=Math.max(r,5.1);if(n.id===selected)r=Math.max(r,7);let row={...p,r,node:n};pro.push(row);pmap.set(n.id,row);}
 const active=highlighted.size>0,selectedMode=selected!==null;
 function drawEdge(e,important=false){let a=pmap.get(e.a),b=pmap.get(e.b);if(!a||!b||!edgeVisible(e))return;let color=important?(e.derived?"156,116,59":"39,97,82"):(e.derived?"163,130,79":"115,137,127");let component=e.relation.includes("component")||e.relation==="has Coulomb term";let alpha=important?(e.derived?.95:.85):(active?(e.derived?.035:component?.012:.028):(e.derived?.055:component?.025:.063));g.strokeStyle="rgba("+color+","+alpha+")";g.lineWidth=important?(e.derived?1.7:1.5):.5;if(important&&e.derived)g.setLineDash([6,5]);else g.setLineDash([]);g.beginPath();g.moveTo(a.x,a.y);let mx=(a.x+b.x)/2,my=(a.y+b.y)/2;let d=Math.hypot(a.x-b.x,a.y-b.y);if(important&&d>55)g.quadraticCurveTo(mx+(a.y-b.y)*.055,my+(b.x-a.x)*.055,b.x,b.y);else g.lineTo(b.x,b.y);g.stroke();}
 for(const e of graph.edges)if(!specialEdges.has(key(e)))drawEdge(e);
 for(const e of graph.edges)if(specialEdges.has(key(e)))drawEdge(e,true);
 g.setLineDash([]);pro.sort((a,b)=>Number(highlighted.has(a.node.id))-Number(highlighted.has(b.node.id))||a.z-b.z);
 for(const p of pro){let n=p.node,focus=highlighted.has(n.id),{color,outline}=groups[n.type];g.globalAlpha=active&&!focus?(selectedMode?.28:.94):1;
  if(focus){g.fillStyle="#ffffff";g.beginPath();g.arc(p.x,p.y,p.r+2.7,0,Math.PI*2);g.fill();g.strokeStyle=outline;g.lineWidth=1.2;g.beginPath();g.arc(p.x,p.y,p.r+2.7,0,Math.PI*2);g.stroke();}
  g.fillStyle=color;g.beginPath();g.arc(p.x,p.y,p.r,0,Math.PI*2);g.fill();g.strokeStyle=outline;g.lineWidth=focus?1.1:Math.max(.45,Math.min(.75,p.r*.20));g.stroke();if(n.id===selected||n.id===pinned){g.strokeStyle=n.id===selected?"#0d3a35":"#9c743b";g.lineWidth=1.4;g.beginPath();g.arc(p.x,p.y,p.r+6,0,Math.PI*2);g.stroke();}
 }
 g.globalAlpha=1;
 // Layer labels use the same underlying categories, even when individual labels are hidden.
 const lbl=[];
 if(!isolate&&cam.zoom<2.1&&!selectedMode){
  for(const [type,info] of Object.entries(groups)){
   if(!enabled.has(type)||!graph.counts[type])continue;
   let c=project([info.center[0],info.center[1]-info.radius*.97,info.center[2]],w,h);
   g.font="bold "+Math.max(10,Math.min(14,w/82))+"px Arial";
   const name=info.label,tw=g.measureText(name).width+29,th=22;
   const opts=[[c.x-tw/2,c.y-13],[c.x-tw/2,c.y-36],[c.x-tw/2,c.y+11],[c.x+10,c.y-13],[c.x-tw-10,c.y-13]];
   const loc=opts.find(([x,y])=>x>=6&&y>=(exp?57:7)&&x+tw<w-6&&y+th<h-(exp?35:7)&&!lbl.some(q=>x<q.x+q.w+4&&x+tw>q.x-4&&y<q.y+q.h+4&&y+th>q.y-4));
   if(!loc)continue;const [x,y]=loc;lbl.push({x,y,w:tw,h:th});
   g.fillStyle="#fffffff5";g.strokeStyle="#d8dfda";g.lineWidth=.65;g.beginPath();g.roundRect(x,y,tw,th,4);g.fill();g.stroke();
   g.fillStyle=info.color;g.strokeStyle=info.outline;g.lineWidth=.8;g.beginPath();g.arc(x+10,y+11,4.2,0,Math.PI*2);g.fill();g.stroke();
   g.fillStyle="#263d35";g.textAlign="left";g.textBaseline="alphabetic";g.fillText(name,x+20,y+15);
  }
 }
 const activeLabels=pro.filter(p=>highlighted.has(p.node.id)&&(showExample||p.node.id===selected||p.node.id===pinned||p.node.id===hover||highlighted.size<=12));
 if(hover&&!activeLabels.some(p=>p.node.id===hover)){let p=pmap.get(hover);if(p)activeLabels.push(p)}
 if(cam.zoom>1.8&&!active&&activeLabels.length<20)activeLabels.push(...pro.filter(p=>p.node.degree>5&&p.x>40&&p.x<w-40&&p.y>50&&p.y<h-40).sort((a,b)=>b.node.degree-a.node.degree).slice(0,14));
 activeLabels.sort((a,b)=>Number(b.node.id===selected)-Number(a.node.id===selected)||Number(b.node.id===example.focus)-Number(a.node.id===example.focus)||b.node.degree-a.node.degree);
 g.font="bold "+Math.max(10,Math.min(13,w/90+1))+"px Arial";g.textBaseline="alphabetic";
 for(const p of activeLabels.slice(0,30)){let msg=p.node.label;if(msg.length>43)msg=msg.slice(0,42)+"…";let tw=g.measureText(msg).width+14,th=20;let options=[[p.x+p.r+7,p.y-11],[p.x-tw-p.r-7,p.y-11],[p.x-tw/2,p.y-p.r-28],[p.x-tw/2,p.y+p.r+7]];
  let loc=options.find(([x,y])=>x>=6&&y>=(exp?57:7)&&x+tw<w-6&&y+th<h-(exp?35:7)&&!lbl.some(q=>x<q.x+q.w+3&&x+tw>q.x-3&&y<q.y+q.h+3&&y+th>q.y-3));if(!loc)continue;let [x,y]=loc;lbl.push({x,y,w:tw,h:th});g.fillStyle="#fffffff5";g.strokeStyle=groups[p.node.type].outline+"85";g.lineWidth=.7;g.beginPath();g.roundRect(x,y,tw,th,2.5);g.fill();g.stroke();g.fillStyle="#243e34";g.fillText(msg,x+7,y+14);}
 if(!exp)projected=pro;
}
function draw(){const rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return;let dpr=Math.min(2,window.devicePixelRatio||1);let w=rect.width,h=rect.height;if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr)}ctx.setTransform(dpr,0,0,dpr,0,0);drawGraph(ctx,w,h);
 $("viewStatus").textContent=neighborhood&&selected?"Neighborhood: "+highlighted.size+" entities":showExample?"Highlighted evidence chain":selected?"Selected: "+graph.byId.get(selected)?.label.slice(0,45):"All enabled layers visible";
}
function pick(x,y){let best=null,dist=Infinity;for(let p of projected){let d=Math.hypot(x-p.x,y-p.y);if(d<=Math.max(6,p.r+3)&&d<dist){best=p.node.id;dist=d}}return best}
canvas.addEventListener("pointerdown",e=>{canvas.setPointerCapture(e.pointerId);dragging={x:e.clientX,y:e.clientY,lastX:e.clientX,lastY:e.clientY,moved:false,pan:e.shiftKey||e.button===1||e.button===2||!mode3};canvas.classList.add("dragging")});
canvas.addEventListener("pointermove",e=>{const r=canvas.getBoundingClientRect();if(!dragging){const id=pick(e.clientX-r.left,e.clientY-r.top);if(id!==hover){hover=id;canvas.title=id?graph.byId.get(id).label:"";schedule()}return}
 const dx=e.clientX-dragging.lastX,dy=e.clientY-dragging.lastY; if(Math.hypot(e.clientX-dragging.x,e.clientY-dragging.y)>4)dragging.moved=true;if(dragging.moved){if(dragging.pan){cam.panX+=dx;cam.panY+=dy;}else{cam.yaw+=dx*.006;cam.pitch=Math.max(-1.3,Math.min(1.3,cam.pitch+dy*.006))}schedule()}dragging.lastX=e.clientX;dragging.lastY=e.clientY;});
canvas.addEventListener("pointerup",e=>{if(!dragging)return;let m=dragging.moved;dragging=null;canvas.classList.remove("dragging");if(!m){let r=canvas.getBoundingClientRect(),id=pick(e.clientX-r.left,e.clientY-r.top);if(id)selectNode(id);else clearSelection();}});
canvas.addEventListener("pointercancel",()=>{dragging=null;canvas.classList.remove("dragging")});canvas.addEventListener("contextmenu",e=>e.preventDefault());
canvas.addEventListener("dblclick",e=>{let r=canvas.getBoundingClientRect(),id=pick(e.clientX-r.left,e.clientY-r.top);if(id)centerOn(id)});
const zoom=f=>{cam.zoom=Math.max(.35,Math.min(12,cam.zoom*f));schedule()};
canvas.addEventListener("wheel",e=>{e.preventDefault();zoom(Math.exp(-e.deltaY*.0012))},{passive:false});
$("zoomIn").onclick=()=>zoom(1.25);$("zoomOut").onclick=()=>zoom(.8);$("fit").onclick=resetCamera;$("reset").onclick=()=>{Object.keys(groups).forEach(k=>enabled.add(k));$("derived").checked=$("direct").checked=true;$("search").value="";$("searchResults").hidden=true;buildLayers();resetCamera();resetSelection()};
$("example").onclick=()=>{resetCamera();resetSelection()};$("allLayers").onclick=()=>{Object.keys(groups).forEach(k=>enabled.add(k));buildLayers();schedule()};
$("derived").onchange=$("direct").onchange=()=>{if(selected)selectNode(selected);schedule()};
$("mode").onclick=()=>{mode3=!mode3;$("mode").textContent=mode3?"3D":"2D";resetCamera()};$("orbit").onclick=()=>{auto=!auto;$("orbit").classList.toggle("active",auto);if(auto){mode3=true;$("mode").textContent="3D";orbit()}};
function orbit(){if(!auto)return;cam.yaw+=.0024;schedule();requestAnimationFrame(orbit)}
$("presentation").onclick=()=>{document.body.classList.toggle("presentation");$("presentation").textContent=document.body.classList.contains("presentation")?"Exit presentation":"Presentation mode";schedule()};
$("search").addEventListener("input",()=>{const q=$("search").value.toLowerCase().trim(),r=$("searchResults");r.replaceChildren();r.hidden=!q;if(!q)return;let a=graph.nodes.filter(n=>(n.label+" "+n.id+" "+Object.values(n.details).map(format).join(" ")).toLowerCase().includes(q)).sort((a,b)=>Number(!a.label.toLowerCase().includes(q))-Number(!b.label.toLowerCase().includes(q))||b.degree-a.degree);if(!a.length)r.append(el("div","No matches","empty"));for(let n of a.slice(0,25)){let b=el("button",null,"neighbor");b.append(el("b",n.label),el("span",groups[n.type].label));colorNode(b,n);b.onclick=()=>{enabled.add(n.type);buildLayers();selectNode(n.id);centerOn(n.id);r.hidden=true};r.append(b)}});
function renderExport(g){
 // Same graph rendering and current camera/filters, with restrained NRV annotation.
 g.save();g.scale(2,2);drawGraph(g,1200,750,true);g.restore();
 g.fillStyle="#ffffff";g.fillRect(0,0,2400,90);g.strokeStyle="#d8dfda";g.lineWidth=2;g.beginPath();g.moveTo(0,90);g.lineTo(2400,90);g.stroke();
 g.fillStyle="#0d3a35";g.font="bold 42px Arial";g.textAlign="left";g.fillText("NRV-AI",38,57);
 g.fillStyle="#b1b7ab";g.fillRect(213,22,2,43);
 g.fillStyle="#0d3a35";g.font="bold 34px Arial";g.fillText("Knowledge Atlas",236,56);
 g.fillStyle="#53695e";g.font="24px Arial";g.textAlign="right";g.fillText(nfmt(graph.nodes.length)+" entities  ·  "+nfmt(graph.edges.length)+" relationships  ·  "+nfmt(graph.derived)+" scope matches",2362,55);
 g.fillStyle="#ffffff";g.fillRect(0,1440,2400,60);g.strokeStyle="#d8dfda";g.lineWidth=2;g.beginPath();g.moveTo(0,1440);g.lineTo(2400,1440);g.stroke();
 g.fillStyle="#53695e";g.font="21px Arial";g.textAlign="left";g.fillText(sourceLabel,38,1478);
 g.font="21px Arial";const note="RIPL scope candidate ≠ validated fit",noteStart=2362-g.measureText(note).width;g.strokeStyle="#9c743b";g.lineWidth=3;g.setLineDash([9,7]);g.beginPath();g.moveTo(noteStart-75,1471);g.lineTo(noteStart-14,1471);g.stroke();g.setLineDash([]);
 g.fillStyle="#53695e";g.textAlign="right";g.fillText(note,2362,1478);
}
$("export").onclick=()=>{let c=document.createElement("canvas");c.width=2400;c.height=1500;renderExport(c.getContext("2d"));let a=el("a");a.download="NRV_AI_Knowledge_Atlas.png";c.toBlob(blob=>{if(!blob)return;let u=URL.createObjectURL(blob);a.href=u;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),4000)},"image/png")};
const endpoints={articles:"/articles/extractions?limit=2000",publications:"/kb/publications?limit=2000",rules:"/kb/rules?limit=2000",frames:"/kb/frames?limit=2000",datasets:"/kb/datasets?limit=2000",runs:"/research-runs?limit=1000"};
async function refreshLive(){
 $("refresh").disabled=true;$("sourceStatus").textContent="Reading local NRV API…";
 let tag="";try{tag=parent.document.querySelector('meta[name="nrv-session"]')?.content||""}catch{}
 let headers=tag?{"X-NRV-Session":tag}:{},copy={...snap},failed=[],ok=[];
 await Promise.all(Object.entries(endpoints).map(async([k,path])=>{try{let response=await fetch("/api"+path,{headers,credentials:"same-origin",signal:AbortSignal.timeout(25000)});if(!response.ok)throw Error(response.status);let body=await response.json();if(!Array.isArray(body.items))throw Error("Invalid response");copy[k]=body.items;ok.push(k)}catch{failed.push(k);copy[k]=snap[k]}}));
 loadedLive=ok.length>0;sourceLabel=ok.length?(failed.length?"Mixed local API + reference snapshot":"Live NRV KB · bundled RIPL/ENSDF"):"Reference snapshot · live API unavailable";
 $("sourceStatus").textContent=sourceLabel;$("sourceStatus").title="Live: "+ok.join(", ")+"; snapshot fallback: "+failed.join(", ")+"; RIPL/ENSDF always from verified bundle";$("footerMeta").textContent=failed.length?"Fallback layers: "+failed.join(", "):"Local API records · RIPL/ENSDF reference snapshot";$("refresh").disabled=false;setGraph(copy);
}
setGraph(snap);new ResizeObserver(resize).observe(canvas);
if(location.protocol.startsWith("http")&&new URLSearchParams(location.search).get("live")==="1"){$("refresh").hidden=false;$("refresh").onclick=refreshLive;refreshLive()}
window.NRVAtlas={get graph(){return graph},get example(){return example},refreshLive,selectNode,clearSelection,renderExport,render(){draw()},get source(){return sourceLabel}};
})();
