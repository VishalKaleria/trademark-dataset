"""Post-parse cleanup of journal events (applied to every issue, old and modern).

Fixes defects measured on the 669-issue run (counts from the Dec 2026 review):
  * registered events that are really page numbers: a run of >=3 consecutive
    integers below 100000 inside one issue (page numbers of huge issues)
  * rg3_due events with fewer than 4 digits (multiclass notice table cells)
  * post_registration rows with an empty new_value when the same issue also has
    a full row for the same (application, class, change)
  * exact duplicate post_registration rows
  * the sub-heading "FORM ARE SHOWN HERE IN ITALICS" glued onto previous_names / new_value
"""
import json
import re
from typing import Dict, List

_ITALICS = re.compile(r"\s*\.?\s*FORM ARE SHOWN HERE IN ITALICS\s*$", re.I)


def clean_events(events: List[Dict]) -> List[Dict]:
    # 1. page numbers inside registered lists
    reg = sorted({e["application_no"] for e in events
                  if e["type"] == "registered" and 0 < e.get("application_no", 0) < 100000})
    bad = set()
    run = []
    for n in reg + [None]:
        if run and n is not None and n == run[-1] + 1:
            run.append(n)
            continue
        if len(run) >= 3:
            bad.update(run)
        run = [n] if n is not None else []
    out = []
    for e in events:
        t = e["type"]
        if t == "registered" and e.get("application_no") in bad:
            continue
        if t == "rg3_due" and e.get("application_no", 0) < 1000:
            continue
        out.append(e)
    # 2. post_registration clean-ups
    full = {(e["application_no"], e.get("class"), e.get("change"))
            for e in out if e["type"] == "post_registration" and e.get("new_value")}
    seen = set()
    res = []
    for e in out:
        if e["type"] == "post_registration":
            for k in ("previous_names", "new_value"):
                v = e.get(k)
                if v and _ITALICS.search(v):
                    e[k] = _ITALICS.sub("", v).strip() or None
            key = (e["application_no"], e.get("class"), e.get("change"))
            if not e.get("new_value") and key in full:
                continue
            sig = json.dumps(e, sort_keys=True)
            if sig in seen:
                continue
            seen.add(sig)
        res.append(e)
    return res
