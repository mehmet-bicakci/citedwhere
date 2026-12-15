"""Verify a relocated app against a disposable fictional library."""
import json
from pathlib import Path
import plistlib
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


def check(app, scratch):
    moved = scratch / "relocated" / app.name
    subprocess.run(["ditto", str(app), str(moved)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(moved)], check=True)
    info = plistlib.loads((moved / "Contents/Info.plist").read_bytes())
    icon = moved / "Contents/Resources" / info["CFBundleIconFile"]
    assert icon.read_bytes() == Path(__file__).with_name("citedwhere.icns").read_bytes()
    engine = moved / "Contents/Resources/engine/citations"
    root = scratch / "fictional library"

    def run(*args, request=None):
        result = subprocess.run(
            [engine, *args], cwd=scratch, capture_output=True, text=True, timeout=120,
            input=json.dumps(request) if request is not None else None,
            env={"PATH": "/usr/bin:/bin", "TMPDIR": str(scratch), "HOME": str(scratch)},
        )
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    run("--demo", root)
    scope = ["--library", root]
    def desktop(action, **payload):
        response = json.loads(run(*scope, "desktop", request={"action": action, "payload": payload}))
        assert response["ok"], response.get("error")
        return response["result"]

    assert info["CFBundleShortVersionString"] == "2.0"
    resources = moved / "Contents/Resources"
    forbidden = {".xlsx", ".pdf", ".sqlite", ".sqlite3", ".jsonl", ".env"}
    assert not any(p.suffix.lower() in forbidden or p.name in {
        "Library.html", "search_config.json", "profile_observations.json",
        "passage_reviews.json", "pdf_files.json", "records.json", ".env"
    } for p in resources.rglob("*")), "Unexpected library data in app"
    scan = json.loads(run(*scope, "scan"))
    assert scan["ready"] == 1
    queue = json.loads((root / "catalog/intake.json").read_text())
    assert any(hint["work_id"] == "W0001" and 2 in hint["pdf_pages"]
               for hint in queue["items"][0]["target_hints"])
    original = next((root / "inbox").glob("*.pdf")).read_bytes()
    def workspace():
        html = desktop("workspace")["html"]
        for marker in ("cw.start()", "window.cwContexts", "window.cwReview", "window.cwProfiles",
                       "window.cwDiscovery", "cw-metrics"):
            assert marker in html, marker
        return json.loads(re.search(r'id="library-data">(.*?)</script>', html, re.S).group(1))

    state = workspace()
    assert not state["profiles"]["links"] and not state["profiles"]["observations"]
    review = json.loads((root / "review.json").read_text())
    review["links"][0]["passage"] = 1
    desktop("review-file", **review, confirmed=True, version=state["review"]["version"],
            sha256=state["review"]["hashes"][review["pdf"]])
    state = workspace()
    link = state["citations"][0]["links"][0]["id"]
    book = state["contexts"]
    group = book["groups"][link]
    payload = dict(link=link, source=group["source"], revision=book["revision"], **group["choices"][0])
    result = desktop("contexts-find", **payload)
    assert result["passages"][0]["page"] == 1
    desktop("contexts-save", **payload, page=1, role="Background", checked=True,
            quote=result["passages"][0]["quote"], reading="The article mentions the earlier study.",
            limit="The authors do not test its method.")
    assert len(workspace()["contexts"]["records"]) == 1
    assert "update mode lists 10" in run(*scope, "mcp", "--diagnose")
    assert "1 citing works, 1 citation links, 1 directly verified links" in run(*scope, "validate")
    assert not list((root / "inbox").rglob("*.pdf"))
    saved_scan = (root / "catalog/intake.json").read_bytes()
    (root / "Library.html").unlink()
    run(*scope, "refresh")
    assert (root / "catalog/intake.json").read_bytes() == saved_scan
    assert not (root / "catalog/search.sqlite3").exists()
    html = (root / "Library.html").read_text()
    assert "<title>citedwhere</title>" in html
    snapshot = re.search(r'<script type="application/json" id="library-data">(.*?)</script>', html, re.S)
    data = json.loads(snapshot.group(1))
    proof = data["citations"][0]["links"][0]["evidence"][0]
    assert proof["locator"] == "pdf page 2"
    source = proof["sources"][0]
    assert source["local"] and source["fragment"] == "page=2"
    assert (root / source["url"]).read_bytes() == original
    assert json.loads(run(*scope, "recover"))["status"] == "no_recovery_needed"
    print("Verified relocated app, clean resources, guided filing, page 2 reference, page 1 passage and both agent modes.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="citation-app-test-") as folder:
        check(Path(sys.argv[1]).resolve(), Path(folder).resolve())
