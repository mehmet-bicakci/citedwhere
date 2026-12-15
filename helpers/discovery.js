/* Online actions are opt-in. The standalone library can inspect coverage and open manual searches. */
(() => {
  const hint = text => el("p", "hint", text);
  const external = (title, href) => {
    const a = link(title, href, "soft");
    a.referrerPolicy = "no-referrer";
    return a;
  };
  function addLead(parent, submit) {
    const details = el("details", "details");
    const form = el("form", "cw-lead");
    details.append(el("summary", "", "Add a citation lead manually"));
    form.append(hint("Enter the citing work. This saves an unverified lead for the selected publication."));
    for (const [field, label, type] of [
      ["title", "Citing title", "text"], ["authors", "Authors", "text"], ["year", "Publication year", "text"],
      ["doi", "Citing DOI", "text"], ["url", "Source URL (HTTPS)", "url"]
    ]) {
      const row = el("label", "", label);
      const input = el("input");
      input.type = type;
      input.name = field;
      input.maxLength = field === "year" ? 4 : 1600;
      row.append(input);
      form.append(row);
    }
    const save = el("button", "primary", "Save for review");
    save.type = "submit";
    form.append(save);
    form.onsubmit = event => {
      event.preventDefault();
      submit("lead", Object.fromEntries(new FormData(form)));
    };
    details.append(form);
    parent.append(details);
  }

  window.cwCandidatePassages = (actions, row, ids) => {
    if (!cw.native || !row.local_pdf || !row.pdf_path?.startsWith("inbox/")) return;
    const choices = ids.filter(id => workMap.has(id));
    if (!choices.length) return;
    const digest = data.review?.hashes?.[row.pdf_path];
    if (!digest) {
      actions.append(button("Check inbox before scanning", "soft", () => cw.go("inbox")));
      return;
    }
    actions.append(button("Find citation passage", "soft", () => {
      const dialog = el("dialog", "rv");
      dialog.setAttribute("aria-label", "Find citation passage");
      dialog.addEventListener("close", () => dialog.remove(), {once: true});
      const output = el("div");
      output.setAttribute("role", "status");
      const picker = el("select");
      picker.setAttribute("aria-label", "Cited work to find");
      for (const id of choices) picker.append(new Option(id + " · " + workMap.get(id).title, id));
      const find = button("Scan selected work", "primary", async () => {
        find.disabled = picker.disabled = true;
        output.replaceChildren(hint("Checking the selected PDF…"));
        try {
          const result = await cw.call("contexts-find", {work: picker.value, inbox: row.pdf_path, sha256: digest});
          output.replaceChildren(hint(result.status + (result.partial ? " · partial scan" : "")));
          for (const [label, matches] of [["Passage", result.passages], ["Reference", result.references]]) {
            for (const item of list(matches)) {
              output.append(button(label + " · page " + item.page, "soft",
                () => cw.pdf(row.pdf_path, item.page, item.quote, result.sha256)), hint(item.quote));
            }
          }
        } catch (error) {
          output.replaceChildren(el("p", "search-notice", error.message));
        } finally {
          find.disabled = picker.disabled = false;
        }
      });
      picker.onchange = () => output.replaceChildren();
      const commands = el("div", "tools");
      commands.append(find, button("Close", "soft", () => dialog.close()));
      dialog.append(el("h2", "", "Find citation passage"), el("h3", "", row.title || row.id),
        hint("These matches are suggestions. Verify the PDF version and reference before filing in Inbox."),
        picker, commands, output);
      document.body.append(dialog);
      dialog.showModal();
      if (choices.length === 1) find.click();
    }));
  };

  window.cwDiscovery = (container, workId = "") => {
    const info = data.discoveryTools || data.discovery || {};
    const work = workMap.get(workId);
    const checks = list(searches.coverage).filter(r => r?.work_id &&
      (!workId || r.work_id === workId) && r.run_id === searches.latest_search?.id);
    const retry = checks.filter(r => r.retryable);
    const panel = el("section", "cw-panel cw-discovery");
    const tools = el("div", "tools");
    const result = el("div", "cw-probe");
    result.setAttribute("role", "status");
    let busy = false;

    async function run(op, fields = {}) {
      if (busy) return;
      busy = true;
      const buttons = Array.from(panel.querySelectorAll("button:not(:disabled)"));
      buttons.forEach(b => b.disabled = true);
      result.replaceChildren(hint(op === "lead" ? "Saving lead…" : "Checking sources…"));
      try {
        const response = await cw.call("discovery-" + op,
          {...fields, work: workId, workbook: info.workbook});
        result.replaceChildren(hint(response.message));
        if (response.url) result.append(external("Open matched publication", response.url));
        if (response.entries?.length) {
          const links = el("ul");
          for (const row of response.entries) {
            const item = el("li");
            item.append(external(row.label, row.url));
            links.append(item);
          }
          result.append(links);
        }
        if (["update", "retry", "lead"].includes(op)) {
          cw.toast(response.message);
          await cw.refresh();
        }
      } catch (error) {
        result.replaceChildren(el("p", "search-notice", error.message));
      } finally {
        buttons.forEach(b => b.disabled = false);
        busy = false;
      }
    }

    panel.append(el("h2", "", work ? "Check this publication" : "Choose what to check"));
    if (checks.length) {
      const done = checks.filter(c => c.status === "complete");
      const targets = new Set(checks.map(c => c.work_id)).size;
      const covered = new Set(done.map(c => c.work_id)).size;
      const carried = checks.filter(c => c.checked_run_id && c.checked_run_id !== c.run_id).length;
      panel.append(hint(covered + " of " + targets + " works had a completed query. " +
        done.length + " of " + checks.length + " database checks completed." +
        (carried ? " Includes " + carried + " checks retained from earlier runs in this series." : "")));
    }
    if (work) {
      panel.append(hint(work.title + (work.doi ? " · " + work.doi : " · No DOI recorded")));
      if (cw.native) {
        tools.append(button("Update this paper", "primary", () => run("update")));
        panel.append(hint("Search only this paper and check the full inbox. Update citations searches all tracked works."));
      }
    } else {
      const picker = el("select");
      picker.setAttribute("aria-label", "Publication for a focused search");
      picker.append(new Option("Choose a publication…", ""));
      for (const w of data.works) picker.append(new Option(w.id + " · " + w.title, w.id));
      picker.onchange = () => { if (picker.value) cw.go("searches", picker.value); };
      tools.append(picker);
    }
    if (cw.native && retry.length && info.retry) {
      tools.append(button("Retry unfinished searches (" + retry.length + ")", "soft",
                          () => run("retry", {run: info.retry})));
      panel.append(hint("Retry only unfinished checks, including rate limits. Wait for any limit to clear. No PDFs will be downloaded."));
    } else if (retry.length && !info.retry) {
      panel.append(hint("Run a new search to establish coverage for this workbook before retrying."));
    }
    panel.append(tools);
    if (work) {
      const more = el("details", "details");
      const actions = el("div", "tools");
      more.append(el("summary", "", "More places to check"),
        hint("Google and Google Scholar open a title search in your browser. Review the source before recording a citation."));
      const query = encodeURIComponent('"' + work.title + '"');
      actions.append(external("Google Scholar", "https://scholar.google.com/scholar?q=" + query),
                     external("Google", "https://www.google.com/search?q=" + query));
      if (work.doi && cw.native) {
        actions.append(button("Check exact DOI in OpenAlex", "soft", () => run("doi")),
                       button("Check this DOI in TR Dizin", "soft", () => run("trdizin")),
                       button("Include Europe PMC in this search", "soft", () => run("update", {europe: true})));
        more.append(hint("The DOI checks look up one record. Europe PMC adds a life-science database for this search only."));
      }
      more.append(actions);
      panel.append(more);
      if (cw.native) addLead(panel, run);
    } else {
      const missing = data.works.filter(w => !w.doi);
      if (missing.length) {
        const details = el("details", "details");
        details.append(el("summary", "", "Works without a DOI (" + missing.length + ")"),
          hint("OpenCitations and Europe PMC require a DOI. Check title matches carefully for different versions."));
        for (const w of missing) details.append(button(w.title, "soft", () => cw.go("searches", w.id)));
        panel.append(details);
      }
    }
    panel.append(result);
    container.append(panel);
  };
  const style = el("style");
  style.textContent = ".cw-discovery .tools{flex-wrap:wrap;gap:8px}.cw-discovery select,.cw-discovery .soft{max-width:100%;overflow-wrap:anywhere;white-space:normal}.cw-discovery details{margin-top:12px}.cw-discovery .soft{display:inline-block;margin:3px 4px 3px 0}.cw-lead{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:10px;align-items:end;margin-top:8px}.cw-lead p{grid-column:1/-1}.cw-lead label{font-size:13px;display:grid;gap:4px;min-width:0}.cw-lead input{min-width:0;border:1px solid var(--rule);padding:8px;border-radius:6px}.cw-probe ul{display:flex;flex-wrap:wrap;list-style:none;padding:0;gap:4px}";
  document.head.append(style);
})();
