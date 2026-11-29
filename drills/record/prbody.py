#!/usr/bin/env python
"""Drill for the PR's first screen numbers (Q6, Q9): a fake journal with seats of every role,
helpers and skills, an audit's disagreements, the owner's touches and battery spend prints
every field in the ruled order; a run with no battery spend reads unmeasured. Run:

    python engine/drill_prbody.py

Throwaway git repo per run; never touches real state.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
FIXTURE = ROOT / "drills" / "fixture"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT / "drills"))

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hb.record import firstscreen
from hb.record import prbody
from hb.runner import usage

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail[:400]})" if detail and not cond else ""))


class FakeJournal:
    def __init__(self, evs, facts=None):
        self._evs, self._facts = evs, facts or {}

    def events(self):
        return self._evs

    def fact(self, key, default=None):
        return self._facts.get(key, default)


def seat(label, minutes, ts, **usage_):
    return {"kind": "seat", "seat": label, "attempt": 1, "state": "ok", "minutes": minutes, "ts": ts, "usage": usage_}


def tool_use(uid, name, **inp):
    return {"type": "tool_use", "id": uid, "name": name, "input": inp}


def stream_with_skills(path):
    """A builder's stream: two skills it invoked (one twice), one helper with its totals, and
    a skill the helper invoked, which is the helper's and not the seat's."""
    lines = [
        {"type": "assistant", "message": {"content": [tool_use("s1", "Skill", skill="diagnosing-bugs")]}},
        {"type": "assistant", "message": {"content": [tool_use("a1", "Agent", prompt="drive")]}},
        {"type": "assistant", "parent_tool_use_id": "a1",
         "message": {"content": [tool_use("s9", "Skill", skill="a-helpers-own")], "usage": {"output_tokens": 5}}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a1"}]},
         "tool_use_result": {"totalTokens": 900, "totalDurationMs": 120000}},
        {"type": "assistant", "message": {"content": [tool_use("s2", "Skill", skill="ponytail")]}},
        {"type": "assistant", "message": {"content": [tool_use("s3", "Skill", skill="diagnosing-bugs")]}},
    ]
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")


def drill_usage(tmp):
    stream = tmp / "stdout.txt"
    stream_with_skills(stream)
    helped = usage.helpers(stream)
    check("usage: a seat's skills are read off its stream, once each, in order, never a helper's",
          bool(helped) and helped["skills_invoked"] == ["diagnosing-bugs", "ponytail"], str(helped))
    check("usage: the helper count, tokens and minutes stand beside the skills",
          bool(helped) and helped["calls"] == 1 and helped["minutes"] == 2.0 and helped["tokens"] == 900, str(helped))
    only_skill = tmp / "skill-only.txt"
    only_skill.write_text(json.dumps({"type": "assistant", "message": {"content": [
        tool_use("s1", "Skill", skill="code-review")]}}) + "\n", encoding="utf-8")
    one = usage.helpers(only_skill)
    check("usage: a seat that invoked a skill and spawned no helper is still recorded",
          bool(one) and one["calls"] == 0 and one["skills_invoked"] == ["code-review"], str(one))
    return helped


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-prbody-drill-"))
    helped = drill_usage(tmp)

    evs = [{"kind": "phase", "phase": "opened", "ts": "2026-01-01T00:00:00+00:00"},
           seat("review", 300, "2026-01-01T05:00:00+00:00", peak_context_tokens=410000, helpers=dict(helped, minutes=30.0)),
           seat("verify", 90, "2026-01-01T09:30:00+00:00"),
           seat("demo", 12, "2026-01-01T09:40:00+00:00"),
           {"kind": "phase", "phase": "opened", "ts": "2026-01-01T10:00:00+00:00"},
           {"kind": "phase", "phase": "standing", "ts": "2026-01-01T11:00:00+00:00"}]
    al = prbody.journal_allowance(FakeJournal(evs))
    text = "\n".join(prbody.numbers_lines(al))
    print("\n" + text)
    want = ["Seat hours: review 5.0 h, audit 1.5 h, demo 0.2 h", "Peak context: 410k tokens", "Battery spend: unmeasured",
            "Wall clock: 10.7 h"]
    at = [text.find(w) for w in want]
    check("numbers: the seats that sat, peak context, battery spend and wall clock print, in order",
          all(x >= 0 for x in at) and at == sorted(at), str(list(zip(want, at))))
    check("numbers: a role no seat sat in prints no line, and nothing the engine never measures is printed",
          "build" not in text and "False greens" not in text and "Human:" not in text and "Skills invoked" not in text, text)

    spent = evs + [{"kind": "battery-spend", "usd": 1.25}, {"kind": "battery-spend", "usd": 0.5}]
    text2 = "\n".join(prbody.numbers_lines(prbody.journal_allowance(FakeJournal(spent))))
    check("numbers: battery spend sums its events", "Battery spend: $1.75" in text2, text2)
    bare = "\n".join(prbody.numbers_lines(prbody.journal_allowance(FakeJournal(evs[:1]))))
    check("numbers: a run no seat sat in says so, never zero hours", "Seat hours: no seat sat" in bare, bare)

    first = "\n".join(firstscreen.markdown(firstscreen.build({"items": []}, [], {}, None, [])))
    check("first screen: nothing prints an audit-disagreements section, which nothing ever measured",
          "Audit disagreements" not in first and "## Needs your ruling" in first, first)
    asked = "\n".join(firstscreen.markdown(firstscreen.build({"items": []}, [], {}, None, [], stops=["[F4] nonwaivable F4: x"])))
    check("first screen: an open stop prints under what needs the owner's ruling", "- [F4] nonwaivable F4: x" in asked, asked)
    check("title: the session's title is sent whole, and with none the headline is, never cut and never prefixed",
          prbody.title("fix(orders): a b", "A sentence.") == "fix(orders): a b"
          and prbody.title(None, "A long sentence " * 8) == ("A long sentence " * 8).strip(), prbody.title(None, "x"))

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed"
          + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
