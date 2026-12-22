"""Build one release of the dataset from one Trade Marks Journal issue.

    python -m trademark_dataset list [--latest 4]          # issue numbers, oldest first
    python -m trademark_dataset build 2291 --out out/2291

Standard library only; needs `pdftotext` (poppler-utils) on PATH.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, timedelta
from html import unescape
from pathlib import Path

from .clean import clean_events
from .parse import iso, parse_issue, pdf_pages

INDEX_URL = "https://search.ipindia.gov.in/IPOJournal/Journal/Trademark"
VIEW_URL = "https://search.ipindia.gov.in/IPOJournal/Journal/ViewJournal"
UA = "trademark-dataset/1.0"

ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
TD_RE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
FORM_RE = re.compile(r"<form[^>]*ViewJournal.*?</form>", re.S | re.I)
FN_RE = re.compile(r'name="FileName"\s+value="([^"]*)"', re.I)
TAG_RE = re.compile(r"<[^>]+>")

MAX_UNPARSED = 0.02  # refuse a release when more than 2% of adverts were not understood

COLUMNS = {
    "advertised": [
        "application_no", "journal_no", "journal_date", "filing_date", "mark_text", "class", "class_text",
        "goods", "proprietor", "address", "applicant_type", "used_since", "jurisdiction_office", "condition",
        "international_registration_no", "priority", "source_file",
    ],
    "registered": ["application_no", "journal_no", "journal_date", "source_file"],
    "renewed": ["application_no", "class", "date", "journal_no", "journal_date", "source_file"],
    "removed": ["application_no", "class", "date", "time", "journal_no", "journal_date", "source_file"],
    "rg3_due": ["application_no", "journal_no", "journal_date", "source_file"],
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def fetch(url, form=None, tries=4):
    data = urllib.parse.urlencode(form).encode() if form else None
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Referer": INDEX_URL})
            with urllib.request.urlopen(req, timeout=300) as res:
                return res.read()
        except OSError as exc:  # URLError, HTTPError, timeouts, resets
            if attempt == tries:
                raise
            log(f"  retry {attempt}: {exc}")
            time.sleep(10 * attempt)


def parse_listing(html):
    """{issue number: {"date": "YYYY-MM-DD", "files": [server file name, ...]}}"""
    issues = {}
    for row in ROW_RE.findall(html):
        cells = [re.sub(r"\s+", " ", TAG_RE.sub(" ", c)).strip() for c in TD_RE.findall(row)]
        if len(cells) < 4 or not cells[0].isdigit():
            continue
        number = re.search(r"\d+", cells[1])
        day = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", cells[2])
        names = [unescape(m.group(1)).strip() for f in FORM_RE.findall(row) if (m := FN_RE.search(f))]
        if number and day and any(names):
            issue = issues.setdefault(int(number.group()), {"date": iso(*day.groups()), "files": []})
            issue["files"] += [n for n in names if n and n not in issue["files"]]
    return issues


def listing():
    issues = parse_listing(fetch(INDEX_URL).decode("utf-8", "replace"))
    if not issues:
        raise SystemExit("no issues found on the journal page (blocked, or its layout changed)")
    return issues


def label(name):
    return re.sub(r"\.pdf$", "", name.replace("\\", "/").split("/")[-1], flags=re.I)


def write_gz(path, text):
    # mtime=0: the same data always gives the same file
    path.write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))


def write_dataset(out, journal_no, journal_date, events, sources, unparsed):
    out.mkdir(parents=True, exist_ok=True)
    counts = Counter(e["type"] for e in events)
    if not counts["advertised"]:
        raise SystemExit("no advertised marks parsed: refusing to build a release")
    if unparsed > MAX_UNPARSED * (counts["advertised"] + unparsed):
        raise SystemExit(f"{unparsed} adverts not understood (journal layout changed?): refusing to build")

    name = f"journal-{journal_no}"
    write_gz(out / f"{name}.ndjson.gz", "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events))
    for kind, columns in COLUMNS.items():
        buf = io.StringIO()
        writer = csv.DictWriter(buf, columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(e for e in events if e["type"] == kind)
        write_gz(out / f"{name}-{kind}.csv.gz", buf.getvalue())

    manifest = {
        "journal_no": journal_no,
        "journal_date": journal_date,
        "source": INDEX_URL,
        "counts": {k: counts[k] for k in COLUMNS},
        "unparsed_adverts": unparsed,
        "source_files": sources,
        "files": {
            p.name: {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(out.glob("*.gz"))
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    rows = "\n".join(f"| {k} | {counts[k]:,} |" for k in COLUMNS)
    (out / "NOTES.md").write_text(
        f"Trade Marks Journal No. {journal_no}, published {journal_date}.\n\n"
        f"| Event | Rows |\n|---|---|\n{rows}\n\n"
        f"Adverts that could not be read: {unparsed}. Field guide: see the README.\n\n"
        "Free for non-commercial use with credit (CC BY-NC 4.0). Business use needs permission: see the README.\n",
        encoding="utf-8",
    )
    return manifest


def build(journal_no, out):
    issue = listing().get(journal_no)
    if not issue:
        raise SystemExit(f"journal {journal_no} is not on the journal page")
    events, sources, unparsed = [], [], 0
    for file_name in issue["files"]:
        # Any failed file stops the build: a release is a whole issue or nothing.
        log(f"journal {journal_no}: {label(file_name)}")
        pdf = fetch(VIEW_URL, {"FileName": file_name})
        if not pdf.startswith(b"%PDF-"):
            raise SystemExit(f"{file_name}: the server did not return a PDF")
        sources.append({"name": label(file_name), "bytes": len(pdf), "sha256": hashlib.sha256(pdf).hexdigest()})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "issue.pdf"
            path.write_bytes(pdf)
            result = parse_issue(pdf_pages(str(path)))
        unparsed += len(result["unparsed_pages"])
        for event in result["events"]:
            event["journal_no"] = journal_no
            event["journal_date"] = event.get("journal_date") or issue["date"]
            event["source_file"] = label(file_name)
            events.append(event)
        time.sleep(2)
    return write_dataset(out, journal_no, issue["date"], clean_events(events), sources, unparsed)


def main():
    parser = argparse.ArgumentParser(prog="trademark_dataset", description="Indian Trade Marks Journal dataset")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list", help="print the newest issue numbers, oldest first")
    p.add_argument("--latest", type=int, default=4)
    p = sub.add_parser("build", help="build the files of one issue")
    p.add_argument("journal", type=int)
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "list":
        # Leave an issue one day, so all of its parts are uploaded.
        cutoff = (date.today() - timedelta(days=1)).isoformat()
        ready = sorted(n for n, i in listing().items() if i["date"] <= cutoff)
        print(*ready[-args.latest:], sep="\n")
    else:
        print(json.dumps(build(args.journal, args.out)["counts"]))


if __name__ == "__main__":
    main()
