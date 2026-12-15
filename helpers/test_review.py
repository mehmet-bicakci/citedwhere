"""Offline desktop review checks with temporary, entirely fictional publications."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import json
import os
import time
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citation_library as cli
from examples.prepare_demo import add_pdf_page
import harvest
import intake
import library
import review


class GuidedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "fictional library"
        self.path = "inbox/example.pdf"
        self.pdf = self.root / self.path
        self.titles = ["Fictional methods for arranging paper flowers",
                       "Fictional applications of folding paper tulips"]
        with patch.object(cli, "refresh"), redirect_stdout(StringIO()):
            cli.init(self.root)
            for title in self.titles:
                cli.add_work(self.root, Namespace(title=title, authors="Rowan Example", year=2024,
                             doi="", url="", venue="", folder="", group="Primary"))
        self.paper()
        self.form = dict(pdf=self.path, sha256=intake.digest(self.pdf), confirmed=True,
                         title="Making flowers from scraps", authors="Lake Sample", year=2026,
                         surname="Sample", kind="full_text", verification="Publisher verified",
                         links=[dict(work_id="W0001", page=2, passage=1), dict(work_id="W0002", page=2)])

    def paper(self):
        writer = PdfWriter()
        add_pdf_page(writer, "Making flowers from scraps", ["Lake Sample, 2026", "See Example (2024)."])
        add_pdf_page(writer, "References", ["Example (2024). " + title for title in self.titles])
        with self.pdf.open("wb") as stream:
            writer.write(stream)
        settled = time.time() - 60
        os.utime(self.pdf, (settled, settled))
        intake.scan(self.root, min_age=0, parser=intake.inspect_pdf)

    def state(self):
        return review.snapshot(self.root, library.library_data(self.root))

    def call(self, operation, **payload):
        payload.setdefault("version", review.version(self.root))
        return review.dispatch(self.root, "review-" + operation, payload)

    def test_file_two_links_and_skip_extra(self):
        self.assertEqual(self.state()["hashes"][self.path], self.form["sha256"])
        self.call("file", **self.form, keep=True)
        self.assertTrue(self.pdf.exists())
        source, = library.library_data(self.root)["citations"]
        self.assertEqual([link["work"] for link in source["links"]], ["W0001", "W0002"])
        self.assertIn("page 1", source["links"][0]["evidence"][0]["notes"])
        self.assertEqual(len(source["files"][0]["paths"]), 2)
        kept = self.root / source["files"][0]["paths"][0]
        expected = kept.read_bytes()
        kept.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.call("duplicate", **self.form)
        self.assertTrue(self.pdf.is_file())
        kept.write_bytes(expected)
        self.call("duplicate", **self.form)
        self.assertFalse(self.pdf.exists())
        self.assertEqual(intake.digest(kept), self.form["sha256"])

    def test_file_checks_and_unresolved(self):
        initial = review.version(self.root)
        for override in (dict(confirmed=False), dict(sha256="0"*64), dict(version={}),
                         dict(links=[dict(work_id="W0001", page=3)]),
                         dict(links=[dict(work_id="W0001", page=2, passage=3)]),
                         dict(links=[dict(work_id="W0001", page=2, overlap="Independent verified")])):
            with self.assertRaises(ValueError):
                self.call("file", **{**self.form, **override})
        self.assertEqual(initial, review.version(self.root))
        self.call("wait", **self.form, reason="Check publication date.")
        self.assertEqual(library.library_data(self.root)["intake"]["items"][0]["status"], "awaiting_info")
        self.assertTrue(self.pdf.exists())

    def test_excerpt_source_preserved_and_excluded_from_full_text_count(self):
        for bad in ([2, 1], [1, 1], [0], [3]):
            with self.assertRaises(ValueError):
                self.call("prepare", **self.form, pages=bad)
        result = self.call("prepare", **self.form, pages=[1, 2])
        excerpt = self.root / result["pdf"]
        self.assertEqual(intake.digest(self.pdf), self.form["sha256"])
        metadata = PdfReader(excerpt).metadata
        self.assertEqual(metadata["/CitedWhereSourceSHA256"], self.form["sha256"])
        self.assertEqual(json.loads(metadata["/CitedWherePageMap"])[1], {"local": 2, "original": 2})
        self.assertEqual(json.loads(next((self.root / "sources").glob("*.json")).read_text())["excerpt_sha256"],
                         intake.digest(excerpt))
        intake.scan(self.root, min_age=0, parser=intake.inspect_pdf)
        form = dict(self.form, pdf=result["pdf"], sha256=result["sha256"])
        with self.assertRaisesRegex(ValueError, "excerpt"):
            self.call("file", **form)
        self.call("file", **dict(form, kind="excerpt"))
        self.call("accept", id="C0001", accept=True, confirmed=True)
        self.assertEqual(self.state()["sufficient"], ["C0001"])
        source, = library.library_data(self.root)["citations"]
        self.assertEqual(source["files"][0]["kind"], "excerpt")
        self.assertTrue(self.pdf.exists())
        self.call("accept", id="C0001", accept=False, confirmed=True)
        self.assertFalse(self.state()["sufficient"])

    def test_restrict_metadata_edits_and_reject_stale_preview(self):
        self.call("file", **self.form)
        initial = review.version(self.root)
        req = dict(id="C0001", sheet="Citing Works", version=initial)
        old = self.call("edit", **req)["fields"]
        self.assertEqual(old["Title"], self.form["title"])
        with self.assertRaises(ValueError):
            self.call("edit", **req, changes={"Title":"A corrected title"})
        for changes in ({"DOI":"10.1234/changed"}, {"Citer_ID":"new"}, {"Authors":"  "}):
            with self.assertRaises(ValueError):
                self.call("edit", **req, confirmed=True, changes=changes)
        self.call("edit", **req, confirmed=True, changes={"Title":"A corrected title", "Metadata_Notes":"=1+1"})
        with self.assertRaises(ValueError):
            self.call("edit", **req, confirmed=True, changes={"Authors":"Another Person"})
        source, = library.library_data(self.root)["citations"]
        self.assertEqual(source["title"], "A corrected title")
        self.assertEqual(source["notes"], "=1+1")
        self.assertEqual(len(source["links"]), 2)

    def test_decisions_are_per_pair_and_reversible(self):
        self.call("file", **self.form)
        initial = review.version(self.root)
        sample = self.root / "example.csv"
        sample.write_text("Title,Authors,Year,DOI\nA possible match,Robin Test,2026,10.1234/sample\n")
        for work in ("W0001", "W0002"):
            harvest.import_file(self.root, sample, "sample", work)
        def saved():
            return json.loads((self.root / review.SEARCH).read_text())["candidates"][0]
        def decide(choice, reason, **kw):
            return self.call("decision", candidate=saved()["id"], work="W0001", search=self.state()["search"],
                             decision=choice, reason=reason, **kw)
        decide("note", "Check the publisher.")
        with self.assertRaises(ValueError):
            decide("duplicate", "Wrong target.", link="L0002")
        decide("duplicate", "Verified duplicate.", link="L0001")
        self.assertEqual(saved()["pending_work_ids"], ["W0002"])
        self.assertIn("L0001", saved()["dispositions"][0]["reason"])
        decide("undo", "")
        self.assertEqual(saved()["pending_work_ids"], ["W0001","W0002"])
        self.assertEqual(saved()["dispositions"][0]["reason"], "Check the publisher.")
        self.assertEqual(initial, review.version(self.root))

    def test_auto_file_is_strictly_holdings_only(self):
        path = self.root / cli.BOOK
        book = cli.load_workbook(path)
        key = "C0001"
        article = dict(Citer_ID=key, Title=self.form["title"], Authors=self.form["authors"], Year=2026,
                       DOI="10.1234/flowers", Venue="Mock Journal 2, 55–58")
        cli.write_row(book, "Citing Works", article)
        cli.write_row(book, "My Works", {"DOI": "10.1234/target"}, 2)
        cli.write_row(book, "Citation Links", dict(Link_ID="L0001", Citer_ID=key, Cited_Work_ID="W0001",
                      Verification="Publisher verified", Primary_Evidence_ID="E0001"))
        cli.write_row(book, "Evidence", dict(Evidence_ID="E0001", Link_ID="L0001", Source_Type="publication",
                      Source_URL="https://example.org/flowers", Locator="Reference on p. 58",
                      Checked_On="2026-03-01", Evidence_Tier="Publisher verified"))
        cli.write_row(book, "PDF Retrieval", {"Citer ID": key, "Download status": "Missing"})
        book.save(path)
        book.close()

        def run(*, last="58", author="Lake Sample", target="10.1234/target", confirm=True):
            writer = PdfWriter()
            add_pdf_page(writer, article["Title"], [author, "2026 Mock Journal, pp. 55-58",
                           "10.1234/flowers", "Abstract", "A folded flower was made from one page.", "55"])
            for p in (56,57):
                add_pdf_page(writer, "Methods", ["We followed Example (2024)."]+
                             ["Fold an example paper in half before turning the sheet again."]*12+[str(p)])
            add_pdf_page(writer, "References", ["Example (2024). "+self.titles[0]+". "+target,
                         "A test paper (2025). The case of the blue wildflowers in western gardens.", last])
            with self.pdf.open("wb") as stream:
                writer.write(stream)
            intake.scan(self.root, min_age=0, parser=intake.inspect_pdf)
            self.call("auto", id=key, confirmed=confirm, sha256=intake.digest(self.pdf), pdf=self.path)

        initial = review.version(self.root)
        prior = library.library_data(self.root)["citations"][0]
        for kwargs in ({"last":"59"}, {"author":"Lake Other"}, {"author":"Lake Sample and Pat River"}, {"target":"10.1234/target2"}, {"confirm":False}):
            with self.assertRaises(ValueError):
                run(**kwargs)
            self.assertTrue(self.pdf.exists())
            self.assertEqual(review.version(self.root), initial)
        run()
        self.assertFalse(self.pdf.exists())
        current, = library.library_data(self.root)["citations"]
        self.assertEqual(current["links"], prior["links"])
        self.assertEqual(current["files"][0]["kind"], "full_text")
        with self.assertRaises(ValueError):
            run()
        self.assertTrue(self.pdf.exists())

    def test_open_queue_edit_is_limited(self):
        path = self.root / cli.BOOK
        book = cli.load_workbook(path)
        cli.write_row(book, "Review Queue", dict(Queue_ID="Q0001", Candidate_Title="A possible source",
                      Priority="Normal", Status="Open", Proposed_Work_ID="W0002"))
        book.save(path)
        book.close()
        args = dict(sheet="Review Queue", id="Q0001")
        self.assertEqual(self.call("edit", **args)["fields"]["Priority"], "Normal")
        with self.assertRaises(ValueError):
            self.call("edit", **args, changes={"Status":"Resolved"}, confirmed=True)
        self.call("edit", **args, changes={"Priority":"High","Required_Action":"Verify page 4"}, confirmed=True)
        self.assertEqual(self.call("edit", **args)["fields"]["Priority"], "High")
        row, = library.library_data(self.root)["queue"]
        self.assertEqual(row["action"], "Verify page 4")
        self.assertEqual(row["status"], "Open")
