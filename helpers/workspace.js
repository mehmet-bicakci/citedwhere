/* CitedWhere • local workspace. The regular browser has no privileged bridge. */
"use strict";
window.cw = (() => {
 const bridge = window.webkit?.messageHandlers?.citedwhere;
 const native = !!bridge;
 const pending = new Map();
 const titles = {overview:"Library overview", all:"All citations", contexts:"Citation contexts",
   profiles:"Profiles and indexing", searches:"Citation searches", queue:"Needs attention",
   review:"Review desk", inbox:"Inbox", history:"Update history", workbook:"Citation workbook", help:"Library guide"};
 const extra = new Set(["overview","contexts","profiles","review","workbook","help"]);
 const sourceHashes = new Map();
 for(const paper of data.citations)for(const file of paper.files)for(const path of file.paths)sourceHashes.set(path,file.sha256);
 let serial = 0, noticeTimer;
 function toast(message){
   const box=$("cw-notice");
   box.textContent=String(message?.message||message);box.hidden=false;
   clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>box.hidden=true,7200);
 }
 function call(action,payload={}){
   if(!native)return Promise.reject(new Error("Open this library in the Mac app to make changes."));
   return new Promise((resolve,reject)=>{
     const id=String(++serial);
     pending.set(id,{resolve,reject});
     try{bridge.postMessage({id,action,payload})}catch(err){pending.delete(id);reject(err)}
   });
 }
 function reply(id,ok,result){
   const handler=pending.get(String(id));
   if(!handler)return;
   pending.delete(String(id));
   if(ok)handler.resolve(result||{});
   else handler.reject(new Error(String(result?.error||result||"The operation did not finish.")));
 }
 function pdf(path,page=1,quote="",sha256=""){
   if(native)return call("pdf",{path,page:Number(page)||1,quote,sha256:sha256||sourceHashes.get(path)||""}).catch(toast);
   const target=link("Open",fileURL(path)+"#page="+(Number(page)||1));
   target.target="_blank";target.rel="noopener";target.click();
   return Promise.resolve();
 }
 async function copy(text){
   if(native)return call("copy",{text});
   try{await navigator.clipboard.writeText(text)}
   catch{
     const box=el("textarea");box.value=text;
     (document.querySelector("dialog[open]")||document.body).append(box);box.select();
     const copied=document.execCommand("copy");box.remove();
     if(!copied)throw new Error("Copy is unavailable. Select the text and use your copy shortcut.");
   }
 }
 function saveState(){
   return {view:state.view,work:state.work,query:state.query,searchMode:state.searchMode,searchYear:state.searchYear,
     filters:Object.fromEntries(Object.keys(defaults).map(k=>[k,state[k]])),
     open:[...document.querySelectorAll(".record[data-id] .details[open]")].map(e=>e.closest("article").dataset.id),
     contexts:window.cwContextState?.()||null,top:scrollY,rail:$("rail").scrollTop};
 }
 function restoreState(saved){
   if(!saved||!Object.hasOwn(titles,saved.view))return;
   const filters={};
   for(const k of Object.keys(defaults)){
     const selected=saved.filters?.[k];
     if([...$(k).options].some(o=>o.value===selected))filters[k]=selected;
   }
   state.searchMode=saved.searchMode||"new";state.searchYear=saved.searchYear||"";
   if(saved.contexts)window.cwRestoreContexts?.(saved.contexts);
   choose(saved.view,workMap.has(saved.work)?saved.work:"",{...filters,query:saved.query||""});
   for(const node of document.querySelectorAll(".record[data-id] .details")){
     if(list(saved.open).includes(node.closest("article").dataset.id))node.open=true;
   }
   requestAnimationFrame(()=>{window.scrollTo(0,saved.top||0);$("rail").scrollTop=saved.rail||0});
 }
 const refresh=()=>call("refresh",{});
 async function run(action,payload={}){
   try{
     const response=await call(action,payload);
     if(response.cancelled||response.canceled)return;
     if(response.message)toast(response.message);
     if(action==="add-pdfs"&&state.view!=="inbox")choose("inbox");
     await refresh();
   }catch(error){toast(error)}
 }
 const update=()=>run("discovery-update",{work:""});
 const scan=()=>run("discovery-scan");
 const add=()=>run("add-pdfs");
 const sufficient=row=>list(data.review?.sufficient).includes(row.id);
 function sources(docType="",indexEvidence=""){openCitations({docType,indexEvidence})}
 function panel(title,subtitle=""){
   const box=el("section","cw-panel");box.append(el("h2","",title));
   if(subtitle)box.append(el("p","hint",subtitle));
   return box;
 }
 function bars(title,entries,select){
   const box=panel(title), max=Math.max(1,...entries.map(r=>r[1]));
   if(!entries.length)box.append(el("p","hint","No citations recorded yet."));
   for(const [key,n,label] of entries){
     const b=button("","cw-bar",()=>select(key));
     const bar=el("span","cw-track"), fill=el("span");
     fill.style.width=(100*n/max)+"%";bar.append(fill);bar.setAttribute("aria-hidden","true");
     b.append(el("span","",label||key),bar,el("strong","",n));box.append(b);
   }
   return box;
 }
 function overview(container){
   const rows=data.citations,links=allLinks,metrics=el("div","cw-metrics");
   const checked=new Set(list(data.contexts?.records).map(r=>r.link)).size;
   const complete=rows.filter(full).length,accepted=rows.filter(r=>!full(r)&&sufficient(r)).length;
   const tile=(title,n,detail,go)=>{
     const b=button("","cw-tile",go);b.append(el("span","",title),el("strong","",n),el("small","",detail));metrics.append(b);
   };
   tile("Citations recorded",links.length,links.filter(l=>direct(l.grade)).length+" verified at source",()=>openCitations());
   tile("Citing sources",rows.length,"Each source counted once",()=>openCitations());
   tile("Complete PDFs",complete,accepted+" accepted excerpts separately",()=>openCitations({availability:"full"}));
   tile("Checked passages",checked+" / "+links.length,"Citation links with a reading",()=>choose("contexts"));
   container.append(metrics);
   if(!data.works.length||!links.length){
     const starter=panel(!data.works.length?"Start with your publications":"Review your first citation",
       !data.works.length?(native?"Choose Add publication above to register a title, authors and year. Include the DOI when available.":"Use Add publication in the Mac app or the add-work command."):
       data.pending.length?"Open the inbox and check the paper’s identity and the reference page before filing. In the fictional demo, the reference is on page 2.":"Search for papers that cite your work or add a PDF you already have.");
     if(data.works.length)starter.append(button(data.pending.length?"Review inbox":"Citation searches","primary",()=>choose(data.pending.length?"inbox":"searches")));
     container.append(starter);
   }
   const tasks=el("div","cw-steps");
   if(addedDates.length)tasks.append(button("Latest additions · "+addedDates[0],"soft",()=>openCitations({added:addedDates[0]})));
   const missing=rows.length-complete-accepted;
   tasks.append(button((pendingSearchPairs.size+data.queue.length)+" leads to review","soft",()=>choose("review")),
     button(missing+" PDFs to find","soft",()=>openCitations({availability:"needed"})),
     button(data.pending.length+" in inbox","soft",()=>choose("inbox")));
   if(data.discovery&&!(searches.source_warning||searches.load_error)){
     const gaps=links.filter(l=>inHistory(l,"absent")).length;
     tasks.append(button(gaps+" discovery gaps","soft",()=>openCitations({"history-filter":"absent"})));
   }
   container.append(tasks);
   if(links.length){
     const chart=el("div","cw-grid");
     const years=new Map(),workCounts=new Map();
     for(const row of rows){
       if(row.year)years.set(String(row.year),(years.get(String(row.year))||0)+row.links.length);
       for(const item of row.links)workCounts.set(item.work,(workCounts.get(item.work)||0)+1);
     }
     const groups=Object.entries(overlapLabels).map(([k,v])=>[k,links.filter(l=>(l.overlap||"Unassessed")===v).length,v]);
     chart.append(bars("Citations by publication year",[...years].sort((a,b)=>Number(b[0])-Number(a[0])),year=>openCitations({year})),
        bars("Author relationships",groups,evidence=>openCitations({evidence})));
     container.append(chart);
     const ranked=[...workCounts].sort((a,b)=>b[1]-a[1]).slice(0,8).map(([k,v])=>[k,v,workMap.get(k)?.title||k]);
     container.append(bars("Most cited publications",ranked,key=>openCitations({},key)));
     const readings=panel("How researchers use your work",
       list(data.contexts?.records).length+" passages reviewed across "+checked+" citation links. A reference alone does not establish how the work was used.");
     readings.append(button("Compare passages and save examples","primary",()=>choose("contexts")));container.append(readings);
   }
   window.cwProfileOverview?.(container);
 }
 function workbook(container){
   const area=panel("Saved worksheets","Read-only view of the saved records. Formula results depend on the last workbook recalculation.");
   const picker=el("select");picker.setAttribute("aria-label","Worksheet");
   for(const name of Object.keys(data.sheets||{}))picker.append(new Option(name,name));
   const viewport=el("div","cw-sheet");viewport.tabIndex=0;
   function draw(){
     const rows=Object.values(data.sheets[picker.value]||{}),table=el("table"),line=el("tr");
     if(!rows.length){viewport.replaceChildren(el("p","hint","This sheet has no saved rows."));return}
     const keys=Object.keys(rows[0]);for(const k of keys)line.append(el("th","",readable(k)));
     table.append(line);
     for(const row of rows){const tr=el("tr");for(const k of keys)tr.append(el("td","",row[k]??""));table.append(tr)}
     viewport.replaceChildren(table);
   }
   picker.onchange=draw;area.append(picker);
   if(native)area.append(button("Open in spreadsheet app","soft",()=>call("workbook").catch(toast)));
   area.append(viewport);container.append(area);draw();
 }
 function guide(container){
   const guide=panel("From a reference to a reading");
   for(const [title,detail] of [
     ["1. Track a publication","Add your title, complete byline, year and DOI. Use Find a work to follow it across citations, contexts and searches."],
     ["2. Discover papers","Update citations checks the inbox and queries configured providers. A partial search may still find useful leads. Refresh view stays offline."],
     ["3. Review the evidence","Check the actual PDF, author list and reference page. File each checked link once. An excerpt can be sufficient evidence without being a complete text."],
     ["4. Read the passage","In Citation contexts, review proposed matches against the PDF. Save a short quotation, describe its role and record what the evidence cannot establish."],
     ["5. Prepare examples","Compare uses and save the strongest evidence to your impact shortlist. Check the original source before sharing a claim."]]){
     guide.append(el("h3","",title),el("p","",detail));
   }
   guide.append(link("Open the full project guide","https://github.com/mehmet-bicakci/citedwhere#readme"));
   container.append(guide);
   const shortcuts=panel("Mac shortcuts","⌘K Find a work · ⌘F Find a citation · ⌘R Update citations · ⇧⌘R Refresh view · ⌘O Add PDFs · ⌘P Print · ⌘B Workbook");
   shortcuts.append(el("p","hint","⌘0 Overview · ⌘1 Citations · ⌘2 Inbox · ⌘3 Review desk · ⌘4 Searches · ⌘5 Contexts · ⌘6 Guide"));
   container.append(shortcuts);
 }
 function renderExtra(){
   if(!extra.has(state.view))return false;
   $("result-count").textContent="";
   const target=$("results");
   const views={overview,contexts:window.cwContexts,profiles:window.cwProfiles,review:window.cwReview,workbook,help:guide};
   views[state.view](target,state.work);return true;
 }
 function nav(){
   const feature=$("featured");feature.replaceChildren();
   for(const view of ["overview","contexts","review","profiles"]){
     const b=button(titles[view],"nav"+(state.view===view?" active":""),()=>choose(view,view==="overview"?"":state.work));
     b.dataset.view=view;feature.append(b);
   }
   const tools=$("cw-tools");tools.replaceChildren();
   if(native&&["contexts","all"].includes(state.view))tools.append(button("Print results…","soft",()=>call("print").catch(toast)));
   if(native&&["overview","searches"].includes(state.view))tools.append(
     button("Manage API keys…","soft",()=>call("keys").catch(toast)),
     button("Ask ChatGPT…","soft",ask));
   if(state.work&&state.view==="all")tools.append(button("All works","soft",()=>openCitations()));
 }
 function ask(){
   const dlg=el("dialog"),info=el("p","","This sends saved totals and coverage through your signed-in Codex CLI. No paper titles, quotations or PDFs are included.");
   const controls=el("div","tools"), send=button("Send counts and coverage","primary",async()=>{
     send.disabled=true;info.textContent="Preparing summary…";
     try{const r=await call("agent-summary",{confirmed:true});info.textContent=r.message}
     catch(err){info.textContent=err.message;send.disabled=false}
   });
   controls.append(send,button("Close","soft",()=>dlg.close()));
   dlg.append(el("h2","","Ask ChatGPT"),info,controls);dlg.onclose=()=>dlg.remove();document.body.append(dlg);dlg.showModal();
 }
 function start(){
   const notice=el("div");notice.id="cw-notice";notice.hidden=true;notice.setAttribute("role","status");document.body.append(notice);
   for(const [id,items] of [["docType",window.cwSourceTypes],["indexEvidence",window.cwIndexFilters]]){
     for(const [value,title] of list(items))$(id).append(new Option(title,value));
   }
   if(native){
     state.view="overview";
     const tool=$("weekly").parentNode;
     tool.replaceChildren(button("Refresh view","soft",()=>refresh().catch(toast)),button("Update citations","primary",update));
     $("find-work").textContent="Find a work · ⌘K";
     const bottom=document.querySelector(".rail-bottom");
     bottom.replaceChildren(button("Add PDFs…","soft",add),button("Citation workbook","soft",()=>choose("workbook")),
       button("Library guide","soft",()=>choose("help")),button("Connect a local agent…","soft",()=>call("agent").catch(toast)),
       button("Prepare an AI update","soft",()=>ai(state.view==="searches")));
     document.addEventListener("click",event=>{
       const a=event.target.closest("a[href]");if(!a)return;
       const href=a.getAttribute("href");
       if(/^https?:\/\//i.test(href))return;
       event.preventDefault();
       if(href===data.guide_url){choose("help");return}
       if(href==="citation_tracker.xlsx"){call("workbook").catch(toast);return}
       const [resource,fragment=""]=href.split("#",2);
       if(/\.pdf$/i.test(resource))pdf(decodeURIComponent(resource),Number(new URLSearchParams(fragment).get("page"))||1);
     },true);
     document.addEventListener("keydown",event=>{
       if(!event.metaKey||event.ctrlKey||event.altKey||document.querySelector("dialog[open]"))return;
       const k=event.key.toLowerCase(),views=["overview","all","inbox","review","searches","contexts","help"];
       if(/^[0-6]$/.test(k))choose(views[Number(k)],["1","4","5"].includes(k)?state.work:"");
       else if(k==="k")openPicker();
       else if(k==="r")event.shiftKey?refresh().catch(toast):update();
       else if(k==="o")add();
       else if(k==="f"){if($("search").hidden)choose("all",state.work);$("search").focus()}
       else if(k==="p")call("print").catch(toast);
       else if(k==="b")choose("workbook");
       else return;
       event.preventDefault();
     });
   }
   render();
 }
 return {start,native,call,reply,copy,pdf,saveState,restoreState,titles,go:choose,sources,
    sufficient,refresh,update,scan,add,toast,renderExtra,nav};
})();
