"""Version-bound readings of individual citations. This module never writes the workbook."""
from collections import Counter
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import re
import secrets

from pypdf import PdfReader
from pypdf.errors import PdfReadError

import intake
from library_paths import external_library


ROLES = ("Background", "Frames an argument", "Supports an interpretation", "Extends or applies",
         "Critiques or qualifies", "Uses a method or example", "Unclear")
LEDGER = "catalog/passage_reviews.json"
HEADING = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s+)?(?:references(?: cited)?|reference list|bibliography|"
                     r"works cited|literatur(?:verzeichnis)?|kaynakça|références|referencias|bibliograf[ií]a|"
                     r"riferimenti(?: bibliografici)?)[:.]?$", re.I)
END_REFS = re.compile(r"^(?:appendix|supplementary materials|about the authors)\b", re.I)
ENTRY = re.compile(r"^(?:\[(\d{1,4})\]|\((\d{1,4})\)|(\d{1,4})[.)])\s+")
AUTHOR_ENTRY = re.compile(r"^[^\W\d_][^\d,\n]{0,62},\s*(?:\w\.|\(\d{4}|[^\W\d_]{2,})")
YEAR = re.compile(r"\b(?:18|19|20)\d{2}[a-z]?\b", re.I)
MARKER = re.compile(r"\[([0-9,;\s\-‐‑‒–—−]{1,60})\]")

def require(ok, message):
    if not ok:
        raise ValueError(message)


def field(obj, key, limit=1200):
    value = obj.get(key)
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit and "\x00" not in value,
            f"Check {key} (1–{limit} characters).")
    return value.strip()


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_ledger(root):
    path = root / LEDGER
    if not path.exists():
        return {"version": 1, "records": [], "unresolved": []}
    require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
            "The passage review file must be a regular local file.")
    book = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(book, dict) and book.get("version") == 1 and
            all(isinstance(book.get(k), list) for k in ("records", "unresolved")),
            "Unsupported passage review format.")
    ids = set()
    for name in ("records", "unresolved"):
        for note in book[name]:
            require(isinstance(note, dict), "Invalid passage review.")
            for key in ("link", "work", "citer", "source", "dated"):
                field(note, key, 100)
            if name == "unresolved":
                field(note, "reason")
                continue
            for key in ("id", "evidence", "role", "quote", "reading", "limit", "sha256", "revision"):
                field(note, key)
            require(type(note["page"]) is int and note["page"] > 0 and note["role"] in ROLES
                    and note["id"] not in ids, "Invalid or duplicate passage.")
            ids.add(note["id"])
    return book


def links(root, data):
    """Only allow catalogued files attached to the exact link's evidence."""
    manifest = json.loads((root / "catalog/pdf_files.json").read_text(encoding="utf-8"))
    files = {(entry.get("citer_id"), p): entry for entry in manifest["files"] for p in entry["paths"]}
    works = {w["id"]: w for w in data["works"]}
    result = {}
    for row in data["citations"]:
        for item in row["links"]:
            target = works[item["work"]]
            choices = []
            for proof in item["evidence"]:
                for ref in proof["sources"]:
                    if not ref["local"]:
                        continue
                    entry = files.get((row["id"], ref["url"]))
                    if entry and ref["url"].startswith("pdfs/" + target["group"] + "/"):
                        page = re.search(r"(?:^|&)page=(\d+)", ref.get("fragment", ""))
                        choices.append(dict(evidence=proof["id"], path=ref["url"], sha256=entry["sha256"],
                                            reference=int(page[1]) if page else None, kind=entry["kind"]))
            choices.sort(key=lambda c: c["evidence"] != item["primary"])
            identity = [[x.get(k) for k in ("id", "title", "authors", "year", "doi")] for x in (row, target)]
            # Exclude mutable display fields and the number of copies in other work folders.
            result[item["id"]] = dict(work=target["id"], citer=row["id"], choices=choices,
                                      source=fingerprint([identity, item["grade"], item["overlap"], choices]))
    return result


def note_revision(note):
    return fingerprint({k: note[k] for k in ("id", "source", "evidence", "sha256", "page", "quote",
                                              "role", "reading", "limit")})


def belongs(note, group):
    return group and all(note[k] == group[k] for k in ("source", "work", "citer"))


def snapshot(root, data):
    """A changed or malformed note must never produce a copyable impact example."""
    try:
        book = read_ledger(root)
        groups = links(root, data)
        records, unresolved = [], []
        for note in book["records"]:
            group = groups.get(note["link"])
            if not belongs(note, group) or note_revision(note) != note["revision"]:
                continue
            source = next((s for s in group["choices"] if s["evidence"] == note["evidence"]
                           and s["sha256"] == note["sha256"]), None)
            if source is None:
                continue
            decision = note.get("decision", {})
            state, correction = "Pending", ""
            if isinstance(decision, dict) and decision.get("revision") == note["revision"]:
                state = decision.get("state")
                require(state in ("Kept", "Corrected", "Unclear"), "Invalid review decision.")
                if state == "Corrected":
                    correction = field(decision, "correction")
            saved = (note.get("saved") == fingerprint([note["revision"], decision])
                     and state in ("Kept", "Corrected") and note["role"] != "Unclear")
            visible = {k: note[k] for k in ("id", "work", "link", "citer", "evidence", "role", "reading",
                                            "limit", "quote", "page", "sha256", "dated")}
            records.append(dict(visible, path=source["path"], state=state, correction=correction, saved=saved))
        for row in book["unresolved"]:
            if belongs(row, groups.get(row["link"])):
                unresolved.append({key: row[key] for key in ("link", "work", "citer", "dated", "reason")})
        stale = len(book["records"]) + len(book["unresolved"]) - len(records) - len(unresolved)
        return dict(records=records, unresolved=unresolved, groups=groups, roles=ROLES,
                    revision=fingerprint(book), stale=stale)
    except (ValueError, KeyError, TypeError, OSError):
        return dict(records=[], unresolved=[], groups={}, roles=ROLES,
                    error="Passage reviews could not be verified. Check catalog/passage_reviews.json before editing.")


def open_pdf(root, path, expected=None, inbox=False):
    pdf = intake.relative_target(root, path, inbox=inbox)
    require(pdf.is_file() and pdf.stat().st_size <= intake.MAX_BYTES,
            "Select a local, readable PDF up to 100 MB.")
    content = pdf.read_bytes()
    digest = sha256(content).hexdigest()
    require(not expected or expected == digest, "The PDF has changed. Check its version before continuing.")
    reader = PdfReader(BytesIO(content), strict=False)
    require(not reader.is_encrypted, "Unlock a copy before reviewing this paper.")
    return reader, digest


def numbers(token, index):
    """Ambiguous, missing and out-of-order ranges do not yield a body lead."""
    result = set()
    for bit in re.split("[,;]", token):
        pair = re.fullmatch(r"\s*(\d{1,4})(?:\s*[-‐‑‒–—−]\s*(\d{1,4}))?\s*", bit)
        if not pair:
            return set()
        start, stop = int(pair[1]), int(pair[2] or pair[1])
        if not 0 <= stop - start < 100:
            return set()
        for number in range(start, stop + 1):
            if index[number] != 1:
                return set()
            result.add(number)
    return result


def reference_match(entry, title, surnames, target_year, identifiers):
    """Distinguish a matching stored DOI from a same-title, conflicting version."""
    text = entry["text"]
    printed = {intake.doi(m.group()) for m in intake.DOI_RE.finditer(text)} - {""}
    if identifiers & printed:
        return "Exact DOI"
    if identifiers and printed:
        return ""
    plain = " " + intake.norm(text) + " "
    if len(title) < 24 or len(title.split()) < 4 or " " + title + " " not in plain:
        return ""
    if not surnames or f" {surnames[0]} " not in plain[:160]:
        return ""
    year = entry["year"][:4]
    if year and target_year and year != target_year:
        if (len(surnames) < 2 or f" {surnames[1]} " not in plain[:178]
                or not target_year.isdigit() or abs(int(year) - int(target_year)) != 1):
            return ""
        return "Full title and both authors, adjacent year"
    return "Full title and author"


def find(reader, work, reference=None):
    """Suggest limited, page-local matches. Keep the bibliography and body disjoint."""
    count = len(reader.pages)
    indices = set(range(min(240, count))) | set(range(max(0, count - 80), count))
    if reference and 1 <= reference <= count:
        indices.add(reference - 1)
    partial = len(indices) != count
    body, refs, entries = [], [], Counter()
    in_refs = done = False
    current = None
    budget = intake.MAX_TEXT
    for i in sorted(indices):
        if done:
            break
        if budget <= 0:
            partial = True
            break
        try:
            text = reader.pages[i].extract_text() or ""
        except (ValueError, KeyError, TypeError, PdfReadError, IndexError, OSError):
            text = ""
        if not text.strip() or len(text) > budget:
            partial = True
        lines = [" ".join(line.split()) for line in text[:budget].splitlines() if line.strip()]
        budget -= len(text)
        if reference and i + 1 >= reference and not any(HEADING.fullmatch(s) for s in lines):
            in_refs = True
        for line in lines:
            if HEADING.fullmatch(line):
                in_refs = True
                current = None
                continue
            if not in_refs:
                body.append((i + 1, line))
                continue
            if END_REFS.match(line):
                done = True
                break
            match = ENTRY.match(line)
            if current is None or match or AUTHOR_ENTRY.match(line):
                number = int(next(v for v in match.groups() if v)) if match else None
                if number:
                    entries[number] += 1
                current = dict(page=i + 1, number=number, text="")
                refs.append(current)
            if len(current["text"]) + len(line) > 4000:
                partial = True
            current["text"] = (current["text"] + " " + line[:4000]).strip()[:4000]

    surnames = [intake.norm(intake.first_author_surname(a)) for a in work.get("authors", "").split(";") if a.strip()]
    year = str(work.get("year", "")).strip()
    title = intake.norm(work["title"])
    dois = {intake.doi(d) for d in [work.get("doi"), *work.get("alternate_dois", [])]} - {""}
    matches, references, passages = [], [], []
    for ref in refs:
        date_match = YEAR.search(ref["text"][:180])
        ref["year"] = date_match[0].lower() if date_match else ""
        method = reference_match(ref, title, surnames, year, dois)
        if method:
            matches.append(ref)
            if len(references) < 20:
                references.append(dict(page=ref["page"], quote=ref["text"][:400], method=method))
    ambiguous = len(matches) > 1
    if len(matches) == 1:
        target = matches[0]
        number = target["number"]
        pattern = None
        if number is not None:
            ambiguous = not number or entries[number] != 1
        elif surnames and (target["year"] or year):
            label = target["year"] or year
            # A bare surname and year cannot select one of several matching references.
            prefix = " " + surnames[0] + " "
            ambiguous = any(r is not target and r["year"] == label
                            and prefix in " " + intake.norm(r["text"][:110]) + " " for r in refs)
            pattern = re.compile(r"\b" + re.escape(surnames[0]) + r"\b.{0,65}?\b" + re.escape(label) + r"\b")
        if not ambiguous:
            for page, line in body:
                by_number = number and any(number in numbers(m[1], entries) for m in MARKER.finditer(line))
                by_author = pattern and pattern.search(intake.norm(line))
                if by_author or by_number:
                    passages.append(dict(page=page, quote=line[:800]))
                    if len(passages) >= 40:
                        partial = True
                        break
    status = "possible body use" if passages else "reference only" if references and not ambiguous else "unresolved"
    return dict(passages=passages, references=references, pages=count, partial=partial, status=status,
                ambiguous=bool(ambiguous))


def dispatch(root, action, payload):
    """All updates are explicit, local and bound to the displayed revision."""
    root = external_library(root)
    require(isinstance(payload, dict), "Choose a citation first.")
    with intake.scan_lock(root):
        intake.require_finished_transaction(root)
        before = intake.source_hashes(root)
        from library import library_data
        data = library_data(root)
        if action == "contexts-find" and "inbox" in payload:
            work = next((w for w in data["works"] if w["id"] == payload.get("work")), None)
            require(work, "Choose an existing publication.")
            reader, digest = open_pdf(root, payload["inbox"], payload.get("sha256"), inbox=True)
            return dict(find(reader, work), sha256=digest)
        grid = snapshot(root, data)
        require(not grid.get("error"), grid.get("error"))
        book = read_ledger(root)
        require(payload.get("revision") == grid["revision"] == fingerprint(book),
                "Passage reviews changed. Refresh the view before continuing.")
        if action == "contexts-check":
            selected = payload.get("ids")
            current = {note["id"] for note in grid["records"] if note["saved"]}
            require(isinstance(selected, list) and selected and all(isinstance(i, str) and i in current for i in selected),
                    "One of these examples changed. Check its current interpretation first.")
            require(before == intake.source_hashes(root), "The library changed. Refresh and retry.")
            return {"current": True}
        link = field(payload, "link", 100)
        group = grid["groups"].get(link)
        require(group and payload.get("source") == group["source"],
                "The citation or PDF changed. Refresh the library first.")
        stamp = dict(link=link, work=group["work"], citer=group["citer"],
                     source=group["source"], dated=date.today().isoformat())
        if action in ("contexts-save", "contexts-find"):
            source = next((s for s in group["choices"] if s["evidence"] == payload.get("evidence")
                           and s["sha256"] == payload.get("sha256")), None)
            require(source, "Select a PDF recorded as evidence for this citation.")
            reader, digest = open_pdf(root, source["path"], source["sha256"])
            if action == "contexts-find":
                target = next(w for w in data["works"] if w["id"] == group["work"])
                result = find(reader, target, source["reference"])
                return dict(result, sha256=digest, partial=result["partial"] or source["kind"] != "full_text")
            page = payload.get("page")
            require(payload.get("checked") is True and type(page) is int and 1 <= page <= len(reader.pages),
                    "Confirm the passage on its physical PDF page first.")
            quote = field(payload, "quote")
            extracted = " ".join((reader.pages[page - 1].extract_text() or "").split())
            require(len(quote) >= 8 and " ".join(quote.split()) in extracted,
                    "Use an exact quotation of at least eight characters from the selected PDF page.")
            role = field(payload, "role", 60)
            require(role in ROLES, "Select a citation role.")
            require(not any(r["link"] == link and r["sha256"] == digest and r["page"] == page and
                            " ".join(r["quote"].split()) == " ".join(quote.split()) for r in grid["records"]),
                    "This passage is already recorded. Review its interpretation instead.")
            record = dict(stamp, id=secrets.token_hex(12), evidence=source["evidence"], sha256=digest,
                          page=page, quote=quote, role=role, reading=field(payload, "reading"),
                          limit=field(payload, "limit"))
            record["revision"] = note_revision(record)
            book["records"].append(record)
            book["unresolved"] = [r for r in book["unresolved"] if r["link"] != link]
        elif action == "contexts-unresolved":
            require(not any(r["link"] == link for r in grid["records"]), "A passage is already checked.")
            book["unresolved"] = [r for r in book["unresolved"] if r["link"] != link]
            book["unresolved"].append(dict(stamp, reason=field(payload, "reason")))
        elif action in ("contexts-review", "contexts-shortlist"):
            active = next((r for r in grid["records"] if r["id"] == payload.get("id") and r["link"] == link), None)
            require(active, "This passage is no longer current.")
            note = next(r for r in book["records"] if r["id"] == active["id"])
            if action == "contexts-review":
                decision = field(payload, "state", 20)
                require(decision in ("Kept", "Corrected", "Unclear"), "Select a review decision.")
                note["decision"] = dict(state=decision, revision=note["revision"], dated=stamp["dated"],
                                        correction=field(payload, "correction") if decision == "Corrected" else "")
                note.pop("saved", None)
            else:
                require(type(payload.get("saved")) is bool, "Choose whether to save this example.")
                if payload["saved"]:
                    require(active["state"] in ("Kept", "Corrected") and active["role"] != "Unclear",
                            "Resolve the interpretation first.")
                    note["saved"] = fingerprint([note["revision"], note["decision"]])
                else:
                    note.pop("saved", None)
        else:
            raise ValueError("Unknown citation context action.")
        require(before == intake.source_hashes(root) and fingerprint(read_ledger(root)) == grid["revision"],
                "The library changed. Refresh and retry.")
        intake.atomic_json(root / LEDGER, book)
        return {"saved": True}
