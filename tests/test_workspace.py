"""Exercise the same rendered document that is sent to the Mac web view."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import citation_library
import desktop


class WorkspaceTest(unittest.TestCase):
    def test_follow_paper_and_restore_scoped_view(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            root = Path(folder).resolve() / "demo"
            subprocess.run([sys.executable, "-B", "examples/prepare_demo.py", root],
                           cwd=ROOT, timeout=60, check=True)
            citation_library.apply_review(root, root / "review.json")
            document = desktop.dispatch(root, "workspace", {})["html"]
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1060, "height": 800})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.evaluate("""() => {
                  window.calls = [];
                  window.webkit = {messageHandlers:{citedwhere:{postMessage(req){
                    window.calls.push(req);
                    window.cw.reply(req.id,true,{});
                  }}}};
                }""")
                page.set_content(document)
                self.assertEqual(page.locator("#heading").inner_text(), "Library overview")
                self.assertEqual(page.locator(".cw-tile strong").first.inner_text(), "1")
                page.locator('[data-view="profiles"]').click()
                self.assertEqual(page.get_by_role("button", name="Add profile…", exact=True).count(), 1)
                self.assertEqual(page.get_by_role("heading", name="Google Scholar").count(), 0)
                page.locator('[data-view="contexts"]').click()
                page.get_by_role("button", name="Find citation passage", exact=True).first.click()
                page.get_by_role("button", name="Open reference", exact=True).click()
                req = page.evaluate("window.calls.at(-1)")
                self.assertEqual(req["action"], "pdf")
                self.assertEqual(req["payload"]["page"], 2)
                self.assertEqual(len(req["payload"]["sha256"]), 64)
                page.keyboard.press("Escape")
                page.get_by_role("button", name="View registered citation", exact=True).first.click()
                self.assertEqual(page.locator(".record").count(), 1)
                page.locator("#search").fill("W0001")
                page.locator(".record .details summary").first.click()
                saved = page.evaluate("cw.saveState()")
                page.evaluate("cw.go('overview')")
                page.evaluate("(saved) => cw.restoreState(saved)", saved)
                self.assertEqual(page.locator("#search").input_value(), "W0001")
                self.assertEqual(page.locator(".record .details[open]").count(), 1)
                page.locator("#export").click()
                self.assertEqual(page.evaluate("window.calls.at(-1).action"), "export")
                for name in ("help", "workbook", "profiles", "review", "inbox", "contexts", "searches", "all"):
                    page.evaluate("(view) => cw.go(view)", name)
                    self.assertTrue(page.locator("#heading").inner_text())
                self.assertEqual(errors, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
