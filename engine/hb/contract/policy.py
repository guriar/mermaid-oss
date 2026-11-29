"""hb.run.policy - what the runner decides about rows and findings, and nothing else.

Every open finding and every red goes to the builder; there is no classification step. The
one exception is the owner's stop list (schemas.stop_kinds()): a `nonwaivable` finding stops the
run until the owner answers its id, and then it goes to the builder with the answer. A
DIVERGED row comes only from a ruling or a manifest revision, never from the builder's note.
"""
import re
from pathlib import Path


def route_findings(findings, answered=None, goal_met=False, scope=None):
    """(to the builder, stops, riding): a `nonwaivable` finding the owner has not answered by its id
    stops the run (stops.py); an answered one carries its answer to the builder. Once the review says
    the goal is met, a finding below P1 rides the record for the owner instead of relaunching the
    builder (ruling 18), and so does any finding whose quote falls outside `scope`, the paths the
    last round touched, because a fresh reading of a large diff always has something new to say."""
    fix, stop, ride = [], [], []
    for f in findings or []:
        if f.get("status") == "fixed":
            continue
        answer = (answered or {}).get(str(f.get("id") or "").casefold())
        if answer:
            f = dict(f, answered=True, answer=answer)
        if f.get("class") == "nonwaivable" and not answer:
            stop.append(f)
            continue
        quoted = ((f.get("quote") or {}).get("file") or "").replace("\\", "/")
        p1 = str(f.get("severity") or "P1").upper() == "P1"
        if scope is not None and quoted and quoted not in scope and not p1 and not answer:
            ride.append(dict(f, rides="outside the paths the round touched"))
        elif goal_met and not p1 and not answer:
            ride.append(dict(f, rides="below P1 after the goal was met"))
        else:
            fix.append(f)
    return fix, stop, ride


def goal_met(report):
    """The last review's word on the goal; a report with no verdict has not said it was met."""
    return bool(((report or {}).get("goal_verdict") or {}).get("met"))


# ── limits ───────────────────────────────────────────────────────────────
# Two kinds of clock, ruled 2026-09-22. A STALL is the only cut on a working seat: no
# commit, no edit, no progress line and no output for this long means the seat is lost,
# and it is relaunched from its progress file. The FUSE is not a guardrail; it is the
# one hard stop on a runaway process. Tool ceilings below are fuses too, each set at
# several times the measured run so far.
SEAT_FUSE_MIN = 360          # measured seats: 1.4 to 52 minutes
VENUE_UP_MIN = 30            # measured 3 minutes, Docker cold start adds up to 6
VENUE_DOWN_MIN = 10


def grey_at_filing(item):
    """An item the manifest filed as not drivable stays UNMEASURED by nature; the owner
    ruled it never blocks a merge."""
    return item.get("drivable") is False


def pinning_test(item, note):
    """The test in the builder's note that pins this item by its id, or None."""
    for t in (note or {}).get("tests") or []:
        if isinstance(t, dict) and re.search(rf"\b{re.escape(str(item.get('item')))}\b", str(t.get("pins") or "")):
            return t.get("path") or "a test"
    return None


def proven_by_test(items, note, tree=None):
    """One WORKS row per item whose proof is a test the builder's note names and, given the
    run's `tree`, that is a file in it: a test nobody wrote proves nothing. An item filed
    for a test with none named is driven like any other, so nothing goes unproven quietly."""
    rows = []
    for it in items or []:
        path = pinning_test(it, note) if it.get("proof") == "test" else None
        if path and tree is not None:
            # the ledger cites a file that exists, so the row carries the test's own path
            found = Path(tree) / str(path).split("::")[0]
            path = str(found) if found.is_file() else None
        if path:
            # the ledger takes a WORKS row with no substate; `by` says who proved it
            rows.append({"item": it["item"], "state": "WORKS", "substate": None, "by": "test",
                         "observed": f"proven by the builder's test {path}; the gates ran it",
                         "seen": f"pinned by {path}", "evidence": [path],
                         "situation": "no stand-in: the run's gates ran the test at this tip",
                         "no_venue": "proven by a test the gates ran; no venue was driven"})
    return rows


def blocking_red(receipts, items):
    """The rows that make a run ship red: BROKEN, and UNMEASURED on an item the manifest
    did not file grey."""
    grey = {it["item"] for it in items or [] if grey_at_filing(it)}
    return [r for r in receipts or []
            if r.get("state") == "BROKEN" or (r.get("state") == "UNMEASURED" and r.get("item") not in grey)]


