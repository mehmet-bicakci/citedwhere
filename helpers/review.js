/* Guided intake and per-relationship decisions. All file mutations go through the local engine. */
(() => {
"use strict";
const sheet = el("style");
sheet.textContent = `
dialog.rv {width:min(760px,94vw);max-height:90vh;padding:24px;overflow:auto;text-align:left}
.rv h2,.rv h3,.rv p{margin:0 0 10px}.rv h3{margin-top:15px}
.rv .rvgrid {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(224px,100%),1fr));gap:10px}
.rv label {display:block;font:600 13px/1.5 -apple-system,sans-serif;min-width:0;margin:6px 0}
.rv :is(input:not([type=checkbox]),select,textarea){box-sizing:border-box;display:block;width:100%;min-width:0;max-width:100%;padding:10px;background:white;color:#282b2a;border:1px solid #bbb9b0;border-radius:7px;font:400 14px/1.35 -apple-system,sans-serif}
.rv textarea {min-height:74px;height:80px;resize:vertical}
.rv input[type=checkbox]{width:17px;height:17px;vertical-align:middle;margin:0 7px 0 0}
.rv .rvgroup {margin:14px 0;border:1px solid #d6d5cc;background:#ffffffa8;padding:15px;border-radius:10px;overflow-wrap:anywhere}
.rv .rvactions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
.rv .rvmessage{white-space:pre-wrap;overflow-wrap:anywhere;background:#f8eaea;color:#842a39;border-radius:6px;padding:10px;margin:12px 0}
.rv .rvmessage:empty{display:none}.rv .rvlabel{white-space:pre-wrap;overflow-wrap:anywhere}
.rv .rvgroup summary{font-weight:600;cursor:pointer}
`;
document.head.append(sheet);
const evidence = data.review || {};
const fields = {Title:"Title",Authors:"Full byline",Venue:"Publication",Metadata_Notes:"Notes",
                Priority:"Priority",Required_Action:"Next action",Notes:"Notes"};
const hint = value => el("p","hint",value);
const workLabel = id => id+" · "+(workMap.get(id)?.title || "Tracked work");
function actions(...items) {
  const box = el("div","rvactions");
  box.append(...items);
  return box;
}
function control(label, box, options = {}) {
  const field = el("label","",label);
  const x = el(options.items ? "select" : options.long ? "textarea" : "input");
  if (options.items) {
    for (const item of options.items) {
      const [id,title] = Array.isArray(item) ? item : [item,item];
      x.add(new Option(title,id));
    }
  } else if (options.check) {
    x.type = "checkbox"; x.checked = !!options.value;
  } else if (options.max) {
    x.type = "number"; x.min = String(options.min || 1); x.max = String(options.max);
  } else {
    x.maxLength = 8000;
  }
  if (options.value != null && !options.check) x.value = options.value;
  if (options.placeholder) x.placeholder = options.placeholder;
  if (options.check) field.prepend(x); else field.append(x);
  box.append(field);
  return x;
}
function windowFor(title) {
  const dialog = el("dialog","rv");
  dialog.setAttribute("aria-label",title);
  const body = el("div"), message = el("div","rvmessage");
  message.setAttribute("role","alert");
  const exit = button("Cancel","soft",()=>dialog.close());
  const footer = actions(exit);
  dialog.append(el("h2","",title),body,message,footer);
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
  function fail(err) {message.textContent = err?.message || String(err); message.scrollIntoView({block:"nearest"});}
  function act(title, fn, cls="primary") {
    const b = button(title,cls,async()=>{
      message.textContent = "";
      b.disabled = true;
      try { await fn(); } catch(err) { fail(err); } finally { b.disabled = false; }
    });
    return b;
  }
  async function save(action, payload) {
    if (dialog.dataset.saving) return;
    dialog.dataset.saving = "true";
    const cancel = e=>e.preventDefault();
    dialog.addEventListener("cancel",cancel);
    exit.disabled = true;
    try {
      const result = await cw.call(action,{...payload,version:evidence.version});
      dialog.close();
      cw.toast(result.message || "Saved");
      try {await cw.refresh();} catch {cw.toast("Saved changes. Use Refresh view to see them.");}
    } finally {
      delete dialog.dataset.saving; exit.disabled=false;
      dialog.removeEventListener("cancel",cancel);
    }
  }
  return {body,footer,act,save,fail,dialog};
}
function brief(item) {
  return {pdf:item.path,sha256:evidence.hashes[item.path]};
}
function pdfPage(item,page,quote="") {
  if (!Number.isInteger(page) || page<1 || page>item.pages) throw new Error("Enter a page in this PDF.");
  return cw.pdf(item.path,page,quote,evidence.hashes[item.path]);
}
function reviewFile(item) {
  const ui = windowFor("Review citation evidence");
  const {body,act,footer} = ui;
  const meta = item.metadata || {};
  const outset = el("div"), verify = el("div"); verify.hidden = true;
  body.append(outset,verify);
  outset.append(hint(item.name+" · "+item.pages+" pages. Check all suggested details against the PDF."),
    actions(act("Open title page",()=>pdfPage(item,1),"soft")));
  const grid = el("div","rvgrid"); outset.append(grid);
  const title = control("Citing publication title",grid,{value:meta.title});
  const authors = control("Full byline, separated by semicolons",grid,{value:meta.authors});
  const surname = control("First author’s family name",grid);
  const year = control("Publication year",grid,{value:meta.year,min:1000,max:2999});
  const venue = control("Publication or publisher",grid);
  const doi = control("Citing DOI, if verified",grid,{value:meta.doi});
  const url = control("Source URL, if available",grid);
  const kind = control("Copy held",grid,{items:[["","Select the copy"],["full_text","Complete text"],["excerpt","Evidence excerpt"]]});
  const tier = control("Reference evidence",grid,{items:[["","Select the source"],"Publisher verified","Institution verified","Excerpt only"]});
  const matches = data.citations.filter(row=>list(item.existing_citers).some(x=>x.citer_id===row.id));
  for (const row of matches) {
    outset.append(act("Use fields from "+row.id+" · "+row.title,()=>{
      title.value=row.title; authors.value=row.authors; year.value=row.year;
      venue.value=row.venue || ""; doi.value=row.doi || ""; url.value=row.url || "";
    },"soft"));
  }
  outset.append(el("h3","","References you checked"),
      hint("Add each work cited by this source. Record physical PDF pages, beginning at 1. A page suggestion needs your review."));
  const targets=el("div"); outset.append(targets);
  const rows=new Map();
  function addTarget(work="") {
    const block=el("section","rvgroup");
    targets.append(block);
    const target=control("Cited work",block,{items:[["","Select a work"],...data.works.map(w=>[w.id,workLabel(w.id)])],value:work});
    const info=el("p","hint"), suggestions=el("div");
    block.append(info);
    const search=act("Find passages and references",async()=>{
      const work=target.value;
      if(!work)throw new Error("Choose the work first.");
      const found=await cw.call("contexts-find",{work,inbox:item.path,sha256:brief(item).sha256});
      if(work!==target.value)return;
      suggestions.replaceChildren(hint(found.status+(found.partial?" · partial scan":"")+" · Inspect the PDF to confirm."));
      for(const [label,hits,input] of [["Passage",found.passages,passage],["Reference",found.references,page]]){
        for(const hit of list(hits)){
          const jump=act(label+" · page "+hit.page,async()=>{
            await pdfPage(item,hit.page,hit.quote);
            input.value=hit.page;
          },"soft");
          suggestions.append(jump,hint(hit.quote));
        }
      }
    },"soft");
    block.append(search,suggestions);
    const pages=el("div","rvgrid"); block.append(pages);
    const page=control("Reference page",pages,{max:item.pages});
    const passage=control("In-text page, if confirmed",pages,{max:item.pages});
    block.append(actions(act("Open reference",()=>pdfPage(item,Number(page.value)),"soft"),
                         act("Open passage",()=>pdfPage(item,Number(passage.value)),"soft")));
    const overlap=control("Author overlap",block,{items:[["","Keep prior assessment or leave unassessed"],
      "Independent verified","No known overlap","Coauthor overlap","Self-citation"]});
    const notes=control("Evidence notes and byline comparison",block,{long:true});
    function update(){
      const w=workMap.get(target.value), hintRow=list(item.target_hints).find(h=>h.work_id===target.value);
      info.textContent=w?[w.authors,w.year,w.doi,hintRow?.pdf_pages?.length?"Suggested pages "+hintRow.pdf_pages.join(", "):""].filter(Boolean).join(" · "):"";
      suggestions.replaceChildren();page.value="";passage.value="";overlap.value="";notes.value="";
    }
    target.onchange=update;update();
    block.append(act("Remove from this review",()=>{rows.delete(block);block.remove();},"soft"));
    rows.set(block,()=>({work_id:target.value,page:Number(page.value),passage:passage.value?Number(passage.value):null,
                         overlap:overlap.value,notes:notes.value.trim()}));
  }
  addTarget(list(item.target_hints).length===1?item.target_hints[0].work_id:"");
  outset.append(act("Add another cited work",()=>addTarget(),"soft"));
  const keep=control("Keep the inbox copy for more checks",outset,{check:true,value:list(item.target_hints).length>1});
  let pending;
  const back=act("Edit details",()=>{outset.hidden=false;verify.hidden=true;footer.replaceChildren(cancel,next);},"soft");
  const cancel=footer.firstChild;
  const next=act("Review filing",()=>{
    if(![title,authors,surname,year,kind,tier].every(x=>x.value.trim() && x.checkValidity()))throw new Error("Check title, authors, family name, year, copy and evidence.");
    const links=Array.from(rows.values(),read=>read());
    const ids=new Set(links.map(x=>x.work_id));
    if(!links.length||links.length!==ids.size||links.some(x=>!x.work_id||!Number.isInteger(x.page)||x.page<1||x.page>item.pages||
      (x.passage!==null&&(!Number.isInteger(x.passage)||x.passage<1||x.passage>item.pages))))throw new Error("Choose distinct works and valid page numbers for each reference.");
    const remaining=list(item.target_hints).some(h=>!ids.has(h.work_id));
    pending={...brief(item),title:title.value.trim(),authors:authors.value.trim(),surname:surname.value.trim(),year:Number(year.value),
      venue:venue.value.trim(),doi:doi.value.trim(),source_url:url.value.trim(),kind:kind.value,verification:tier.value,
      links,keep:keep.checked||remaining,confirmed:true};
    verify.replaceChildren(el("h3","",pending.title),el("p","",[pending.authors,pending.year,pending.venue,pending.doi,pending.source_url].filter(Boolean).join(" · ")),
      hint(item.name+" · "+kind.selectedOptions[0].textContent+" · "+tier.value));
    for(const link of links)verify.append(el("p","rvgroup",[workLabel(link.work_id),"Reference p. "+link.page,link.passage?"In-text p. "+link.passage:"",link.overlap,link.notes].filter(Boolean).join(" · ")));
    verify.append(hint(pending.keep?"The inbox copy stays for further review.":"The inbox copy will be removed after successful filing."));
    const checked=control("I checked this source, version, byline and each selected reference in the PDF.",verify,{check:true});
    const apply=act("Confirm and file",async()=>{
      if(!checked.checked)throw new Error("Confirm the evidence checks before filing.");
      await ui.save("review-file",pending);
    });
    footer.replaceChildren(cancel,back,apply);outset.hidden=true;verify.hidden=false;ui.dialog.scrollTop=0;
  });
  footer.append(next);
}
function deferFile(item) {
  const ui=windowFor("Leave unresolved");
  ui.body.append(hint(item.name+" will stay in the inbox. This note applies to identical copies."));
  const reason=control("What needs checking?",ui.body,{long:true});
  ui.footer.append(ui.act("Save reason",()=>ui.save("review-wait",{...brief(item),reason:reason.value})));
}
function prepare(item) {
  const ui=windowFor("Prepare evidence excerpt");
  ui.body.append(hint(item.name+" · "+item.pages+" pages. Include identifying pages, the byline, passage and reference. The original stays in the inbox."));
  const pages=control("Original PDF pages in ascending order",ui.body,{placeholder:"1, 2, 17, 26"});
  ui.body.append(hint("The new PDF includes bookmarks linking each excerpt page to its original page number. A JSON map is saved under sources."));
  ui.footer.append(ui.act("Open original",()=>pdfPage(item,1),"soft"),
    ui.act("Create excerpt",()=>ui.save("review-prepare",{...brief(item),pages:pages.value.trim().split(/[,\s]+/).map(Number)})));
}
function question(title,description,label,action,payload){
  const ui=windowFor(title);ui.body.append(el("p","",description));
  ui.footer.append(ui.act(label,()=>ui.save(action,{...payload,confirmed:true})));
}
window.cwInbox=container=>{
  if(!cw.native)return;
  const host=container.querySelector(".intake-intro")||container;
  if(host.querySelector(".rv-tools"))return;
  const tools=host.querySelector(".tools")||host;
  tools.classList.add("rv-tools");
  tools.prepend(button("Add PDFs…","primary",()=>cw.add()));
  const intro=host.querySelector("p");
  if(intro)intro.textContent="Select PDFs or place them in your inbox. Check suggested matches against the source before filing. A new copy may need 15 seconds to settle.";
  const rows=container.querySelectorAll(".intake-item");
  list(data.intake?.items).forEach((item,index)=>{
    const row=rows[index];
    if(!row||!evidence.hashes?.[item.path])return;
    const tools=actions();
    tools.classList.add("tools");
    if(row.querySelector(".tag")&&item.status==="ready")row.querySelector(".tag").textContent="Ready for reference review";
    if(item.pages){
      const hits=list(item.existing_citers);
      const existing=hits.length===1&&data.citations.find(r=>r.id===hits[0].citer_id);
      if(item.status==="ready"&&existing&&!existing.files.length&&existing.links.length&&existing.links.every(l=>direct(l.grade))){
        tools.append(button("Auto-file verified match…","soft",()=>question(
          "Check and file the complete article?",item.name+" will be matched against "+existing.id+" · "+existing.title+
          ". The app checks published page range, pagination, DOI, byline and cited references. A complete match moves from the inbox to the existing record without adding links. Other files stay in the inbox.",
          "Check and file","review-auto",{...brief(item),id:existing.id})));
      }
      tools.append(button("Review matches…","primary",()=>reviewFile(item)),button("Prepare excerpt…","soft",()=>prepare(item)));
    }
    tools.append(button("Leave unresolved…","soft",()=>deferFile(item)));
    if(item.status==="duplicate")tools.append(button("Skip exact duplicate…","soft",()=>question(
      "Remove extra copy?",item.name+" will leave the inbox only after its registered copies are checked.",
      "Remove extra copy","review-duplicate",brief(item))));
    row.append(tools);
  });
};
async function editRow(row,sheetName) {
  const ui=windowFor("Edit "+row.id);
  const req={sheet:sheetName,id:row.id,version:evidence.version};
  const intro=hint("Loading saved fields…");ui.body.append(intro);
  try{
    const original=(await cw.call("review-edit",req)).fields;
    intro.textContent="Close the workbook in other apps before saving. Changing a byline requires checking author overlap again.";
    const form=el("div"),summary=el("div");ui.body.append(form,summary);
    const values=Object.entries(original).map(([k,v])=>[k,control(fields[k],form,{value:v,long:k!=="Priority"&&k!=="Venue"})]);
    const cancel=ui.footer.firstChild;
    const preview=ui.act("Review changes",()=>{
      const changes={};summary.replaceChildren();
      for(const [k,input] of values){
        const next=input.value.trim();
        if(next===original[k])continue;
        summary.append(el("h3","",fields[k]),el("p","rvlabel","Before · "+(original[k]||"—")),el("p","rvlabel","After · "+(next||"—")));
        changes[k]=next;
      }
      if(!Object.keys(changes).length)throw new Error("There are no changes.");
      form.hidden=true;summary.hidden=false;
      ui.footer.replaceChildren(cancel,ui.act("Back",()=>{form.hidden=false;summary.hidden=true;ui.footer.replaceChildren(cancel,preview);},"soft"),
         ui.act("Save changes",()=>ui.save("review-edit",{...req,changes,confirmed:true})));
    });
    ui.footer.append(preview);
  }catch(error){ui.fail(error);}
}
window.cwEditButton=row=>cw.native?button("Edit citation…","soft",()=>editRow(row,"Citing Works")):document.createDocumentFragment();
function decision(row,work,previous) {
  const undo=previous?.status==="excluded";
  const ui=windowFor(undo?"Reopen lead":"Record decision");
  ui.body.append(el("h3","",row.title||row.id),hint("Reported citation to "+workLabel(work)));
  const req={candidate:row.id,work,search:evidence.search};
  if(undo){
    ui.body.append(el("p","",previous.reason),hint("Undo a Review Desk exclusion and restore the preceding pending note."));
    ui.footer.append(ui.act("Undo exclusion",()=>ui.save("review-decision",{...req,decision:"undo"})));return;
  }
  const choice=control("Decision",ui.body,{items:[["note","Keep pending with a note"],["exclude","Rule out for this work"],["duplicate","Already registered as a duplicate"]]});
  const matches=[["","Select a registered link"]];
  for(const src of data.citations)for(const link of src.links)if(link.work===work)matches.push([link.id,link.id+" · "+src.title]);
  const duplicate=control("Existing citation",ui.body,{items:matches});
  duplicate.parentNode.hidden=true;choice.onchange=()=>duplicate.parentNode.hidden=choice.value!=="duplicate";
  const reason=control("Reason",ui.body,{long:true,value:previous?.reason||""});
  ui.body.append(hint("This changes only the selected lead. Citation totals stay the same."));
  ui.footer.append(ui.act("Save decision",()=>ui.save("review-decision",{...req,decision:choice.value,link:duplicate.value,reason:reason.value})));
}
window.cwReview=(container,workId="")=>{
  const box=el("div","rv");container.append(box);
  const active=el("div"),excluded=el("div"),missing=el("div"),accepted=el("div");
  const selected=id=>!workId||workId===id;
  if(!cw.native)box.append(hint("Open the Mac app to edit records and review leads."));
  for(const row of data.queue.filter(r=>selected(r.work))){
    const block=el("article","rvgroup");
    block.append(el("strong","",row.title||row.id),hint([row.id,row.status,row.authors,row.year,row.work].filter(Boolean).join(" · ")),
      el("p","","Next step · "+row.action),el("p","",row.notes));
    if(cw.native)block.append(button("Edit review…","soft",()=>editRow(row,"Review Queue")));
    active.append(block);
  }
  if(searches.source_warning||searches.load_error)box.append(el("p","rvmessage",searches.source_warning||searches.load_error));
  for(const row of searchCandidates){
    const pending=pendingSearchWorks(row);
    for(const work of list(row.work_ids).filter(selected)){
      const previous=list(row.dispositions).find(r=>r.work_id===work);
      const closed=previous?.status==="excluded";
      if((!closed&&!pending.includes(work))||list(row.known_link_work_ids).includes(work))continue;
      const block=el("article","rvgroup");
      block.append(el("strong","",row.title||row.id),hint([row.id,row.authors,row.year,row.doi].filter(Boolean).join(" · ")),
        el("p","","Reported citation to "+workLabel(work)));
      if(previous?.reason)block.append(el("p","rvlabel",previous.reason));
      const tools=actions();
      if(row.local_pdf)tools.append(button("Open PDF","soft",()=>cw.pdf(row.pdf_path,1)));
      if(safeURL(row.url))tools.append(link("Source",safeURL(row.url),"soft"));
      if(cw.native&&!searches.source_warning)tools.append(button(closed?"Undo exclusion…":"Record decision…","soft",()=>decision(row,work,previous)));
      block.append(tools);(closed?excluded:active).append(block);
    }
  }
  for(const row of data.citations){
    if(full(row)||!row.links.some(l=>selected(l.work)))continue;
    const approved=list(evidence.sufficient).includes(row.id);
    const block=el("article","rvgroup");block.append(el("strong","",row.title),hint([row.id,row.authors,row.year,row.status].filter(Boolean).join(" · ")));
    const tools=actions();
    const excerpt=row.files.find(f=>f.kind==="excerpt");
    if(excerpt)tools.append(button("Open excerpt","soft",()=>cw.pdf(excerpt.paths[0],1)));
    const source=safeURL(row.pdf_url)||safeURL(row.url);
    if(source)tools.append(link("Open source",source,"soft"));
    if(cw.native&&excerpt&&row.files.length===1)tools.append(button(approved?"Request full text…":"Accept excerpt…","soft",()=>question(
      approved?"Return to full PDF search?":"Is this excerpt sufficient?",
      approved?"The excerpt stays on file and this item returns to Find full PDFs.":"Confirm that the excerpt preserves the identity and reference evidence for every citation from this source. It will remain an excerpt.",
      approved?"Request full text":"Accept evidence","review-accept",{id:row.id,accept:!approved})));
    block.append(tools);(approved?accepted:missing).append(block);
  }
  box.append(hint("Review database leads and manual requests separately from missing PDFs. Only filing checked evidence registers a new citation."));
  for(const [label,group,opened] of [["Verify citations",active,true],["Find full PDFs",missing,true],["Accepted evidence excerpts",accepted,false],["Ruled-out leads",excluded,false]]){
    const panel=el("details","rvgroup");panel.open=opened&&group.childElementCount>0;
    panel.append(el("summary","",label+" · "+group.childElementCount),group);
    if(!group.childElementCount)group.append(hint("No matching records."));
    box.append(panel);
  }
  box.append(button("Review inbox","soft",()=>cw.go("inbox")));
};
})();
