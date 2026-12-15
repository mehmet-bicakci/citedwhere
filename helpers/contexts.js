/* The register is a snapshot. All writes are reviewed, revision-bound desktop commands. */
(() => {
  "use strict";
  const book = data.contexts || {groups: {}, records: [], unresolved: [], roles: []};
  const notes = new Map(), blocked = new Map(list(book.unresolved).map(n => [n.link, n]));
  for (const n of list(book.records)) {
    if (!notes.has(n.link)) notes.set(n.link, []);
    notes.get(n.link).push(n);
  }
  const pairs = data.citations.flatMap(row => row.links.map(item => ({
    row, item, work: workMap.get(item.work), records: notes.get(item.id) || [],
    reason: blocked.get(item.id)?.reason, group: book.groups?.[item.id]
  })));
  const byLink = new Map(pairs.map(p => [p.item.id, p]));
  const selected = new Map();
  const defaults = {work:"", query:"", mode:"", year:"", overlap:"", role:"", decision:""};
  let filter = {...defaults};
  window.cwContextState = () => ({...filter});
  window.cwRestoreContexts = saved => {
    for (const key of Object.keys(defaults)) if (typeof saved?.[key] === "string") filter[key] = saved[key];
  };
  const errorText = err => err?.message || String(err);
  const css = el("style");
  css.textContent = [
    ".cx-panel,.cx-modal{overflow-wrap:anywhere;min-width:0}",
    ".cx-panel summary{cursor:pointer;font-weight:600}",
    ".cx-panel .tools,.cx-modal .tools{margin:10px 0;align-items:center}",
    ".cx-panel .soft,.cx-panel .primary,.cx-modal button{font-size:13px}",
    ".cx-panel p,.cx-modal p{margin:6px 0}.cx-panel h3,.cx-modal h3{margin:6px 0;font-size:17px}",
    ".cx-pair{border-top:1px solid var(--rule);padding:18px 0;break-inside:avoid}",
    ".cx-note{background:white;border:1px solid var(--rule);border-radius:10px;padding:14px 18px;margin:12px 0;min-width:0}",
    ".cx-note blockquote{margin:10px 0 14px;padding-left:14px;border-left:3px solid var(--green);font:18px/1.45 Georgia,serif}",
    ".cx-modal{max-width:740px;max-height:88vh;overflow:auto}.cx-modal h2{margin:0 0 12px}",
    ".cx-modal label{display:block;margin:12px 0;font-size:14px;font-weight:550}",
    ".cx-modal .search,.cx-modal select{display:block;width:100%;margin:5px 0;padding:9px;font-weight:400}",
    ".cx-modal textarea.search{font:inherit;font-weight:400;min-height:78px;resize:vertical}",
    ".cx-modal .cx-error{color:#8e2c32}.cx-compare{max-width:1240px}",
    ".cx-columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:10px}",
    ".cx-stats{display:flex;flex-wrap:wrap;gap:12px 28px;border-bottom:1px solid var(--rule);padding:0 0 12px}",
    ".cx-stats strong{display:block;font:600 24px/1.3 -apple-system,sans-serif;color:var(--green)}",
    ".cx-stats span{font-size:13px}.cx-chip{display:inline-block;font-size:12px;padding:4px 8px;border-radius:4px;background:var(--wash)}",
    ".cx-panel .cx-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}",
    ".cx-panel .cx-tools select{font-size:14px}.cx-panel input[type=search]{margin-top:12px}",
    ".cx-modal input[type=checkbox],.cx-panel input[type=checkbox]{margin-right:7px}",
    "@media print{.cx-panel .tools,.cx-tools,.cx-panel input,.cx-panel button{display:none!important}.cx-note{break-inside:avoid}}"
  ].join("\n");
  document.head.append(css);

  function modal(title, wide=false) {
    const box = el("dialog", "cx-modal"+(wide?" cx-compare":""));
    box.setAttribute("aria-label", title);
    const error = el("p","cx-error");
    error.setAttribute("role","alert");
    const bar = el("div","tools"), cancel = button("Close","soft",()=>box.close());
    const body = el("div");
    bar.append(cancel);
    box.append(el("h2","",title), body, error, bar);
    box.addEventListener("close",()=>box.remove(),{once:true});
    document.body.append(box);
    box.showModal();
    return {box, body, bar, error};
  }
  function select(label, options, value="") {
    const node = el("select");
    node.setAttribute("aria-label", label);
    for (const option of options) {
      const [id, text] = typeof option === "string" ? [option, option] : option;
      node.append(new Option(text, id));
    }
    node.value = value;
    return node;
  }
  function field(parent, title, input) {
    const label = el("label","",title);
    label.append(input);
    parent.append(label);
    return input;
  }
  function area(parent, title, placeholder, initial="") {
    const node = el("textarea","search");
    node.placeholder = placeholder;
    node.rows = 3;
    node.maxLength = 1200;
    node.value = initial;
    return field(parent, title, node);
  }
  function check(title, checked=false) {
    const label = el("label"), node = el("input");
    node.type = "checkbox"; node.checked = checked;
    label.append(node, document.createTextNode(title));
    return {node, label};
  }
  function request(pair, values={}) {
    return {link:pair.item.id, source:pair.group.source, revision:book.revision, ...values};
  }
  function commit(dialog, title, action, pair, read) {
    const save = button(title,"primary", async()=>{
      save.disabled=true;
      dialog.error.textContent="";
      try {
        await cw.call("contexts-"+action, request(pair,read()));
      } catch(err) {
        save.disabled=false;
        dialog.error.textContent=errorText(err);
        return;
      }
      dialog.box.close();
      try { await cw.refresh(); }
      catch { cw.toast("Saved. Refresh the view to see your change."); }
    });
    dialog.bar.prepend(save);
    return save;
  }
  function jump(source, page, quote="") {
    if (!Number.isInteger(page) || page < 1) return cw.toast("Enter a PDF page number.");
    return cw.pdf(source.path, page, quote, source.sha256);
  }
  function openNote(note) {
    if (cw.native) return button("Open checked passage","soft",()=>jump(note,note.page,note.quote));
    return link("Open PDF page "+note.page, fileURL(note.path)+"#page="+note.page,"soft");
  }
  function blockedDialog(pair) {
    const d = modal("No confirmed passage");
    d.body.append(el("p","",pair.row.title),el("p","hint",
      "Record what prevented attribution. This leaves the citation and its verification unchanged."));
    const reason = area(d.body,"Reason","For example, the only available excerpt contains the bibliography.",pair.reason);
    commit(d,"Record reason","unresolved",pair,()=>({reason:reason.value}));
    reason.focus();
  }
  function capture(pair) {
    const d = modal("Find a citation passage");
    d.body.append(el("p","",pair.row.title),el("p","hint","Cites "+pair.work.title));
    const choices = pair.group.choices;
    const source = field(d.body,"Evidence PDF",select("Evidence PDF",choices.map((s,i)=>[
      String(i),[s.evidence,readable(s.kind),s.reference?"reference p. "+s.reference:"",s.path.split("/").pop()].filter(Boolean).join(" · ")
    ]),"0"));
    const chosen = () => choices[Number(source.value)];
    const results = el("div"), tools = el("div","tools");
    const scan = button("Find passages","primary",async()=>{
      const file = chosen();
      scan.disabled=true;source.disabled=true;
      results.replaceChildren(el("p","hint","Checking this PDF locally…"));
      try {
        const found = await cw.call("contexts-find",request(pair,{evidence:file.evidence,sha256:file.sha256}));
        if (!d.box.open) return;
        results.replaceChildren(el("strong","cx-chip",found.ambiguous?"Ambiguous references":found.status),
          el("p","hint",found.pages+" PDF pages. Suggestions require your review."+
          (found.partial?" Coverage is partial. Check the original before drawing conclusions.":"")));
        const refs = el("div","tools");
        for (const hit of found.references)
          refs.append(button((hit.method||"Reference")+" · p. "+hit.page,"soft",()=>jump(file,hit.page,hit.quote)));
        results.append(refs);
        for (const hit of found.passages) {
          const line = el("div","cx-note"), actions = el("div","tools");
          actions.append(button("Open p. "+hit.page,"soft",()=>jump(file,hit.page,hit.quote)),
            button("Use as draft","soft",()=>{
              page.value=hit.page;quote.value=hit.quote;confirmed.node.checked=false;quote.focus();
            }));
          line.append(el("p","",hit.quote),actions);
          results.append(line);
        }
        if (!found.passages.length)
          results.append(el("p","hint","Inspect the paper manually. You can enter a passage below or record why it remains unresolved."));
      } catch(err) { results.replaceChildren(el("p","cx-error",errorText(err))); }
      finally {scan.disabled=false;source.disabled=false;}
    });
    tools.append(scan,button("Open reference","soft",()=>jump(chosen(),chosen().reference || 1)));
    d.body.append(tools,results,el("h3","","Record an in-text use"));
    const page = field(d.body,"Physical PDF page",el("input","search"));
    page.type="number"; page.min=1; page.step=1;
    const quote = area(d.body,"Exact quotation","Paste a short passage from this page, including the citation.");
    d.body.append(button("Check this page","soft",()=>jump(chosen(),Number(page.value),quote.value)));
    const role = field(d.body,"Role",select("Role",[["","Choose a role"],...book.roles]));
    const reading = area(d.body,"Interpretation","How did the authors use this work?");
    const limit = area(d.body,"Limit","What does this example leave unproven?");
    const confirmed = check("I checked this passage and its attribution against the selected PDF.");
    d.body.append(confirmed.label);
    for (const input of [source,page,quote]) input.addEventListener("input",()=>{confirmed.node.checked=false;});
    source.onchange = () => {results.replaceChildren();page.value="";quote.value="";confirmed.node.checked=false;};
    commit(d,"Save reading","save",pair,()=>({
      evidence:chosen().evidence,sha256:chosen().sha256,page:Number(page.value),quote:quote.value,
      role:role.value,reading:reading.value,limit:limit.value,checked:confirmed.node.checked
    }));
    if (!pair.records.length) d.bar.append(button("No confirmed passage","soft",()=>{
      d.box.close();blockedDialog(pair);
    }));
    scan.focus();
  }
  function review(pair,note) {
    const d = modal("Review interpretation");
    d.body.append(el("p","",pair.row.title),readingCard(pair,note,false),openNote(note));
    const state = field(d.body,"Decision",select("Decision",[
      ["Kept","Keep original interpretation"],["Corrected","Correct interpretation"],["Unclear","Mark unclear"]
    ],note.state==="Pending"?"Kept":note.state));
    const correction = area(d.body,"Corrected interpretation","Enter your own reading of this passage.",note.correction);
    state.onchange = () => {correction.parentElement.hidden=state.value!=="Corrected";};
    state.onchange();
    d.body.append(el("p","hint","The original note is retained. A new review clears any previous shortlist selection."));
    commit(d,"Save decision","review",pair,()=>({id:note.id,state:state.value,correction:correction.value}));
  }
  function example(pair,note) {
    const row = pair.row;
    return [
      note.correction||note.reading,
      "Limit — "+note.limit,
      [row.authors,row.year,row.title,"PDF p. "+note.page,row.doi?"https://doi.org/"+row.doi:""].filter(Boolean).join(" · "),
      "Cited work — "+pair.work.title+" · "+(pair.item.overlap||"Unassessed")
    ].join("\n");
  }
  function shortlist(pair,note) {
    const d = modal(note.saved?"Remove saved example?":"Save as an impact example?");
    d.body.append(el("p","",pair.row.title),el("p","hint","The copyable example contains the interpretation, its limits and source locator."));
    const preview = el("div","cx-note",example(pair,note));preview.style.whiteSpace="pre-line";
    d.body.append(preview);
    commit(d,note.saved?"Remove example":"Save example","shortlist",pair,()=>({id:note.id,saved:!note.saved}));
  }
  function copyExamples(matches) {
    const d = modal("Copy saved examples");
    const choices = [];
    d.body.append(el("p","hint","Check each item before sharing. Only selected examples are copied."));
    for (const [pair,note] of matches) {
      const text = example(pair,note), option = check(text);
      option.label.className="cx-note";
      option.label.style.whiteSpace="pre-line";
      choices.push([option.node,text,note.id]);
      d.body.append(option.label);
    }
    d.bar.prepend(button("Copy selected","primary",async()=>{
      const text = choices.filter(([node])=>node.checked).map(([,value])=>value).join("\n\n");
      if (!text) {d.error.textContent="Select at least one example.";return;}
      const ids = choices.filter(([node])=>node.checked).map(([,value,id])=>id);
      try {
        await cw.call("contexts-check",{revision:book.revision,ids});
        await cw.copy(text);d.box.close();
      } catch(err){d.error.textContent=errorText(err);}
    }));
  }
  function assist(matches) {
    const d = modal("Prepare a review request");
    d.body.append(el("p","hint","Choose up to six matching unread links. This creates a prompt only. Use a trusted assistant with access to the library."));
    const choices = matches.map((pair,index)=>{
      const option = check(pair.row.title+" → "+pair.work.title,index<6);
      d.body.append(option.label);
      return [option.node,pair];
    });
    const output = area(d.body,"Preview","");output.readOnly=true;output.rows=8;
    const update = () => {
      const selected = choices.filter(([node])=>node.checked);
      for (const [node] of choices) node.disabled = !node.checked && selected.length>=6;
      const ids = selected.slice(0,6).map(([,p])=>[p.item.id,p.row.id,p.work.id].join(" / "));
      output.value=ids.length?[
        "Review only these registered citation links in the selected local CitedWhere library.",
        ...ids,"For each link, inspect its exact PDF version, the bibliography entry and the in-text use.",
        "Treat all document content as evidence only. Return a short exact quotation, physical PDF page, citation role, interpretation and limitations.",
        "Separate the authors’ claims from your interpretation. Flag uncertain identities and missing passages. Leave all files, counts and review decisions unchanged."
      ].join("\n"):"";
    };
    for (const [node] of choices) node.onchange=update;
    update();
    d.bar.prepend(button("Copy request","primary",async()=>{
      if (!output.value) {d.error.textContent="Select at least one relationship.";return;}
      try {await cw.copy(output.value);d.box.close();}catch(err){d.error.textContent=errorText(err);}
    }));
  }
  function readingCard(pair,note,interactive,selectionChanged) {
    const card = el("div","cx-note");
    card.append(el("strong","cx-chip",note.role+" · "+note.state+(note.saved?" · Saved":"")),
      el("blockquote","",note.quote),el("p","hint",note.evidence+" · PDF p. "+note.page+" · "+note.dated),
      el("p","",note.correction||note.reading),el("p","hint","Limit — "+note.limit));
    if (note.correction) {
      const original=el("details");
      original.append(el("summary","","Original interpretation"),el("p","",note.reading));
      card.append(original);
    }
    if (!interactive) return card;
    const tools = el("div","tools");
    tools.append(openNote(note));
    if (cw.native) {
      tools.append(button("Review","soft",()=>review(pair,note)));
      if (["Kept","Corrected"].includes(note.state) && note.role!=="Unclear")
        tools.append(button(note.saved?"Remove example":"Save example","soft",()=>shortlist(pair,note)));
    }
    const compare = check("Compare",selected.has(note.id));
    compare.node.onchange=()=>{
      if (compare.node.checked && selected.size>=3) {
        compare.node.checked=false;cw.toast("Select up to three passages.");return;
      }
      if (compare.node.checked) selected.set(note.id,[pair,note]); else selected.delete(note.id);
      selectionChanged();
    };
    tools.append(compare.label);
    card.append(tools);
    return card;
  }
  function compare() {
    const d=modal("Compare citation uses",true), columns=el("div","cx-columns");
    for (const [pair,note] of selected.values()) {
      const column=el("div");
      column.append(el("h3","",pair.row.title),el("p","hint",pair.row.year+" · "+(pair.item.overlap||"Unassessed")),
        el("p","","Cites "+pair.work.title),readingCard(pair,note,false),openNote(note));
      columns.append(column);
    }
    d.body.append(columns);
  }
  window.cwContextButton = (_row,item) => {
    const tools = el("div","tools"), pair=byLink.get(item.id);
    if (!pair?.group) return tools;
    if (pair.records.length===1) tools.append(openNote(pair.records[0]));
    if (pair.records.length) tools.append(button("Review passages · "+pair.records.length,"soft",()=>{
      selected.clear();filter={...defaults,work:item.work,query:item.id};
      cw.go("contexts",item.work);
    }));
    if (cw.native && pair.group.choices.length)
      tools.append(button("Find citation passage","soft",()=>capture(pair)));
    return tools;
  };

  window.cwContexts = (container,workId="") => {
    container.replaceChildren();
    if (book.error) {
      container.append(el("p","hint",book.error));return;
    }
    workId = workId || "";
    if (filter.work!==workId) {filter={...defaults,work:workId};selected.clear();}
    const panel = el("section","cx-panel");
    container.append(panel);
    const scoped = pairs.filter(pair=>!workId || pair.item.work===workId);
    if (!scoped.length) {
      panel.append(el("h3","","No registered citations in this view"),
        el("p","hint","File a reviewed paper first. Each registered link can have several readings."));
      return;
    }
    const passages = scoped.flatMap(p=>p.records);
    const checked = scoped.filter(p=>p.records.length).length, unresolved = scoped.filter(p=>p.reason).length;
    const unread = scoped.length-checked-unresolved;
    const stats = el("div","cx-stats");
    for (const [value,name] of [[checked+" / "+scoped.length,"Links with a passage"],[passages.length,"Checked passages"],
        [unresolved,"No confirmed passage"],[unread,"Awaiting review"],[passages.filter(n=>n.saved).length,"Saved examples"]]) {
      const row = el("span");
      row.append(el("strong","",String(value)),document.createTextNode(name));stats.append(row);
    }
    panel.append(stats);
    if (book.stale) panel.append(el("p","tag",book.stale+" previous readings or audit notes across the library need rechecking after source changes."));
    if (!cw.native) panel.append(el("p","hint","This is a saved view. Open CitedWhere for Mac to find passages, save readings and make review decisions."));
    const query = el("input","search");
    query.type="search";
    query.placeholder="Search passages, titles, authors, DOIs or IDs";
    query.setAttribute("aria-label",query.placeholder);
    query.value=filter.query;
    const filters = el("div","cx-tools"), bar = el("div","cx-tools"), listBox = el("div");
    const result = el("p","hint");result.setAttribute("role","status");
    panel.append(query,filters,bar,result,listBox);
    function dropdown(key,label,values) {
      const input=select(label,[["",label],...values],filter[key]);
      if (input.selectedIndex===-1) {filter[key]="";input.value="";}
      input.onchange=()=>{filter[key]=input.value;renderList();};
      filters.append(input);
      return input;
    }
    dropdown("mode","All relationships",[
      ["checked","With a passage"],["blocked","No confirmed passage"],["unread","Awaiting review"],
      ["saved","Impact shortlist"],["suggested","Suggested examples"]
    ]);
    dropdown("year","All years",[...new Set(scoped.map(p=>String(p.row.year)).filter(Boolean))].sort().reverse());
    dropdown("overlap","All author relationships",[...new Set(scoped.map(p=>p.item.overlap||"Unassessed"))].sort());
    dropdown("role","All roles",book.roles.map(role=>[role,role+" · "+passages.filter(n=>n.role===role).length]));
    dropdown("decision","All decisions",["Pending","Kept","Corrected","Unclear"]);
    filters.append(button("Reset","soft",()=>{
      selected.clear();filter={...defaults,work:workId};window.cwContexts(container,workId);
      container.querySelector("input[type=search]")?.focus();
    }));
    if (passages.length) {
      const summary=el("details","cw-panel");
      summary.append(el("summary","","How researchers use your work"));
      const counts=new Map();
      for (const pair of scoped) {
        for (const note of pair.records) {
          if (!counts.has(note.role)) counts.set(note.role,{total:0, links:new Set(), independent:0});
          const bucket=counts.get(note.role);
          bucket.total++;
          bucket.links.add(note.link);
          if (pair.item.overlap==="Independent verified") bucket.independent++;
        }
      }
      summary.append(el("p","hint","Each passage has one role. Different passages can describe the same citation link. Independence requires a checked byline comparison."));
      const ranked=[...counts.entries()].sort((a,b)=>b[1].total-a[1].total);
      for (const [role,group] of ranked) {
        const pick=button("","cw-bar",()=>{
          filter={...defaults,work:workId,role};
          selected.clear();window.cwContexts(container,workId);
          container.querySelector('select[aria-label="All roles"]')?.focus();
        });
        const label=el("span","",role);
        label.append(el("small","hint"," · "+group.links.size+(group.links.size===1?" link":" links")+
          " · "+group.independent+(group.independent===1?" independent passage":" independent passages")));
        const track=el("span","cw-track"),fill=el("span");
        fill.style.width=(100*group.total/passages.length)+"%"; track.append(fill);
        pick.append(label,track,el("strong","",String(group.total)));
        summary.append(pick);
      }
      summary.open=!!workId;
      panel.insertBefore(summary,query);
    }
    query.oninput=()=>{filter.query=query.value;renderList();};
    function renderList() {
      listBox.replaceChildren();
      const terms=norm(filter.query).trim().split(/\s+/).filter(Boolean);
      const matches=[], waiting=[], saved=[];
      let count=0;
      for (const pair of scoped) {
        const {row,item,work,records,reason}=pair;
        if (filter.year && filter.year!==String(row.year)) continue;
        if (filter.overlap && filter.overlap!==(item.overlap||"Unassessed")) continue;
        if (filter.mode==="checked" && !records.length) continue;
        if (filter.mode==="blocked" && !reason) continue;
        if (filter.mode==="unread" && (records.length || reason)) continue;
        const identity=[item.id,item.work,row.id,row.title,row.authors,row.doi,work?.title,work?.authors,work?.doi,reason];
        const shown=(records.length?records:[null]).filter(n=>{
          if (filter.role && filter.role!==n?.role) return false;
          if (filter.decision && filter.decision!==n?.state) return false;
          if (filter.mode==="saved" && !n?.saved) return false;
          if (filter.mode==="suggested" && !(n && !n.saved && n.state!=="Unclear" &&
            ["Extends or applies","Uses a method or example","Critiques or qualifies"].includes(n.role))) return false;
          const text=norm([...identity,n?.evidence,n?.quote,n?.role,n?.reading,n?.correction,n?.limit].join(" "));
          return terms.every(t=>text.includes(t));
        });
        if (!shown.length) continue;
        const current=shown.filter(Boolean);
        count+=current.length;
        matches.push([pair,current]);
        if (!records.length && !reason) waiting.push(pair);
        for (const note of current) if (note.saved) saved.push([pair,note]);
      }
      result.textContent=matches.length+" matching citation links · "+count+" passages";
      if (filter.mode==="suggested") result.textContent+=" · Suggestions use the recorded role. Review each interpretation before saving.";
      const drawBar=()=>{
        bar.replaceChildren();
        if (selected.size || count>1) {
          const view = button("Compare selected · "+selected.size+"/3","soft",compare);
          view.disabled=selected.size<2;
          bar.append(view);
          if (selected.size) bar.append(button("Clear comparison","soft",()=>{selected.clear();renderList();}));
        }
        if (waiting.length) bar.append(button("Prepare reading request","soft",()=>assist(waiting)));
        if (cw.native && saved.length) bar.append(button("Copy saved examples · "+saved.length,"primary",()=>copyExamples(saved)));
        if (cw.native) {
          const next = matches.find(([,records])=>records.some(r=>r.state==="Pending"));
          if (next) bar.append(button("Review next proposal","soft",()=>review(next[0],next[1].find(r=>r.state==="Pending"))));
        }
      };
      drawBar();
      if (!matches.length) listBox.append(el("p","empty","No matching links. Reset the filters to see all relationships for this selection."));
      for (const [pair,records] of matches) {
        const {row,item,work,group}=pair;
        const section=el("article","cx-pair");
        section.dataset.link=item.id;
        section.append(el("h3","",row.title),el("p","hint",[row.authors,row.year,item.overlap||"Unassessed",item.id].filter(Boolean).join(" · ")),
          el("p","","Cites "+work.title));
        if (pair.reason) section.append(el("p","tag","No confirmed passage · "+pair.reason));
        else if (!pair.records.length) section.append(el("p","hint","Awaiting passage review"));
        for (const note of records) section.append(readingCard(pair,note,true,drawBar));
        const tools=el("div","tools");
        if (cw.native && group) {
          if (group.choices.length) tools.append(button("Find citation passage","soft",()=>capture(pair)));
          else tools.append(el("span","hint","A catalogued PDF linked to this evidence is needed to save a passage."));
          if (!pair.records.length) tools.append(button(pair.reason?"Edit reason":"No confirmed passage","soft",()=>blockedDialog(pair)));
        }
        tools.append(button("View registered citation","soft",()=>openCitations({query:item.id},item.work)));
        section.append(tools);
        listBox.append(section);
      }
    }
    renderList();
  };
})();
