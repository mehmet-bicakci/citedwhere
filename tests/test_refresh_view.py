"""Rebuilding the local view must leave intake and discovery untouched."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import citation_library as cli
from intake import JOURNAL, scan_lock


class RefreshViewTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve() / "fictional library"
        with patch.object(cli, "refresh"):
            cli.init(self.root)
        self.view = self.root / "Library.html"
        self.view.write_text("previous view", encoding="utf-8")
        self.command = [sys.executable, "-B", str(cli.PROJECT / "citedwhere.py"),
                        "--library", str(self.root), "refresh"]

    def refresh(self):
        return subprocess.run(self.command, capture_output=True, text=True, timeout=30)

    def test_rebuild_preserves_inbox_and_search_state(self):
        inbox = self.root / "inbox" / "unreviewed.pdf"
        inbox.write_bytes(b"unfinished test file")
        before = cli.baseline(self.root)
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('id="library-data"', self.view.read_text(encoding="utf-8"))
        self.assertEqual(cli.baseline(self.root), before)
        self.assertEqual(inbox.read_bytes(), b"unfinished test file")
        for name in ("intake.json", "search.sqlite3", "search_results.json", "import_log.jsonl"):
            self.assertFalse((self.root / "catalog" / name).exists(), name)

    def test_open_only_dispatches_view_builder(self):
        with patch.object(sys, "argv", [*self.command[2:], "--open"]), \
                patch.object(cli, "run_helper", return_value=0) as worker:
            self.assertEqual(cli.main(), 0)
            worker.assert_called_once_with(self.root, "library", "--open")

    def test_busy_or_unrecovered_library_keeps_previous_view(self):
        with scan_lock(self.root):
            result = self.refresh()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("is running", result.stderr)
        self.assertEqual(self.view.read_text(encoding="utf-8"), "previous view")
        journal = self.root / JOURNAL
        journal.write_bytes(b"{}")
        result = self.refresh()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("recovery", result.stderr)
        self.assertEqual(journal.read_bytes(), b"{}")
        self.assertEqual(self.view.read_text(encoding="utf-8"), "previous view")


if __name__ == "__main__":
    unittest.main()
