"""Fictional page, version, intervention and audit checks for citation readings."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citation_library as cli
from examples.prepare_demo import add_pdf_page, write_sample, TARGET_TITLE, PDF_PATH
import contexts
import intake
import library


class FinderTests(unittest.TestCase):
    def locate(self, text, bibliography):
        writer = PdfWriter()
        add_pdf_page(writer, "Methods", [text])
        add_pdf_page(writer, "References", bibliography)
        stream = BytesIO()
        writer.write(stream)
        return contexts.find(PdfReader(stream), dict(title=TARGET_TITLE, year=2025, authors="Taylor Example"))

    def test_numeric_range_and_duplicate_numbers(self):
        refs = ["[7] Other publication.", "[8] Example, T. (2025) " + TARGET_TITLE, "[9] Another article."]
        result = self.locate("We followed a prior procedure [7-9].", refs)
        self.assertEqual(result["status"], "possible body use")
        self.assertEqual([x["page"] for x in result["passages"]], [1])
        self.assertEqual(result["references"][0]["page"], 2)
        for ambiguous in (refs[:-1], refs + [refs[0]], refs + [refs[1]]):
            self.assertFalse(self.locate("A range [7-9].", ambiguous)["passages"])

    def test_no_anchor_and_bibliography_only(self):
        self.assertEqual(self.locate("Example (2025) wrote this.", ["Another book."])["status"], "unresolved")
        result = self.locate("Prior work informed this study.", ["Example (2025) " + TARGET_TITLE])
        self.assertEqual(result["status"], "reference only")
        self.assertFalse(result["passages"])

    def test_multiple_candidates_are_never_passage_proof(self):
        first = "Example, T. (2025). " + TARGET_TITLE
        second = "Example, S. (2025). An unrelated study."
        for refs in ([first, first], [first, second]):
            result = self.locate("Example (2025) proposed this.", refs)
            self.assertTrue(result["ambiguous"])
            self.assertFalse(result["passages"])

    def test_full_title_fallback_requires_the_right_byline_and_version(self):
        work = dict(title=TARGET_TITLE, year=2025, authors="Taylor Example; Jo Sample", doi="10.1234/fictional")
        entry = dict(text="Example, T. and Sample, J. (2024). " + TARGET_TITLE, year="2024")
        def match():
            return contexts.reference_match(entry, TARGET_TITLE, ["example", "sample"], "2025", {work["doi"]})
        self.assertIn("adjacent", match())
        entry["text"] += " 10.1234/fictional-other"
        self.assertFalse(match())
        entry["text"] = "Example, T. (2024). " + TARGET_TITLE
        self.assertFalse(match())
        entry["text"] += " 10.1234/fictional."
        self.assertEqual(match(), "Exact DOI")



class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "a library"
        with patch.object(cli, "refresh"), redirect_stdout(StringIO()):
            cli.init(self.root)
            cli.add_work(self.root, Namespace(title=TARGET_TITLE, authors="Taylor Example", year=2025,
                         doi="", url="", venue="", folder="", group="Primary"))
            write_sample(self.root)
            lead = contexts.dispatch(self.root, "contexts-find", {"work": "W0001", "inbox": PDF_PATH})
            self.assertEqual(lead["status"], "possible body use")
            cli.apply_review(self.root, self.root / "review.json")
        self.data = library.library_data(self.root)
        self.link = self.data["citations"][0]["links"][0]["id"]
        self.baseline = intake.source_hashes(self.root)
        self.source = self.snapshot()["groups"][self.link]["choices"][0]
        self.note = dict(self.source, page=1, checked=True, role="Background", quote=lead["passages"][0]["quote"],
                         reading="The study is mentioned in the introduction.", limit="No method was adopted.")

    def snapshot(self):
        return contexts.snapshot(self.root, self.data)

    def invoke(self, action, **args):
        grid = self.snapshot()
        payload = dict(link=self.link, revision=grid["revision"], source=grid["groups"][self.link]["source"])
        return contexts.dispatch(self.root, "contexts-" + action, {**payload, **args})

    def test_mapped_passage_and_impact(self):
        found = self.invoke("find", **self.source)
        self.assertEqual(found["status"], "possible body use")
        self.assertEqual(found["sha256"], self.source["sha256"])
        self.assertFalse((self.root / contexts.LEDGER).exists())
        self.invoke("unresolved", reason="Needs a closer look.")
        self.assertEqual(len(self.snapshot()["unresolved"]), 1)
        self.invoke("save", **self.note)
        self.assertFalse(self.snapshot()["unresolved"])
        note = self.snapshot()["records"][0]
        self.assertEqual(note["path"], self.source["path"])
        with self.assertRaises(ValueError):
            self.invoke("shortlist", id=note["id"], saved=True)
        self.invoke("review", id=note["id"], state="Corrected", correction="The authors only mention this study.")
        self.invoke("shortlist", id=note["id"], saved=True)
        self.assertTrue(self.snapshot()["records"][0]["saved"])
        version = self.snapshot()["revision"]
        self.assertTrue(self.invoke("check", ids=[note["id"]])["current"])
        self.invoke("review", id=note["id"], state="Unclear")
        self.assertFalse(self.snapshot()["records"][0]["saved"])
        with self.assertRaises(ValueError):
            self.invoke("check", ids=[note["id"]], revision=version)
        with self.assertRaises(ValueError):
            self.invoke("check", ids=[note["id"]])
        self.assertEqual(self.baseline, intake.source_hashes(self.root))

    def test_stale_and_wrong_evidence(self):
        for updates in (dict(checked=False), dict(page=2), dict(page=0), dict(quote="This passage was invented."),
                        dict(sha256="0"*64), dict(evidence="missing"), dict(revision="stale"), dict(role="Approved")):
            with self.assertRaises(ValueError):
                self.invoke("save", **{**self.note, **updates})
        self.assertFalse((self.root / contexts.LEDGER).exists())
        self.invoke("save", **self.note)
        with self.assertRaises(ValueError):
            self.invoke("save", **self.note)
        path = self.root / contexts.LEDGER
        entries = json.loads(path.read_text())
        entries["records"][0]["reading"] = "Changed interpretation."
        path.write_text(json.dumps(entries))
        self.assertEqual(self.snapshot()["stale"], 1)
        self.assertFalse(self.snapshot()["records"])

    def test_changed_pdf_and_escape(self):
        with self.assertRaises((ValueError, intake.IntakeError)):
            contexts.dispatch(self.root, "contexts-find", {"inbox": "inbox/../out.pdf", "work": "W0001"})
        pdf = self.root / self.source["path"]
        pdf.write_bytes(pdf.read_bytes() + b"\n% modified")
        with self.assertRaises(ValueError):
            self.invoke("find", **self.source)

    def test_malformed_register_is_preserved(self):
        path = self.root / contexts.LEDGER
        path.write_text("{", encoding="utf-8")
        self.assertIn("error", self.snapshot())
        with self.assertRaises(ValueError):
            contexts.dispatch(self.root, "contexts-save", {})
        self.assertEqual(path.read_bytes(), b"{")


if __name__ == "__main__":
    unittest.main()
