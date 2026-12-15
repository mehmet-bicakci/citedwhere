"""Offline agent integration on fictional libraries and an isolated mock model."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citation_library as cli
import agent
import harvest
from examples.prepare_demo import TARGET_TITLE, PDF_PATH, write_sample


def request(method, key, **params):
    return {"jsonrpc": "2.0", "id": key, "method": method, "params": params}


def wire(*messages):
    return b"".join(json.dumps(message).encode() + b"\n" for message in messages)


class AgentTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="citedwhere-agent-test-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "fictional library"
        with patch.object(cli, "refresh"), redirect_stdout(StringIO()):
            cli.init(self.root)
        self.server = agent.Server(self.root, updates=True)

    def sample(self):
        with patch.object(cli, "refresh"), redirect_stdout(StringIO()):
            cli.add_work(self.root, Namespace(
                title=TARGET_TITLE, authors="Taylor Example", year=2025, doi="", url="",
                venue="", folder="", group="Primary"))
            write_sample(self.root)

    def tool(self, name, **args):
        return self.server.call("citations_" + name, args)

    def test_real_stdio_defaults_and_disabled_writes(self):
        before = {p.name: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        messages = wire(request("initialize", 1, protocolVersion="2025-06-18"),
                        {"jsonrpc": "2.0", "method": "notifications/initialized"},
                        request("tools/list", 2),
                        request("tools/call", 3, name="citations_status"),
                        request("tools/call", 4, name="citations_inbox"),
                        request("tools/call", 5, name="citations_validate"))
        for updates in (False, True):
            with self.subTest(updates=updates):
                process = subprocess.run(
                    [sys.executable, "-B", str(cli.HELPERS.parent / "citedwhere.py"),
                     "--library", str(self.root), "mcp", *(["--updates"] if updates else [])],
                    input=messages, capture_output=True, timeout=30, check=True)
                output = [json.loads(line) for line in process.stdout.splitlines()]
                self.assertEqual([msg["id"] for msg in output], [1, 2, 3, 4, 5])
                self.assertEqual(output[0]["result"]["protocolVersion"], "2025-06-18")
                self.assertEqual(len(output[1]["result"]["tools"]), 10 if updates else 5)
                for i in (2, 4):
                    self.assertTrue(json.loads(output[i]["result"]["content"][0]["text"])["valid"])
                if not updates:
                    self.assertEqual(output[3]["error"]["code"], -32602)
                    self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
                else:
                    self.assertNotIn("isError", output[3]["result"])

    def test_protocol_limits_and_validation(self):
        reader = BytesIO(b"bad json\n" + b"x" * (agent.LIMIT + 2) + b"\n" + wire(
            request("tools/list", 1), request("initialize", 2), request("ping", 3),
            request("tools/call", 4, name="citations_evidence", arguments={}),
            request("tools/call", 5, name="citations_search", arguments={"work_id": "--status"})))
        writer = BytesIO()
        agent.transport(self.server, reader, writer)
        responses = [json.loads(row) for row in writer.getvalue().splitlines()]
        self.assertEqual([r["error"]["code"] for r in responses[:3]], [-32700, -32600, -32002])
        self.assertEqual(responses[4]["result"], {})
        self.assertTrue(all(r["result"]["isError"] for r in responses[-2:]))
        with self.assertRaises(agent.RequestError):
            self.tool("candidates", limit=True)
        with self.assertRaises(agent.RequestError):
            self.tool("status", root="elsewhere")
        self.assertFalse((self.root / "catalog/intake.json").exists())

    def test_counts_are_numeric_and_coverage_separate_from_imports(self):
        self.sample()
        data = {
            "schema_version": 1, "source_workbook_sha256": cli.baseline(self.root)[cli.BOOK],
            "latest_run": {"id": 8, "summary": {"imported_records": 1}},
            "latest_search": {"id": 7, "summary": {"targets": 1}, "status": "partial"},
            "coverage": [{"run_id": 7, "work_id": "W0001", "status": s} for s in ("complete", "complete", "partial")],
            "candidates": [{"id": "H00001", "title": "Synthetic citation", "pending_work_ids": ["W0001"],
                            "pdf_path": "inbox/synthetic.pdf", "secret": "excluded"}],
        }
        cli.write_json(self.root / "catalog/search_results.json", data)
        record = self.tool("status")
        self.assertEqual((record["search_run"], record["completed_queries"], record["works_with_completed_query"],
                          record["pending_pairs"], record["registered_links"]), (7, 2, 1, 1, 0))
        page = self.tool("candidates", work_id="W0001")
        self.assertEqual(page["total"], 1)
        self.assertNotIn("excluded", str(page))
        self.assertNotIn("inbox/", str(page))
        data["source_workbook_sha256"] = "stale"
        cli.write_json(self.root / "catalog/search_results.json", data)
        self.assertIsNone(self.tool("status")["pending_pairs"])
        with self.assertRaises(agent.RequestError):
            self.tool("candidates")

    def test_interrupted_retry_history_and_diagnostics(self):
        data = {"search_data": {
            "latest_run": {"id": 3, "status": "interrupted", "summary": {"retry_from": 2, "targets": 1}},
            "coverage": [{"run_id": 3, "work_id": key, "status": "complete"}
                         for key in ["W0001", "W0002"]], "candidates": [],
        }, "discovery": {"seen": {"L0001": ["openalex", "semantic_scholar"], "L0002": []}}}
        summary = agent.coverage(data)
        self.assertEqual(summary["target_works"], 2)
        self.assertEqual(summary["registered_pairs_seen_by_providers"], 1)
        self.assertEqual(summary["registered_pairs_missing_from_provider_history"], 1)
        self.assertIn("10", agent.dispatch(self.root, "agent-diagnose", {})["message"])
        self.assertFalse((self.root / "catalog/intake.json").exists())

    def test_invalid_filing_plan_cannot_be_previewed(self):
        self.sample()
        self.tool("inbox")
        path = self.root / "review.json"
        plan = json.loads(path.read_text())
        plan["links"][0]["page"] = 20
        cli.write_json(path, plan)
        with self.assertRaises(ValueError):
            self.tool("review", kind="intake")
        self.assertIsNone(self.server.pending)
        elsewhere = self.root.parent / "other.json"
        path.rename(elsewhere)
        path.symlink_to(elsewhere)
        with self.assertRaises(agent.RequestError):
            self.tool("review", kind="intake")

    def test_explicit_summary_shares_aggregates_only(self):
        self.sample()
        with patch.object(agent.shutil, "which", return_value="/opt/example/bin/codex"), \
                patch.object(agent.subprocess, "run") as run:
            local = agent.dispatch(self.root, "agent-summary", {})
            self.assertEqual(local["mode"], "local")
            run.assert_not_called()
            run.side_effect = [subprocess.CompletedProcess([], 0, "", "Logged in using ChatGPT"),
                               subprocess.CompletedProcess([], 0, "One source to review.", "")]
            result = agent.dispatch(self.root, "agent-summary", {"confirmed": True})
            self.assertEqual(result["mode"], "chatgpt")
            kwargs = run.call_args.kwargs
            self.assertNotIn(TARGET_TITLE, kwargs["input"])
            self.assertNotIn("Taylor", kwargs["input"])
            self.assertNotIn("fictional", kwargs["input"])
            self.assertNotIn(str(self.root), kwargs["input"])
            self.assertNotIn("OPENALEX_API_KEY", kwargs["env"])
            self.assertIn("features.shell_tool=false", run.call_args.args[0])
            self.assertNotEqual(kwargs["cwd"], str(self.root))
            run.side_effect = [subprocess.CompletedProcess([], 1, "", "not authenticated")]
            fallback = agent.dispatch(self.root, "agent-summary", {"confirmed": True})
            self.assertEqual(fallback["mode"], "local")
            self.assertNotIn("authenticated", fallback["message"])

    def test_pause_online_search_on_actionable_inbox(self):
        self.sample()
        with patch.object(harvest, "main") as main:
            reply = self.tool("search", work_id="W0001")
            main.assert_not_called()
        self.assertTrue(reply["paused"])
        self.assertEqual(self.tool("inbox")["actionable"], 1)
        with self.assertRaises(agent.RequestError):
            self.tool("search", work_id="W9999")

    def test_single_use_review_bound_to_saved_record(self):
        book = cli.load_workbook(self.root / cli.BOOK)
        cli.write_row(book, "Review Queue", {"Queue_ID": "Q0001", "Status": "Pending", "Priority": "Low"})
        book.save(self.root / cli.BOOK)
        book.close()
        args = {"kind": "queue", "record_id": "Q0001", "changes": {"Priority": "High"}}
        with self.assertRaises(agent.RequestError):
            self.tool("review", **{**args, "changes": {"Status": "Resolved"}})
        preview = self.tool("review", **args)
        self.assertEqual(preview["before"], {"Priority": "Low"})
        with patch.object(agent.time, "monotonic", return_value=10**14), self.assertRaises(agent.RequestError):
            self.tool("apply", review_token=preview["review_token"])
        token = self.tool("review", **args)["review_token"]
        (self.root / cli.CATALOGUE).write_bytes((self.root / cli.CATALOGUE).read_bytes() + b" ")
        with self.assertRaises(agent.RequestError):
            self.tool("apply", review_token=token)
        token = self.tool("review", **args)["review_token"]
        result = self.tool("apply", review_token=token)
        self.assertIn("Saved", result["message"])
        self.assertEqual(agent.snapshot(self.root)["_source_records"]["Review Queue"]["Q0001"]["Priority"], "High")
        with self.assertRaises(agent.RequestError):
            self.tool("apply", review_token=token)
        self.assertEqual(self.tool("status")["registered_links"], 0)

    def test_reviewed_intake_rechecks_bytes_and_scopes_evidence(self):
        self.sample()
        self.tool("inbox")
        preview = self.tool("review", kind="intake")
        self.assertEqual(preview["review"]["links"][0]["page"], 2)
        source = self.root / "review.json"
        source.write_bytes(source.read_bytes() + b" ")
        with self.assertRaises(agent.RequestError):
            self.tool("apply", review_token=preview["review_token"])
        self.assertTrue((self.root / PDF_PATH).exists())
        token = self.tool("review", kind="intake")["review_token"]
        with patch.object(cli, "run_helper", return_value=0):
            self.tool("apply", review_token=token)
        self.assertEqual(self.tool("refresh")["directly_verified"], 1)
        proof = self.tool("evidence", link_id="L0001", work_id="W0001")["items"]
        self.assertEqual(proof[0]["locator"], "pdf page 2")
        self.assertNotIn("notes", str(proof))
        self.assertEqual(self.tool("evidence", link_id="L0001", evidence_id="E0002")["total"], 0)
        self.assertEqual(self.tool("missing")["total"], 0)


if __name__ == "__main__":
    unittest.main()
