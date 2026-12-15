/* Dated metrics and bibliographic evidence are independent of verified citation totals. */
(() => {
  const ledger = data.profiles || {observations: [], links: {}, sources: {}, pins: {}};
  const providers = {
    scholar: "Google Scholar", openalex: "OpenAlex", semantic: "Semantic Scholar",
    scopus: "Scopus", wos: "Web of Science", researchgate: "ResearchGate",
    academia: "Academia.edu", zenodo: "Zenodo", orcid: "ORCID",
    institution: "Institution", website: "Personal website"
  };
  const builtin = Object.entries(providers);
  Object.assign(providers,ledger.names || {});
  const active = Object.keys(ledger.links);
  const canCheck = () => ledger.links.openalex || ledger.links.scopus ||
    (ledger.links.semantic && ledger.batchDOIs?.length);
  const labels = {
    citations: "Citations", hIndex: "h-index", documents: "Documents",
    citing: "Citing documents", views: "Views", downloads: "Downloads"
  };
  const types = window.cwSourceTypes = Object.entries({
    article: "Journal article", conference: "Conference contribution", book: "Book",
    chapter: "Book chapter", thesis: "Thesis or dissertation", report: "Report",
    preprint: "Preprint", dataset: "Dataset", software: "Software", other: "Other document",
    unknown: "Type not recorded"
  });
  const indexes = ["scopus", "wos"];
  const levels = {document: "Document confirmed", venue: "Venue only", unknown: "No evidence saved"};
  const filters = window.cwIndexFilters = indexes.flatMap(key =>
    Object.entries(levels).map(([level, title]) => [key + "-" + level, providers[key] + " · " + title]));
  const source = row => ledger.sources[row.id] || {type: "unknown"};
  window.cwMatchesSource = (row, type, filter) => {
    const evidence = source(row);
    if (type && evidence.type !== type) return false;
    if (!filter) return true;
    const [key, level] = filter.split("-");
    return (evidence[key]?.level || "unknown") === level;
  };

  const style = document.createElement("style");
  style.textContent = [
    ".pf-box{border:1px solid var(--rule);border-radius:11px;background:white;padding:18px;margin:15px 0;overflow-wrap:anywhere;min-width:0}",
    ".pf-box h2,.pf-box h3{margin:0 0 8px;line-height:1.35;font-size:17px}",
    ".pf-box p{margin:6px 0 12px}.pf-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center}",
    ".pf-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(255px,100%),1fr));gap:10px;margin:12px 0}",
    ".pf-grid .pf-box{margin:0}.pf-grid button{font-size:13px}",
    ".pf-title{font:29px/1.26 Georgia,serif;letter-spacing:-.02em;color:var(--green)}",
    ".pf-box small,.pf-note{font-size:13px;color:var(--muted);display:block;line-height:1.5}",
    ".pf-row{display:flex;align-items:center;gap:8px;justify-content:space-between;font-size:14px;padding:8px 0;border-top:1px solid var(--rule);overflow-wrap:anywhere}",
    "button.pf-row{border:0;border-bottom:1px solid var(--rule);text-align:left;background:none;width:100%}",
    "button.pf-row:hover{color:var(--green);background:var(--wash)}.pf-row strong{font-variant-numeric:tabular-nums}",
    ".pf-choice{display:grid;gap:4px;min-width:0;margin:6px 0;font-size:13px;font-weight:600;flex:1 1 155px}",
    ".pf-choice input,.pf-choice select{width:100%;min-width:0;border:1px solid #b5c3bb;padding:9px 10px;background:white;color:var(--ink);border-radius:6px;font-size:15px;font-weight:400}",
    ".pf-box summary,.pf-dialog summary{cursor:pointer;color:var(--green);font-weight:550;padding:9px 0}",
    ".pf-box details{margin-top:8px}.pf-dialog{max-height:90vh;overflow-y:auto}",
    ".pf-dialog fieldset{margin:13px 0;padding:10px 12px;border:1px solid var(--rule);border-radius:8px;min-width:0}",
    ".pf-dialog textarea{min-height:88px}.pf-dialog [role=alert],.pf-box .pf-warning{color:#8e3426}",
    ".pf-dialog input[type=checkbox]{width:17px;height:17px;vertical-align:middle}.pf-box .pf-hist{margin:6px 0;border-top:1px solid var(--rule);padding:8px 0}",
    ".pf-hist small{margin-top:5px}.pf-box .pf-action{margin-top:12px}.pf-box select{max-width:100%;text-overflow:ellipsis}",
    "@media print{.pf-tools{display:none}.pf-box{break-inside:avoid}}"
  ].join("\n");
  document.head.append(style);
  const title = s => el("h3", "", s);
  const note = s => el("p", "pf-note", s);
  const tools = () => el("div", "pf-tools");
  const box = () => el("section", "pf-box");
  const grid = () => el("div", "pf-grid");
  const human = n => Number(n).toLocaleString();
  function today() {
    const d = new Date();
    return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
  }
  function field(parent, label, input) {
    const wrap = el("label", "pf-choice", label);
    wrap.append(input);
    parent.append(wrap);
    return input;
  }
  function input(parent, label, type, value = "", placeholder = "") {
    const item = el("input");
    Object.assign(item, {type, value, placeholder});
    if (type === "number") item.min = "0";
    if (type === "date") item.max = today();
    return field(parent, label, item);
  }
  function select(parent, label, options, value) {
    const item = el("select");
    for (const [k,v] of options) item.add(new Option(v,k));
    item.value = value;
    return field(parent, label, item);
  }
  function details(parent, label) {
    const part = el("details");
    part.append(el("summary", "", label));
    parent.append(part);
    return part;
  }
  function appendLink(parent, url, text) {
    if (url && safeURL(url)) parent.append(link(text, url, ""));
  }
  function showDialog(heading, submitText, build, save) {
    const dialog = el("dialog", "pf-dialog");
    dialog.setAttribute("aria-label", heading);
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove(), {once: true});
    const form = el("form"), footer = tools(), status = el("p", "pf-note");
    status.setAttribute("role", "alert");
    dialog.append(el("h2", "", heading), form);
    const value = build(form, status);
    const cancel = button(save ? "Cancel" : "Close", "soft", () => dialog.close());
    footer.append(cancel);
    if (save) {
      const submit = el("button", "primary", submitText);
      submit.type = "submit";
      footer.append(submit);
      form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        cancel.disabled = true;
        dialog.oncancel = e => e.preventDefault();
        status.textContent = submitText === "Send selected identifiers" ? "Checking selected profiles…" : "Saving…";
        try {
          await save(value());
        } catch (error) {
          status.textContent = error.message || String(error);
          submit.disabled = cancel.disabled = false;
          dialog.oncancel = null;
          return;
        }
        dialog.close();
        try { await cw.refresh(); }
        catch (_) { cw.toast("Saved. Refresh the view to see the change."); }
      };
    }
    form.append(status, footer);
    dialog.showModal();
  }

  function sourceDialog(row) {
    const item = source(row);
    const editable = cw.native && !ledger.error;
    showDialog("Document and index evidence", "Save review", form => {
      form.append(el("strong", "", row.title), note([row.venue, row.year, row.doi].filter(Boolean).join(" · ")));
      const type = select(form, "Document type", types, item.type);
      type.disabled = !editable;
      form.append(note("Check the exact document or the venue’s coverage in the publication year. Missing evidence leaves indexing unknown."));
      const sections = [];
      for (const key of indexes) {
        const saved = item[key] || {};
        const group = el("fieldset");
        group.append(el("legend", "", providers[key]));
        if (saved.url) appendLink(group, saved.url, "Open evidence · " + saved.date);
        const level = select(group, "Status", Object.entries(levels), saved.level || "unknown");
        const fields = el("div"), doc = el("div"), venue = el("div");
        const identifier = input(doc, key === "scopus" ? "Scopus EID" : "Core Collection accession", "text",
                                 saved.identifier || "", key === "scopus" ? "2-s2.0-…" : "WOS:…");
        const issn = input(venue, "ISSN", "text", saved.issn || "");
        const interval = tools();
        const first = input(interval, "Coverage from", "number", saved.first || "");
        const last = input(interval, "Through year", "number", saved.last || "");
        venue.append(interval);
        fields.append(doc, venue);
        const url = input(fields, "Public evidence link", "url", saved.url || "", "https://…");
        const date = input(fields, "Checked on", "date", saved.date || today());
        group.append(fields);
        function update() {
          fields.hidden = level.value === "unknown";
          doc.hidden = level.value !== "document";
          venue.hidden = level.value !== "venue";
          for (const element of fields.querySelectorAll("input")) {
            element.disabled = !editable || !!element.closest("[hidden]");
            element.required = !element.disabled;
          }
        }
        level.onchange = update;
        level.disabled = !editable;
        update();
        form.append(group);
        sections.push(() => [key, level.value === "unknown" ? null : {
          level: level.value, identifier: identifier.value.trim(), issn: issn.value.trim(),
          first: first.value, last: last.value, url: url.value.trim(), date: date.value
        }]);
      }
      return () => ({revision: ledger.revision, pin: ledger.pins[row.id], id: row.id, type: type.value,
                     ...Object.fromEntries(sections.map(read => read()))});
    }, editable ? payload => cw.call("profiles-source", payload) : null);
  }
  window.cwSourceButton = row => {
    const item = source(row);
    const summary = indexes.filter(k => item[k]).map(k => providers[k] + " · " + levels[item[k].level]);
    const text = item.type !== "unknown" || summary.length ?
      [new Map(types).get(item.type), ...summary].join(" · ") : "Document type & indexing";
    return button(text, "soft", () => sourceDialog(row));
  };

  function breakdown(container) {
    const cards = grid(), docs = box(), index = box();
    docs.append(title("Citing document types"), note("Unique sources · citation links"));
    index.append(title("Index evidence"), note("Unique sources · citation links. A source may appear in both indexes. Venue evidence does not establish individual indexing."));
    function addRow(parent, name, kind, filter) {
      const rows = data.citations.filter(row => window.cwMatchesSource(row, kind, filter));
      if (!rows.length && kind) return;
      const b = button(name, "pf-row", () => cw.sources(kind, filter));
      const n = rows.reduce((acc,row) => acc + row.links.length, 0);
      b.append(el("strong", "", human(rows.length) + " · " + human(n)));
      b.setAttribute("aria-label", name + ", " + rows.length + " sources, " + n + " citation links");
      parent.append(b);
    }
    for (const [key,label] of types) addRow(docs,label,key,"");
    if (!data.citations.length) docs.append(note("File a citation to classify its source."));
    for (const [key,label] of filters) addRow(index,label,"",key);
    docs.append(note("Open a citation’s evidence in the Mac app to review its document type and indexing."));
    cards.append(docs,index);
    container.append(cards);
  }

  function observations(provider, work = "") {
    return ledger.observations.filter(r => r.provider === provider && r.work === work)
      .reverse().sort((a,b) => b.date.localeCompare(a.date));
  }
  function historyFor(provider, work) {
    const all = observations(provider, work);
    const scope = all.filter(r => work || provider === "semantic" || !ledger.links[provider] || r.url === ledger.links[provider]);
    const [latest, previous] = scope.filter(r => !r.failure);
    const failure = scope[0]?.failure ? scope[0] : null;
    return {all, latest, previous, failure};
  }
  function importText(form, fields, status) {
    const part = details(form, "Read a saved profile page or text");
    part.append(note("Choose UTF-8 text or HTML up to 256 KiB, or paste one total per line. Only the reviewed values and link are saved. Check dates and counts against the source, including hidden or ambiguous columns."));
    const file = input(part, "Local snapshot", "file");
    file.accept = ".txt,.html,.htm";
    const text = field(part, "Or paste labelled totals", el("textarea"));
    text.placeholder = "One labelled count per line";
    const notice = el("p","pf-note");
    notice.setAttribute("role","status");
    file.onchange = () => { text.disabled = !!file.files.length; };
    part.append(button("Preview counts", "soft", async () => {
      try {
        notice.textContent = status.textContent = "";
        const selected = file.files[0];
        if (selected?.size > 262144) throw new Error("Select at most 256 KiB or paste a shorter excerpt.");
        const contents = selected ? new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer()) : text.value;
        const response = await cw.call("profiles-preview", {text:contents});
        const found = Object.keys(fields).filter(key => key in response.values);
        if (!found.length) throw new Error("No matching metric for this source.");
        for (const [key, element] of Object.entries(fields)) element.value = response.values[key] ?? "";
        notice.textContent = "Check " + found.map(key => labels[key] + " " + response.values[key]).join(" · ") + " before saving.";
      } catch (e) { notice.textContent = e.message || String(e); }
    }), notice);
  }
  function entry(initial = "", work = "") {
    const adding = !initial;
    const heading = adding ? "Add profile" : work ? providers[initial] + " · Paper count" : "Edit " + providers[initial];
    showDialog(heading, adding ? "Add profile" : "Save", (form,status) => {
      const selector = adding ? select(form, "Profile service", [["","Choose a service…"],
        ...builtin.filter(([id]) => !active.includes(id)), ["custom","Custom profile…"]], "") : null;
      const pane = el("div");
      form.append(pane);
      let collect;
      function draw() {
        pane.replaceChildren();
        status.textContent = "";
        const provider = selector ? selector.value : initial;
        collect = null;
        if (!provider) return;
        const custom = provider === "custom" || provider.startsWith("custom_");
        const linkOnly = ["orcid","institution","website"].includes(provider) || provider === "semantic" && !work;
        const keys = linkOnly ? [] : provider === "zenodo" ? ["views", "downloads"] :
          work ? ["citations"] : ["citations", "hIndex", "documents", "citing"];
        const {latest} = historyFor(provider,work);
        if (work) pane.append(note(workMap.get(work)?.title || work));
        let name;
        if (custom && !work) {
          name = input(pane, "Profile name", "text", ledger.names?.[provider] || "");
          name.required = true;
          name.maxLength = 80;
          pane.append(note("Custom profiles use manual counts. Add a separate name for each account."));
        }
        const previous = work ? latest?.url || "" : ledger.links[provider] || "";
        const url = input(pane, work ? "Public paper link (HTTPS)" : provider === "zenodo" ?
                          "Specific release URL (HTTPS)" : "Public profile URL (HTTPS)", "url", previous);
        url.required = true;
        if (provider === "openalex" && !work) pane.append(note("Use the profile link ending in your OpenAlex author ID."));
        if (provider === "scopus" && !work) pane.append(note("Use your author profile URL with the authorId parameter."));
        if (provider === "semantic" && !work) pane.append(note("Online checks use matched publication DOIs to avoid mixing authors."));
        let confirm;
        if (previous && !work) {
          const wrap = el("label"), toggle = el("input");
          toggle.type = "checkbox";
          wrap.append(toggle, el("strong", "", " Archive the previous link and history and start a fresh record."));
          pane.append(wrap);
          confirm = toggle;
          url.oninput = () => {
            wrap.hidden = url.value.trim() === previous;
            toggle.checked = false;
            toggle.required = !wrap.hidden;
          };
          url.oninput();
        }
        const fields = {};
        let day;
        if (!linkOnly) {
          pane.append(note("Leave unavailable values blank. A checked zero counts as an observation." +
            (work ? " Use only the selected paper’s record." : " Counts are optional.")));
          day = input(pane, "Checked on", "date", today());
          const readings = tools();
          for (const key of keys) fields[key] = input(readings, labels[key], "number");
          pane.append(readings);
          importText(pane, fields, status);
        }
        collect = () => {
          const values = {};
          for (const [k,v] of Object.entries(fields)) if (v.value !== "") values[k] = v.value;
          return {revision:ledger.revision, provider, work, pin:ledger.pins[work] || "",
                  url:url.value.trim(), name:name?.value.trim() || "", replace:!!confirm?.checked,
                  date:day?.value || "", values};
        };
      }
      if (selector) {
        selector.required = true;
        selector.onchange = draw;
      }
      draw();
      return () => {
        if (!collect) throw new Error("Choose a profile service.");
        return collect();
      };
    }, payload => cw.call("profiles-save", payload));
  }
  function archive(provider) {
    showDialog("Archive " + providers[provider] + "?", "Archive profile", form => {
      form.append(note("This removes the profile and its counts from view. You can restore them later from Archived profiles in this library."));
      appendLink(form,ledger.links[provider],"Open this profile");
      return () => ({provider, revision:ledger.revision, confirmed:true});
    }, payload=>cw.call("profiles-archive",payload));
  }
  function archived(panel) {
    if (!ledger.archives?.length || !cw.native) return;
    const part = details(panel,"Archived profiles · " + ledger.archives.length);
    for (const item of ledger.archives) {
      const row = el("div","pf-row");
      const name = item.name || providers[item.provider];
      row.append(el("span","",name+" · "+item.date+" · "+item.count+" saved checks"));
      const restore = button("Restore","soft",async () => {
        restore.disabled = true;
        try {
          await cw.call("profiles-restore",{revision: ledger.revision,archive:item.id});
          try { await cw.refresh(); } catch (_) {cw.toast("Restored. Refresh the view.");}
        } catch (e) {cw.toast(e.message || String(e)); restore.disabled=false;}
      });
      if (active.includes(item.provider)) {
        restore.disabled = true;
        restore.textContent = "Archive current profile first";
      }
      row.append(restore);
      part.append(row);
    }
  }
  function checkProfiles() {
    showDialog("Check configured profiles", "Send selected identifiers", form => {
      form.append(note("Select each database you want to contact. Only the displayed public identifiers and any configured access keys go to those providers. This saves dated counts locally. PDFs and citation notes stay on your Mac."));
      const choices = [];
      function option(provider, label) {
        const wrap = el("label"), toggle = el("input");
        toggle.type = "checkbox";
        wrap.append(toggle, el("strong", "", " " + providers[provider]));
        const group = box();
        group.append(wrap,note(label));
        form.append(group);
        choices.push([provider,toggle]);
        return group;
      }
      for (const key of ["openalex","scopus"]) {
        const url = ledger.links[key];
        if (!url) continue;
        const id = key === "scopus" ? new URL(url).searchParams.get("authorId") :
          new URL(url).pathname.split("/").filter(Boolean).pop()?.toUpperCase();
        if (!(key === "scopus" ? /^[0-9]+$/ : /^A[0-9]+$/).test(id || "")) {
          form.append(note(providers[key] + " needs a valid public author link before checking."));
          continue;
        }
        const group = option(key, "Author ID " + id +
          (key === "scopus" ? " · Requires authorized access." : ""));
        appendLink(group, url, "Open profile");
      }
      const dois = ledger.batchDOIs || [];
      if (ledger.links.semantic && dois.length && dois.length <= 500 && new Set(dois).size === dois.length) {
        const group = option("semantic", dois.length + " primary DOI" + (dois.length === 1 ? "" : "s") +
          " from your tracked publications. Only exact matches count.");
        const list = details(group, "Review DOI list");
        for (const doi of dois) list.append(el("small", "", doi));
      } else if (ledger.links.semantic) {
        form.append(note("Semantic Scholar requires 1–500 distinct primary DOIs. You can also check an individual paper."));
      }
      if (!choices.length) form.append(note("Add a public OpenAlex or Scopus author link or a publication with a DOI to get started."));
      return () => {
        const selected = choices.filter(([,toggle]) => toggle.checked).map(([key]) => key);
        if (!selected.length) throw new Error("Select at least one provider to check.");
        return {revision:ledger.revision, inventory:ledger.inventory, provider:"batch", confirmed:true, providers:selected};
      };
    }, payload => cw.call("profiles-check", payload));
  }
  function checkButton(provider, work = "") {
    const group = tools();
    const ids = work ? identifiers(workMap.get(work)) : [];
    const choose = ids.length > 1 ? select(group, "Registered DOI to check", ids.map(id=>[id,id]), ids[0]) : null;
    const b = button("Check online", "soft", async () => {
      b.disabled = true;
      b.textContent = "Checking…";
      try {
        await cw.call("profiles-check", {provider, work, revision:ledger.revision, pin:ledger.pins[work] || "",
                                         inventory:ledger.inventory, doi:choose?.value || ids[0] || ""});
        try { await cw.refresh(); }
        catch (_) { cw.toast("Check recorded. Refresh to see the result."); }
      } catch (e) {
        cw.toast(e.message || String(e));
      } finally {
        b.disabled = false;
        b.textContent = "Check online";
      }
    });
    group.append(b);
    return group;
  }
  function readingCard(provider, work, summary) {
    const card = box();
    const {all,latest,previous,failure} = historyFor(provider, work);
    const name = title(providers[provider]);
    card.append(name);
    if (latest) {
      const {values} = latest;
      const key = values.citations != null ? "citations" : Object.keys(values)[0];
      card.append(el("div","pf-title",human(values[key])+" "+labels[key].toLowerCase()));
      const other = Object.entries(values).filter(([k])=>k!==key).map(([k,v])=>labels[k]+" "+human(v));
      if (other.length) card.append(el("small","",other.join(" · ")));
      const change = values[key] - previous?.values[key];
      const delta = Number.isFinite(change) && latest.url === previous.url ?
        JSON.stringify(latest.coverage) !== JSON.stringify(previous.coverage) ? "Coverage changed" :
        (change > 0 ? "+" : "") + human(change) + " since " + previous.date : "Baseline";
      const days = Math.round((Date.parse(today()) - Date.parse(latest.date)) / 86400000);
      card.append(note(latest.date + (days > 0 ? " · " + days + (days === 1 ? " day ago" : " days ago") : " · Today") + " · " + delta));
      if (latest.checked_doi) card.append(el("small", "", "DOI " + latest.checked_doi));
      if (latest.inventoryChanged) card.append(note("Your publication list changed after this observation. Run a fresh check for the current set."));
      if (latest.coverage) card.append(note("Sum across " + latest.coverage.length + " of " + latest.eligible +
        " eligible DOI papers. The same source can cite several papers."));
    } else if (provider === "semantic" && !work) {
      card.append(note("Check matched papers across author profiles. This uses the library’s registered DOIs."));
    } else if (provider === "scopus" && !work) {
      card.append(note("Online checks require an authorized Scopus API key."));
    } else if (provider === "zenodo") {
      card.append(note("Track views and downloads for a named release."));
    } else if (!["orcid","website","institution"].includes(provider)) card.append(note("No checked count yet."));
    if (failure) card.append(el("p","pf-note pf-warning",failure.date + " · " + failure.failure));
    const actions = tools();
    appendLink(actions, work ? latest?.url : ledger.links[provider], work ? "Source" : "Open");
    if (cw.native && !ledger.error && !summary) {
      actions.append(button(work ? "Record snapshot" : "Edit profile…", "soft", ()=>entry(provider,work)));
      if (!work) actions.append(button("Archive…", "soft", ()=>archive(provider)));
      const online = work ? ["openalex","semantic"].includes(provider) && identifiers(workMap.get(work)).length :
        provider === "semantic" || (["openalex","scopus"].includes(provider) && ledger.links[provider]);
      if (online) actions.append(checkButton(provider, work));
    }
    card.append(actions);
    if (!summary && all.length) {
      const part = details(card,"History · "+all.length);
      for (const row of all) {
        const item = el("div","pf-hist");
        item.append(el("small","",row.date+" · "+row.method + (row.checked_doi ? " · DOI "+row.checked_doi : "")));
        appendLink(item, row.url, "Source");
        item.append(el("small","",row.failure || Object.entries(row.values).map(([k,v])=>labels[k]+" "+human(v)).join(" · ")));
        part.append(item);
      }
    }
    return card;
  }
  window.cwProfileOverview = container => {
    if (ledger.error) { container.append(note(ledger.error)); return; }
    const panel = box(), cards=grid();
    panel.append(title("Public profile metrics"));
    for (const id of active) cards.append(readingCard(id,"",true));
    if (cards.childElementCount) panel.append(cards);
    else panel.append(note("Add public profiles to compare dated counts with your library."));
    const actions = tools();
    if (cw.native) actions.append(button("Add profile…", active.length ? "soft" : "primary",()=>entry()));
    if (active.length || ledger.archives?.length || !cw.native)
      actions.append(button("Profiles and paper comparisons","soft",()=>cw.go("profiles")));
    if (cw.native && canCheck()) {
      actions.append(button("Check configured profiles…","soft",checkProfiles));
    }
    panel.append(actions);
    container.append(panel);
    breakdown(container);
  };
  window.cwProfiles = (container, workId = "") => {
    if (ledger.error) { container.append(note(ledger.error)); return; }
    const panel = box();
    panel.append(title(active.length ? "Compare counts" : "Set up your profiles"),
      note(active.length ? "Each database covers different publications. Keep these observations separate from library totals." :
        "Add a public profile or custom research page. Your choices apply only to this library."));
    const controls = tools();
    if (cw.native) controls.append(button("Add profile…","primary",()=>entry()));
    if (cw.native && !workId && canCheck()) controls.append(button("Check configured profiles…","soft",checkProfiles));
    panel.append(controls);
    archived(panel);
    if (!cw.native) panel.append(note("Open this library in the Mac app to record or update metrics."));
    if (ledger.stale) panel.append(note(ledger.stale+" entries require a new review after record changes."));
    if (!active.length) {
      container.append(panel);
      if (data.citations.length) breakdown(container);
      return;
    }
    const workPicker = select(panel, "Compare one paper", [["","All public profiles"],...data.works.map(w=>[w.id,w.id+" · "+w.title])],workId);
    workPicker.onchange = () => cw.go("profiles", workPicker.value);
    const cards = grid();
    if (workId) {
      const links = data.citations.flatMap(row => row.links.filter(item => item.work === workId));
      panel.append(el("p","",links.filter(item=>direct(item.grade)).length+" directly verified links · "+links.length+" registered in your library."));
    }
    if (canCheck()) panel.append(note("Check online sends the selected public author ID or DOI to the named provider." +
      (ledger.links.semantic ? " The Semantic Scholar library check sends all primary DOIs." : "") + " No documents are uploaded."));
    container.append(panel);
    for (const id of active) {
      if (workId && ["orcid","institution","website","zenodo"].includes(id)) continue;
      cards.append(readingCard(id, workId, false));
    }
    container.append(cards);
    if (!workId) breakdown(container);
  };
})();
