"""hb.venue.standin - the venue a run drives on, kept across rounds.

Up at a tip, down when the run is done, and the facts a tester needs to reach it. A venue is
reused only while it still serves the tip the run is about to measure.
"""

import json
import re
from pathlib import Path

from hb.contract import policy
from hb.rig import gitops
from hb.runner import hbcall


def venue_number(slug):
    """A venue is keyed by an integer issue number. A run from a
    sentence has none, so it takes a stable number from its slug, high enough
    never to collide with a real issue."""
    import zlib
    m = re.match(r"^#?(\d+)$", (slug or "").strip()) or re.match(r"^issue-(\d+)$", (slug or "").strip())
    if m:
        return int(m.group(1))
    return 900000 + zlib.crc32(slug.encode("utf-8")) % 90000


def venue_landed(p, tip=None):
    """A venue op landed only while its venue still stands AND serves `tip`: one that stood
    once and is down now, or serves an older commit (a re-drive after a fix), is
    retried, not handed back."""
    if not (p or {}).get("venue"):
        return False
    rec = ((p or {}).get("record") or {}).get("record")
    try:
        record = json.loads(Path(rec).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False
    if record.get("state") != "up":
        return False
    served = str(record.get("served_sha") or "")
    if tip and served and not (tip.startswith(served[:9]) or served.startswith(tip[:9])):
        return False
    return True


def venue_up(j, slug, wt, stand_in=False, key="venue-up", attempt=1):
    """Stand a venue for the run, once per key: a second ask finds the standing one. The real model unless the
    caller asks for the stand-in."""
    number = str(venue_number(slug))

    def check():
        rc, js, _ = hbcall.hb(["venue", "list"], cwd=wt, timeout=120)
        for row in js.get("venues") or []:
            if (str(row.get("issue")).lstrip("#") == number and int(row.get("attempt") or 1) == attempt
                    and row.get("state") == "up" and row.get("model") == ("mock" if stand_in else "real")):
                return {"venue": row.get("venue"), "record": row}
        return None

    def do():
        args = ["venue", "up", "--issue", number, "--owner", "runner", "--worktree", str(wt)]
        if stand_in:
            args.append("--stand-in")
        if attempt != 1:
            args += ["--attempt", str(attempt)]
        rc, js, text = hbcall.hb(args, cwd=wt, timeout=policy.VENUE_UP_MIN * 60)
        vid = js.get("venue")
        if rc != 0 or not vid:
            return {"error": (js.get("error") or text[-400:]), "venue": None, "legs": js.get("legs")}
        return {"venue": vid, "record": js}
    tip = gitops.head_of(wt)
    return j.op(j.fresh_key(key, lambda p: venue_landed(p, tip)), do, check=check) or {}


def venue_down(j, venue, wt, key="venue-down"):
    if not venue:
        return None
    return j.op(key, lambda: hbcall.hb(["venue", "down", "--venue", venue], cwd=wt, timeout=policy.VENUE_DOWN_MIN * 60)[1])


def venue_facts(venue_rec):
    """What a seat, the checks runner and the battery need to reach the venue: the record's own
    keys and the receipt's `facts`, flattened, nothing invented."""
    rec = venue_rec or {}
    keep = {}
    for k in ("venue", "origin", "served_sha", "tenant_id", "browser_profile", "storage_state", "name", "record", "model", "capabilities"):
        val = rec.get(k) if isinstance(rec, dict) else None
        if val:
            keep[k] = val
    inner = rec.get("record") if isinstance(rec, dict) else None
    if isinstance(inner, dict):
        for k, val in inner.items():
            if k not in keep and isinstance(val, (str, int, list)) and k not in ("legs",):
                keep[k] = val
        for k, val in (inner.get("facts") or {}).items():
            keep.setdefault(k, val)
    return keep
