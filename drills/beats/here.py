#!/usr/bin/env python
"""Drill of the instruments as verbs (ruling 17): a session opens a worktree, works there, and asks
for a review of its own diff against its own ask, with no contract. Pins: the worktree receipt and
its idempotence (MO-44), the review receipt's honesty line and findings (MO-45), and that the
verbs journal into one run per worktree (MO-49), and that the run's one list closes at the landing:
a step nothing measured reads UNMEASURED and refuses nothing, none closes on a bare UNMEASURED, and every
opening step gone says why (H8)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from fixture.common import HB, PASS, FAIL, ROOT, check, journal, last_json, make_repo, with_ci, stub_venue  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-here-drill-"))
    repo = with_ci(make_repo(tmp))

    print("drill H1 - worktree open: a worktree off the landing branch, once")
    rc, d = hb(repo, "worktree", "open", "Breaks Double Count")
    wt = Path(d.get("worktree") or "")
    check("open: the receipt names the worktree, the branch here/<slug> and the base sha",
          rc == 0 and d.get("verdict") == "open" and d.get("branch") == "here/breaks-double-count"
          and len(d.get("base_sha") or "") == 40 and wt.is_dir(), str(d)[:300])
    check("open: the run is one per slug", d.get("run_id") == "here-breaks-double-count", d.get("run_id"))
    rc2, d2 = hb(repo, "worktree", "open", "breaks-double-count")
    check("open: a second call returns the same worktree, never a rival",
          rc2 == 0 and d2.get("worktree") == d.get("worktree") and d2.get("reused") is True, str(d2)[:200])
    evs = journal(repo, d.get("run_id") or "")
    check("open: the run journals its worktree op once",
          sum(1 for e in evs if e.get("kind") == "op" and e.get("key") == "worktree" and e.get("state") == "complete") == 1,
          str([e.get("kind") for e in evs]))

    print("drill H2 - review --here: one reviewer seat on this worktree's diff against the ask")
    (wt / "docs" / "fix.md").write_text("breaks are counted once\n", encoding="utf-8")
    g = ["git", "-C", str(wt), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(g + ["add", "docs/fix.md"], capture_output=True)
    subprocess.run(g + ["commit", "-qm", "the fix", "--", "docs/fix.md"], capture_output=True)
    script = {"review": {"mode": "ok", "report": {"findings": [
        {"id": "F1", "axis": "goal", "severity": "P1", "class": "broken", "confidence": 8, "status": "open",
         "title": "x returns a constant", "summary": "the fix hard-codes the answer",
         "rule": "the ask", "quote": {"file": "docs/fix.md", "line": 1, "text": "breaks are counted once"}}]}}}
    sp = tmp / "fake-script.json"
    sp.write_text(json.dumps(script), encoding="utf-8")
    rc, r = hb(wt, "review", "--here", "breaks are counted twice in the cost function", "--runtime", "fake",
               "--rate-limit-wait-min", "0", env={"FAKE_SCRIPT": str(sp)})
    check("review: the seat read and the receipt carries its findings",
          rc == 0 and r.get("verdict") == "ok" and [f.get("id") for f in r.get("findings") or []] == ["F1"], str(r)[:400])
    check("review: the receipt says no contract was supplied",
          r.get("contract") == "no contract supplied; completeness not measured", r.get("contract"))
    check("review: the receipt names the ask, the base sha and the tip it read",
          r.get("ask", "").startswith("breaks are counted") and r.get("base_sha") == d.get("base_sha")
          and len(r.get("tip") or "") == 40 and r.get("tip") != r.get("base_sha"), str({k: r.get(k) for k in ("ask", "base_sha", "tip")}))
    check("review: the fix-class finding is listed to fix", r.get("to_fix") == ["F1"], str(r.get("to_fix")))
    check("review: it journals into the worktree's run, not a new one", r.get("run_id") == d.get("run_id"), r.get("run_id"))
    evidence = repo / ".context" / "harness" / "runs" / d.get("run_id", "x") / "evidence" / "review-here.json"
    check("review: the receipt is written beside the run's evidence", evidence.exists(), str(evidence))

    print("drill H3 - review --here outside a worktree hb opened refuses")
    rc, r = hb(repo, "review", "--here", "anything", "--runtime", "fake")
    check("review: the product checkout itself is refused, naming the door to open first",
          rc == 2 and "hb worktree open" in str(r.get("why")), str(r)[:200])

    print("drill H6 - a checkout with no origin opens off its own landing branch, and a refused open is retried")
    solo = tmp / "solo"
    solo.mkdir()
    gs = ["git", "-C", str(solo), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(["git", "init", "-q", "-b", "dev", str(solo)], capture_output=True)
    (solo / ".claude").mkdir()
    shutil.copy(repo / ".claude" / "harness-config.json", solo / ".claude" / "harness-config.json")
    (solo / ".gitignore").write_text(".context/\n.claude/worktrees/\n", encoding="utf-8")
    (solo / "README.md").write_text("solo\n", encoding="utf-8")
    subprocess.run(gs + ["add", "-A"], capture_output=True)
    subprocess.run(gs + ["commit", "-qm", "init"], capture_output=True)
    rc, bad = hb(solo, "worktree", "open", "solo-fix", "--base", "no-such-ref")
    check("no origin: a base that does not exist is a refusal", rc == 2 and "unreadable" in str(bad.get("why")), str(bad)[:200])
    rc, good = hb(solo, "worktree", "open", "solo-fix")
    check("no origin: the next open tries again and branches off the local landing branch",
          rc == 0 and good.get("verdict") == "open" and good.get("reused") is False and Path(good.get("worktree") or "").is_dir(), str(good)[:300])

    print("drill H4 - audit --here: the venue up through the venue block, one audit seat, rows in the receipt")
    stub_venue(repo, capabilities=("ui",))
    script["verify"] = {"mode": "ok", "report": {"items": [
        {"item": "ASK", "state": "WORKS", "substate": None, "seen": "breaks counted once", "observed": "once",
         "situation": "fresh venue", "paths_tried": ["happy"], "scenario": None, "capture": None,
         "plan": "plan.md", "tenant_id": "tenant-fake", "evidence": ["plan.md"]}]}}
    sp.write_text(json.dumps(script), encoding="utf-8")
    rc, au = hb(wt, "audit", "--here", "--runtime", "fake", "--rate-limit-wait-min", "0",
                env={"FAKE_SCRIPT": str(sp), "HB_VENUE_STUB": "1"})
    check("audit: one seat drove the change and the receipt carries its rows",
          rc == 0 and au.get("verdict") == "ok" and [(r.get("item"), r.get("state")) for r in au.get("rows") or []] == [("ASK", "WORKS")],
          str(au)[:400])
    check("audit: the ask defaults to the last review's", au.get("ask", "").startswith("breaks are counted"), au.get("ask"))
    check("audit: it journals into the worktree's run", au.get("run_id") == d.get("run_id"), au.get("run_id"))
    evs = journal(repo, d.get("run_id") or "")
    check("audit: the venue went up and came down in the journal",
          any(e.get("kind") == "op" and str(e.get("key", "")).startswith("venue-up-audit") and e.get("state") == "complete" for e in evs)
          and any(e.get("kind") == "op" and str(e.get("key", "")).startswith("venue-down-audit") for e in evs),
          str(sorted({e.get("key") for e in evs if e.get("kind") == "op"})))

    print("drill H4b - worktree open stands the build's own venue, and the landing takes it down")
    rc, sh = hb(repo, "worktree", "open", "Sees The Venue", env={"HB_VENUE_STUB": "1"})
    check("open: the receipt's venue names the venue that stands for the build",
          rc == 0 and (sh.get("venue") or {}).get("venue") and (sh.get("venue") or {}).get("offered") is True, str(sh.get("venue"))[:300])
    venue_evs = journal(repo, sh.get("run_id") or "")
    check("open: the build venue went up in the worktree's journal",
          any(e.get("kind") == "op" and e.get("key") == "venue-up-build" and e.get("state") == "complete" for e in venue_evs),
          str(sorted({e.get("key") for e in venue_evs if e.get("kind") == "op"})))
    rc, again = hb(repo, "worktree", "open", "Sees The Venue", env={"HB_VENUE_STUB": "1"})
    check("open: a second open finds the same standing venue", rc == 0 and (again.get("venue") or {}).get("venue") == sh["venue"]["venue"], str(again.get("venue"))[:200])
    rc, ns = hb(repo, "worktree", "open", "No Venue Please", "--no-venue", env={"HB_VENUE_STUB": "1"})
    check("open --no-venue: no venue stands", rc == 0 and ns.get("venue") is None, str(ns)[:200])

    print("drill H5 - land --shadow: the record and the PR body from the receipts, through the one lander")
    rc, ld = hb(wt, "land", "--shadow", env={"FAKE_SCRIPT": str(sp), "HB_GH_STUB": str(ROOT / "drills" / "fixture" / "gh_stub.py")})
    run_dir = repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x")
    record = (run_dir / "evidence" / "record.md").read_text(encoding="utf-8") if (run_dir / "evidence" / "record.md").exists() else ""
    body = (run_dir / "evidence" / "pr-body.md").read_text(encoding="utf-8") if (run_dir / "evidence" / "pr-body.md").exists() else ""
    check("land: the record and the PR body are written by the beats' own lander",
          rc == 0 and record.startswith("# Record of run here-") and "## Record" in body, str(ld)[:300] + body[:200])
    check("land: the receipt counts the audit's WORKS row", (ld.get("receipts") or {}).get("WORKS") == 1, str(ld.get("receipts")))
    rc_item, li = hb(wt, "land", "--shadow", "--item", "ASK", "WORKS", str(sp), env={"FAKE_SCRIPT": str(sp)})
    check("land: --item on a run opened with no list is refused, never ignored",
          rc_item == 2 and "opened with none" in str(li.get("why")), str(li)[:200])
    check("land: the receipt says no contract was supplied", ld.get("contract") == "no contract supplied; completeness not measured",
          ld.get("contract"))
    check("land: shadow pushed nothing and opened no PR", ld.get("shadow") is True and not ld.get("pr"), str(ld)[:200])

    print("drill H8 - one list in the worktree: every final step closes, every opening step gone says why")
    brief = tmp / "BRIEF.md"
    brief.write_text("# The brief\n\nWhy, in prose.\n\n1. **Instrument** the grader.\n   1. an indented detail, not a step\n"
                     "2. Move the shared fixtures.\n3) Retire the battery.\n", encoding="utf-8")
    rc, b = hb(repo, "worktree", "open", "three-steps", "--brief", str(brief))
    bwt = Path(b.get("worktree") or "")
    steps = Path(b.get("list") or "")
    check("open: the list is copied into the worktree, where the session edits it",
          rc == 0 and steps.is_file() and steps.read_text(encoding="utf-8") == brief.read_text(encoding="utf-8")
          and bwt in steps.parents, str(b)[:400])
    check("open: the receipt prints the steps the parser found, the indented line left out",
          b.get("steps") == ["B1: Instrument the grader.", "B2: Move the shared fixtures.", "B3: Retire the battery."], str(b)[:400])
    rc, nb = hb(repo, "worktree", "open", "no-steps", "--brief", str(tmp / "fake-script.json"))
    check("open: a list with no step is refused, naming the shape of one", rc == 2 and "`1. <the step>`" in str(nb.get("why")), str(nb)[:200])
    (bwt / "docs" / "steps.md").write_text("instrumented\n", encoding="utf-8")
    (bwt / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased: Older\n\n- An older line.\n", encoding="utf-8")
    gb = ["git", "-C", str(bwt), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(gb + ["add", "docs/steps.md", "CHANGELOG.md"], capture_output=True)
    subprocess.run(gb + ["commit", "-qm", "step one", "--", "docs/steps.md", "CHANGELOG.md"], capture_output=True)
    changelog_before = (bwt / "CHANGELOG.md").read_bytes()
    receipt = tmp / "suite.log"
    receipt.write_text("TRUE_EXIT=0\n", encoding="utf-8")
    empty = tmp / "empty.log"
    empty.write_text("", encoding="utf-8")
    land_env = {"FAKE_SCRIPT": str(sp), "HB_GH_STUB": str(ROOT / "drills" / "fixture" / "gh_stub.py")}
    rc, ld = hb(bwt, "land", "--item", "B1", "WORKS", str(receipt), env=land_env)
    check("land: a step nothing measured reads UNMEASURED and refuses nothing",
          rc == 0 and ld.get("verdict") != "refused" and ld.get("gaps") == []
          and ld.get("receipts") == {"WORKS": 1, "BROKEN": 0, "DIVERGED": 0, "UNMEASURED": 2}, str(ld)[:300])
    rc, ld = hb(bwt, "land", "--item", "B2", "UNMEASURED", "not done", env=land_env)
    check("land: a bare UNMEASURED does not close a step", rc == 2 and "bare UNMEASURED" in str(ld.get("refused")), str(ld)[:300])
    rc, ld = hb(bwt, "land", "--item", "B2", "UNMEASURED", "not done; ", env=land_env)
    check("land: a disposition with one half empty does not close a step", rc == 2 and "B2" in str(ld.get("refused")), str(ld)[:300])
    rc, ld = hb(bwt, "land", "--item", "B3", "BROKEN", str(tmp / "no-such.log"), env=land_env)
    check("land: a BROKEN row with no receipt on disk does not close", rc == 2 and "B3" in str(ld.get("refused")), str(ld)[:300])
    rc, ld = hb(bwt, "land", "--item", "B3", "WORKS", str(empty), env=land_env)
    check("land: an empty receipt does not close a step", rc == 2 and "empty" in str(ld.get("refused")), str(ld)[:300])
    rc, ld = hb(bwt, "land", "--shadow", "--item", "B2", "UNMEASURED", "the battery runner needs the owner's key; the owner decides",
                env=land_env)
    brun = repo / ".context" / "harness" / "runs" / (b.get("run_id") or "x") / "evidence"
    brecord = (brun / "record.md").read_text(encoding="utf-8") if (brun / "record.md").exists() else ""
    check("land --shadow: the record names the step nothing measured, and B1's close was kept",
          rc == 0 and ld.get("gaps") == [] and "nothing measured this step" in brecord
          and (ld.get("receipts") or {}).get("WORKS") == 1, str(ld)[:300] + brecord[:300])

    print("drill H8b - the session edits the list as it learns: an added step closes, a dropped or reworded one says why")
    steps.write_text("1. Instrument the grader.\n2. Move the shared fixtures.\n3. Write the lore.\n", encoding="utf-8")
    rc, ld = hb(bwt, "land", env=land_env)
    check("land: an opening step gone with no `dropped:` line refuses, and a step added mid-run is no gap",
          rc == 2 and ld.get("gaps") == ["opening step B3 gone with no `dropped:` line naming it: Retire the battery."],
          str(ld)[:300])
    rc, ld = hb(bwt, "land", "--item", "B3", "WORKS", str(receipt), env=land_env)
    check("land: with the added step closed, the opening step gone with no reason still refuses",
          rc == 2 and ld.get("gaps") == ["opening step B3 gone with no `dropped:` line naming it: Retire the battery."], str(ld)[:300])
    # a long step and a long disposition, so a table that cuts them shows it
    long_step = "Write the lore, " + "and say why each rule holds for a reader with no memory of this run, " * 2 + "end."
    long_why = ("the battery runner needs the owner's key, which lives only on the owner's machine and never in "
                "the repo; the owner decides")
    steps.write_text(f"1. Instrument the grader.\n2. Move every shared fixture.\n3. {long_step}\n\n"
                     "dropped: Retire the battery.; the battery moves to its own run, the owner rules it\n"
                     "dropped: the step about fixtures; reworded\n", encoding="utf-8")
    rc, ld = hb(bwt, "land", "--item", "B2", "UNMEASURED", long_why, "--item", "B3", "WORKS", str(receipt), env=land_env)
    check("land: a reworded step with no `dropped:` line naming its opening id or words refuses",
          rc == 2 and ld.get("gaps") == ["opening step B2 gone with no `dropped:` line naming it: Move the shared fixtures."], str(ld)[:300])
    with steps.open("a", encoding="utf-8") as f:
        f.write("dropped: B2; reworded as step 2\n")
    rc, ld = hb(bwt, "land", env=land_env)
    nobody = (brun / "pr-body.md").read_text(encoding="utf-8") if (brun / "pr-body.md").exists() else ""
    check("land: with every step closed, a landing with no changelog line lands, and its PR body has no Changelog block",
          rc == 0 and ld.get("verdict") != "refused" and "## Changelog" not in nobody, str(ld)[:300])
    rc, ld = hb(bwt, "land", "--changelog", "Breaks are counted once in the cost.", "--changelog", "The grader says why.",
                "--changelog", "Breaks are counted once in the cost.", env=land_env)
    subjects = subprocess.run(gb + ["log", "-3", "--format=%s"], capture_output=True, text=True).stdout
    check("land: the landing leaves the product's changelog byte for byte and commits nothing to it",
          (bwt / "CHANGELOG.md").read_bytes() == changelog_before and "changelog:" not in subjects, subjects)
    bbody = (brun / "pr-body.md").read_text(encoding="utf-8") if (brun / "pr-body.md").exists() else ""
    check("land: the PR body carries the lines under the one Changelog heading, each once",
          "## Changelog\n\n- Breaks are counted once in the cost.\n- The grader says why.\n\n" in bbody, bbody[:900])
    check("land: every final step closed and each opening step gone named with why, it lands with nothing open",
          rc == 0 and ld.get("gaps") == [] and ld.get("receipts") == {"WORKS": 2, "BROKEN": 0, "DIVERGED": 0, "UNMEASURED": 1},
          str(ld)[:400])
    check("land: the PR body prints the final list with each state and proof, and the dropped steps with their reasons",
          "## The list" in bbody
          and re.search(r"\| B1 \| Instrument the grader\. \| WORKS \|  \| \[receipts/B1-suite\.log\]"
                        r"\(https://github\.com/drill/drill/blob/[0-9a-f]{40}/evidence/here-three-steps/receipts/B1-suite\.log\) \|", bbody)
          and f"| B2 | Move every shared fixture. | UNMEASURED |  | disposition: {long_why} |" in bbody
          and f"| B3 | {long_step} | WORKS |  | [receipts/B3-suite.log](" in bbody
          and "- dropped: Retire the battery.; the battery moves to its own run" in bbody
          and "- dropped: B2; reworded as step 2" in bbody, bbody[:1200])
    check("land: each receipt is copied into the record, so a reader of the PR can open it",
          (brun / "receipts" / "B1-suite.log").read_text(encoding="utf-8") == "TRUE_EXIT=0\n"
          and (brun / "receipts" / "B3-suite.log").is_file(), str(sorted(p.name for p in (brun / "receipts").glob("*"))))
    check("land: the record says the list was supplied", ld.get("contract", "").startswith("the run's list was supplied"),
          ld.get("contract"))
    check("land: the first changelog line is the PR's headline", bbody.lstrip().startswith("Breaks are counted once in the cost."),
          bbody[:120])
    rc, ld = hb(bwt, "land", "--changelog", "Breaks are counted once in the cost.", "--changelog", "The grader says why it is red.",
                env=land_env)
    bbody = (brun / "pr-body.md").read_text(encoding="utf-8") if (brun / "pr-body.md").exists() else ""
    check("land: a reworded changelog line replaces the old wording in the PR body's block, and the file stays untouched",
          rc == 0 and "## Changelog\n\n- Breaks are counted once in the cost.\n- The grader says why it is red.\n\n" in bbody
          and "- The grader says why.\n" not in bbody and (bwt / "CHANGELOG.md").read_bytes() == changelog_before, bbody[:900])

    print("drill H9 - with no contract the audit's rows close the list's steps they measured, on the words they read")
    brief2 = tmp / "BRIEF2.md"
    brief2.write_text("1. The count shows once.\n2. The battery moves.\n", encoding="utf-8")
    rc, c9 = hb(repo, "worktree", "open", "audit-closes", "--brief", str(brief2))
    cwt, row = Path(c9.get("worktree") or ""), script["verify"]["report"]["items"][0]
    script["verify"] = {"mode": "ok", "report": {"items": [dict(row, item="B1"), dict(row, item="B2", state="UNMEASURED",
                                                                                         substate="not-driven")]}}
    sp.write_text(json.dumps(script), encoding="utf-8")
    rc, au = hb(cwt, "audit", "--here", "the count shows once", "--runtime", "fake", "--rate-limit-wait-min", "0",
                env={"FAKE_SCRIPT": str(sp), "HB_VENUE_STUB": "1"})
    check("audit: the list's steps walk as one group, each row with its own receipt and the words it read",
          rc == 0 and [(r.get("item"), r.get("text")) for r in au.get("rows") or []] == [("B1", "The count shows once."), ("B2", "The battery moves.")]
          and all(Path(r.get("receipt_path") or "").is_file() for r in au["rows"]), str(au)[:400])
    rc, ld = hb(cwt, "land", "--shadow", env=land_env)
    check("land: the audit's WORKS row closes its step; its UNMEASURED row books the step UNMEASURED",
          rc == 0 and ld.get("gaps") == [] and ld.get("receipts") == {"WORKS": 1, "BROKEN": 0, "DIVERGED": 0, "UNMEASURED": 1},
          str(ld)[:300])
    Path(c9["list"]).write_text("1. The count shows twice.\n2. The battery moves.\n\ndropped: B1; reworded\n", encoding="utf-8")
    rc, ld = hb(cwt, "land", "--shadow", env=land_env)
    check("land: a reworded step is not closed by the row the audit read on its old words",
          rc == 0 and (ld.get("receipts") or {}).get("WORKS") == 0, str(ld)[:300])

    print("drill H7 - the git guard owns here/: a landed here/ branch is the harness's litter to sweep")
    guard = ROOT / "hooks" / "git_guard.py"

    def ask(cmd, tool="Bash"):
        payload = {"tool_name": tool, "tool_input": {"command": cmd}, "cwd": str(repo)}
        p = subprocess.run([sys.executable, str(guard)], input=json.dumps(payload), capture_output=True, text=True,
                           cwd=str(repo), env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
        return p.returncode
    check("guard: `git branch -D here/<slug>` passes when here/<slug> is not the current branch",
          ask("git branch -D here/breaks-double-count") == 0, "refused")
    check("guard: `git push origin --delete here/<slug>` passes", ask("git push origin --delete here/breaks-double-count") == 0, "refused")
    check("guard: hotfix/ stays protected", ask("git branch -D hotfix/x") == 2, "allowed")
    check("guard: the same walls stand through PowerShell, after a Set-Location with backslashes",
          ask("git push origin dev", "PowerShell") == 2 and ask("git reset --hard", "PowerShell") == 2
          and ask(f"Set-Location {repo}; git push origin HEAD:dev", "PowerShell") == 2
          and ask("git status", "PowerShell") == 0, "a wall did not stand")
    check("guard: a redirection after the branch is not read as a second branch",
          ask("git push origin --delete here/breaks-double-count 2>&1 | tail -1") == 0, "refused")
    outside = tmp / "no-harness-repo"
    outside.mkdir(exist_ok=True)
    p_out = subprocess.run([sys.executable, str(guard)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push origin main"},
                                                                          "cwd": str(outside)}),
                           capture_output=True, text=True, cwd=str(outside), env={**os.environ, "CLAUDE_PROJECT_DIR": str(outside)})
    check("guard: a repo with no harness config is nobody's business, even a push to main", p_out.returncode == 0, p_out.stderr[-200:])

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
