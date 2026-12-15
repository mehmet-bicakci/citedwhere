"""Check the real desktop protocol against throwaway public libraries."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DesktopTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.scratch = Path(folder.name).resolve()
        self.root = self.scratch / "new library"
        self.cli("init", self.root)

    def cli(self, *args, request=None):
        p = subprocess.run([sys.executable, "-B", "citedwhere.py", "--library", self.root, *args],
                           input=json.dumps(request) if request is not None else None,
                           cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def send(self, action, success=True, **payload):
        result = json.loads(self.cli("desktop", request={"action": action, "payload": payload}))
        self.assertIs(result["ok"], success, result.get("error"))
        return result.get("result")

    def snapshot(self):
        html = self.send("workspace")["html"]
        self.assertNotIn("untrusted-script-marker", html)
        self.assertIn("cw.start()", html)
        return json.loads(re.search('id="library-data">(.*?)</script>', html, re.S)[1])

    def test_workspace_is_rebuilt_from_known_resources(self):
        html = self.root / "Library.html"
        html.write_text("<script>untrusted-script-marker</script>")
        data = self.snapshot()
        for key in ("works", "citations", "pending", "queue", "history"):
            self.assertEqual(data[key], [])
        self.assertFalse(data["contexts"]["records"])
        self.assertFalse(data["profiles"]["links"])
        self.assertFalse(data["profiles"]["observations"])
        self.assertEqual(len(data["sheets"]["My Works"]), 0)
        self.assertNotIn("untrusted-script-marker", html.read_text())
        self.assertFalse((self.root / "catalog/search.sqlite3").exists())
        self.assertFalse((self.root / "catalog/intake.json").exists())
        self.send("arbitrary", success=False)

    def test_escaped_title_and_no_inter_library_leak(self):
        title = 'A fictional title </script><script>window.unwanted=true</script> __WORKSPACE_SCRIPTS__'
        self.cli("add-work", "--title", title, "--year", "2024", "--authors", "A. Example")
        self.assertEqual(self.snapshot()["works"][0]["title"], title)
        self.assertNotIn("<script>window.unwanted", (self.root / "Library.html").read_text())
        self.root = self.scratch / "independent library"
        self.cli("init", self.root)
        self.assertFalse(self.snapshot()["works"])

    def test_import_copy_duplicate_and_different_bytes(self):
        from pypdf import PdfWriter
        source = self.scratch / "paper.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=500)
        writer.write(source)
        original = source.read_bytes()
        self.assertEqual(self.send("files-import", paths=[str(source)])["added"], 1)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(self.send("files-import", paths=[str(source)])["duplicates"], 1)
        writer.add_blank_page(width=400, height=500)
        writer.write(source)
        self.assertEqual(self.send("files-import", paths=[str(source)])["added"], 1)
        self.assertEqual((self.root / "inbox/paper.pdf").read_bytes(), original)
        self.assertEqual((self.root / "inbox/paper (2).pdf").read_bytes(), source.read_bytes())
        alias = self.scratch / "alias.pdf"
        alias.symlink_to(source)
        self.send("files-import", success=False, paths=[str(alias)])
        self.send("files-import", success=False, paths=["../paper.pdf"])
        self.send("files-import", success=False, paths=[str(self.root / "inbox/paper.pdf")])
        self.assertEqual(len(self.snapshot()["pending"]), 2)


if __name__ == "__main__":
    unittest.main()
