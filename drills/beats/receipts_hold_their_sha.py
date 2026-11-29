#!/usr/bin/env python
"""Drill of what the first two factory runs on 0.4.0 taught. Pins: a close, an audit row and a review stand
for the sha they measured, and the landing refuses one the code moved past (RS1-RS3); the config a branch
changed lays over canon's (RS4); the contract is read as committed and changed only by `hb amend`, and a
model rule's owed golden cases are absent at the open and owed at the landing (RS5, RS6); `hb decide --pin`
and the config keys print apart (RS7); a new catalog state is built by `hb state` before the landing (RS8);
a seat's browser writes into its own folder (RS9); `hb where` prints the open runs (RS10); a merge of the
landing branch moves no close and owes no state the landing branch brought (RS12); a test case closes from CI at
the tip, and a commit voids an audit row or a review only where it read (RS13-RS15)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))

import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from fixture.common import HB, PASS, FAIL, check, journal, last_json, make_repo, stub_venue  # noqa: E402
from beats.factory_contract import product  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-600:], "_err": p.stderr[-400:]}


def commit(wt, path, text):
    (wt / path).parent.mkdir(parents=True, exist_ok=True)
    (wt / path).write_bytes(text.encode("utf-8"))
    g = ["git", "-C", str(wt), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(g + ["add", path], capture_output=True)
    subprocess.run(g + ["commit", "-qm", f"touch {path}", "--", path], capture_output=True)


def unmeasured_of(rc, d, repo):
    """(the landing landed, what each UNMEASURED row it booked says, joined): a measurement the code moved past
    reads UNMEASURED naming why, and refuses nothing."""
    landed = next((e["landed"] for e in reversed(journal(repo, d.get("run_id") or "")) if e.get("landed")), {})
    rows = [f"{r['item']}: {r.get('observed')}" for r in landed.get("receipts") or [] if r.get("state") == "UNMEASURED"]
    # these repos name no CI, so the landing opens no PR and exits 2; what is pinned here is that it books and refuses nothing
    return d.get("verdict") in ("stopped", "run-complete") and bool(landed), " | ".join(rows) or str(d)[:300]


def closes_and_reads(tmp):
    repo = make_repo(tmp / "a")
    brief = tmp / "brief.md"
    brief.write_text("1. Breaks are counted once\n2. The total reads the same on both screens\n", encoding="utf-8")
    rc, d = hb(repo, "worktree", "open", "stale", "--brief", str(brief), "--no-venue")
    wt = Path(d["worktree"])
    proof = tmp / "proof.txt"
    proof.write_text("measured: breaks counted once\n", encoding="utf-8")
    os.utime(proof, (1_000_000_000, 1_000_000_000))
    commit(wt, "src/breaks.txt", "once\n")

    print("drill RS1 - a session's close stands for the sha it was taken at")
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", str(proof))
    check("close: a receipt written before the last code commit measured older code, and closes nothing",
          rc == 2 and any("written before the branch's last code commit" in x for x in d.get("refused") or []), str(d)[:300])
    proof.write_text("measured: breaks counted once, at the tip\n", encoding="utf-8")
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", str(proof), "--item", "B2", "UNMEASURED", "not built yet; the owner decides")
    check("close: both steps close at the tip, and the landing lands with nothing open",
          d.get("verdict") != "refused" and d.get("gaps") == [], str(d)[:300])
    commit(wt, "src/breaks.txt", "once, and now twice\n")
    rc, d = hb(wt, "land")
    ok, why = unmeasured_of(rc, d, repo)
    check("close: a commit after the close leaves it behind UNMEASURED, naming the file that moved, and refuses nothing",
          ok and "B1: nothing measured this step; step B1's close was measured at" in why and "src/breaks.txt" in why, why)
    check("close: an UNMEASURED close is no claim about the code, so it stands", "B2: disposition: not built yet" in why, why)
    proof.touch()  # measured again at the tip
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", str(proof))
    commit(wt, "docs/ledger/runs/here-stale.jsonl", "{}\n")
    rc, d = hb(wt, "land")
    ok, why = unmeasured_of(rc, d, repo)
    check("close: a landing writes no ledger file on the branch, so a commit to one moves the close like any other",
          ok and "docs/ledger/runs/here-stale.jsonl" in why, why)

    print("drill RS2 - a review stands for the tip it read")
    script = tmp / "fake.json"
    script.write_text(json.dumps({"review": {"mode": "ok", "report": {"findings": []}}}), encoding="utf-8")
    rc, r = hb(wt, "review", "--here", "breaks are counted once", "--runtime", "fake", "--rate-limit-wait-min", "0",
               env={"FAKE_SCRIPT": str(script)})
    check("review: the read finished at the tip", rc == 0 and len(r.get("tip") or "") == 40, str(r)[:300])
    commit(wt, "src/breaks.txt", "once, read then changed\n")
    proof.touch()
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", str(proof))
    body = repo / ".context" / "harness" / "runs" / "here-stale" / "evidence" / "pr-body.md"
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("review: a commit after the read refuses nothing, and the PR body prints what moved for the owner",
          d.get("verdict") != "refused" and "## Unread by any reviewer" in text and "src/breaks.txt" in text,
          str(d)[:200] + text[:300])

    print("drill RS3 - an audit row stands for the tip the audit walked")
    rc, d = hb(repo, "worktree", "open", "stale-audit", "--brief", str(brief), "--no-venue")
    awt = Path(d["worktree"])
    commit(awt, "src/total.txt", "the same total\n")
    walked = subprocess.run(["git", "-C", str(awt), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    evidence = repo / ".context" / "harness" / "runs" / "here-stale-audit" / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    receipt = evidence / "seat-row.txt"
    receipt.write_text("walked: the same total on both screens\n", encoding="utf-8")
    rows = [{"item": f"B{n}", "state": "WORKS", "text": words, "receipt_path": str(receipt), "tenant_id": "t"}
            for n, words in ((1, "Breaks are counted once"), (2, "The total reads the same on both screens"))]
    (evidence / "audit-here.json").write_text(json.dumps({"verdict": "ok", "tip": walked, "rows": rows}), encoding="utf-8")
    rc, d = hb(awt, "land")
    check("audit: rows walked at the tip close their steps", d.get("verdict") != "refused" and d.get("gaps") == [],
          str(d)[:300])
    commit(awt, "src/total.txt", "the same total, fixed again\n")
    rc, d = hb(awt, "land")
    ok, why = unmeasured_of(rc, d, repo)
    check("audit: rows walked before the last commit close nothing, read UNMEASURED, and say to audit again",
          ok and "B1: nothing measured this step; the audit was measured at" in why and "B2: nothing measured this step; the audit"
          in why and "hb audit --here" in why, why)
    return repo, wt


def merged_landing(tmp):
    print("drill RS12 - a merge of the landing branch moves nothing the branch did not change")
    repo = make_repo(tmp / "m")
    brief = tmp / "merge-brief.md"
    brief.write_text("1. Breaks are counted once\n", encoding="utf-8")
    rc, d = hb(repo, "worktree", "open", "merged", "--brief", str(brief), "--no-venue")
    wt = Path(d["worktree"])
    commit(wt, "src/breaks.txt", "once\n")
    proof = tmp / "merge-proof.txt"
    proof.write_text("measured: breaks counted once, at the tip\n", encoding="utf-8")
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", str(proof))
    commit(repo, "src/sibling.txt", "a sibling run's change\n")
    git = ["git", "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(git + ["-C", str(repo), "push", "-q", "origin", "dev"], capture_output=True)
    subprocess.run(git + ["-C", str(wt), "fetch", "-q", "origin"], capture_output=True)
    subprocess.run(git + ["-C", str(wt), "merge", "-q", "--no-edit", "origin/dev"], capture_output=True)
    rc, d = hb(wt, "land")
    check("merge: the landing branch's own change leaves the close standing",
          d.get("verdict") != "refused" and d.get("gaps") == [], str(d)[:300])
    commit(wt, "src/breaks.txt", "once, after the merge\n")
    rc, d = hb(wt, "land")
    ok, why = unmeasured_of(rc, d, repo)
    check("merge: the branch's own commit after it still moves the close, naming only its file",
          ok and "src/breaks.txt" in why and "src/sibling.txt" not in why, why)


def config_overlay(repo, wt):
    print("drill RS4 - the keys a branch changed lay over canon's config, and a deleted key keeps canon's")
    path = wt / ".claude" / "harness-config.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    c["ci"] = {"checks": "python tools/ci/checks.py"}  # adds checks, drops gate_check
    commit(wt, ".claude/harness-config.json", json.dumps(c, indent=2))
    probe = ("import json,sys; sys.path.insert(0, %r); from hb.rig.common import cfg; print(json.dumps(cfg()['ci']))"
             % str(ROOT / "engine"))
    seen = json.loads(subprocess.run([sys.executable, "-c", probe], cwd=str(wt), capture_output=True, text=True).stdout)
    check("overlay: the branch's new ci.checks is read in its worktree", seen.get("checks") == "python tools/ci/checks.py", str(seen))
    check("overlay: the key the branch deleted keeps canon's value", seen.get("gate_check") == "CI Gate", str(seen))
    canon_seen = json.loads(subprocess.run([sys.executable, "-c", probe], cwd=str(repo), capture_output=True, text=True).stdout)
    check("overlay: canon reads its own file", "checks" not in canon_seen, str(canon_seen))

    print("drill RS7 - a pin loosened and the config keys print under how the run changed its own measures")
    rc, _ = hb(wt, "decide", "--pin", "the tier gate counts four doors, not five: the fifth door is the one this run folded")
    rc, d = hb(wt, "land", "--shadow")
    body = (repo / ".context" / "harness" / "runs" / "here-stale" / "evidence" / "pr-body.md")
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    section = text.split("## How this run changed its own measures", 1)[-1].split("\n## ", 1)[0] if "own measures" in text else ""
    check("measures: the pin prints apart, and never among the ordinary decisions",
          "Pin loosened: the tier gate counts four doors" in section
          and "the tier gate counts four doors" not in text.split("## Decisions the session made", 1)[-1].split("\n## ", 1)[0],
          section[:400] or text[:400])
    check("measures: the config keys the branch changed are named", "harness config changed on this branch: ci.checks" in section,
          section[:400])


def contract_provenance(tmp):
    repo, _studio, _log = product(tmp / "c")
    manifest = repo / "docs" / "manifests" / "rich.json"
    print("drill RS5 - the contract is read as committed, and changed by name")
    text = manifest.read_bytes()
    manifest.write_bytes(text.replace(b'"rev": 1', b'"rev": 2', 1))
    rc, d = hb(repo, "worktree", "open", "rich-run", "--contract", "docs/manifests/rich.json", "--no-venue")
    check("open: a manifest with uncommitted edits in the checkout is refused, naming them",
          rc == 2 and "read as it is committed" in str(d.get("why")) and "rich.json" in str(d.get("why")), str(d)[:300])
    manifest.write_bytes(text)
    rc, d = hb(repo, "worktree", "open", "rich-run", "--contract", "docs/manifests/rich.json", "--no-venue")
    check("open: the committed manifest opens", rc == 0 and d.get("verdict") == "open", str(d)[:300])
    wt = Path(d["worktree"])
    doc = json.loads((wt / "docs" / "manifests" / "rich.json").read_text(encoding="utf-8"))
    signed_words = doc["rules"][0]["says"]
    rid = doc["rules"][0]["id"]
    doc["rules"][0]["says"] = signed_words + " Amended."
    commit(wt, "docs/manifests/rich.json", json.dumps(doc, indent=1))
    rc, d = hb(wt, "land", "--shadow")
    why = " | ".join(d.get("gaps") or [])
    check("land: a contract changed with no amendment is a gap", "changed since the run took it" in why, why[:400])
    rc, a = hb(wt, "amend", "--why", "the first rule's words name the second screen too")
    check("amend: a rule's signed words are the sitting's to change, never the run's; the refusal names the rule",
          rc == 2 and rid in str(a.get("why")) and "hb decide" in str(a.get("next")), str(a)[:400])
    doc["rules"][0]["says"] = signed_words
    doc["rules"][0]["cases"].append({"id": "ZZ-98", "when": "a week is solved three times", "then": "one draft stands",
                                     "boundary": "wire", "by": "builder"})
    commit(wt, "docs/manifests/rich.json", json.dumps(doc, indent=1))
    rc, a = hb(wt, "amend", "--why", "the builder's own coverage of the first rule")
    check("amend: a case by the builder is the run's coverage, checked, kept and named",
          rc == 0 and a.get("verdict") == "amended" and "case ZZ-98 added by the builder" in (a.get("changes") or []), str(a)[:400])
    journal = repo / ".context" / "harness" / "runs" / "here-rich-run" / "journal.jsonl"
    case_records = [line for line in journal.read_text(encoding="utf-8").splitlines() if '"cases"' in line] if journal.exists() else []
    steps = (wt / ".context" / "harness" / "steps.md").read_text(encoding="utf-8")
    check("amend: the builder's case joins the cases the audit, the review and the list walk",
          bool(case_records) and "ZZ-98" in case_records[-1] and "when a week is solved three times, then one draft stands" in steps,
          (case_records[-1][:300] if case_records else "no cases record") + steps[-200:])
    rc, d = hb(wt, "land", "--shadow")
    why = " | ".join(d.get("gaps") or [])
    check("land: an amended contract is no longer a gap", "changed since the run took it" not in why, why[:400])
    check("land: the builder's cases read by no reviewer refuse nothing", "read by no reviewer" not in why, why[:400])
    body = repo / ".context" / "harness" / "runs" / "here-rich-run" / "evidence" / "pr-body.md"
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    amended = text.split("## The contract as the run amended it", 1)[-1].split("\n## ", 1)[0] if "as the run amended it" in text else ""
    check("land: the PR body prints the amendment apart, and never as the run changing its own measures, so it holds no merge",
          "Contract amended at" in amended and "read by no reviewer" in amended and "own measures" not in text, text[:600])
    doc["rules"][0]["cases"].append(dict(doc["rules"][0]["cases"][0], id="ZZ-99", when="a new case the run wanted"))
    commit(wt, "docs/manifests/rich.json", json.dumps(doc, indent=1))
    rc, a = hb(wt, "amend", "--why", "a case the run wanted")
    check("amend: a new case not by the builder is the sitting's to sign, never the run's", rc == 2 and rid in str(a.get("why")),
          str(a)[:300])
    doc["rules"][0]["cases"].pop()
    landed = json.loads((repo / "docs" / "manifests" / "rich.json").read_text(encoding="utf-8"))
    landed["rules"][0]["says"] = doc["rules"][0]["says"] = signed_words + " Ruled again at a sitting."
    ruled = {"id": "R-NEW", "rev": 1, "says": "a week never holds two drafts", "wall": True, "proof": "test",
             "states": ["all"], "crop": None, "cases": []}
    landed["rules"].append(ruled)
    doc["rules"].append(dict(ruled))
    commit(repo, "docs/manifests/rich.json", json.dumps(landed, indent=1))
    subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "dev"], capture_output=True)
    subprocess.run(["git", "-C", str(wt), "fetch", "-q", "origin"], capture_output=True)
    commit(wt, "docs/manifests/rich.json", json.dumps(doc, indent=1))
    rc, a = hb(wt, "amend", "--why", "the owner ruled the first rule again; the sitting's file is on dev")
    check("amend: a signed change the landing branch already carries is taken, and named",
          rc == 0 and any(c.startswith(f"{rid}: says ") for c in a.get("changes") or []), str(a)[:400])
    rc, d = hb(wt, "land", "--shadow")
    why = " | ".join(d.get("gaps") or [])
    check("land: a signed rule still without a case at the landing is a gap the builder's coverage closes",
          "rule R-NEW has no case" in why, why[:400])
    rc, u = hb(repo, "worktree", "open", "rich-unread", "--contract", "docs/manifests/rich.json", "--no-venue")
    uwt = Path(u["worktree"])
    fake = tmp / "fake-review.json"
    fake.write_text(json.dumps({"review": {"mode": "ok", "report": {"findings": []}}}), encoding="utf-8")
    review = ("review", "--here", "the coverage is read", "--runtime", "fake", "--rate-limit-wait-min", "0")
    hb(uwt, *review, env={"FAKE_SCRIPT": str(fake)})
    moved = json.loads((uwt / "docs" / "manifests" / "rich.json").read_text(encoding="utf-8"))
    model = next(r for r in moved["rules"] if r.get("golden"))
    model["golden"], model["doors"] = model["golden"][:1], ["quiet"]
    (uwt / "docs" / "manifests" / "rich.json").write_bytes(json.dumps(moved, indent=1).encode("utf-8"))
    rc, a = hb(uwt, "amend", "--why", "the model rule cites one golden case and wears the quiet door")
    rc, d = hb(uwt, "land", "--shadow")
    why = " | ".join(d.get("gaps") or [])
    ubody = repo / ".context" / "harness" / "runs" / str(u.get("run_id")) / "evidence" / "pr-body.md"
    check("land: after a read, golden ids or doors amended are no gap; the PR body says no reviewer read the coverage",
          a.get("verdict") == "amended" and "read by no reviewer" not in why and "the last review was measured at" not in why
          and "coverage as it stands was read by no reviewer" in ubody.read_text(encoding="utf-8"),
          str(a.get("verdict")) + " | " + why[:400])
    hb(uwt, *review, env={"FAKE_SCRIPT": str(fake)})
    rc, d = hb(uwt, "land", "--shadow")
    check("land: a read of the contract as it stands takes the line off the PR body",
          "read by no reviewer" not in ubody.read_text(encoding="utf-8"), ubody.read_text(encoding="utf-8")[:400])

    print("drill RS8 - a state the branch adds is built on the run's venue before the landing")
    rc, d = hb(repo, "worktree", "open", "new-state", "--brief", str(tmp / "brief.md"), env={"HB_VENUE_STUB": "1"})
    st_wt = Path(d["worktree"])
    catalog_path = st_wt / "tools" / "venue-states.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["states"].append({"id": "a-fresh-state", "says": "the run's new state", "steps": ["build a-fresh-state"],
                              "undo": ["undo a-fresh-state"], "check": "check a-fresh-state"})
    commit(st_wt, "tools/venue-states.json", json.dumps(catalog, indent=1))
    rc, d = hb(st_wt, "land", "--shadow", env={"HB_VENUE_STUB": "1"})
    why = " | ".join(d.get("gaps") or [])
    check("land: a new state no venue built is a gap that names `hb state`", "hb state a-fresh-state" in why, why[:400])
    rc, s = hb(st_wt, "state", "a-fresh-state", env={"HB_VENUE_STUB": "1"})
    check("state: built on the run's venue and found holding", rc == 0 and s.get("verdict") == "holds", str(s)[:300])
    rc, d = hb(st_wt, "land", "--shadow", env={"HB_VENUE_STUB": "1"})
    why = " | ".join(d.get("gaps") or [])
    check("land: the state built is no longer a gap", "a-fresh-state" not in why, why[:400])

    print("drill RS10 - hb where prints every open run, and a hook says nothing outside a product")
    p = subprocess.run([sys.executable, HB, "where"], cwd=str(repo), capture_output=True, text=True, encoding="utf-8")
    check("where: the open runs are printed with their next verb",
          "## here-rich-run" in p.stdout and "## here-new-state" in p.stdout and "- next:" in p.stdout, p.stdout[:400])
    bare = tmp / "no-repo"
    bare.mkdir()
    p = subprocess.run([sys.executable, HB, "where", "--hook"], cwd=str(bare), capture_output=True, text=True, encoding="utf-8")
    check("where --hook: outside a product it prints nothing and exits 0", p.returncode == 0 and not p.stdout.strip(), p.stdout[:200])


def units():
    from hb.contract import battery, rules
    from hb.runner import adapters
    print("drill RS6 - a model rule's owed golden cases are absent at the open and owed at the landing")
    rule = {"id": "R-1", "proof": "model", "says": "x", "states": ["all"], "pass_rate": "4/5", "golden_owed": ["G-9"],
            "cases": [{"id": "C-1", "when": "w", "then": "t"}]}
    doc = {"schema": rules.SCHEMA, "rulings": [], "states": [], "crops": [], "rules": [rule]}
    problems = [p for p in rules.check(doc) if "R-1" in p and "golden" in p]
    check("checker: golden_owed alone with a pass rate signs", not problems, str(problems))
    tmp = Path(tempfile.mkdtemp(prefix="hb-owed-"))
    (tmp / "golden.json").write_text(json.dumps({"cases": [{"id": "G-1"}]}), encoding="utf-8")
    c = {"battery": {"golden": "golden.json"}}
    item = {"item": "R-1", "golden": ["G-1"], "golden_owed": ["G-9"]}
    check("golden: an owed case may be absent while the run is open", battery.unknown_golden_ids(tmp, c, [item]) == [],
          str(battery.unknown_golden_ids(tmp, c, [item])))
    late = battery.unknown_golden_ids(tmp, c, [item], owed_ok=False)
    check("golden: at the landing the owed case is named as owed", len(late) == 1 and "G-9" in late[0] and "the run owes it" in late[0], str(late))

    print("drill RS11 - the run merges only under the config's grant, and only a clean PR")
    from hb.beats.landing import merge_if_granted
    from hb.record.journal import Journal
    merges = []
    fake_gh = lambda args: (merges.append(args) or (0, "merged", ""))
    repo = make_repo(Path(tempfile.mkdtemp(prefix="hb-merge-")))
    here = os.getcwd()
    os.chdir(repo)
    try:
        j = Journal("here-merge-drill")
        clean = {"merge": "eligible", "why": []}
        pr = {"url": "https://github.com/o/r/pull/1"}
        check("merge: with no grant the owner merges", merge_if_granted(j, {}, repo, pr, clean, {}, False, fake_gh) is None
              and not merges, str(merges))
        grant = {"landing": {"merge": "when-clean"}}
        left = merge_if_granted(j, grant, repo, pr, clean, {"measures": ["Pin loosened: x"]}, False, fake_gh)
        check("merge: a PR that changed its own measures is left for the owner",
              left == {"merged": False, "why": ["the run changed its own measures, which the owner reads before a merge"]}
              and not merges, str(left))
        left = merge_if_granted(j, grant, repo, pr, {"merge": "not-eligible", "why": ["red: ci"]}, {}, False, fake_gh)
        check("merge: a PR the record does not call mergeable is left for the owner", left["merged"] is False
              and "red: ci" in left["why"][0] and not merges, str(left))
        left = merge_if_granted(j, {**grant, "branches": {"landing": "main", "promotion_base": "main"}}, repo, pr, clean,
                                {}, False, fake_gh)
        check("merge: never to the protected branch, whatever the grant", left["merged"] is False and not merges, str(left))
        left = merge_if_granted(j, grant, repo, pr, clean, {"unread": ["changed since the last review read: a.py"]}, False,
                                fake_gh)
        check("merge: files no reviewer read hold the granted merge until a re-read", left["merged"] is False
              and "hb review --here" in left["why"][0] and not merges, str(left))
        done = merge_if_granted(j, grant, repo, pr, clean, {}, False, fake_gh)
        again = merge_if_granted(j, grant, repo, pr, clean, {}, False, fake_gh)
        check("merge: a clean PR under the grant merges as a merge commit, once", done["merged"] and again["merged"]
              and merges == [["pr", "merge", pr["url"], "--merge"]], str(merges))
    finally:
        os.chdir(here)

    print("drill RS9 - a seat's browser writes into the seat's own folder")
    spec = adapters._scratch_out({"command": "npx", "args": ["@playwright/mcp@0.0.82", "--storage-state", "s"]}, Path("/seat/scratch"))
    check("scratch: a Playwright driver with no output folder gets the seat's",
          spec["args"][-2:] == ["--output-dir", str(Path("/seat/scratch"))], str(spec))
    spec = adapters._scratch_out({"command": "drv", "args": ["--out", "{scratch}"], "env": {"OUT": "{scratch}/x"}}, Path("/s"))
    check("scratch: {scratch} is filled in the arguments and the environment",
          spec["args"] == ["--out", str(Path("/s"))] and spec["env"]["OUT"] == f"{Path('/s')}/x", str(spec))


# a gh that answers the PR tip's check runs green or red (HB_GH_CI) and every other call as nothing
CI_STUB = """import json, os, sys
argv = sys.argv[1:]
if argv[:1] == ["api"] and "/check-runs" in argv[1]:
    end = "success" if os.environ.get("HB_GH_CI") == "green" else "failure"
    suite = {"id": 9}
    print(json.dumps({"check_runs": [
        {"id": 1, "name": "CI Gate", "status": "completed", "conclusion": end, "check_suite": suite, "html_url": "u/1"},
        {"id": 2, "name": "backend", "status": "completed", "conclusion": end, "check_suite": suite, "html_url": "u/2"}]}))
elif argv[:2] == ["pr", "list"]:
    print("[]")
elif argv[:2] == ["pr", "create"]:
    print("https://example.invalid/pr/1")
else:
    print("{}")
"""


def measured_once(tmp):
    """RS13-RS15: a test case closes from CI at the tip with no receipt file, and a commit voids an audit row or a
    review only where the measurement read."""
    from hb.record.journal import Journal
    repo = make_repo(tmp / "once")
    cfg_path = repo / ".claude" / "harness-config.json"
    c = json.loads(cfg_path.read_text(encoding="utf-8"))
    c["ci"] = {"gate_check": "CI Gate", "checks": "python ci/registry.py"}
    cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
    stub = tmp / "ci_stub.py"
    stub.write_text(CI_STUB, encoding="utf-8")
    brief = tmp / "once-brief.md"
    brief.write_text("1. Breaks are counted once\n2. The total reads the same on both screens\n", encoding="utf-8")

    print("drill RS13 - a test case closes from CI's result at the tip, with no receipt file")
    rc, d = hb(repo, "worktree", "open", "tested", "--brief", str(brief), "--no-venue")
    wt = Path(d["worktree"])
    commit(wt, "tests/test_breaks.py", "def test_breaks_once():\n    assert True\n")
    green, red = {"HB_GH_STUB": str(stub), "HB_GH_CI": "green"}, {"HB_GH_STUB": str(stub), "HB_GH_CI": "red"}
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", "test:tests/missing.py", env=green)
    check("test: a test that is not a file in the tree closes nothing",
          rc == 2 and any("tests/missing.py is not a file" in x for x in d.get("refused") or []), str(d)[:300])
    rc, d = hb(wt, "land", "--item", "B1", "WORKS", "test:tests/test_breaks.py::test_breaks_once",
               "--item", "B2", "UNMEASURED", "not built yet; the owner decides", env=green)
    check("test: CI's gate green at the tip closes the case WORKS", rc == 0 and d.get("gaps") == []
          and (d.get("receipts") or {}).get("WORKS") == 1, str(d)[:400])
    commit(wt, "src/breaks.txt", "once, and fixed\n")
    rc, d = hb(wt, "land", env=green)
    check("test: a later commit leaves it standing, since CI measures the new tip", rc == 0 and d.get("gaps") == []
          and (d.get("receipts") or {}).get("WORKS") == 1, str(d)[:400])
    rc, d = hb(wt, "land", env=red)
    check("test: CI red at the tip reads it UNMEASURED, never WORKS", rc == 0
          and (d.get("receipts") or {}).get("WORKS") == 0 and (d.get("receipts") or {}).get("UNMEASURED") == 2, str(d)[:400])

    print("drill RS14 - an audit row stands while the diff misses what its walk exercised and its coverage sees")
    rc, d = hb(repo, "worktree", "open", "covered", "--brief", str(brief), "--no-venue")
    awt = Path(d["worktree"])
    commit(awt, "src/total.txt", "the same total\n")
    walked = subprocess.run(["git", "-C", str(awt), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    evidence = repo / ".context" / "harness" / "runs" / "here-covered" / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    receipt = evidence / "seat-row.txt"
    receipt.write_text("walked: the same total on both screens\n", encoding="utf-8")
    rows = [{"item": f"B{n}", "state": "WORKS", "text": words, "receipt_path": str(receipt), "tenant_id": "t"}
            for n, words in ((1, "Breaks are counted once"), (2, "The total reads the same on both screens"))]
    # B1 walked a door group whose coverage sees src/ alone; B2 is a battery row whose run the venue measured too
    battery_ran = {"cases": ["B2"], "walked_at": walked, "exercised": ["src/agent.txt"], "sees": ["src/**", "docs/**"]}
    (evidence / "audit-here.json").write_text(json.dumps({"verdict": "ok", "tip": walked, "rows": rows,
                                                          "walks": [{"sig": "g1", "cases": ["B1"]}],
                                                          "battery": battery_ran}), encoding="utf-8")
    here = os.getcwd()
    os.chdir(repo)
    try:
        Journal("here-covered").append("audit-walk", sig="g1", cases=["B1"], rows=rows[:1], walked_at=walked,
                                       exercised=["src/total.txt"], sees=["src/**"], age=0)
    finally:
        os.chdir(here)
    commit(awt, "src/other.txt", "a file the walk never ran\n")
    rc, d = hb(awt, "land", "--shadow")
    check("audit: a commit to a seen file neither the walk nor the battery exercised leaves every row standing",
          d.get("gaps") == [] and (d.get("receipts") or {}).get("WORKS") == 2, str(d)[:400])
    commit(awt, "docs/notes.md", "a doc the venue never reads\n")
    rc, d = hb(awt, "land", "--shadow")
    ok, why = unmeasured_of(rc, d, repo)
    check("audit: a doc commit voids only the rows whose coverage cannot see docs, naming only that file",
          "B1: nothing measured this step; the audit was measured at" in why and "docs/notes.md" in why
          and "src/other.txt" not in why and "B2:" not in why and (d.get("receipts") or {}).get("WORKS") == 1, why[:400])
    commit(awt, "src/agent.txt", "the code the battery ran\n")
    rc, d = hb(awt, "land", "--shadow")
    ok, why = unmeasured_of(rc, d, repo)
    check("audit: a commit to a file the battery exercised voids its row", "B2: nothing measured this step; the audit" in why
          and "src/agent.txt" in why, why[:400])

    print("drill RS15 - a commit after a review voids nothing; what moved since prints for the owner")
    rc, d = hb(repo, "worktree", "open", "read-scope", "--no-venue")
    rwt = Path(d["worktree"])
    commit(rwt, "src/a.txt", "read\n")
    script = tmp / "once-fake.json"
    script.write_text(json.dumps({"review": {"mode": "ok", "report": {"findings": []}}}), encoding="utf-8")
    rc, r = hb(rwt, "review", "--here", "a is read", "--runtime", "fake", "--rate-limit-wait-min", "0",
               env={"FAKE_SCRIPT": str(script)})
    check("review: the read finished", rc == 0 and len(r.get("tip") or "") == 40, str(r)[:300])
    body = repo / ".context" / "harness" / "runs" / "here-read-scope" / "evidence" / "pr-body.md"
    rc, d = hb(rwt, "land", "--shadow")
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("review: with nothing moved since the read, nothing prints unread", "## Unread by any reviewer" not in text, text[:300])
    commit(rwt, "src/b.txt", "never read\n")
    commit(rwt, "src/a.txt", "read, then changed\n")
    rc, d = hb(rwt, "land", "--shadow")
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("review: a file the readers had or never had voids nothing, and the PR body prints each unread",
          d.get("gaps") == [] and "## Unread by any reviewer" in text and "src/b.txt" in text and "src/a.txt" in text,
          str(d.get("gaps")) + text[:300])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-sha-drill-"))
    repo, wt = closes_and_reads(tmp)
    merged_landing(tmp)
    config_overlay(repo, wt)
    contract_provenance(tmp)
    measured_once(tmp)
    units()
    for line in FAIL:
        print("FAIL", line[:600])
    print("\n====================================================")
    print(f"  {len(PASS)} passed · {len(FAIL)} failed  " + ("SUITE GREEN" if not FAIL else f"-> {FAIL}"))
    print("====================================================")
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
