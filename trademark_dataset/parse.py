"""Parse the modern (2020s) Trade Marks Journal text into dated events.

Input is the text of one journal PDF made with ``pdftotext -layout`` (poppler):
about 15x faster than pypdf and it keeps table columns. Hindi labels come out garbled, so
the parser only relies on the English labels and on the value column.

Event types (one dict each, always ``journal_no``, ``journal_date`` (YYYY-MM-DD), ``type``):

* ``advertised``  one per "TRADE MARKS PUBLICATION DETAILS" block (application details)
* ``registered``  application number listed as registered in this issue
* ``renewed``     application number, class, renewal date
* ``removed``     application number, class, removal date + time (not renewed in time)
* ``rg3_due``     application number with an RG-3 renewal notice

    python -m trademark_dataset.parse FILE.pdf [FILE2.pdf ...] --out events.ndjson

Nothing here writes to a database; the output is plain NDJSON for review.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from typing import Dict, Iterator, List, Optional

_DATE_DMY = re.compile(r"(\d{2})[-/](\d{2})[-/](\d{4})")
_NUM_ONLY = re.compile(r"^\s*\d{1,5}\s*$")
_ROW3 = re.compile(r"^\s*(\d{1,8})\s+(\d{1,2})\s+(\d{2})-(\d{2})-(\d{4})(?:\s+(\d{2}:\d{2}:\d{2}))?\s*$")
_APP_NO = re.compile(r"Application Number:\s*(\d+)")
_JRN_NO = re.compile(r"Journal Number:\s*(\d+)")
_HDR_NO = re.compile(r"Trade Marks Journal No:?\s*(\d{3,5})")
_HDR_DATE = re.compile(r"Date:?\s*(\d{2}/\d{2}/\d{4})")

_SECTIONS = (
    ("Registered Trademark Applications", "registered"),
    ("Renewed Trade Mark Applications", "renewed"),
    ("Removed Trade Marks", "removed"),
    ("RG-3 Notice", "rg3_due"),
)


def iso(d: str, m: str, y: str) -> str:
    return f"{y}-{m}-{d}"


def pdf_pages(path: str) -> List[str]:
    """Text of every page (``pdftotext -layout``); pages are split on form feeds."""
    out = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, check=True)
    text = out.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


def _lines(page: str) -> List[str]:
    return [ln.rstrip() for ln in page.split("\n") if ln.strip()]


def _find(lines: List[str], needle: str, start: int = 0) -> int:
    for i in range(start, len(lines)):
        if needle in lines[i]:
            return i
    return -1


def _cut(lines: List[str], a: int, b: int, col: int) -> str:
    """Value column text of lines[a:b], joined with single spaces."""
    parts = [ln[col:].strip() for ln in lines[a:b] if len(ln) > col]
    return " ".join(p for p in parts if p)


def parse_advertised(page: str) -> Optional[Dict]:
    """One publication block (a whole page). Returns None if the layout is not recognised."""
    lines = [ln for ln in _lines(page) if not _NUM_ONLY.match(ln)]  # drop page numbers
    m = _APP_NO.search(page)
    if not m:
        return None
    ev: Dict = {"application_no": int(m.group(1))}
    jm = _JRN_NO.search(page)
    if jm:
        ev["journal_no"] = int(jm.group(1))
    # filing date is on the line below "Date of Filing:", publication date on the same line (right side)
    i = _find(lines, "Date of Filing")
    if i >= 0 and i + 1 < len(lines):
        dates = _DATE_DMY.findall(lines[i + 1])
        if dates:
            ev["filing_date"] = iso(dates[0][0], dates[0][1], dates[0][2])
        if len(dates) > 1:
            ev["journal_date"] = iso(dates[1][0], dates[1][1], dates[1][2])
    adl = _find(lines, "Application Details")
    a3 = _find(lines, "Type of Applicant", adl)
    if adl < 0 or a3 < 0:
        return None
    mm = re.search(r"Applicant\s{2,}(\S)", lines[a3])
    if not mm:
        return None
    col = mm.start(1)
    ac = _find(lines, "/Class", a3)
    au = _find(lines, "Used Since", ac)
    aj = _find(lines, "Jurisdiction", au)
    ar = _find(lines, "Condition And", aj)
    amk = _find(lines, "Advertised Trade Mark", ar)
    if min(ac, au, aj, ar, amk) < 0:
        return None
    # Proprietor then address share one value column; each label sits in the middle of its own
    # value lines (on a line of its own when the value has an even number of lines), so the number of
    # proprietor lines is 2 * (value lines above its label) + (1 if the label line carries a value).
    region = list(range(adl + 1, a3))
    ip = next((i for i in region if "Proprietor/Applicant" in lines[i] and "Address" not in lines[i]), -1)
    if ip < 0:
        return None
    vals = [(i, lines[i][col:].strip() if len(lines[i]) > col else "") for i in region]
    vals = [(i, t) for i, t in vals if t]
    above = sum(1 for i, _ in vals if i < ip)
    has_own = any(i == ip for i, _ in vals)
    k_p = 2 * above + (1 if has_own else 0)
    ev["proprietor"] = " ".join(t for _, t in vals[:k_p])
    ev["address"] = " ".join(t for _, t in vals[k_p:])
    ev["applicant_type"] = _cut(lines, a3, ac, col)
    ev["class_text"] = _cut(lines, ac, ac + 1, col)
    cm = re.match(r"(\d+)", ev["class_text"])
    ev["class"] = int(cm.group(1)) if cm else None
    ev["goods"] = _cut(lines, ac + 1, au, col)
    ev["used_since"] = _cut(lines, au, aj, col)
    ev["jurisdiction_office"] = _cut(lines, aj, aj + 1, col)
    # condition runs to the next anchor (International Registration / Priority / mark)
    end = amk
    ir = _find(lines, "International Registration No", ar)
    pr = _find(lines, "Priority Details", ar)
    for x in (ir, pr):
        if 0 <= x < end:
            end = x
    ev["condition"] = _cut(lines, aj + 1, end, col)
    if ir >= 0:
        ev["international_registration_no"] = _cut(lines, ir, ir + 1, col)
    if pr >= 0:
        ev["priority"] = _cut(lines, pr, amk, col)
    mark = [ln.strip() for ln in lines[amk + 1:] if not _NUM_ONLY.match(ln)]
    # first line of the mark may sit on the label line ("... Advertised Trade Mark   TEXT")
    ev["mark_text"] = " ".join(mark).strip()
    return ev


def _section_of(page_lines: List[str]) -> Optional[str]:
    head = " ".join(page_lines[:4])
    for title, kind in _SECTIONS:
        if title.lower() in head.lower():
            return kind
    return None


def parse_list_page(lines: List[str], kind: str) -> Iterator[Dict]:
    if kind in ("renewed", "removed"):
        for ln in lines:
            m = _ROW3.match(ln)
            if m:
                ev = {"type": kind, "application_no": int(m.group(1)), "class": int(m.group(2)),
                      "date": iso(m.group(3), m.group(4), m.group(5))}
                if m.group(6) and kind == "removed":
                    ev["time"] = m.group(6)
                yield ev
    else:  # registered / rg3_due: grids of application numbers, last line is the page number
        body = lines[:-1] if lines and _NUM_ONLY.match(lines[-1]) else lines
        for ln in body:
            if re.search(r"[A-Za-z]", ln):
                continue
            for n in re.findall(r"\b\d{4,8}\b", ln):  # application numbers have 4+ digits
                yield {"type": kind, "application_no": int(n)}


def parse_issue(pages: List[str]) -> Dict:
    """All events of one issue file. Returns {"journal_no", "journal_date", "events", "unparsed"}."""
    jno: Optional[int] = None
    jdate: Optional[str] = None
    for pg in pages[:5]:
        flat = re.sub(r"\s+", " ", pg)
        h = _HDR_NO.search(flat)
        if h and jno is None:
            jno = int(h.group(1))
        d = re.search(r"Date:?\s*(\d{2})/(\d{2})/(\d{4})", flat)
        if d and jdate is None:
            jdate = iso(*d.groups())
    events: List[Dict] = []
    unparsed: List[int] = []
    section: Optional[str] = None
    skip_until = -1
    for idx, pg in enumerate(pages):
        if idx <= skip_until:
            continue
        lines = _lines(pg)
        if not lines:
            continue
        if _APP_NO.search(pg):
            # a block may run over to the next page(s) (long goods lists): they carry no header
            j = idx + 1
            while j < len(pages) and j - idx <= 30 and not _APP_NO.search(pages[j]) \
                    and _section_of(_lines(pages[j])) is None and _lines(pages[j]) \
                    and not _ROW3.match(_lines(pages[j])[0]):
                j += 1
            ev = parse_advertised("\n".join(pages[idx:j]))
            skip_until = j - 1
            if ev is None:
                unparsed.append(idx + 1)
            else:
                ev["type"] = "advertised"
                if j - idx > 1:
                    ev["pages"] = j - idx
                events.append(ev)
            section = None
            continue
        sec = _section_of(lines)
        if sec:
            section = sec
        elif section is not None and re.search(r"CORRIGENDA|NOTIFICATION|POST REGISTRATION|NOTICE\b", " ".join(lines[:3]).upper()) \
                and not _ROW3.match(lines[0]):
            section = None
        if section:
            events.extend(parse_list_page(lines, section))
    for ev in events:
        ev.setdefault("journal_no", jno)
        ev["journal_date"] = ev.get("journal_date") or jdate
    return {"journal_no": jno, "journal_date": jdate, "events": events, "unparsed_pages": unparsed}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--out", help="write events as NDJSON")
    a = ap.parse_args(argv)
    out = open(a.out, "w", encoding="utf-8") if a.out else None
    for path in a.pdf:
        res = parse_issue(pdf_pages(path))
        c = Counter(e["type"] for e in res["events"])
        print(f"{path}: journal {res['journal_no']} {res['journal_date']}  {dict(c)}  unparsed pages: {len(res['unparsed_pages'])}")
        if out:
            for e in res["events"]:
                out.write(json.dumps(e, ensure_ascii=False) + "\n")
    if out:
        out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
