"""Offline provider and workspace regressions using fictional records only."""
from hashlib import sha256
import json
import os
from unittest.mock import Mock, patch

import discovery as d
import harvest as h
from test_harvest import Fixture, oa_row, paper


class DiscoveryTests(Fixture):
    def setUp(self):
        super().setUp()
        (self.root / "catalog/search_config.json").write_text(json.dumps(self.config))
        self.client = Mock(calls=1)
        self.client.remaining.return_value = 30
        replacement = patch.object(h, "Client", return_value=self.client)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.key = self.work["Work_ID"]

    def action(self, operation, **kwargs):
        return d.dispatch(self.root, "discovery-" + operation, kwargs)

    def saved(self):
        return json.loads((self.root / "catalog/search_results.json").read_text())

    def test_scan_is_local_and_update_scans_twice(self):
        with patch.object(d.intake, "scan", return_value={"actionable": 1, "waiting": 0}) as scan:
            self.action("scan")
            self.client.json.assert_not_called()
            self.client.json.side_effect = [oa_row(), {"meta": {"count": 0}, "results": []}]
            result = self.action("update")
            self.assertEqual(scan.call_count, 3)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(self.saved()["coverage"][0]["count"], 0)

    def test_focused_update_and_scoped_downloads(self):
        self.tables["My Works"]["W2"] = dict(self.work, Work_ID="W2", DOI="10.1234/other")
        self.snapshot()
        store = self.store()
        store.add(dict(paper(), pdf_urls=["https://example.org/other.pdf"]), "W2", "openalex", h.now())
        self.client.json.side_effect = [oa_row(), {"meta": {"count": 0}, "results": []}]
        data, _ = h.run(self.root, dict(self.config, max_pdfs=1, work_ids=[self.key]), self.client)
        self.assertEqual([x["work_id"] for x in data["coverage"]], [self.key])
        self.client.pdf.assert_not_called()

    def test_retries_preserve_previous_checks_and_reject_stale_views(self):
        self.tables["My Works"]["W2"] = dict(self.work, Work_ID="W2", DOI="10.1234/other")
        self.snapshot()
        self.client.json.side_effect = [oa_row(), {"meta": {"count": 0}, "results": []}, h.HTTPFailure(429)]
        self.action("update")
        first = self.saved()["latest_search"]["id"]
        self.assertEqual([r["retryable"] for r in self.saved()["coverage"]], [False, True])
        self.action("lead", work=self.key, title="Example publication", authors="Mira Elm", year="2020")
        self.assertEqual(self.saved()["latest_search"]["id"], first)
        self.client.json.side_effect = [oa_row("W2", doi_value="10.1234/other"), {"meta": {"count": 0}, "results": []}]
        self.action("retry", run=first, work="W2")
        data = self.saved()
        self.assertEqual(self.client.json.call_count, 5)
        self.assertEqual(data["latest_search"]["summary"]["targets"], 2)
        self.assertEqual(data["coverage"][0]["checked_run_id"], first)
        self.assertTrue(all(x["status"] == "complete" for x in data["coverage"]))
        with self.assertRaisesRegex(h.SearchError, "changed"):
            self.action("retry", run=first)
        with self.assertRaisesRegex(h.SearchError, "No unfinished"):
            self.action("retry", run=data["latest_search"]["id"])
        self.assertEqual(self.client.json.call_count, 5)

    def test_interruption_records_unstarted_checks(self):
        self.client.json.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.action("update")
        row = self.saved()["coverage"][0]
        self.assertEqual(row["status"], "not_attempted")
        self.assertTrue(row["retryable"])
        (self.root / "citation_tracker.xlsx").write_bytes(b"edited")
        self.snapshot()
        with self.assertRaisesRegex(h.SearchError, "fresh search"):
            self.action("retry", run=row["run_id"])

    def test_denied_access_is_not_retryable(self):
        self.client.json.side_effect = h.HTTPFailure(403)
        self.action("update")
        self.assertFalse(self.saved()["coverage"][0]["retryable"])

    def test_api_credential_stays_out_of_query_and_history(self):
        test_value = "fictional-unit-test-value"
        self.client.json.side_effect = h.HTTPFailure(429)
        with patch.dict(os.environ, {"OPENALEX_API_KEY": test_value}):
            self.action("update")
        _, url, params, headers = self.client.json.call_args.args
        self.assertEqual(headers["Authorization"], "Bearer " + test_value)
        self.assertNotIn(test_value, url + str(params) + json.dumps(self.saved()))

    def test_recheck_exact_doi_invalidates_only_confirmed_missing(self):
        self.client.json.side_effect = [h.HTTPFailure(404), oa_row(), {"meta": {"count": 0}, "results": []}]
        self.action("update")
        self.action("update")
        self.assertEqual(self.client.json.call_count, 1)
        before = self.saved()
        response = self.action("doi", work=self.key)
        self.assertEqual(response["url"], "https://openalex.org/W1")
        self.assertEqual(before, self.saved())
        self.action("update")
        self.assertEqual(self.saved()["coverage"][0]["status"], "complete")
        self.assertEqual(self.client.json.call_count, 3)

    def test_no_negative_cache_for_malformed_or_wrong_response(self):
        self.client.json.side_effect = [{"id": "", "doi": self.work["DOI"]},
                                        oa_row(doi_value="10.1234/elsewhere"), h.HTTPFailure(503)]
        for status in ("partial", "needs_review", "error"):
            self.action("update")
            self.assertEqual(self.saved()["coverage"][0]["status"], status)
        self.assertEqual(self.client.json.call_count, 3)

    def test_tr_uses_citing_source_not_reference_id(self):
        self.client.json.return_value = {"id": 11, "doi": self.work["DOI"], "orderCitationCount": 2,
                                        "citedReferences": [{"id": 12, "sourceId": 35, "year": 2024},
                                                            {"sourceId": 35}, {"sourceId": "../bad"}]}
        result = self.action("trdizin", work=self.key)
        self.assertIn("incomplete", result["message"])
        self.assertEqual([r["url"] for r in result["entries"]], [d.TR + "/en/yayin/detay/35"])
        self.client.json.return_value["doi"] = "10.1234/wrong"
        with self.assertRaises(ValueError):
            self.action("trdizin", work=self.key)
        self.assertFalse((self.root / "catalog/search.sqlite3").exists())

    def test_no_unscoped_lookups_or_stale_requests(self):
        for op in ("trdizin", "doi"):
            with self.assertRaises(ValueError):
                self.action(op)
        with self.assertRaises(ValueError):
            self.action("update", europe=True)
        with self.assertRaises(ValueError):
            self.action("update", workbook="old")
        self.client.json.assert_not_called()

    def test_manual_leads_do_not_establish_verified_relationships(self):
        for _ in range(2):
            self.action("lead", work=self.key, title="One, two", authors="Ava Bell; Jane Red",
                        year="2023", doi="10.1234/novel")
        candidates = self.saved()["candidates"]
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["pending_work_ids"], [self.key])
        self.assertEqual(self.saved()["coverage"], [])
        self.client.json.assert_not_called()
        with self.assertRaises(ValueError):
            self.action("lead", work=self.key, title="Some file", url="file:///example")

    def test_one_search_can_opt_into_europe_pmc(self):
        self.assertNotIn("europe_pmc", h.DEFAULTS["sources"])
        target = {"source": "MED", "id": "150", "doi": self.work["DOI"]}
        citing = {"source": "MED", "id": "320", "title": "Outcomes for sample A", "pubYear": "2026"}
        self.client.json.side_effect = [
            oa_row(), {"meta": {"count": 0}, "results": []},
            {"hitCount": 1, "resultList": {"result": [target]}},
            {"request": {**target, "offSet": 0, "pageSize": 25}, "hitCount": 1, "citationList": {"citation": [citing]}},
            {"meta": {"count": 0}, "results": []}]
        self.action("update", work=self.key, europe=True)
        self.assertEqual(self.saved()["candidates"][0]["sources"], ["europe_pmc"])
        self.assertEqual(len(self.saved()["coverage"]), 2)
        self.action("update", work=self.key)
        self.assertEqual(len(self.saved()["coverage"]), 1)

    def test_europe_pmc_ambiguous_target_malformed_page_and_duplicates(self):
        provider = h.Provider("europe_pmc", self.client, self.config)
        target = {"source": "MED", "id": "150", "doi": self.work["DOI"]}
        self.client.json.return_value = {"hitCount": 2, "resultList": {"result": [target, dict(target, id="321")]}}
        with self.assertRaises(h.SearchError):
            provider.resolve(self.work)
        self.client.json.return_value = {"request": {**target, "offSet": 1, "pageSize": 25}, "hitCount": 0}
        with self.assertRaises(h.SearchError):
            list(provider.citations("MED:150"))
        citing = {"source": "MED", "id": "300"}
        self.client.json.return_value = {"request": {**target, "offSet": 0, "pageSize": 25}, "hitCount": 2,
                                         "citationList": {"citation": [citing, citing]}}
        results = []
        with self.assertRaises(h.SearchError):
            results.extend(provider.citations("MED:150"))
        self.assertEqual(len(results), 1)

    def test_accepted_excerpt_only_covers_unchanged_reviewed_links(self):
        (self.root / "pdfs").mkdir()
        path = self.root / "pdfs" / "example.pdf"
        path.write_bytes(b"synthetic")
        entry = {"citer_id": "C1", "accepted_links": {"L1": "E1"}, "paths": ["pdfs/example.pdf"],
                 "sha256": sha256(path.read_bytes()).hexdigest()}
        self.tables["Citation Links"]["L1"] = {"Citer_ID": "C1", "Cited_Work_ID": "W1",
            "Verification": "Publisher verified", "Primary_Evidence_ID": "E1"}
        self.assertEqual(h.accepted_targets(self.root, entry, self.tables), {"W1"})
        entry["accepted_links"]["L1"] = "E2"
        self.assertEqual(h.accepted_targets(self.root, entry, self.tables), set())
        entry["accepted_links"]["L1"] = "E1"
        path.write_bytes(b"changed")
        self.assertEqual(h.accepted_targets(self.root, entry, self.tables), set())

    def test_new_target_still_gets_pdf_after_excerpt_acceptance(self):
        (self.root / "pdfs").mkdir()
        (self.root / "pdfs/excerpt.pdf").write_bytes(b"fictional excerpt")
        entry = {"citer_id": "C1", "accepted_links": {"L1": "E1"}, "paths": ["pdfs/excerpt.pdf"],
                 "kind": "excerpt", "sha256": sha256(b"fictional excerpt").hexdigest()}
        self.tables["Citing Works"]["C1"] = {"Citer_ID": "C1", "DOI": "10.1234/citer"}
        self.tables["Citation Links"]["L1"] = {"Citer_ID": "C1", "Cited_Work_ID": self.key,
            "Verification": "Publisher verified", "Primary_Evidence_ID": "E1"}
        store = self.store()
        item = dict(paper(), pdf_urls=["https://example.org/whole.pdf"])
        store.add(item, self.key, "openalex", h.now())
        self.client.pdf.side_effect = h.SearchError("Fixture closed")
        def download():
            return h.download_pdfs(self.root, store, self.client, dict(self.config, max_pdfs=1),
                                   self.tables, {"files": [entry]}, h.load_sources(self.root)[2])
        self.assertEqual(download(), (0, 0))
        store.add(item, "W2", "openalex", h.now())
        self.assertEqual(download(), (0, 1))
        self.client.pdf.assert_called_once()
