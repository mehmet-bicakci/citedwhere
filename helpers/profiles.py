"""Private per-library profile observations and reviewed indexing evidence.

Online checks use only explicit identifiers at fixed official API endpoints.
Neither profile totals nor source classifications create citation links.
"""
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
import re
from uuid import uuid4
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

import harvest
import intake
from library_paths import external_library
from library import alternate_dois

PROVIDERS = {
    "scholar": "scholar.google.com", "researchgate": "researchgate.net",
    "academia": "academia.edu", "wos": "webofscience.com",
    "openalex": "openalex.org", "semantic": "semanticscholar.org",
    "scopus": "scopus.com", "orcid": "orcid.org", "zenodo": "zenodo.org",
    "institution": "", "website": "",
}
TYPES = ("article", "conference", "book", "chapter", "thesis", "report",
         "preprint", "dataset", "software", "other", "unknown")
FIELDS = ("citations", "hIndex", "documents", "citing", "views", "downloads")
LEDGER = "catalog/profile_observations.json"
MAX_SIZE = 16 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def public_url(url, provider=""):
    require(isinstance(url, str) and 0 < len(url) <= 1024 and
            not re.search(r"[\s\\\x00-\x1f]", url), "Use a public HTTPS link.")
    parsed = urlsplit(url)
    domain = parsed.hostname or ""
    require(parsed.scheme == "https" and parsed.netloc.lower() == domain and "." in domain
            and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain)
            and not parsed.fragment, "Use a public link without credentials or fragments.")
    target = PROVIDERS.get(provider)
    require(not target or domain == target or domain.endswith("." + target)
            or (provider == "scholar" and re.fullmatch(r"scholar\.google\.(?:[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})", domain)),
            "Check the selected provider and the public link.")
    # Retain only public lookup parameters. Never keep signed or session URLs.
    try:
        params = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise ValueError("Remove private or tracking parameters from this link.") from None
    for key, values in params.items():
        lookup = (key.lower() in {"user", "authorid", "hl", "eid", "id", "sourceid", "citation_for_view"}
                  or (key == "view_op" and values == ["view_citation"])
                  or (key == "oi" and values == ["ao"]))
        require(lookup and len(values) == 1 and re.fullmatch(r"[\w:.-]{1,120}", values[0]),
                "Remove private or tracking parameters from this link.")
    return url


def checked(day):
    require(isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day)
            and date.fromisoformat(day) <= date.today(), "Check the observation date.")
    return day


def count(value):
    require((type(value) is int or (isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}", value)))
            and 0 <= int(value) < 10**12, "Use whole, non-negative counts.")
    return int(value)


def readings(raw, provider, paper):
    require(isinstance(raw, dict), "Check the metric fields.")
    allowed = (("views", "downloads") if provider == "zenodo"
               else ("citations",) if paper else FIELDS[:4])
    values = {k: count(v) for k, v in raw.items() if k in allowed and v not in (None, "")}
    require(values, "Enter a checked number. Leave unavailable fields blank.")
    return values


def fingerprint(row):
    fields = [str(row.get(k) or "") for k in ("id", "title", "authors", "year", "venue", "doi")]
    fields.extend(sorted(row.get("alternate_dois", [])))
    return sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def inventory(works):
    return sha256("".join(sorted(fingerprint(work) for work in works)).encode()).hexdigest()


def batch_dois(works):
    """Use exactly the same normalization for the preview and outgoing batch."""
    return [doi for work in works if (doi := harvest.doi(work["doi"]))]


def read_ledger(root):
    path = root / LEDGER
    require(not path.is_symlink() and not path.parent.is_symlink(), "Use a local profile file.")
    if not path.exists():
        return {"version": 1, "links": {}, "observations": [], "sources": {}}, "empty"
    require(path.is_file() and path.stat().st_size <= MAX_SIZE and path.stat().st_nlink == 1,
            "Check the local profile file before continuing.")
    content = path.read_bytes()
    state = json.loads(content)
    require(isinstance(state, dict) and state.get("version") == 1 and
            isinstance(state.get("links"), dict) and isinstance(state.get("observations"), list)
            and isinstance(state.get("sources"), dict), "Unsupported profile file.")
    return state, sha256(content).hexdigest()


def profile_name(value):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= 80
            and all(c.isprintable() for c in value), "Enter a profile name of up to 80 characters.")
    return value.strip()


def archive_profile(state, provider):
    """Keep retired observations separate, even when a new account uses the same service."""
    require(provider in state["links"], "Choose a current profile.")
    records = state["observations"]
    state.setdefault("archives", {})[uuid4().hex] = {
        "provider": provider, "url": state["links"].pop(provider),
        "date": date.today().isoformat(), "name": state.setdefault("names", {}).pop(provider, ""),
        "rows": [r for r in records if r["provider"] == provider],
    }
    state["observations"] = [r for r in records if r["provider"] != provider]


def restore_profile(state, archive_id):
    archive = state.get("archives", {}).get(archive_id)
    require(archive, "Select an archived profile.")
    provider = archive["provider"]
    require(provider not in state["links"] and not any(
        r["provider"] == provider for r in state["observations"]),
        "Archive the current profile on this service before restoring the old one.")
    if provider not in PROVIDERS:
        require(re.fullmatch(r"custom_[a-f0-9]{32}", provider), "Invalid custom profile ID.")
        state.setdefault("names", {})[provider] = profile_name(archive["name"])
    require(all(r["provider"] == provider for r in archive["rows"]), "Check the archived profile.")
    state["links"][provider] = public_url(archive["url"], provider)
    state["observations"].extend(archive["rows"])
    del state["archives"][archive_id]


def source_review(payload, row):
    kind = payload.get("type")
    require(kind in TYPES, "Choose a document type.")
    result = {"type": kind, "pin": fingerprint(row)}
    for index in ("scopus", "wos"):
        evidence = payload.get(index)
        if not evidence:
            continue
        level = evidence["level"]
        require(level in ("document", "venue"), "Check the evidence level.")
        value = {"date": checked(evidence["date"]), "url": public_url(evidence["url"]), "level": level}
        if level == "document":
            pattern = r"2-s2\.0-\d{5,20}" if index == "scopus" else r"WOS:[A-Z0-9]{8,24}"
            require(re.fullmatch(pattern, evidence["identifier"]),
                    "Enter the exact Scopus EID or Web of Science accession starting with WOS.")
            identifier = evidence["identifier"]
            url = urlsplit(value["url"])
            linked = (parse_qs(url.query).get("eid", []) if index == "scopus" else
                      re.findall(r"WOS:[A-Z0-9]{8,24}", url.path))
            require(not linked or linked == [identifier], "The evidence link identifies a different document.")
            value["identifier"] = identifier
        else:
            issn = evidence["issn"].replace("-", "").strip().upper()
            require(re.fullmatch(r"\d{7}[\dX]", issn)
                    and sum((10 if char == "X" else int(char)) * (8-i)
                            for i, char in enumerate(issn)) % 11 == 0, "Check the ISSN and its check digit.")
            first, last = count(evidence["first"]), count(evidence["last"])
            require(row.get("venue") and 1000 <= first <= int(row["year"]) <= last <= 9999,
                    "Check the source venue and coverage in its publication year.")
            value.update(issn=issn[:4]+"-"+issn[4:], first=first, last=last)
        result[index] = value
    return result


def snapshot(root, data):
    """Project only observations whose recorded publication identity still matches."""
    pins = {row["id"]: fingerprint(row) for row in data["works"] + data["citations"]}
    result = {"links": {}, "observations": [], "sources": {}, "pins": pins, "stale": 0,
              "names": {}, "archives": [], "inventory": inventory(data["works"]),
              "batchDOIs": batch_dois(data["works"])}
    try:
        state, revision = read_ledger(root)
        result["revision"] = revision
        for key, item in state.get("archives", {}).items():
            provider = item["provider"]
            require(re.fullmatch(r"[a-f0-9]{32}", key) and (provider in PROVIDERS or
                    re.fullmatch(r"custom_[a-f0-9]{32}", provider)), "Check archived profile.")
            result["archives"].append({"id": key, "date": checked(item["date"]),
                                       "provider": provider, "count": len(item["rows"]),
                                       "name": profile_name(item["name"]) if provider not in PROVIDERS else ""})
        for key, url in state["links"].items():
            if key not in PROVIDERS:
                require(re.fullmatch(r"custom_[a-f0-9]{32}", key), "Check profile provider.")
                result["names"][key] = profile_name(state["names"][key])
            result["links"][key] = public_url(url, key)
        for row in data["citations"]:
            item = state["sources"].get(row["id"])
            if item and item.get("pin") == pins[row["id"]]:
                result["sources"][row["id"]] = source_review(item, row)
            elif item:
                result["stale"] += 1
        for record in state["observations"]:
            work = record.get("work", "")
            if work and (work not in pins or pins[work] != record["pin"]):
                result["stale"] += 1
                continue
            require(record["provider"] in PROVIDERS or record["provider"] in result["names"],
                    "Check profile provider.")
            checked(record["date"])
            if record.get("url"):
                public_url(record["url"], record["provider"])
            visible = {k: record[k] for k in ("work", "date", "provider", "method", "url")}
            require(visible["method"] in ("API", "Reviewed"), "Check profile provenance.")
            if record.get("failure"):
                visible["failure"] = ("Skipped. Set up authorized Scopus access before checking."
                                      if record["failure"] == "missing_access" else
                                      "No confirmed result. Check access and record identity, then retry.")
            else:
                visible["values"] = readings(record["values"], record["provider"], work)
                if "coverage" in record:
                    covered = record["coverage"]
                    require(isinstance(covered, list) and all(re.fullmatch(r"[a-f0-9]{64}", x)
                                                            for x in covered), "Check paper coverage.")
                    visible.update(coverage=covered, eligible=count(record["eligible"]))
                    if record.get("inventory") != result["inventory"]:
                        visible["inventoryChanged"] = True
                if record.get("checked_doi"):
                    visible["checked_doi"] = harvest.doi(record["checked_doi"])
            result["observations"].append(visible)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return {"error": "Check the saved profile file. Citation records remain available.",
                "links": {}, "sources": {}, "observations": [], "pins": pins}
    return result


class VisibleText(HTMLParser):
    """Parse saved text offline. Never load resources, run code or interpret a stylesheet."""
    VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
    BLOCK = frozenset("p tr li div h1 h2 h3 header section br table".split())

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        style = re.sub(r"\s+", "", (a.get("style") or "").lower())
        if self.hidden or tag in ("head", "script", "style", "template", "noscript", "iframe", "svg") or \
                "hidden" in a or (a.get("aria-hidden") or "").lower() == "true" or \
                "display:none" in style or "visibility:hidden" in style:
            if tag not in self.VOID:
                self.hidden.append(tag)
        elif tag == "table":
            self.parts.append("\n<start of table>\n")
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag == "table":
            self.parts.append("\n<end of table>\n")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, value):
        if not self.hidden:
            self.parts.append(value)


def preview(raw):
    require(isinstance(raw, str) and 0 < len(raw.encode()) <= 262144,
            "Use at most 256 KiB of saved text or HTML.")
    parser = VisibleText()
    parser.feed(raw)
    parser.close()
    fields = {"citations": "citations", "cited by": "citations", "h-index": "hIndex",
              "h index": "hIndex", "documents": "documents", "citing documents": "citing",
              "views": "views", "downloads": "downloads"}
    values = {}
    annual_table = False
    in_table = False
    for text in "".join(parser.parts).splitlines():
        text = " ".join(text.lower().split())
        if text in ("<start of table>", "<end of table>"):
            in_table = text == "<start of table>"
            annual_table = False
            continue
        if in_table and re.fullmatch(r"all since [0-9]{4}", text):
            annual_table = True
            continue
        number = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
        pattern = r"([a-z -]+?)\s*[:=]?\s*(" + number + ")"
        # A dual-column export is interpretable only with a known column order.
        if annual_table:
            pattern += r"\s+" + number
        match = re.fullmatch(pattern, text)
        if match and match[1] in fields:
            field = fields[match[1]]
            value = count(match[2].replace(",", ""))
            require(field not in values or values[field] == value, "Conflicting totals. Review the source manually.")
            values[field] = value
    require(values, "No unambiguous fields. Use one label and number per line or enter counts manually.")
    return {"ok": True, "values": values}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, headers, body=None):
    req = Request(url, headers={"Accept": "application/json", **headers}, data=body)
    with build_opener(NoRedirect()).open(req, timeout=12) as response:
        payload = response.read(4_000_001)
    require(len(payload) <= 4_000_000, "Response too large.")
    return json.loads(payload)


def official(provider, url, work):
    """Retrieve a single exact author or DOI from the documented API."""
    identifier = harvest.doi(work.get("query_doi", work["doi"])) if work else ""
    if provider == "openalex":
        if work:
            target = "works/https://doi.org/" + quote(identifier, safe="")
        else:
            author = urlsplit(public_url(url, provider)).path.rstrip("/").split("/")[-1].upper()
            require(re.fullmatch(r"A\d+", author), "Use an OpenAlex author link ending in its A number.")
            target = "authors/" + author
        key = os.getenv("OPENALEX_API_KEY")
        record = request_json("https://api.openalex.org/" + target +
                              ("?" + urlencode({"api_key": key}) if key else ""), {})
        values = {"citations": record["cited_by_count"]}
        if work:
            require(harvest.doi(record["doi"]) == identifier, "Unexpected DOI.")
            url = public_url(record["id"], provider)
        else:
            require(record["id"].rstrip("/").split("/")[-1].upper() == author, "Unexpected author.")
            values.update(documents=record.get("works_count"), hIndex=(record.get("summary_stats") or {}).get("h_index"))
    else:
        author = parse_qs(urlsplit(public_url(url, provider)).query).get("authorId", [""])[0]
        require(re.fullmatch(r"\d+", author), "Use the public Scopus author link containing authorId.")
        key = os.getenv("SCOPUS_API_KEY")
        require(key, "A configured Scopus API key with authorized access is required.")
        response = request_json("https://api.elsevier.com/content/author/author_id/" + author + "?view=ENHANCED",
                                {"X-ELS-APIKey": key})
        record, = response["author-retrieval-response"]
        core = record["coredata"]
        require(core["dc:identifier"] == "AUTHOR_ID:" + author, "Unexpected author.")
        values = {"citations": core.get("citation-count", core.get("citations-count")),
                  "citing": core.get("cited-by-count"), "documents": core.get("document-count"),
                  "hIndex": record.get("h-index")}
    values["citations"] = count(values["citations"])
    return public_url(url, provider), readings(values, provider, work)


def semantic(works):
    """One bounded batch, one result per registered DOI and unique paper record."""
    identifiers = [harvest.doi(row.get("query_doi", row["doi"])) for row in works]
    require(1 <= len(works) <= 500 and all(identifiers) and len(set(identifiers)) == len(identifiers),
            "Check a single paper or up to 500 works with distinct DOIs.")
    headers = {"Content-Type": "application/json"}
    key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    if key:
        headers["x-api-key"] = key
    rows = request_json("https://api.semanticscholar.org/graph/v1/paper/batch?fields=externalIds,citationCount",
                        headers, json.dumps({"ids": ["DOI:" + value for value in identifiers]}).encode())
    require(isinstance(rows, list) and len(rows) == len(works), "Incomplete response.")
    seen, matched = set(), []
    for row, work, identifier in zip(rows, works, identifiers):
        if not row or harvest.doi((row.get("externalIds") or {}).get("DOI")) != identifier:
            continue
        paper = row["paperId"]
        require(re.fullmatch(r"[0-9a-f]{40}", paper) and paper not in seen, "Check ambiguous paper identity.")
        seen.add(paper)
        matched.append((work, "https://www.semanticscholar.org/paper/" + paper, count(row["citationCount"])))
    require(matched, "No matching papers.")
    return matched


def online(provider, url, work, works):
    require(provider in ("openalex", "semantic", "scopus") and not (work and provider == "scopus"),
            "This source requires manual review.")
    require(not work or harvest.doi(work.get("query_doi", work["doi"])), "This paper needs a DOI for API checks.")
    require(work or provider == "semantic" or url, "Save the public profile link first.")
    if provider == "scopus":
        require(os.getenv("SCOPUS_API_KEY"), "Set up authorized Scopus access before checking.")
    targets = [work] if work else [r for r in works if harvest.doi(r["doi"])]
    if provider == "semantic":
        require(0 < len(targets) <= 500, "Select a paper with a DOI or a library of up to 500 DOI works.")
    base = {"provider": provider, "date": date.today().isoformat(),
            "work": work["id"] if work else "", "pin": fingerprint(work) if work else "",
            "method": "API", "url": url}
    if work:
        base["checked_doi"] = harvest.doi(work.get("query_doi", work["doi"]))
    try:
        if provider == "semantic":
            matches = semantic(targets)
            output = [dict(base, url=link, work=w["id"], pin=fingerprint(w),
                           checked_doi=harvest.doi(w.get("query_doi", w["doi"])), values={"citations": n})
                      for w, link, n in matches]
            if not work:
                output.append(dict(base, url="", coverage=sorted(fingerprint(w) for w, _, _ in matches),
                                   eligible=len(targets), inventory=inventory(works),
                                   values={"citations": sum(n for _, _, n in matches), "documents": len(matches)}))
            return output
        link, values = official(provider, url, work)
        return [dict(base, url=link, values=values)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError,
            HTTPException, RecursionError):
        # Do not expose request URLs, headers, or provider responses in saved errors.
        return [dict(base, failure="No confirmed result. Check access and record identity, then retry.")]


def dispatch(root, action, payload):
    if action == "profiles-preview":
        return preview(payload.get("text"))
    root = external_library(root)
    state, revision = read_ledger(root)
    require(payload.get("revision") == revision, "Profile data changed. Refresh the view before saving.")
    tables, _, before = intake.load_sources(root)
    rows = {}
    for table, key in (("My Works", "Work_ID"), ("Citing Works", "Citer_ID")):
        rows[table] = {r[key]: {"id": r[key], "title": r["Title"], "authors": r["Authors"],
                                 "year": r["Year"], "doi": r["DOI"],
                                 "alternate_dois": alternate_dois(r),
                                 "venue": r["Venue"] if table == "Citing Works" else ""}
                       for r in tables[table].values()}
    if action == "profiles-archive":
        require(payload.get("confirmed") is True, "Confirm the profile to archive.")
        archive_profile(state, payload.get("provider"))
    elif action == "profiles-restore":
        restore_profile(state, payload.get("archive"))
    elif action == "profiles-source":
        row = rows["Citing Works"].get(payload.get("id"))
        require(row and payload.get("pin") == fingerprint(row), "The source changed. Refresh before reviewing.")
        state["sources"][row["id"]] = source_review(payload, row)
    elif action == "profiles-check" and payload.get("provider") == "batch":
        works = list(rows["My Works"].values())
        require(payload.get("confirmed") is True and payload.get("inventory") == inventory(works),
                "Review the current profile and DOI list before checking online.")
        providers = payload.get("providers")
        require(isinstance(providers, list) and 1 <= len(providers) <= 3
                and all(k in ("openalex", "semantic", "scopus") for k in providers)
                and len(set(providers)) == len(providers), "Choose the providers to check.")
        require(all(k == "semantic" or k in state["links"] for k in providers),
                "Save the selected profile links first.")
        if "semantic" in providers:
            identifiers = batch_dois(works)
            require(1 <= len(identifiers) <= 500 and len(identifiers) == len(set(identifiers)),
                    "Select up to 500 works with distinct DOIs or check a single paper.")
        for provider in providers:
            url = "" if provider == "semantic" else public_url(state["links"][provider], provider)
            if provider == "scopus" and not os.getenv("SCOPUS_API_KEY"):
                state["observations"].append({"provider": provider, "work": "", "url": url,
                                              "date": date.today().isoformat(), "method": "API",
                                              "failure": "missing_access"})
                continue
            state["observations"].extend(online(provider, url, None, works))
    else:
        provider, key = payload.get("provider"), payload.get("work", "")
        if provider == "custom" and action == "profiles-save" and not key:
            provider = "custom_" + uuid4().hex
            state.setdefault("names", {})[provider] = profile_name(payload.get("name"))
        require(provider in PROVIDERS or (provider in state.get("names", {}) and
                re.fullmatch(r"custom_[a-f0-9]{32}", provider)), "Choose a provider.")
        work = rows["My Works"].get(key)
        require(key == "" or (work and payload.get("pin") == fingerprint(work)),
                "The work changed. Refresh before reviewing.")
        if action == "profiles-save":
            url = public_url(payload.get("url"), provider)
            if not work:
                previous = state["links"].get(provider)
                if previous and previous != url:
                    require(payload.get("replace") is True, "Confirm the change to this profile link.")
                    archive_profile(state, provider)
                if provider not in PROVIDERS:
                    name = profile_name(payload.get("name") or state["names"].get(provider))
                    require(all(k == provider or v.casefold() != name.casefold()
                                for k, v in state["names"].items()), "Use a different profile name.")
                    state["names"][provider] = name
                state["links"][provider] = url
            if payload.get("values"):
                require(work or provider != "semantic", "Use an individual Semantic Scholar paper.")
                values = readings(payload["values"], provider, work)
                state["observations"].append({"provider": provider, "work": key, "url": url,
                                              "pin": fingerprint(work) if work else "",
                                              "date": checked(payload.get("date")), "method": "Reviewed", "values": values})
            else:
                require(not work, "Enter a count for the selected paper.")
        elif action == "profiles-check":
            if work:
                requested = harvest.doi(payload.get("doi") or work["doi"])
                require(requested and requested in [harvest.doi(work["doi"]), *work["alternate_dois"]],
                        "Choose a registered DOI for this work.")
                work = dict(work, query_doi=requested)
            elif provider == "semantic":
                require(payload.get("inventory") == inventory(rows["My Works"].values()),
                        "Refresh your works before checking this set of papers.")
            links = state["links"]
            url = public_url(links[provider], provider) if provider in links and not work else ""
            state["observations"].extend(online(provider, url, work, list(rows["My Works"].values())))
        else:
            raise ValueError("Unknown profile action.")
    with intake.scan_lock(root):
        intake.require_finished_transaction(root)
        require(read_ledger(root)[1] == revision and intake.source_hashes(root) == before,
                "The library changed. Refresh before saving.")
        require(len(json.dumps(state, ensure_ascii=False, indent=2).encode()) < MAX_SIZE,
                "Profile ledger is full. Preserve the existing file for review.")
        harvest.atomic_json(root / LEDGER, state)
    return {"ok": True}
