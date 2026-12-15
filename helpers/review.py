"""Guided local reviews. Only confirmed filing can introduce a citation."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import uuid

import intake
from library_paths import external_library
from pypdf import PdfReader, PdfWriter

FIELDS = {"Citing Works": ("Title", "Authors", "Venue", "Metadata_Notes"),
          "Review Queue": ("Priority", "Required_Action", "Notes")}
OVERLAPS = {"", "Unassessed", "No known overlap", "Independent verified", "Self-citation", "Coauthor overlap"}
BOOK, CATALOG = "citation_tracker.xlsx", "catalog/pdf_files.json"
SEARCH = "catalog/search_results.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value, limit=2000):
    require(isinstance(value, str) and len(value) <= limit and value.strip(),
            f"Enter a value of 1–{limit} characters.")
    return value.strip()


def version(root):
    return {name: intake.digest(root / name) for name in (BOOK, CATALOG)}


def checked_version(root, request):
    require(request.get("version") == version(root), "Records changed. Refresh and review the current version.")


def saved_checks(links):
    return {row["id"]: row["primary"] for row in links
            if row["grade"] in ("Publisher verified", "Institution verified")}


def snapshot(root, data):
    """Derive controls only from current, validated records and the last scan."""
    manifest = json.loads((root / CATALOG).read_text(encoding="utf-8"))
    by_id = {row["id"]: row for row in data["citations"]}
    sufficient = []
    for item in manifest["files"]:
        if item["kind"] != "excerpt" or not item.get("accepted_links"):
            continue
        row = by_id.get(item["citer_id"])
        if row and len(item["accepted_links"]) == len(row["links"]) and item["accepted_links"] == saved_checks(row["links"]):
            sufficient.append(row["id"])
    scanned = [x for x in data["intake"]["items"] if x.get("current") and x["status"] != "waiting"]
    hashes = {}
    if scanned:
        queue = json.loads((root / "catalog/intake.json").read_text(encoding="utf-8"))
        scanned_paths = {x["path"] for x in scanned}
        hashes = {path: x["sha256"] for x in queue["items"] if x.get("sha256")
                  for path in x["paths"] if path in scanned_paths}
    return {"version": version(root), "hashes": hashes, "sufficient": sufficient,
            "search": intake.digest(root / SEARCH) if (root / SEARCH).is_file() else ""}


def checked_file(root, req):
    path = intake.relative_target(root, req.get("pdf"), inbox=True)
    require(intake.safe_inbox_file(root, path) and intake.digest(path) == req.get("sha256"),
            "This file changed. Check the inbox and inspect the new copy.")
    queue = json.loads((root / "catalog/intake.json").read_text(encoding="utf-8"))
    require(all(queue.get(k) == v for k, v in intake.source_hashes(root).items()),
            "Scan the inbox after changing the workbook or catalogue.")
    require(any(req["pdf"] in item["paths"] and item.get("sha256") == req["sha256"]
                and item.get("status") != "waiting" for item in queue["items"]),
            "Wait for the copy to finish and scan the inbox again.")
    return path


def file_review(root, req):
    import citation_library as app
    require(req.get("confirmed") is True, "Check the identity and reference pages before filing.")
    require(type(req.get("keep", False)) is bool, "Choose whether to retain the inbox copy.")
    source = checked_file(root, req)
    document = PdfReader(source)
    require(not document.is_encrypted, "Use an unlocked copy.")
    links = req.get("links")
    require(isinstance(links, list) and 1 <= len(links) <= 100, "Select a reference to file.")
    reviewed = {key: app.text_field(req, key) for key in
                ("pdf", "title", "authors", "surname", "venue", "doi", "source_url", "verification", "kind")}
    reviewed.update(year=req.get("year"), links=[])
    for item in links:
        require(isinstance(item, dict), "Check the reference details.")
        overlap = item.get("overlap", "")
        require(overlap in OVERLAPS, "Select a byline assessment.")
        notes = app.text_field(item, "notes")
        if overlap == "Independent verified":
            require(len(notes) >= 12, "Document the complete byline comparison for an independent citation.")
        passage = item.get("passage")
        if passage is not None:
            require(type(passage) is int and 1 <= passage <= len(document.pages), "Check the in-text page.")
            notes = f"In-text evidence on PDF page {passage}. " + notes
        reviewed["links"].append({"work_id": item.get("work_id"), "page": item.get("page"),
                                  "notes": notes.strip(), "overlap": overlap})
    require(all(len(s) <= 8000 for s in reviewed.values() if isinstance(s, str))
            and all(len(link["notes"]) <= 8000 for link in reviewed["links"]), "Shorten these fields before filing.")
    with tempfile.TemporaryDirectory(prefix="citedwhere-review-") as folder:
        plan = Path(folder) / "review.json"
        app.write_json(plan, reviewed)
        app.apply_review(root, plan, expected_hash=req["sha256"], expected_sources=req["version"],
                         keep_inbox=req.get("keep") is True)
    return {"message": "Filed the selected relationships."}


def complete_article(path, article, targets):
    """A deliberately narrow fast path for printed, paginated journal articles."""
    import contexts
    import harvest
    require(path.stat().st_size <= 35_000_000, "Review large files manually.")
    pdf = PdfReader(path)
    require(not pdf.is_encrypted and not (pdf.metadata or {}).get("/CitedWhereExcerpt"),
            "Select an unlocked complete publication.")
    spans = lambda s: set(re.findall(r"(?<!\d)([1-9]\d{0,4})\s*[-–—]\s*([1-9]\d{0,4})(?!\d)", s))
    expected = spans(str(article["Venue"]) + " " + str(article["Metadata_Notes"]))
    require(len(expected) == 1, "A unique published page range is required in the venue or notes.")
    start, stop = map(int, next(iter(expected)))
    require(4 <= len(pdf.pages) <= 75 and len(pdf.pages) == stop - start + 1,
            "The PDF must cover the entire registered article range of 4–75 pages.")
    pages = []
    for i, page in enumerate(pdf.pages):
        content = page.extract_text() or ""
        lines = [s.strip() for s in content.splitlines() if s.strip()]
        require(90 <= len(content.strip()) <= 35000 and str(start+i) in lines[:4] + lines[-4:],
                "Printed pagination and readability must agree throughout the article.")
        pages.append(content)
    front = re.split(r"(?im)^\s*(?:abstract|introduction)\b", pages[0], maxsplit=1)[0]
    require(not re.search(r"(?i)\b(?:preview|excerpt|proof|preprint|manuscript)\b", pages[0])
            and spans(front) == expected, "The first page does not confirm the published version.")
    citation_doi = intake.doi(article["DOI"])
    require(citation_doi and intake.own_dois(front, {}) == [citation_doi], "Check the article DOI.")
    identity = harvest.candidate_key(article)
    require(identity, "A complete, ordered author list is required.")
    title, year, authors = identity
    heading = " " + harvest.norm(front) + " "
    require(len(title) >= 25 and " " + title + " " in heading and year in heading.split(),
            "Title or year could not be confirmed on the first page.")
    names = " ".join(" ".join(a) for a in authors)
    require(" " + names + " " in heading[heading.index(title) + len(title):]
            and sum(harvest.norm(line) == names for line in front.splitlines()) == 1,
            "The exact, complete byline could not be confirmed on one line.")
    joined = "\n".join(pages)
    headings = list(re.finditer(r"(?im)^[ \t]*(?:references|bibliography|works cited)[ \t]*$", joined))
    require(len(headings) == 1 and headings[0].start() > sum(map(len, pages[:2]))
            and len(joined[:headings[0].start()].split()) >= 55 * len(pages),
            "Check the article body and reference section manually.")
    section = joined[headings[0].end():]
    require(len(section.strip()) >= 150 and not re.search(r"(?i)continued|end of preview", pages[-1]),
            "The reference list may be incomplete.")
    # Require title and DOI on one reference line, avoiding joins across adjacent entries.
    for target in targets:
        doi = intake.doi(target["DOI"])
        title = intake.norm(target["Title"])
        matches = [line for line in section.splitlines()
                   if doi and doi in [intake.doi(m.group()) for m in intake.DOI_RE.finditer(line)]]
        require(len(matches) == 1 and len(title) >= 20 and title in intake.norm(matches[0]),
                "A cited title and its DOI could not be confirmed together in the bibliography.")
        hit = contexts.find(pdf, {"title": target["Title"], "authors": target["Authors"],
                                 "year": target["Year"], "doi": doi})
        require(hit["passages"] and not hit["partial"], "Inspect the in-text use manually.")


def auto_file(root, req):
    """Acquire missing holdings only. Preserve every relationship and proof decision."""
    import citation_library as app
    require(req.get("confirmed") is True, "Confirm filing to the existing record.")
    source = checked_file(root, req)
    before, book, catalogue = app.read_state(root)
    require(before == req["version"], "Check the latest records.")
    citer = text(req.get("id"), 80)
    queue = json.loads((root / "catalog/intake.json").read_text())
    matches = [row for row in queue["items"]
               if any(h.get("citer_id") == citer for h in row.get("existing_citers", []))]
    require(len(matches) == 1 and matches[0]["status"] == "ready" and
            len(matches[0]["existing_citers"]) == 1 and matches[0]["paths"] == [req["pdf"]],
            "Review competing versions or incomplete scans manually.")
    require(not any(f.get("citer_id") == citer or f["sha256"] == req["sha256"] for f in catalogue["files"]),
            "A copy already exists. Review the versions first.")
    def records(name):
        return {key: app.entry(book, name, n) for key, n in app.table_rows(book, name).items()}
    article = records("Citing Works").get(citer)
    links = [row for row in records("Citation Links").values() if row["Citer_ID"] == citer]
    require(article and links and all(row["Verification"] in app.DIRECT for row in links),
            "Every existing reference must already be directly verified.")
    targets = sorted(row["Cited_Work_ID"] for row in links)
    require({h["work_id"] for h in matches[0]["target_hints"]} == set(targets),
            "The PDF may cite other works. Review all references first.")
    works = records("My Works")
    complete_article(source, article, [works[key] for key in targets])
    year, title = article["Year"], article["Title"]
    surname = intake.first_author_surname(article["Authors"])
    name = f"{year} - {app.clean_name(surname, 42)} - {app.clean_name(title, 150)} ({citer.lower()}).pdf"
    paths = [f'pdfs/{catalogue["groups"][key]}/{year}/{name}' for key in targets]
    for path in paths:
        require(not intake.relative_target(root, path).exists(), "A target file already exists.")
    catalogue["files"].append(dict(citer_id=citer, kind="full_text", year=year, surname=surname,
                                   title=title, sha256=req["sha256"], paths=paths, notes=""))
    date, day = app.stamp()
    app.write_row(book, "PDF Retrieval", {
        "Citer ID": citer, "Title": title, "Year": year, "Cited work IDs": "; ".join(targets),
        "DOI": article["DOI"], "Local file / planned filename": "\n".join(paths),
        "Download status": "Downloaded - verified PDF", "Checked": day,
    }, app.table_rows(book, "PDF Retrieval").get(citer))
    with tempfile.TemporaryDirectory(prefix="citedwhere-copy-") as folder:
        staged = Path(folder) / "copy.pdf"
        staged.write_bytes(source.read_bytes())
        require(intake.digest(staged) == req["sha256"], "PDF changed. Scan again.")
        app.install(root, book, catalogue, before,
                    {"date":date, "event":"matched complete article", "citer_id":citer,
                     "source_sha256":req["sha256"], "new_links":0},
                    [(staged, path) for path in paths], [{"path":req["pdf"], "sha256":req["sha256"]}])
    return {"message":"Filed the complete article. Citation links and verification decisions are unchanged."}


def skip_duplicate(root, req):
    """Require every retained copy in the catalogue to match the reviewed bytes."""
    checked_file(root, req)
    require(req.get("confirmed") is True, "Confirm removal of this extra copy.")
    source = req["sha256"]
    matches = [f for f in json.loads((root / CATALOG).read_text())["files"]
               if f.get("sha256") == source and f.get("citer_id")]
    require(len(matches) == 1 and matches[0].get("paths"), "No unique registered copy was found.")
    tables, _, _ = intake.load_sources(root)
    targets = {link["Cited_Work_ID"] for link in tables["Citation Links"].values()
               if link["Citer_ID"] == matches[0]["citer_id"]}
    queue = json.loads((root / "catalog/intake.json").read_text())
    scanned = [row for row in queue["items"] if req["pdf"] in row["paths"]]
    require(len(scanned) == 1 and scanned[0]["status"] == "duplicate"
            and {h["work_id"] for h in scanned[0]["target_hints"]} <= targets,
            "Review possible additional citations in this copy before removing it.")
    before = dict(req["version"])
    for name in matches[0]["paths"]:
        retained = intake.relative_target(root, name)
        require(retained.is_file() and intake.digest(retained) == source, "The retained PDF changed.")
        before[name] = source
    with tempfile.TemporaryDirectory(prefix="citedwhere-duplicate-") as folder:
        plan = Path(folder) / "duplicate.json"
        plan.write_text(json.dumps({"schema_version": 1, "baseline": before, "writes": [],
            "remove_inbox": [{"path": req["pdf"], "sha256": source}],
            "event": {"event": "removed identical inbox copy", "citer_id": matches[0]["citer_id"],
                      "sha256": source}}))
        intake.install_plan(root, plan)
    return {"message": "Removed the extra copy. The registered files are unchanged."}


def prepare_excerpt(root, req):
    """Save selected original pages without replacing the source or filing a citation."""
    with intake.scan_lock(root):
        intake.require_finished_transaction(root)
        checked_version(root, req)
        path = checked_file(root, req)
        reader = PdfReader(path)
        require(not reader.is_encrypted and not (reader.metadata or {}).get("/CitedWhereExcerpt"),
                "Select the unlocked original PDF.")
        pages = req.get("pages")
        require(isinstance(pages, list) and 1 <= len(pages) <= 100 and
                all(type(n) is int and 1 <= n <= len(reader.pages) for n in pages)
                and pages == sorted(set(pages)), "Choose up to 100 distinct source pages in ascending order.")
        marks = [{"local": i, "original": n} for i, n in enumerate(pages, 1)]
        out = PdfWriter()
        for mark in marks:
            out.add_page(reader.pages[mark["original"] - 1], excluded_keys=("/Annots", "/AA"))
            out.add_outline_item("Original PDF page " + str(mark["original"]), mark["local"] - 1)
        out.add_metadata({"/CitedWhereExcerpt": "1", "/CitedWhereSourceSHA256": req["sha256"],
                          "/CitedWherePageMap": json.dumps(marks)})
        name = "evidence excerpt " + uuid.uuid4().hex[:12]
        file = root / "inbox" / (name + ".pdf")
        mapping = root / "sources" / (name + ".json")
        mapping.parent.mkdir(exist_ok=True)
        require(intake.digest(path) == req["sha256"], "Source changed while preparing the excerpt.")
        with file.open("xb") as stream:
            out.write(stream)
        require(len(PdfReader(file).pages) == len(marks), "Check the output before using this excerpt.")
        receipt = {"source_sha256": req["sha256"], "excerpt_sha256": intake.digest(file), "pages": marks}
        with mapping.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2)
    return {"message": f"Saved {file.name} in the inbox and its page map in sources. Scan again after 15 seconds.",
            "pdf": file.relative_to(root).as_posix(), "sha256": receipt["excerpt_sha256"]}


def accept_excerpt(root, req):
    import citation_library as app
    before, book, catalogue = app.read_state(root)
    require(before == req["version"] and req.get("confirmed") is True, "Review the latest copy.")
    key = text(req.get("id"), 80)
    files = [f for f in catalogue["files"] if f.get("citer_id") == key]
    require(len(files) == 1 and files[0]["kind"] == "excerpt", "A single filed excerpt is required.")
    item = files[0]
    for name in item["paths"]:
        require(intake.digest(intake.relative_target(root, name)) == item["sha256"], "The filed excerpt changed.")
    require(type(req.get("accept")) is bool, "Choose whether this excerpt is sufficient.")
    if req["accept"]:
        links = [app.entry(book, "Citation Links", n) for n in app.table_rows(book, "Citation Links").values()]
        links = [row for row in links if row["Citer_ID"] == key]
        require(links and all(row["Verification"] in app.DIRECT for row in links),
                "Check all references against a publisher or institution copy first.")
        item["accepted_links"] = {row["Link_ID"]: row["Primary_Evidence_ID"] for row in links}
    else:
        item.pop("accepted_links", None)
    app.install(root, book, catalogue, before, {"date": app.stamp()[0], "event": "excerpt review",
                "citer_id": key, "accepted": bool(item.get("accepted_links")), "sha256": item["sha256"]})
    return {"message": "Updated excerpt status. Complete PDF counts are unchanged."}


def edit(root, req):
    import citation_library as app
    before, book, catalogue = app.read_state(root)
    require(before == req["version"], "The record changed. Load it again.")
    sheet = req.get("sheet")
    require(sheet in FIELDS, "Choose an editable table.")
    key = text(req.get("id"), 80)
    number = app.table_rows(book, sheet).get(key)
    require(number, "No such record.")
    current = app.entry(book, sheet, number)
    require(current.get("Status") not in {"Resolved", "Excluded"}, "This queue item is closed.")
    values = {k: str(current.get(k, "")) for k in FIELDS[sheet]}
    updates = req.get("changes")
    if updates is None:
        return {"fields": values}
    require(req.get("confirmed") is True and isinstance(updates, dict) and updates and set(updates) <= set(values),
            "Review changes to the editable fields first.")
    require(all(isinstance(v, str) and len(v) <= 8000 for v in updates.values()), "Check the length of your entries.")
    updates = {k: v.strip() for k, v in updates.items() if v.strip() != values[k]}
    require(updates, "There are no changes.")
    for field in ("Title", "Authors"):
        if field in updates:
            text(updates[field], 8000)
    if "Title" in updates:
        require(not any(app.entry(book, sheet, row)["Title"].casefold() == updates["Title"].casefold()
                        for identifier, row in app.table_rows(book, sheet).items() if identifier != key),
                "Another record has this title. Check its identity first.")
        index = app.table_rows(book, "PDF Retrieval").get(key)
        if index:
            app.write_row(book, "PDF Retrieval", {"Title": updates["Title"]}, index)
        for item in catalogue["files"]:
            if item.get("citer_id") == key:
                item["title"] = updates["Title"]
    app.write_row(book, sheet, updates, number)
    app.install(root, book, catalogue, before, {"date": app.stamp()[0], "event": "metadata edit",
                "record": key, "fields": sorted(updates), "recheck_bylines": "Authors" in updates})
    return {"message": "Saved. Recheck author overlap for every link." if "Authors" in updates else "Saved changes."}


def decide(root, req):
    """Keep decisions specific to one observed pair. Undo restores its preceding note."""
    import harvest
    cid = text(req.get("candidate"), 50)
    work = text(req.get("work"), 80)
    choice = req.get("decision")
    require(choice in {"note", "exclude", "duplicate", "undo"}, "Choose a decision.")
    reason = "" if choice == "undo" else text(req.get("reason"), 1500)
    with intake.scan_lock(root):
        intake.require_finished_transaction(root)
        checked_version(root, req)
        require((root / SEARCH).is_file() and intake.digest(root / SEARCH) == req.get("search"),
                "The saved search changed. Review it again.")
        saved = json.loads((root / SEARCH).read_text())
        require(saved.get("source_workbook_sha256") == req["version"][BOOK], "Reconcile the search before reviewing.")
        row = next((r for r in saved["candidates"] if r["id"] == cid), None)
        require(row and work in row["work_ids"] and work not in row["known_link_work_ids"],
                "This candidate is no longer waiting for that work.")
        number = int(cid.removeprefix("H"))
        tables, manifest, hashes = harvest.load_sources(root)
        if choice == "duplicate":
            match = tables["Citation Links"].get(req.get("link"))
            require(match and match["Cited_Work_ID"] == work, "Choose an existing citation for this exact work.")
            reason = f'Duplicate of {match["Link_ID"]} ({match["Citer_ID"]}). {reason}'
        database = root / "catalog/search.sqlite3"
        require(database.is_file(), "No search database is available.")
        store = harvest.Store(database, recover_interrupted=False)
        db = store.db
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                record = db.execute("SELECT title,doi,authors,year FROM candidates WHERE id=?", (number,)).fetchone()
                require(record and all(record[k] == row[k] for k in record.keys()) and
                        db.execute("SELECT 1 FROM observations WHERE candidate_id=? AND work_id=?", (number, work)).fetchone(),
                        "This lead changed. Reconcile the saved search.")
                prior = db.execute("SELECT work_id,status,reason,checked FROM dispositions WHERE candidate_id=? AND work_id=?",
                                   (number, work)).fetchone()
                expected = next((d for d in row["dispositions"] if d["work_id"] == work), None)
                require((dict(prior) if prior else None) == expected, "The saved decision changed. Refresh first.")
                db.execute("""CREATE TABLE IF NOT EXISTS desktop_exclusions
                           (candidate INTEGER, work TEXT, stamp TEXT, previous TEXT, PRIMARY KEY(candidate, work))""")
                if choice == "undo":
                    previous = db.execute("SELECT stamp,previous FROM desktop_exclusions WHERE candidate=? AND work=?",
                                          (number, work)).fetchone()
                    require(prior and prior["status"] == "excluded" and previous and previous["stamp"] == prior["checked"],
                            "Only a current Review Desk exclusion can be undone here.")
                    db.execute("DELETE FROM dispositions WHERE candidate_id=? AND work_id=?", (number, work))
                    db.execute("DELETE FROM desktop_exclusions WHERE candidate=? AND work=?", (number, work))
                    restore = json.loads(previous["previous"])
                    if restore:
                        db.execute("INSERT INTO dispositions VALUES(?,?,?,?,?)",
                                   (number, work, restore["status"], restore["reason"], restore["checked"]))
                else:
                    require(work in row["pending_work_ids"] and (not prior or prior["status"] != "excluded"),
                            "Only pending leads can be reviewed.")
                    stamp = harvest.now()
                    status = "needs_review" if choice == "note" else "excluded"
                    if status == "excluded":
                        db.execute("INSERT OR REPLACE INTO desktop_exclusions VALUES(?,?,?,?)",
                                   (number, work, stamp, json.dumps(expected)))
                    db.execute("INSERT OR REPLACE INTO dispositions VALUES(?,?,?,?,?)", (number, work, status, reason, stamp))
                harvest.check_sources(root, hashes)
            try:
                harvest.export(root, store, tables, manifest, hashes)
            except Exception as error:
                raise ValueError("Decision saved. Reconcile the search to refresh the display.") from error
        finally:
            db.close()
    return {"message": "Updated the lead. Registered citations are unchanged."}


def dispatch(root, action, payload):
    root = external_library(root)
    intake.require_finished_transaction(root)
    checked_version(root, payload)
    with redirect_stdout(StringIO()):
        if action == "review-decision":
            return decide(root, payload)
        if action == "review-wait":
            checked_file(root, payload)
            intake.review(root, payload["sha256"], text(payload.get("reason"), 1500))
            return {"message": "Kept the PDF in the inbox for later review."}
        if action == "review-prepare":
            return prepare_excerpt(root, payload)
        if action == "review-file":
            return file_review(root, payload)
        operation = {"review-duplicate": skip_duplicate, "review-edit": edit,
                     "review-accept": accept_excerpt, "review-auto": auto_file}.get(action)
        require(operation, "Unknown review action.")
        result = operation(root, payload)
        if action == "review-edit" and "changes" not in payload:
            return result
        try:
            if (root / "catalog/search.sqlite3").is_file() and action != "review-duplicate":
                import harvest
                harvest.reconcile(root)
            intake.scan(root)
        except Exception:
            return {"message": "Changes saved. Reconcile and rescan the inbox before further review."}
        return result
