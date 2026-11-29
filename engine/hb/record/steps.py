"""hb.record.steps - the run's list as the factory verbs and the page both read it.

The list is the one file the session edits in its worktree: a step is a line that opens at the
margin with its number, and an opening step gone from it says why in a `dropped:` line. Here are
its parser, its items (a line that reads as a manifest case carries the case's id, any other is
B<n>), and which audit row measured which step; `hb land` and the run page call these and keep no
reading of their own.
"""
import re
from pathlib import Path

from hb.rig.common import cfg

# a step is a line that opens at the margin with its number; an indented list is detail, not a step
LIST_STEP = re.compile(r"^\d+[.)]\s+(\S.*)$", re.M)
# an opening step gone from the list says so, named by its opening id or words: `dropped: B2; <why>`
DROPPED = re.compile(r"^dropped:\s*(.+?)\s*;\s*(\S.*)$", re.M)
# an eyes case is measured by the audit's door walk and a model case by the battery, never by the
# session's own receipt
AUDITED_KINDS = ("eyes", "model")
# a step nothing measured, as the landing books it and the page shows it; it holds nothing
OPEN_ROW = {"state": "UNMEASURED", "substate": "not-driven", "open": True, "observed": "nothing measured this step"}


def list_path(wt):
    """The run's one list, in the worktree under the state dir, which the product's git ignores."""
    return Path(wt) / cfg()["state_dir"] / "steps.md"


def parse(text):
    """(the list's steps in order, {each dropped step: why})."""
    steps = [m.group(1).replace("**", "").strip() for m in LIST_STEP.finditer(text)]
    return steps, {m.group(1): m.group(2).strip() for m in DROPPED.finditer(text)}


def items(steps, cases):
    """One item per step: a line that reads as a case of the run's manifest is that case, named by its
    id, with its rule and kind; any other line is B<n> by its position."""
    case_by_words = {c_["words"]: c_ for c_ in cases or []}
    out, seen = [], set()
    for n, s_ in enumerate(steps, 1):
        case = case_by_words.get(s_) if s_ not in seen else None
        seen.add(s_)
        out.append({"item": case["case"], "rule": case["rule"], "kind": case["kind"], "text": s_, "then": s_}
                   if case else {"item": f"B{n}", "kind": "code", "text": s_, "then": s_})
    return out


def audited(listed, audit_rows):
    """{item: the audit row that measures it}: an eyes or model case from any row of its own, any other
    step only from a WORKS or BROKEN row read on the step's words as they stand."""
    words = {it["item"]: it["text"] for it in listed}
    kinds = {it["item"]: it["kind"] for it in listed}
    return {r.get("item"): r for r in audit_rows or [] if kinds.get(r.get("item")) in AUDITED_KINDS
            or (r.get("state") in ("WORKS", "BROKEN") and r.get("text") == words.get(r.get("item")))}
