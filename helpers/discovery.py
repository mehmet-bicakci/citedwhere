"""On-demand discovery for the desktop. Use the existing collector and review queue."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import harvest as h
import intake
from library_paths import external_library

TR = "https://search.trdizin.gov.tr"


def settings(root):
    path = root / "catalog/search_config.json"
    values = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if not isinstance(values, dict):
        raise ValueError("Check search_config.json. Expected a settings object.")
    config = {**h.DEFAULTS, **values}
    sources = config["sources"]
    if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and s in h.LABELS for s in sources):
        raise ValueError("Select known citation providers in search_config.json.")
    for key in ("max_pages", "max_requests", "max_pdf_candidates", "max_pdfs"):
        if type(config[key]) is not int or config[key] < (0 if key == "max_pdfs" else 1):
            raise ValueError(f"Check the {key} search limit.")
    for key in ("run_seconds", "request_timeout", "max_pdf_mb"):
        if type(config[key]) not in (int, float) or not config[key] > 0:
            raise ValueError(f"Check the {key} search limit.")
    return config


def snapshot(root, data):
    """No database writes or network traffic when opening or refreshing a view."""
    results = data["search_data"]
    latest = results.get("latest_search") or {}
    digest = sha256((root / "citation_tracker.xlsx").read_bytes()).hexdigest()
    valid = (isinstance(latest, dict) and isinstance(latest.get("summary"), dict)
             and latest["summary"].get("workbook") == digest and not results.get("load_error"))
    return {"retry": latest.get("id") if valid else None, "workbook": digest}


def tr_lookup(client, identifier):
    """A direct publication lookup returns leads for manual review only."""
    row = client.json("trdizin", TR + "/api/public/yayin/doi/", {"doi": identifier})
    if (not isinstance(row, dict) or h.exact_doi(row.get("doi")) != identifier
            or not re.fullmatch(r"[1-9]\d{0,11}", str(row.get("id")), re.ASCII)):
        raise ValueError("TR Dizin did not return the exact publication. No records changed.")
    incoming = row.get("citedReferences")
    links = {}
    detail = TR + "/en/yayin/detay/"
    if isinstance(incoming, list):
        for entry in incoming[:1500]:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("sourceId"))
            if key == str(row["id"]) or not re.fullmatch(r"[1-9]\d{0,11}", key, re.ASCII):
                continue
            year = str(entry.get("year", ""))
            links[key] = {"url": detail + key, "label": "Publication " + key +
                          (" · " + year if re.fullmatch(r"[12]\d{3}", year) else "")}
    total = row.get("orderCitationCount")
    complete = isinstance(incoming, list) and type(total) is int and len(links) == len(incoming) == total
    lead = f"{total} incoming records reported." if complete else "The list of incoming records may be incomplete."
    return {"url": detail + str(row["id"]), "entries": list(links.values())[:30],
            "message": f"{lead} Showing up to 30 leads. Check each reference before adding a citation."}


def probe(root, work, config, fingerprints):
    """Bypass a cached 404. Only write a target cache entry after the exact lookup."""
    with h.run_lock(root):
        client = h.Client(config)
        provider = h.Provider("openalex", client, {**config, "target_overrides": {}})
        found = provider.resolve(work)
        h.check_sources(root, fingerprints)
        key = work["Work_ID"]
        if not config.get("target_overrides", {}).get(key, {}).get("openalex"):
            store = h.Store(root / "catalog/search.sqlite3", recover_interrupted=False)
            try:
                h.save_target(store.db, "openalex", key, h.target_key(work, "openalex", None), found or "", h.now())
            finally:
                store.db.close()
    if found:
        return {"message": "OpenAlex matched this DOI. This check covers identity only.",
                "url": "https://openalex.org/" + found.rsplit("/", 1)[-1]}
    return {"message": "OpenAlex returned HTTP 404 for this DOI. This is not a citation count."}


def manual_lead(root, key, payload):
    """Re-use import provenance and deduplication rather than creating a second queue."""
    values = {}
    for field in ("title", "authors", "year", "doi", "url"):
        value = payload.get(field, "")
        if (not isinstance(value, str) or len(value) > 1600 or re.search(r"[\x00-\x1f\x7f]", value)
                or value.strip().startswith(("=", "+", "-", "@"))):
            raise ValueError("Check the lead's " + field + ".")
        values[field] = value.strip()
    if not values["title"] and not values["doi"]:
        raise ValueError("Enter the citing work’s title or DOI.")
    if values["doi"] and not h.doi(values["doi"]):
        raise ValueError("Enter a valid DOI or leave it blank.")
    if values["year"] and not re.fullmatch(r"(?:19|20)[0-9]{2}", values["year"]):
        raise ValueError("Enter a four-digit year or leave it blank.")
    if values["url"]:
        url = urlsplit(values["url"])
        if url.scheme != "https" or not url.hostname or url.username is not None:
            raise ValueError("Use a public HTTPS source URL without credentials.")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "manual lead.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=values)
            writer.writeheader()
            writer.writerow(values)
        h.import_file(root, path, "Manual lead", key)
    return {"message": "Lead saved. Review its identity and reference before counting it."}


def dispatch(root, action, payload):
    root = external_library(root)
    intake.require_finished_transaction(root)
    if action == "discovery-scan":
        scan = intake.scan(root)
        return {**scan, "message": f"Inbox checked. {scan['actionable']} to review, {scan['waiting']} waiting."}
    if action not in {"discovery-update", "discovery-retry", "discovery-doi", "discovery-trdizin", "discovery-lead"}:
        raise ValueError("Unknown discovery action.")
    key = payload.get("work", "")
    tables, _, fingerprints = h.load_sources(root)
    if payload.get("workbook", fingerprints[0]) != fingerprints[0]:
        raise ValueError("The workbook changed. Refresh the view before continuing.")
    if not isinstance(key, str) or key and key not in tables["My Works"]:
        raise ValueError("Choose a tracked publication.")
    work = tables["My Works"].get(key)
    if action == "discovery-lead":
        if not work:
            raise ValueError("Choose the publication the lead may cite.")
        return manual_lead(root, key, payload)
    config = settings(root)
    config["work_ids"] = [key] if key else []
    if key:
        config["include_supplemental"] = True
    pilot = action == "discovery-update" and payload.get("europe") is True
    if pilot or action in ("discovery-doi", "discovery-trdizin"):
        identifier = h.exact_doi(work.get("DOI")) if work else ""
        if not identifier:
            raise ValueError("Select a tracked publication with a registered DOI.")
        if action == "discovery-doi":
            return probe(root, work, config, fingerprints)
        if action == "discovery-trdizin":
            return tr_lookup(h.Client(config), identifier)
        config["sources"] = [*config["sources"], "europe_pmc"]

    retry = None
    if action == "discovery-retry":
        retry = payload.get("run")
        if type(retry) is not int or retry < 1:
            raise ValueError("Choose an unfinished search from the saved view.")
        # A retry checks only previously attempted or planned pairs in this series.
        config["sources"] = [*config["sources"], "europe_pmc"]
        config["max_pdfs"] = 0
    else:
        intake.scan(root)
    h.check_sources(root, fingerprints)
    result, status = h.run(root, config, retry_from=retry)
    summary = result["latest_search"]["summary"]
    scoped = [row for row in result["coverage"] if not key or row["work_id"] == key]
    complete = sum(row["status"] == "complete" for row in scoped)
    message = (f"Search {'partially completed' if status else 'finished'}. "
               f"{complete} of {len(scoped)} checks completed. "
               f"{summary['new_candidates']} new candidate records.")
    if retry is None:
        scan = intake.scan(root)
        message += f" {summary['pdfs_downloaded']} PDFs downloaded. {scan['actionable']} inbox items to review."
        if scan["waiting"]:
            message += f" {scan['waiting']} still copying or settling. Check again in 15 seconds."
    return {"message": message, "status": result["latest_search"]["status"], "summary": summary}
