"""Isolated fictional sources. API checks use fixed responses only."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citation_library as cli
import library
import profiles


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name).resolve()
        (root / "catalog").mkdir()
        cli.write_json(root / cli.CATALOGUE, {"version": 1, "groups": {}, "files": []})
        path = root / cli.BOOK
        cli.make_workbook(path)
        book = load_workbook(path)
        for i in range(1, 3):
            cli.write_row(book, "My Works", {
                "Work_ID": f"W{i:04d}", "Title": f"Fictional rain garden {i}", "Year": 2020,
                "Authors": "I. Example", "Track_Group": "Primary", "DOI": f"10.1234/fictional.{i}",
                "Alternate_ID": "doi:10.1234/alternate" if i == 1 else "",
                "Citation_Links": f'=COUNTIF(tblCitationLinks[Cited_Work_ID],A{i+1})',
            })
        cli.write_row(book, "Citing Works", {
            "Citer_ID": "C0001", "Title": "A second garden", "Year": 2022,
            "Authors": "A. Sample", "Venue": "Garden journal",
        })
        cli.write_row(book, "Citation Links", {
            "Link_ID": "L0001", "Citer_ID": "C0001", "Cited_Work_ID": "W0001",
            "Verification": "Index only", "Primary_Evidence_ID": "E0001", "First_Seen": "2022-05-01"})
        cli.write_row(book, "Evidence", {
            "Evidence_ID": "E0001", "Link_ID": "L0001", "Evidence_Tier": "Index only",
            "Source_URL": "https://example.org/garden", "Checked_On": "2022-05-01"})
        book.save(path)
        book.close()
        self.before = cli.baseline(root)
        self.data = library.library_data(root)
        self.oa = "https://openalex.org/A1234"
        self.path = root / profiles.LEDGER

    def tearDown(self):
        self.assertEqual(cli.baseline(self.root), self.before)

    def state(self):
        return profiles.snapshot(self.root, self.data)

    def act(self, action, **payload):
        state = self.state()
        payload.setdefault("revision", state.get("revision"))
        payload.setdefault("inventory", state.get("inventory"))
        key = payload.get("work") or payload.get("id")
        if key:
            payload.setdefault("pin", state["pins"][key])
        return profiles.dispatch(self.root, "profiles-" + action, payload)

    def test_new_libraries_start_empty_and_custom_profiles_do_not_leak(self):
        for key in ("links", "names", "observations", "archives"):
            self.assertFalse(self.state()[key])
        with patch("profiles.request_json", side_effect=AssertionError):
            for i, label in enumerate(["Garden data", "Open garden project"]):
                self.act("save", provider="custom", name=label, url=f"https://example.org/{i}",
                         values={"citations": i, "documents": 3}, date="2023-04-04")
            state = self.state()
            first, second = state["names"]
            self.assertNotEqual(first, second)
            self.assertEqual(state["names"][first], "Garden data")
            self.assertEqual(state["observations"][1]["values"]["citations"], 1)
            self.act("save", provider=first, name="Garden results", url=state["links"][first])
            self.assertEqual(self.state()["names"][first], "Garden results")
            self.assertEqual(len(self.state()["observations"]), 2)
            with self.assertRaises(ValueError):
                self.act("check", provider=first)
            with tempfile.TemporaryDirectory() as other:
                # The same work identifiers in another library must never select these accounts.
                blank = profiles.snapshot(Path(other), self.data)
                self.assertFalse(blank["names"])
                self.assertFalse(blank["links"])
                self.assertFalse(blank["observations"])

    def test_archive_and_restore_are_bound_to_the_original_account(self):
        self.act("save", provider="custom", name="Garden survey", url="https://example.org/survey",
                 date="2023-05-04", values={"citations": 0})
        provider, = self.state()["names"]
        with self.assertRaises(ValueError):
            self.act("archive", provider=provider)
        self.act("archive", provider=provider, confirmed=True)
        archived = self.state()
        self.assertFalse(archived["links"])
        self.assertFalse(archived["observations"])
        self.assertNotIn("https://example.org/survey", json.dumps(archived))
        self.act("restore", archive=archived["archives"][0]["id"])
        self.assertEqual(self.state()["names"][provider], "Garden survey")
        self.assertEqual(self.state()["observations"][0]["values"]["citations"], 0)
        self.act("save", provider="openalex", url=self.oa, date="2022-01-03", values={"citations": 8})
        with self.assertRaises(ValueError):
            self.act("save", provider="openalex", url="https://openalex.org/A5678")
        self.act("save", provider="openalex", url="https://openalex.org/A5678", replace=True)
        self.assertEqual(len(self.state()["observations"]), 1)
        original = self.state()["archives"][0]["id"]
        with self.assertRaises(ValueError):
            self.act("restore", archive=original)
        self.act("archive", provider="openalex", confirmed=True)
        self.act("restore", archive=original)
        self.assertEqual(self.state()["links"]["openalex"], self.oa)
        self.assertEqual(self.state()["observations"][1]["values"]["citations"], 8)

    def test_custom_profiles_require_a_distinct_label_and_a_public_url(self):
        for name, url in (("  ", "https://example.org/1"), ("a", "file:///example"),
                          ("b", "https://example.org/2?token=secret"), ("a"*81, "https://example.org/3")):
            with self.assertRaises(ValueError):
                self.act("save", provider="custom", name=name, url=url)
        self.act("save", provider="custom", name="One", url="https://example.org/1")
        with self.assertRaises(ValueError):
            self.act("save", provider="custom", name="ONE", url="https://example.org/2")
        self.assertEqual(len(self.state()["links"]), 1)

    def test_manual_counts_do_not_change_bibliography(self):
        self.act("save", provider="openalex", url=self.oa, values={"citations": "0"}, date="2023-10-10")
        self.act("save", provider="openalex", url=self.oa, values={"citations": 2, "hIndex": 1}, date="2024-12-01")
        state = self.state()
        self.assertEqual([x["values"]["citations"] for x in state["observations"]], [0, 2])
        self.assertEqual(len(self.data["citations"]), 1)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.act("save", provider="openalex", url=self.oa, revision="empty")
        for bad in (True, -3, 5.2, "11aa"):
            with self.assertRaises(ValueError):
                self.act("save", provider="openalex", url=self.oa, values={"citations": bad}, date="2024-12-01")
        self.assertEqual(state, self.state())

    def test_bad_links_and_automatic_semantic_author_totals_rejected(self):
        for link in ("javascript:void(0)", "http://example.org", "https://openalex.org@site.test",
                     "https://openalex.org.invalid/A1", "https://openalex.org/A1?session=abc",
                     "https://user:pass@openalex.org/"):
            with self.assertRaises(ValueError):
                self.act("save", provider="openalex", url=link)
        with self.assertRaisesRegex(ValueError, "individual"):
            self.act("save", provider="semantic", url="https://www.semanticscholar.org/author/1",
                     values={"citations": 100}, date="2023-01-01")
        self.assertFalse(self.path.exists())

    def test_import_never_executes_or_persists_html(self):
        html = ("<script>citations 94</script><div hidden>citations 91</div>"
                "<div style='display: none'>citations 99</div><div>citations 1,234</div>"
                "<table><tr><th>h-index</th><td>12</td></tr></table>")
        with patch("profiles.request_json", side_effect=AssertionError):
            self.assertEqual(self.act("preview", text=html)["values"], {"citations": 1234, "hIndex": 12})
        table = ("<table><tr><th></th><th>All</th><th>Since 2020</th></tr>"
                 "<tr><td>Citations</td><td>12</td><td>8</td></tr></table>")
        self.assertEqual(self.act("preview", text=table)["values"], {"citations": 12})
        for raw in ("Citations 10\ncitations 20", "Citations 8 4", "<script>citations 4000</script>", "x"*262145):
            with self.assertRaises(ValueError):
                self.act("preview", text=raw)
        self.assertFalse(self.path.exists())

    def test_evidence_depends_on_actual_journal_and_source_identifiers(self):
        venue = {"level": "venue", "first": 2018, "last": 2021, "issn": "1234-5679",
                 "date": "2024-09-10", "url": "https://example.org/coverage"}
        exact = {"level": "document", "identifier": "2-s2.0-1234567",
                 "date": "2024-09-10", "url": "https://example.org/record"}
        for row in (venue, dict(venue, last=2023, issn="1234-5678"), exact):
            with self.assertRaises(ValueError):
                self.act("source", id="C0001", type="article", wos=row)
        with self.assertRaisesRegex(ValueError, "different document"):
            self.act("source", id="C0001", type="article",
                     scopus=dict(exact, url="https://example.org/record?eid=2-s2.0-999999"))
        self.act("source", id="C0001", type="article", scopus=exact, wos=dict(venue, last=2023))
        state = self.state()["sources"]["C0001"]
        self.assertEqual(state["scopus"]["level"], "document")
        self.assertEqual(state["wos"]["level"], "venue")
        self.data["citations"][0]["authors"] = "New byline"
        self.assertEqual(self.state()["sources"], {})
        self.assertEqual(self.state()["stale"], 1)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.act("source", id="C0001", type="report")

    @patch("profiles.request_json")
    def test_bound_counts_and_failed_profile_checks(self, api):
        self.act("save", provider="openalex", url=self.oa)
        api.return_value = {"id": self.oa, "works_count": 8, "cited_by_count": 17,
                            "summary_stats": {"h_index": 3}}
        self.act("check", provider="openalex")
        api.return_value = {"id": "https://openalex.org/A999", "cited_by_count": 999}
        self.act("check", provider="openalex")
        api.side_effect = OSError("private response data")
        self.act("check", provider="openalex")
        first, second, third = self.state()["observations"]
        self.assertEqual(first["values"], {"citations": 17, "documents": 8, "hIndex": 3})
        self.assertIn("failure", second)
        self.assertIn("failure", third)
        self.assertNotIn("private response data", self.path.read_text())

    @patch("profiles.request_json")
    def test_semantic_uses_only_exact_doi_matches_and_records_coverage(self, api):
        api.return_value = [
            {"paperId": "a"*40, "externalIds": {"DOI": "10.1234/FICTIONAL.1"}, "citationCount": 11},
            {"paperId": "b"*40, "externalIds": {"DOI": "10.1234/other"}, "citationCount": 24},
        ]
        self.act("check", provider="semantic")
        paper, group = self.state()["observations"]
        self.assertEqual(paper["work"], "W0001")
        self.assertEqual(group["values"], {"citations": 11, "documents": 1})
        self.assertEqual(group["eligible"], 2)
        self.assertEqual(len(group["coverage"]), 1)
        self.assertEqual(self.state()["batchDOIs"], ["10.1234/fictional.1", "10.1234/fictional.2"])
        self.assertEqual(json.loads(api.call_args.args[2])["ids"],
                         ["DOI:" + doi for doi in self.state()["batchDOIs"]])
        api.return_value[1].update(paperId="a"*40, externalIds={"DOI": "10.1234/fictional.2"})
        self.act("check", provider="semantic")
        self.assertIn("failure", self.state()["observations"][-1])

    @patch("profiles.request_json")
    def test_api_checks_stay_bound_to_confirmed_publication_identifiers(self, api):
        with self.assertRaisesRegex(ValueError, "registered DOI"):
            self.act("check", provider="openalex", work="W0001", doi="10.1234/fictional.2")
        with self.assertRaisesRegex(ValueError, "Refresh"):
            self.act("check", provider="semantic", inventory="old")
        api.assert_not_called()
        api.return_value = {"id": "https://openalex.org/W123", "doi": "https://doi.org/10.1234/alternate",
                            "cited_by_count": 0}
        self.act("check", provider="openalex", work="W0001", doi="10.1234/alternate")
        row, = self.state()["observations"]
        self.assertEqual(row["checked_doi"], "10.1234/alternate")
        self.assertEqual(row["values"]["citations"], 0)
        self.data["works"][0]["alternate_dois"] = []
        self.assertEqual(self.state()["observations"], [])

    @patch.dict(os.environ, {"SCOPUS_API_KEY": ""})
    @patch("profiles.request_json")
    def test_batch_checks_require_consent_and_preserve_provider_scope(self, api):
        self.act("save", provider="openalex", url=self.oa)
        self.act("save", provider="scopus", url="https://www.scopus.com/authid/detail.uri?authorId=12345")
        for bad in ({"confirmed": False}, {"inventory": "old"}, {"providers": ["scholar"]},
                    {"providers": ["semantic", "semantic"]}, {"providers": []}):
            payload = {"provider": "batch", "providers": ["openalex"], "confirmed": True, **bad}
            with self.assertRaises(ValueError):
                self.act("check", **payload)
        api.assert_not_called()
        api.return_value = {"id": self.oa, "works_count": 8, "cited_by_count": 17}
        self.act("check", provider="batch", providers=["openalex","scopus"], confirmed=True)
        self.assertEqual(api.call_count, 1)
        self.assertTrue(api.call_args.args[0].startswith("https://api.openalex.org/authors/A1234"))
        first, second = self.state()["observations"]
        self.assertEqual(first["values"]["citations"], 17)
        self.assertIn("Skipped", second["failure"])
        api.return_value = [{"paperId": "c"*40, "externalIds": {"DOI": "10.1234/fictional.1"},
                             "citationCount": 5}, None]
        self.act("check", provider="batch", providers=["semantic"], confirmed=True)
        self.assertEqual(api.call_count, 2)
        self.assertIn("api.semanticscholar.org", api.call_args.args[0])
        self.assertEqual(self.state()["observations"][-1]["values"]["citations"], 5)

    @patch.dict(os.environ, {"SCOPUS_API_KEY": "fictional-test-value"})
    @patch("profiles.request_json")
    def test_scopus_separates_citation_and_document_metrics(self, api):
        self.act("save", provider="scopus", url="https://www.scopus.com/authid/detail.uri?authorId=12345")
        api.return_value = {"author-retrieval-response": [{"coredata": {
            "dc:identifier": "AUTHOR_ID:12345", "citation-count": "12", "document-count": "4",
            "cited-by-count": "9"}, "h-index": "2"}]}
        self.act("check", provider="scopus")
        self.assertEqual(self.state()["observations"][0]["values"],
                         {"citations": 12, "documents": 4, "citing": 9, "hIndex": 2})
        self.assertNotIn("fictional-test-value", self.path.read_text())

    def test_malformed_ledger_stays_untouched(self):
        self.path.write_text("invalid")
        self.assertIn("error", self.state())
        with self.assertRaises(ValueError):
            self.act("save", provider="openalex", url=self.oa)
        self.assertEqual(self.path.read_text(), "invalid")


if __name__ == "__main__":
    unittest.main()
