import csv
import gzip
import json
import tempfile
import unittest
from pathlib import Path

from trademark_dataset.__main__ import parse_listing, write_dataset

ROW = """<tr><td>1</td><td>2291</td><td>14/12/2026</td><td>
<form action="/IPOJournal/Journal/ViewJournal"><input name="FileName" value="ipo-docs\\TMR\\Class 1-9.pdf"></form>
<form action="/IPOJournal/Journal/ViewJournal"><input name="FileName" value="ipo-docs\\TMR\\A &amp; B.pdf"></form>
</td></tr>"""


def advert(n):
    return {"type": "advertised", "application_no": n, "mark_text": 'मार्क, "X"', "journal_no": 2291}


class BuildTest(unittest.TestCase):
    def test_listing(self):
        got = parse_listing("<table><tr><td>No</td></tr>" + ROW + "</table>")
        self.assertEqual(got, {2291: {"date": "2026-12-14",
                                      "files": ["ipo-docs\\TMR\\Class 1-9.pdf", "ipo-docs\\TMR\\A & B.pdf"]}})

    def test_files_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            write_dataset(out, 2291, "2026-12-14", [advert(1), {"type": "registered", "application_no": 5}], [], 0)
            with gzip.open(out / "journal-2291-advertised.csv.gz", "rt", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual((rows[0]["application_no"], rows[0]["mark_text"]), ("1", 'मार्क, "X"'))
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["counts"]["registered"], 1)
            self.assertEqual(len(manifest["files"]), 6)

    def test_refuses_bad_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                write_dataset(Path(tmp), 1, "2026-12-14", [], [], 0)
            with self.assertRaises(SystemExit):
                write_dataset(Path(tmp), 1, "2026-12-14", [advert(1)], [], 5)


if __name__ == "__main__":
    unittest.main()
