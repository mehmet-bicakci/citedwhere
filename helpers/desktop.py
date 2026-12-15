"""One JSON request per local desktop operation. No server, listener or remote origin."""
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

import intake
import library
from library_paths import external_library


def import_files(root, paths):
    """Only import native picker selections. Never move or overwrite a source."""
    if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
        raise ValueError("Select between one and 100 PDFs.")
    sources = []
    for value in paths:
        if not isinstance(value, str):
            raise ValueError("Invalid PDF path.")
        source = Path(value)
        if (not source.is_absolute() or source.suffix.lower() != ".pdf"
                or not stat.S_ISREG(source.lstat().st_mode)):
            raise ValueError("Select ordinary PDF files.")
        if source.resolve().is_relative_to(root):
            raise ValueError("This file is already inside the library. Check the inbox instead.")
        sources.append(source)
    inbox = root / "inbox"
    added = duplicates = 0
    with intake.scan_lock(root):
        intake.require_finished_transaction(root)
        inbox.mkdir(exist_ok=True)
        existing = {intake.digest(p) for p in inbox.rglob("*")
                    if p.is_file() and p.suffix.lower() == ".pdf"}
        known = json.loads((root / "catalog/pdf_files.json").read_text())
        for entry in known["files"]:
            if any((root / p).resolve().is_relative_to(root / "pdfs")
                   and (root / p).is_file() and intake.digest(root / p) == entry["sha256"]
                   for p in entry["paths"]):
                existing.add(entry["sha256"])
        for src in sources:
            with tempfile.TemporaryDirectory(dir=inbox, prefix=".copy-") as stage:
                saved = Path(stage) / "copy"
                with os.fdopen(os.open(src, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                    before = os.fstat(stream.fileno())
                    if not stat.S_ISREG(before.st_mode) or b"%PDF-" not in stream.read(1024):
                        raise ValueError(f"{src.name} is not a PDF. Check previously copied files in Inbox.")
                    stream.seek(0)
                    with saved.open("xb") as out:
                        shutil.copyfileobj(stream, out)
                    after = os.fstat(stream.fileno())
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError("A source changed during copying. Wait for it to finish.")
                os.utime(saved, ns=(after.st_atime_ns, after.st_mtime_ns))
                digest = intake.digest(saved)
                if digest in existing:
                    duplicates += 1
                    continue
                stem = src.stem.lstrip(".").strip() or "paper"
                while len(stem.encode()) > 205:
                    stem = stem[:-1]
                for n in range(1, 10001):
                    target = inbox / (stem + (f" ({n})" if n > 1 else "") + ".pdf")
                    try:
                        os.link(saved, target)
                    except FileExistsError:
                        continue
                    break
                else:
                    raise ValueError("Choose a less common file name.")
                existing.add(digest)
                added += 1
    # The source was stable throughout the copy. A second scan remains safe.
    intake.scan(root)
    return {"added": added, "duplicates": duplicates,
            "message": f"Copied {added}. Skipped {duplicates} identical files. Check the inbox again if a file is still settling."}


def dispatch(root, action, payload):
    root = external_library(root)
    if not (root / "citation_tracker.xlsx").is_file():
        raise ValueError("Open a CitedWhere library first.")
    if not isinstance(action, str) or not isinstance(payload, dict):
        raise ValueError("Expected an action and a JSON object.")
    intake.require_finished_transaction(root)
    if action == "workspace":
        # Generate the document in memory from trusted resources. Never load a
        # library's own HTML into a web view with privileged message handlers.
        with intake.scan_lock(root):
            intake.require_finished_transaction(root)
            return {"html": library.refresh(root, for_desktop=True)}
    if action == "files-import":
        return import_files(root, payload.get("paths"))
    import contexts
    import profiles
    import review
    import discovery
    import agent
    modules = {"contexts": contexts, "profiles": profiles, "review": review,
               "discovery": discovery, "agent": agent}
    module = modules.get(action.partition("-")[0])
    if module is None:
        raise ValueError("Unknown desktop operation.")
    return module.dispatch(root, action, payload)


def main(root):
    # Some old helper commands inherit stdout in subprocesses. Keep their
    # diagnostics off the reply channel so a successful filing cannot appear to fail.
    sys.stdout.flush()
    reply = os.dup(1)
    try:
        os.dup2(2, 1)
        try:
            raw = sys.stdin.buffer.read(1048577)
            if len(raw) > 1048576:
                raise ValueError("This request is too large.")
            request = json.loads(raw)
            result = dispatch(root, request["action"], request.get("payload", {}))
            response = json.dumps({"ok": True, "result": result}, allow_nan=False)
        except Exception as error:
            response = json.dumps({"ok": False, "error": str(error)[:1600] or "Operation failed."})
    finally:
        sys.stdout.flush()
        os.dup2(reply, 1)
        os.close(reply)
    print(response)
    return 0
