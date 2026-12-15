"""Workbook projections for the offline browser, using a fictional library."""
from datetime import date
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

from openpyxl import load_workbook
from openpyxl.utils.datetime import to_excel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citation_library as cli
import library


class BrowserMetadataTests(unittest.TestCase):
    def test_registration_date_supports_serial_or_iso_and_leaves_unknown_dates_blank(self):
        day = to_excel(date(2024, 2, 29))
        for value in (day, str(day + 0.75), "2024-02-29"):
            self.assertEqual(library.excel_date(value), "2024-02-29")
        self.assertEqual(library.excel_date("59"), "1900-02-28")
        self.assertEqual(library.excel_date("61"), "1900-03-01")
        for value in (None, "", "0", "-1", "60", "nan", "inf", "2958466", "2024-02-30", "unknown"):
            with self.subTest(value=value):
                self.assertEqual(library.excel_date(value), "")

    def test_only_explicit_alternate_identifiers_are_searchable_as_dois(self):
        row = {"DOI": "10.1234/primary", "Alternate_ID": (
            "doi:10.1234/PRIMARY; https://doi.org/10.1234/Alt | doi:10.1234/alt\n"
            "possible DOI 10.1234/other; 10.1234/pending review; 10.1234/second")}
        self.assertEqual(library.alternate_dois(row), ["10.1234/alt", "10.1234/second"])
        self.assertEqual(library.alternate_dois({"Metadata_Notes": "doi:10.1234/notes"}), [])

    def test_refresh_preserves_uncited_works_and_distinct_dates_for_one_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "catalog").mkdir()
            cli.write_json(root / cli.CATALOGUE, {"version": 1, "groups": {"W0001": "shade"}, "files": []})
            path = root / cli.BOOK
            cli.make_workbook(path)
            book = load_workbook(path)
            for i, title in enumerate(("Tree shade", "Tree height", "Tree roots"), 1):
                cli.write_row(book, "My Works", {
                    "Work_ID": f"W{i:04d}", "Title": title, "Year": 2019, "Authors": "Zoë Example",
                    "Track_Group": "Primary" if i == 1 else "Supplemental",
                    "Alternate_ID": "doi:10.1234/shade" if i == 1 else "",
                    "Citation_Links": f'=COUNTIF(tblCitationLinks[Cited_Work_ID],A{i+1})',
                })
            cli.write_row(book, "Citing Works", {
                "Citer_ID": "C0001", "Title": "Trees revisited", "Year": 2021,
                "Authors": "A. Sample", "Alternate_ID": "doi:10.1234/trees",
            })
            for i, first in enumerate((to_excel(date(2023, 5, 1)), "2024-03-01"), 1):
                cli.write_row(book, "Citation Links", {
                    "Link_ID": f"L{i:04d}", "Citer_ID": "C0001", "Cited_Work_ID": f"W{i:04d}",
                    "Verification": "Index only", "Primary_Evidence_ID": f"E{i:04d}", "First_Seen": first,
                })
                cli.write_row(book, "Evidence", {
                    "Evidence_ID": f"E{i:04d}", "Link_ID": f"L{i:04d}", "Evidence_Tier": "Index only",
                    "Source_URL": "https://example.org/trees", "Checked_On": "2025-01-02",
                })
            book.save(path)
            book.close()
            before = cli.baseline(root)
            html = library.refresh(root).read_text(encoding="utf-8")
            self.assertEqual(cli.baseline(root), before)
            data = json.loads(re.search(r'id="library-data">(.*?)</script>', html, re.S).group(1))
            self.assertEqual([w["id"] for w in data["works"]], ["W0001", "W0002", "W0003"])
            one, two, three = data["works"]
            self.assertTrue(one["has_filing_group"])
            self.assertEqual(one["authors"], "Zoë Example")
            self.assertEqual(one["alternate_doi"], "10.1234/shade")
            self.assertFalse(three["has_filing_group"])
            self.assertEqual(three["group"], "Tree roots")
            self.assertEqual(two["alternate_dois"], [])
            source, = data["citations"]
            self.assertEqual(source["alternate_dois"], ["10.1234/trees"])
            self.assertEqual([link["first_seen"] for link in source["links"]], ["2023-05-01", "2024-03-01"])
            self.assertEqual(source["links"][1]["evidence"][0]["checked"], "2025-01-02")
            self.assertIsNone(data["discovery"])
