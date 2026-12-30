/* Integration into existing Knowledge Base; lazy, read-only and no changes to NRV API. */
(function(){
"use strict";
function init(){
 const header=document.querySelector("#knowledge .knowledge-summary .panel-head");
 if(!header||document.getElementById("nrvKnowledgeAtlasButton"))return;
 const trigger=document.createElement("button");trigger.type="button";trigger.id="nrvKnowledgeAtlasButton";trigger.textContent="Knowledge Atlas ↗";trigger.title="Interactive knowledge graph / Интерактивный граф знаний";
 trigger.style.cssText="white-space:nowrap;margin-left:auto;color:#276152;font-weight:650";
 const existing=header.querySelector("button");header.insertBefore(trigger,existing||null);
 let dlg=document.createElement("dialog");dlg.id="nrvKnowledgeAtlasDialog";dlg.style.cssText="width:98vw;height:97vh;max-width:none;max-height:none;padding:0;border:1px solid #d8dfda;border-radius:9px;background:#fbf6f0;color:#0d3a35;overflow:hidden";
 const style=document.createElement("style");style.textContent="#nrvKnowledgeAtlasDialog::backdrop{background:rgba(13,58,53,.28)} #nrvKnowledgeAtlasDialog .atlas-close{position:absolute;right:12px;bottom:3px;border:1px solid #b1b7ab;background:#fffdfa;color:#0d3a35;border-radius:7px;padding:6px 10px;z-index:2;cursor:pointer}";document.head.append(style);
 const close=document.createElement("button");close.className="atlas-close";close.type="button";close.textContent="← Back to NRV";close.onclick=()=>dlg.close();dlg.append(close);
 const iframe=document.createElement("iframe");iframe.title="NRV-AI Knowledge Atlas";iframe.style.cssText="display:block;width:100%;height:calc(100% - 34px);border:0;border-bottom:1px solid #d8dfda";dlg.append(iframe);document.body.append(dlg);
 trigger.addEventListener("click",()=>{iframe.src="/static/knowledge-graph/index.html?live=1";dlg.showModal()});
 dlg.addEventListener("close",()=>{iframe.src="about:blank";trigger.focus()});
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
