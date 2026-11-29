#!/usr/bin/env python
"""Drill of the factory taking a contract (factory-takes-a-contract plan): a session opens a worktree on a
sitting's manifest and its list opens one line per case, the case's identity kept in the journal, never in
the list's text. Pins, one section per piece: intake (FC1), the studio start (FC2), the review against the
manifest (FC5), the eyes audit by doors (FC3), the battery as the only measure of a model case (FC6), and
one ledger row per case through the shared booking, in the run's record and never on its branch (FC4), and a
landing that closes again at the same tip books nothing more (FC5). The fixture is
drills/fixture/contract_rich.json."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))

import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from fixture.common import FAIL, HB, PASS, VENUE_STATES, check, journal, last_json, make_repo, stub_venue, with_ci  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
FIXTURE = ROOT / "drills" / "fixture" / "contract_rich.json"
CASES = ["T-01", "T-02", "E-01", "E-02", "E-03", "E-04", "M-01", "M-02", "M-03"]
# the venue's state doors: every call logged, and the check of two-drafts holds only once the drill says so
STATE_STUB = ("import os, sys\nverb, state = sys.argv[1], sys.argv[2]\n"
              "open(sys.argv[3], 'a', encoding='utf-8').write(f'{verb} {state}\\n')\n"
              "once = os.environ.get('OOM_ONCE')\n"
              "if verb == 'build' and once and os.path.exists(once):\n"
              "    os.remove(once)\n    print('OSError: [Errno 12] Cannot allocate memory')\n    sys.exit(1)\n"
              "sys.exit(1 if (verb, state) == ('check', 'two-drafts') and not os.environ.get('TWO_DRAFTS_HOLDS') else 0)\n")
# the venue's coverage: read prints the file the drill writes, what every walk exercised
COVERAGE_STUB = ("import sys\nif sys.argv[1] == 'read':\n    print(open(sys.argv[2], encoding='utf-8').read().strip())\n"
                 "else:\n    print('{}')\n")
# the battery runner: set-limited is rate limited (exit 3); any other set passes every cited case once
BATTERY_STUB = ("import json, os, sys\nargs = sys.argv[1:]\nset_id = args[args.index('--set') + 1]\n"
                "log = os.environ.get('BATTERY_LOG')\nif log:\n    open(log, 'a', encoding='utf-8').write(set_id + '\\n')\n"
                "ids = args[args.index('--ids') + 1].split(',') if '--ids' in args else ['g-1']\n"
                "if set_id == 'set-limited':\n    print(json.dumps({'error': 'rate limited'}))\n    sys.exit(3)\n"
                "for i in ids:\n    print(json.dumps({'case': i, 'try': 1, 'call_ok': True, 'card_ok': True, 'state_ok': True}))\n"
                "print(json.dumps({'cases': len(ids), 'k': 1, 'pass_k': 1.0}))\n")
CATALOG = {"schema": "venue-states/v1", "doors": [{"id": "sales"}, {"id": "quiet"}],
           "states": [{"id": "one-open-draft", "says": "one draft is open", "check": "asked by the stub"},
                      {"id": "two-drafts", "says": "two drafts are open", "check": "asked by the stub"}]}


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=d@d", "-c", "user.name=d", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout.strip()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def product(tmp):
    """make_repo's product with a venue that offers ui, model and states, the doors stub, the battery stub,
    the crops, a studio branch cut from dev, and the fixture manifest naming the studio commit."""
    repo = with_ci(make_repo(tmp))
    stub_venue(repo, capabilities=("ui", "model", "states", "coverage"), states=True, commit=False)
    stubs, py = repo.parent / "stubs", Path(sys.executable).as_posix()
    write(stubs / "state_stub.py", STATE_STUB)
    write(stubs / "battery_stub.py", BATTERY_STUB)
    write(stubs / "coverage_stub.py", COVERAGE_STUB)
    write(tmp / "coverage.json", json.dumps({"files": ["src/card.txt"], "sees": ["src/*", "docs/*"]}))
    log = tmp / "states.log"
    cfg_path = repo / ".claude" / "harness-config.json"
    c = json.loads(cfg_path.read_text(encoding="utf-8"))
    for verb in ("build", "check", "undo"):
        c["venue"][f"state_{verb}"] = f"{py} {(stubs / 'state_stub.py').as_posix()} {verb} {{state}} {log.as_posix()} --name {{name}}"
    for verb in ("reset", "read"):
        c["venue"][f"coverage_{verb}"] = (f"{py} {(stubs / 'coverage_stub.py').as_posix()} {verb} "
                                          f"{(tmp / 'coverage.json').as_posix()} --name {{name}}")
    c["battery"] = {"command": f"{py} {(stubs / 'battery_stub.py').as_posix()}", "scope": "new", "k": 1}
    write(cfg_path, json.dumps(c, indent=2))
    write(repo / VENUE_STATES, json.dumps(CATALOG, indent=1))
    crops = {"DRAFT_CARD": repo / "design" / "rich" / "crops" / "draft-card.png", "PANE": repo / "design" / "rich" / "crops" / "pane.png"}
    for name, path in crops.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG " + name.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "venue, battery and crops")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", "-b", "studio/rich")
    write(repo / "src" / "studio.txt", "the studio's frozen screens\n")
    git(repo, "add", "src/studio.txt")
    git(repo, "commit", "-qm", "the frozen studio")
    git(repo, "push", "-q", "origin", "studio/rich")
    _, studio = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "dev")
    text = FIXTURE.read_text(encoding="utf-8").replace("STUDIO_COMMIT", studio)
    for name, path in crops.items():
        text = text.replace(f"CROP_SHA_{name}", hashlib.sha256(path.read_bytes()).hexdigest())
    write(repo / "docs" / "manifests" / "rich.json", text)
    git(repo, "add", "docs/manifests/rich.json")
    git(repo, "commit", "-qm", "the contract")
    git(repo, "push", "-q", "origin", "dev")
    return repo, studio, log


def carry_drill(repo, wt, d, sp, script, env, tmp):
    print("drill FC7 - carry-over: a measured WORKS group the diff never touched is carried, the rest walk")
    env = dict(env, TWO_DRAFTS_HOLDS="1")
    orig = list(script["verify"]["report"]["items"])
    ok = orig[0]

    def says(*items):
        script["verify"]["report"]["items"] = list(items)
        write(sp, json.dumps(script))
    says(ok, dict(ok, item="E-02"), dict(ok, item="E-03"))

    def audit(*extra):
        return hb(wt, "audit", "--here", "--runtime", "fake", "--rate-limit-wait-min", "0", *extra, env=env)[1]

    def commit(path, text):
        write(wt / path, text)
        git(wt, "add", path)
        git(wt, "commit", "-qm", f"touch {path}", "--", path)

    def walked(au):
        return sorted(tuple(w["states"]) for w in au.get("walks") or [] if "carried_from" not in w)
    # a new tip, or FC3's seat is kept: a reader's report stands for the tip it read
    commit("docs/start.md", "carry starts here\n")
    au = audit()
    check("carry: a group last walked BROKEN or unbuilt walks again, measured",
          walked(au) == [("no-door-state",), ("one-open-draft",), ("two-drafts",)]
          and all(w.get("exercised") == 1 for w in au["walks"] if w["states"] != ["no-door-state"]), str(au.get("walks"))[:400])
    au = audit("--full")
    check("carry: --full walks every group and carries none", (au.get("carry") or {}).get("carried") == 0
          and all(w.get("why_walked") == "--full" for w in au.get("walks") or []), str(au.get("carry")))
    commit("docs/note.md", "a note\n")
    au = audit()
    rows = {r["item"]: r for r in au.get("rows") or []}
    plan = au.get("carry") or {}
    carried = [r for r in rows.values() if r.get("carried_from")]
    check("carry: of two untouched WORKS groups one is carried, the other walked as the spot check, and it held",
          plan.get("carried") == 1 and (plan.get("spot") or {}).get("outcome") == "held" and carried
          and str(carried[0].get("observed")).startswith("carried from ") and "docs/note.md" in carried[0]["observed"]
          and (plan.get("trust") or {}).get("checked") == 1, str(plan) + str([w.get("why_walked") for w in au.get("walks") or []]))
    commit("src/card.txt", "the card\n")
    au = audit()
    check("carry: a diff touching an exercised file walks every group that ran it",
          (au.get("carry") or {}).get("carried") == 0
          and all("exercised files: src/card.txt" in str(w.get("why_walked")) for w in au.get("walks") or [] if w["states"] != ["no-door-state"]),
          str([w.get("why_walked") for w in au.get("walks") or []]))
    commit("assets/x.css", "a {}\n")
    au = audit()
    check("carry: a diff coverage cannot see carries nothing",
          (au.get("carry") or {}).get("carried") == 0 and any("cannot see: assets/x.css" in str(w.get("why_walked")) for w in au.get("walks") or []),
          str([w.get("why_walked") for w in au.get("walks") or []]))
    says(dict(ok, state="BROKEN", substate="failed"), dict(ok, item="E-02"), dict(ok, item="E-03", state="BROKEN", substate="failed"))
    commit("docs/note.md", "a second note\n")
    au = audit()
    plan = au.get("carry") or {}
    check("carry: a spot check that finds a carried group broken voids every carry, and the rate keeps it",
          (plan.get("spot") or {}).get("outcome") == "broke" and plan.get("carried") == 0
          and any("voided" in str(w.get("why_walked")) for w in au.get("walks") or [])
          and (plan.get("trust") or {}).get("broke") == 1, str(plan))
    from hb.beats import carry
    sees = ["server/*", "!server/migrations/*", "*.md"]
    check("carry: a `!glob` in sees names what the measurement cannot see inside what it can",
          carry.seen_by("server/x.py", sees) and not carry.seen_by("server/migrations/v1.py", sees)
          and carry.seen_by("README.md", sees) and not carry.seen_by("venue/x.py", sees), "")
    check("carry: a group carried MAX_CARRIES audits running walks fresh",
          carry.why_not({"rows": [{"state": "WORKS"}], "exercised": [], "sees": ["*"], "age": carry.MAX_CARRIES}, wt)[0]
          == f"carried {carry.MAX_CARRIES} audits running", "")
    # FC4 lands on FC3's rows: the first script, the two-drafts check failing again, every group walked
    print("drill FC8 - a door that ran out of memory is the host's failure: walked again with the other lanes down")
    says(ok, dict(ok, item="E-02"), dict(ok, item="E-03"))
    once = tmp / "oom-once"
    write(once, "x")
    commit("docs/note.md", "an oom note\n")
    au = hb(wt, "audit", "--here", "--full", "--runtime", "fake", "--rate-limit-wait-min", "0", env=dict(env, OOM_ONCE=str(once)))[1]
    eyes = {r["item"]: r["state"] for r in au.get("rows") or [] if r["item"].startswith("E-")}
    evs = journal(repo, d.get("run_id") or "")
    check("oom: the group whose door hit Errno 12 walks again and measures, never a no-door row",
          not once.exists() and eyes == {"E-01": "WORKS", "E-02": "WORKS", "E-03": "WORKS", "E-04": "UNMEASURED"}, str(eyes))
    began = max(n for n, e in enumerate(evs) if e.get("kind") == "op" and str(e.get("key", "")).startswith("venue-up-audit-"))
    shed = [n for n, e in enumerate(evs) if n > began and e.get("kind") == "op" and e.get("state") == "complete"
            and "venue-down-audit-" in str(e.get("key")) and str(e.get("key")).endswith(("-l1", "-l2"))]
    last_walk = max(n for n, e in enumerate(evs) if e.get("kind") == "audit-walk")
    check("oom: the other lanes' venues come down before it walks again", shed and shed[0] < last_walk, f"{shed} {last_walk}")
    says(*orig)
    commit("docs/note.md", "a third note\n")
    hb(wt, "audit", "--here", "--full", "--runtime", "fake", "--rate-limit-wait-min", "0", env=dict(env, TWO_DRAFTS_HOLDS=""))


def budget_drill(repo, manifest, env, tmp):
    print("drill FC10 - the battery never spends past the signed budget: over it, no case runs; at it, the cases run")
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    model = {k: v for k, v in doc.items() if k not in ("studio", "crops", "states")}
    model.update(states=[], crops=[], rules=[r for r in doc["rules"] if r["id"] in ("R-M1", "R-M2")])
    for slug, budget in (("budget-over", 2), ("budget-at", 3)):
        write(repo / "docs" / "manifests" / f"{slug}.json", json.dumps(dict(model, paid_calls=budget), indent=1))
    git(repo, "add", "docs/manifests")
    git(repo, "commit", "-qm", "two budgeted contracts")
    git(repo, "push", "-q", "origin", "dev")
    calls, runs = {}, {}
    for slug in ("budget-over", "budget-at"):
        rc, opened = hb(repo, "worktree", "open", slug, "--contract", str(repo / "docs" / "manifests" / f"{slug}.json"))
        runs[slug] = opened
        log = tmp / f"{slug}.calls"
        rc, au = hb(Path(opened.get("worktree") or repo), "audit", "--here", "--runtime", "fake", "--rate-limit-wait-min", "0",
                    env=dict(env, BATTERY_LOG=str(log)))
        calls[slug] = (log.read_text(encoding="utf-8").split() if log.exists() else [], {r["item"]: r for r in au.get("rows") or []})
    made, rows = calls["budget-over"]
    check("budget: three golden cases over a budget of two run none, and every model case says why with both numbers",
          made == [] and all(r.get("state") == "UNMEASURED" and "would run 3 golden cases" in str(r.get("observed"))
                             and "paid_calls 2" in str(r.get("observed")) for r in rows.values()) and sorted(rows) == ["M-01", "M-02"],
          str(made) + str({k: v.get("observed") for k, v in rows.items()})[:400])
    made, rows = calls["budget-at"]
    check("budget: three golden cases at a budget of three run, one try each",
          made == ["set-a", "set-limited"] and (rows.get("M-01") or {}).get("state") == "WORKS", str(made) + str(rows)[:300])
    at = runs["budget-at"]
    rc, r = hb(Path(at.get("worktree") or repo), "land", "--shadow", "--found-different", "the card reads no dates; src/card.txt:1",
               "--paid-calls", "40", env=env)
    body = repo / ".context" / "harness" / "runs" / str(at.get("run_id")) / "evidence" / "pr-body.md"
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("budget: the real model tried while building is counted and printed, never held to the golden cases' budget",
          "tried while building: 3" in text and "past the" not in str(r.get("why")), str(r)[:300] + text[:300])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-factory-contract-drill-"))
    repo, studio, log = product(tmp)
    manifest = repo / "docs" / "manifests" / "rich.json"

    print("drill FC1 - intake: the manifest checked, the list opened one line per case, identity in the journal")
    outside = tmp / "rich.json"
    shutil.copy(manifest, outside)
    rc, r = hb(repo, "worktree", "open", "elsewhere", "--contract", str(outside))
    check("intake: a manifest outside docs/manifests is refused, naming where a contract is read",
          rc == 2 and "is not that file" in str(r.get("why")), str(r)[:300])
    broken = json.loads(manifest.read_text(encoding="utf-8"))
    broken["rules"][0]["proof"] = "vibes"
    write(repo / "docs" / "manifests" / "broken.json", json.dumps(broken))
    rc, r = hb(repo, "worktree", "open", "broken", "--contract", str(repo / "docs" / "manifests" / "broken.json"))
    check("intake: a manifest the contract checker refuses opens no worktree, naming its problems",
          rc == 2 and any("R-T1" in p and "proof" in p for p in r.get("problems") or [])
          and not (repo / ".claude" / "worktrees" / "here-broken").exists(), str(r)[:300])
    rc, d = hb(repo, "worktree", "open", "rich-run", "--contract", str(manifest))
    wt = Path(d.get("worktree") or "")
    steps_file = Path(d.get("list") or "")
    check("intake: the receipt names each opening line by its case id, in the manifest's order",
          rc == 0 and [s.split(":")[0] for s in d.get("steps") or []] == CASES, str(d)[:400])
    numbered = [ln for ln in steps_file.read_text(encoding="utf-8").splitlines() if ln[:1].isdigit()] if steps_file.is_file() else []
    check("intake: the list's lines carry the case's words and no id",
          len(numbered) == 9 and not any(i in ln for ln in numbered for i in CASES + ["R-T1", "R-E1", "R-M1"])
          and numbered[0] == "1. when a week is solved twice, then one draft stands for the week", str(numbered)[:400])
    evs = journal(repo, d.get("run_id") or "")
    cases = next((e.get("cases") for e in evs if e.get("kind") == "record" and e.get("cases")), [])
    check("intake: the journal keeps each case's rule and kind as data; a measure case keeps its own kind",
          [(c["case"], c["rule"], c["kind"]) for c in cases][:3] == [("T-01", "R-T1", "test"), ("T-02", "R-T1", "measure"),
                                                                    ("E-01", "R-E1", "eyes")]
          and {c["kind"] for c in cases if c["rule"].startswith("R-M")} == {"model"}, str(cases)[:400])

    print("drill FC2 - studio start: the fresh tree starts from the frozen studio, a moved landing branch merged in")
    _, head = git(wt, "rev-parse", "HEAD")
    _, dev = git(repo, "rev-parse", "origin/dev")
    check("studio: the tree carries the studio commit and the landing branch that moved past it",
          git(wt, "merge-base", "--is-ancestor", studio, "HEAD")[0] == 0 and git(wt, "merge-base", "--is-ancestor", dev, "HEAD")[0] == 0
          and (wt / "src" / "studio.txt").is_file() and d.get("base_sha") == head and head != dev, f"{d.get('base_sha')} {head} {dev}")
    rc, d2 = hb(repo, "worktree", "open", "rich-run", "--contract", str(manifest))
    evs = journal(repo, d.get("run_id") or "")
    check("studio: a second open returns the same tree at the same start and moves nothing",
          rc == 0 and d2.get("reused") is True and d2.get("base_sha") == head
          and sum(1 for e in evs if e.get("kind") == "op" and str(e.get("key")).startswith("studio-base") and e.get("state") == "complete") == 1,
          str(d2)[:300])
    bad = json.loads(manifest.read_text(encoding="utf-8"))
    bad["studio"]["commit"] = "deadbee"
    bad_path = repo / "docs" / "manifests" / "rich-bad.json"
    write(bad_path, json.dumps(bad))
    rc, r = hb(repo, "worktree", "open", "bad-studio", "--contract", str(bad_path))
    check("studio: a studio commit not on the studio branch is refused", rc == 2 and "not on origin/studio/rich" in str(r.get("why")),
          str(r)[:300])
    bad_wt = repo / ".claude" / "worktrees" / "here-bad-studio"
    write(bad_wt / "docs" / "a.md", "# a, edited and not committed\n")
    rc, r = hb(repo, "worktree", "open", "bad-studio", "--contract", str(bad_path))
    check("studio: a reused tree with uncommitted work is refused, never reset",
          rc == 2 and "uncommitted work" in str(r.get("why"))
          and (bad_wt / "docs" / "a.md").read_text(encoding="utf-8") == "# a, edited and not committed\n", str(r)[:300])
    rc, m = hb(repo, "worktree", "open", "moved")
    moved_wt = Path(m.get("worktree") or "")
    write(moved_wt / "docs" / "a.md", "# a, worked on\n")
    git(moved_wt, "commit", "-qam", "work on the tree")
    rc, r = hb(repo, "worktree", "open", "moved", "--contract", str(manifest))
    _, moved_head = git(moved_wt, "log", "-1", "--format=%s")
    check("studio: a reused tree whose work moved past its base is refused, its commit kept",
          rc == 2 and "commits past" in str(r.get("why")) and moved_head == "work on the tree", str(r)[:300])

    print("drill FC1b - the list lives: reorder, drop a case by its id, add a step; the ids follow the words")
    lines = steps_file.read_text(encoding="utf-8").splitlines()
    words = {n: ln.split(". ", 1)[1] for n, ln in enumerate(numbered, 1)}
    write(steps_file, "\n".join(lines[:2] + [f"1. {words[2]}"] + [f"{n - 1}. {words[n]}" for n in range(3, 10)]
                                + ["9. Write the lore.", "", "dropped: T-01; the solver already writes one draft; the owner rules it"]) + "\n")
    write(wt / "docs" / "fix.md", "one draft per week\n")
    git(wt, "add", "docs/fix.md")
    git(wt, "commit", "-qm", "the work", "--", "docs/fix.md")

    print("drill FC5 - review: the manifest is the reviewer's contract, the ask its goal, the list's edits in view")
    script = {"review": {"mode": "ok", "report": {"findings": [
        {"id": "F1", "axis": "spec", "severity": "P1", "class": "broken", "confidence": 8, "status": "open",
         "title": "R-E1 E-02: the card reads no dates", "summary": "the dates are not drawn", "rule": "R-E1",
         "quote": {"file": "docs/fix.md", "line": 1, "text": "one draft per week"}},
        {"id": "F2", "axis": "standards", "severity": "P2", "class": "broken", "confidence": 6, "status": "open",
         "title": "a helper nothing calls", "summary": "dead code", "rule": "delete aggressively",
         "quote": {"file": "docs/fix.md", "line": 1, "text": "one draft per week"}}]}},
        "verify": {"mode": "ok", "report": {"items": [
            {"item": "E-01", "state": "WORKS", "substate": None, "seen": "one draft card", "observed": "one card",
             "situation": "the draft the door opened", "paths_tried": ["happy"], "scenario": None, "capture": None,
             "plan": "plan.md", "tenant_id": "tenant-fake", "evidence": ["plan.md"]},
            {"item": "E-02", "state": "BROKEN", "substate": "failed", "seen": "no dates", "observed": "the card reads no dates",
             "situation": "the draft the door opened", "paths_tried": ["happy"], "scenario": None, "capture": None,
             "plan": "plan.md", "tenant_id": "tenant-fake", "evidence": ["plan.md"]}]}}}
    sp = tmp / "fake-script.json"
    write(sp, json.dumps(script))
    # starts settle at once, so the lanes' venues stand while the fake seats still sit
    env = {"FAKE_SCRIPT": str(sp), "HB_VENUE_STUB": "1", "HB_GH_STUB": str(ROOT / "drills" / "fixture" / "gh_stub.py")}
    rc, rv = hb(wt, "review", "--here", "a manager opens one draft", "--runtime", "fake", "--rate-limit-wait-min", "0", env=env)
    check("review: the receipt says the manifest was the contract", rc == 0 and str(rv.get("contract")).startswith(f"the contract {manifest}"),
          str(rv)[:300])
    check("review: each finding is tied to the rule and case ids its words name, and one naming none is listed",
          (rv.get("named") or {}).get("by_finding") == {"F1": ["E-02", "R-E1"], "F2": []} and rv["named"].get("none") == ["F2"],
          str(rv.get("named")))
    evs = journal(repo, d.get("run_id") or "")
    brief_path = next((e.get("brief") for e in evs if e.get("kind") == "seat" and e.get("seat") == "review" and e.get("brief")), "")
    brief = Path(brief_path).read_text(encoding="utf-8") if brief_path and Path(brief_path).exists() else ""
    check("review: the seat reads the rules as signed, the ask as the goal and the list's edits",
          "Rules, as signed" in brief and "R-M1" in brief and "The assistant opens the draft when asked" in brief
          and "a manager opens one draft" in brief and "Write the lore." in brief
          and "the solver already writes one draft" in brief, brief[:300])

    print("drill FC3 - eyes audit: each case through its rule's door, the check, the crop; every state undone")
    rc, au = hb(wt, "audit", "--here", "--runtime", "fake", "--rate-limit-wait-min", "0", env=env)
    rows = {r.get("item"): r for r in au.get("rows") or []}
    check("audit: the receipt carries one row per eyes and model case on the list, in the list's order",
          rc == 0 and list(rows) == ["E-01", "E-02", "E-03", "E-04", "M-01", "M-02", "M-03"], str(au)[:400])
    check("audit: the cases of one state ride one seat, each with its own verdict",
          (rows.get("E-01") or {}).get("state") == "WORKS" and (rows.get("E-02") or {}).get("state") == "BROKEN", str(rows)[:300])
    check("audit: a state whose check does not hold after its door is UNMEASURED with the reason, never driven",
          (rows.get("E-03") or {}).get("state") == "UNMEASURED" and "did not hold after its door" in str(rows["E-03"].get("observed")),
          str(rows.get("E-03")))
    check("audit: a case whose state has no door is UNMEASURED with the reason",
          (rows.get("E-04") or {}).get("state") == "UNMEASURED" and "not in the venue's states catalog" in str(rows["E-04"].get("observed")),
          str(rows.get("E-04")))
    walked = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    per_state = {st: [w.split()[0] for w in walked if w.endswith(" " + st)] for st in ("one-open-draft", "two-drafts")}
    check("audit: each state is built, checked, then undone, and the venue ends restored",
          per_state == {"one-open-draft": ["build", "check", "undo"], "two-drafts": ["build", "check", "undo"]}
          and len(walked) == 6 and au.get("restored") is True, str(walked))
    check("audit: groups walk side by side, each lane on its own venue",
          len({w.get("lane") for w in au.get("walks") or []}) >= 2
          and any(str(e.get("key", "")).endswith("-l1") and e.get("state") == "complete" for e in journal(repo, d.get("run_id") or "")),
          str([(w.get("states"), w.get("lane")) for w in au.get("walks") or []]))
    evs = journal(repo, d.get("run_id") or "")
    verify_briefs = [Path(e["brief"]).read_text(encoding="utf-8") for e in evs
                     if e.get("kind") == "seat" and e.get("seat") == "verify" and e.get("brief") and Path(e["brief"]).exists()]
    check("audit: one seat sat, handed the rule's crop and words and the cases its doors built, nothing else",
          len(verify_briefs) == 1 and "design/rich/crops/draft-card.png" in verify_briefs[0] and "E-02" in verify_briefs[0]
          and "E-03" not in verify_briefs[0] and "the open draft reads as one card" in verify_briefs[0], str(len(verify_briefs)))
    check("audit: every case's row has its own receipt on disk",
          all(Path(r.get("receipt_path") or "").is_file() for r in rows.values()), str([r.get("receipt_path") for r in rows.values()])[:300])

    print("drill FC6 - model cases: the battery's number, or UNMEASURED naming why; never a verdict from prose")
    m1, m2, m3 = rows.get("M-01") or {}, rows.get("M-02") or {}, rows.get("M-03") or {}
    check("battery: a model case takes its rule's pass^k from the battery over the golden ids it cites",
          m1.get("state") == "WORKS" and (m1.get("battery") or {}).get("pass_k") == 1.0
          and (m1.get("battery") or {}).get("case_ids") == ["g-1", "g-2"], str(m1)[:300])
    check("battery: a rate-limited runner is UNMEASURED battery-runner with the reason",
          m2.get("state") == "UNMEASURED" and m2.get("substate") == "battery-runner" and "rate limited" in str(m2.get("observed")), str(m2)[:300])
    check("battery: a model rule with no case set is UNMEASURED no-battery", m3.get("state") == "UNMEASURED"
          and m3.get("substate") == "no-battery", str(m3)[:300])
    receipt = tmp / "receipt.log"
    write(receipt, "TRUE_EXIT=0\n")
    rc, r = hb(wt, "land", "--shadow", "--item", "M-01", "BROKEN", str(receipt), "--item", "E-01", "WORKS", str(receipt), env=env)
    check("battery and doors: the session cannot close a model or eyes case WORKS or BROKEN",
          rc == 2 and any("M-01" in x and "the battery" in x for x in r.get("refused") or [])
          and any("E-01" in x and "its doors" in x for x in r.get("refused") or []), str(r)[:400])

    print("drill FC9 - the hand-back: what the audit did not cover, and a landing that says what it found and spent")
    check("hand-back: the audit names what it did not cover and which cases the builder wrote",
          au.get("builder_cases") == [] and any(x.startswith("E-04: ") for x in au.get("not_covered") or [])
          and "1 test or measure cases: the audit drives eyes and model cases" in " | ".join(au.get("not_covered") or []),
          str(au.get("not_covered"))[:400])
    rc, r = hb(wt, "land", env=env)
    check("hand-back: no changelog, no found-different list, no paid-call count and no open step refuse anything",
          rc == 0 and r.get("verdict") != "refused", str(r)[:300])
    rc, r = hb(wt, "land", "--shadow", "--found-different", "nothing", env=env)
    text = (repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "pr-body.md").read_text(encoding="utf-8")
    check("hand-back: given nothing, the PR body prints the run's own record and says the count was not reported",
          "- from the run's record: review finding F1 (P1) not fixed" in text and "- tried while building: not reported" in text
          and "- nothing" not in text, text[:900])
    rc, r = hb(wt, "land", "--shadow", "--found-different", "the card has two readers, not one; src/card.txt:1",
               "--paid-calls", "3", env=env)
    body = (repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "pr-body.md")
    text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("hand-back: the PR body prints the finds beside the run's own record, the two paid counts, each rule's proof "
          "and what was not covered",
          "## Found different from the sitting\n\n- the card has two readers, not one; src/card.txt:1" in text
          and "- from the run's record: review finding F1 (P1) not fixed: R-E1 E-02: the card reads no dates" in text
          and "- run by the battery: 2 (measured)" in text and "- tried while building: 1 (self-reported, unmeasured)" in text
          and "- the golden-case budget signed: none" in text
          and "- R-T1, proof test: 2 cases, 2 the owner's and 0 the builder's; " in text and "## Not covered\n\n- " in text
          and "Tried the real model by hand" not in text, text[:900])
    rc, clean = hb(repo, "worktree", "open", "clean-run", "--contract", str(manifest), "--no-venue")
    rc, r = hb(Path(clean.get("worktree") or repo), "land", "--found-different", "nothing", "--paid-calls", "0",
               "--changelog", "Nothing new.", env=env)
    check("hand-back: a run whose steps nothing measured, with nothing else owed, lands",
          rc == 0 and r.get("verdict") != "refused" and (r.get("receipts") or {}).get("WORKS") == 0, str(r)[:400])

    carry_drill(repo, wt, d, sp, script, env, tmp)

    print("drill FC4 - landing: one ledger row per case through the shared booking, once")
    measure = tmp / "solve-time.log"
    write(measure, "solve_time_s=1.2 work_units=4000\nTRUE_EXIT=0\n")
    write(wt / "CHANGELOG.md", "# Changelog\n\n## Unreleased: Older\n\n- An older line.\n")
    changelog_before = (wt / "CHANGELOG.md").read_bytes()
    receipt.touch()  # measured again at the tip the carry-over moved
    # the carry-over committed src/card.txt after the review read, a file the readers never had
    rc, ld = hb(wt, "land", "--item", "T-02", "WORKS", str(measure), "--item", "B9", "WORKS", str(receipt),
                "--changelog", "Drafts staff to one usual.", "--found-different", "the card reads no dates; review F1", "--paid-calls", "2", env=env)
    unread = (repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "pr-body.md").read_text(encoding="utf-8")
    check("land: a file committed after the review that it never read voids nothing, and the PR body prints it unread",
          not any("the last review" in g for g in ld.get("gaps") or [])
          and "## Unread by any reviewer" in unread and "src/card.txt" in unread.split("## Unread by any reviewer", 1)[-1],
          str(ld)[:400])
    rc, _rr = hb(wt, "review", "--here", "Drafts staff to one usual.", "--runtime", "fake", "--rate-limit-wait-min", "0", env=env)
    rc, ld = hb(wt, "land", "--item", "T-02", "WORKS", str(measure), "--item", "B9", "WORKS", str(receipt),
                "--changelog", "Drafts staff to one usual.", "--found-different", "the card reads no dates; review F1", "--paid-calls", "2", env=env)
    check("land: every line closed by the session or the audit, the dropped case named, it lands",
          rc == 0 and ld.get("gaps") == [] and ld.get("receipts") == {"WORKS": 3, "BROKEN": 1, "DIVERGED": 0, "UNMEASURED": 5},
          str(ld)[:400])
    ledger = repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "ledger.jsonl"
    booked = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()] if ledger.exists() else []
    by = {b["item"]: b for b in booked}
    check("land: each case of the manifest is a row under its own id; the session's own step is not",
          sorted(by) == ["E-01", "E-02", "E-03", "E-04", "M-01", "M-02", "M-03", "T-01", "T-02"] and len(booked) == 9, str(sorted(by)))
    check("land: rows carry the close's state, the rule's rev and the contract's slug",
          (by.get("T-02") or {}).get("state") == "WORKS" and by["T-02"].get("rev") == 2 and by["T-02"].get("slug") == "rich"
          and (by.get("E-02") or {}).get("state") == "BROKEN" and (by.get("M-02") or {}).get("substate") == "battery-runner"
          and "dropped from the run's list: the solver already writes one draft" in str((by.get("T-01") or {}).get("observed")),
          str({k: (v.get("state"), v.get("rev"), v.get("substate")) for k, v in by.items()}))
    check("land: a golden case tried once is never tried again by a later audit; its row names the one try",
          (by.get("M-01") or {}).get("state") == "UNMEASURED" and "g-1 tried once at" in str(by["M-01"].get("observed"))
          and "a golden case is one try in a run" in str(by["M-01"].get("observed")) and not ld.get("ledger_refused"),
          str(by.get("M-01"))[:300])
    _, subject = git(wt, "log", "--format=%s %cn")
    check("land: the rows ride the run's record, and the landing commits nothing to the branch",
          "ledger:" not in subject and not (wt / "docs" / "ledger").exists(), subject[:300])
    evs = journal(repo, d.get("run_id") or "")
    booked_before = sum(1 for e in evs if e.get("kind") == "op" and str(e.get("key")).startswith("ledger-cases-") and e.get("state") == "complete")
    rc, ld2 = hb(wt, "land", env=env)
    body = (repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "pr-body.md")
    body_text = body.read_text(encoding="utf-8") if body.exists() else ""
    check("land: a second landing keeps the changelog lines in the PR body's block, once, and never edits the file",
          rc == 0 and "## Changelog\n\n- Drafts staff to one usual.\n\n" in body_text
          and (wt / "CHANGELOG.md").read_bytes() == changelog_before, body_text[:600])
    again = [x for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()]
    evs = journal(repo, d.get("run_id") or "")
    check("land: a second landing on the same closes books nothing again",
          rc == 0 and len(again) == 9 and sum(1 for e in evs if e.get("kind") == "op" and str(e.get("key")).startswith("ledger-cases-") and e.get("state") == "complete") == booked_before,
          f"{len(again)} rows; {[(str(e.get('key')), e.get('state')) for e in evs if e.get('kind') == 'op' and str(e.get('key')).startswith('ledger-cases-')]}")
    check("land: the PR body prints the list by case id and the dropped case with its reason",
          "| T-02 |" in body_text and "| E-03 |" in body_text and "| B9 | Write the lore. | WORKS |" in body_text
          and "- dropped: T-01; the solver already writes one draft" in body_text, body_text[:600])

    print("drill FC5 - a landing that closes again at the same tip books nothing more")
    # no landing moves the tip, so closes taken again at it are the rows already booked
    rc, ld3 = hb(wt, "land", "--item", "T-02", "WORKS", str(measure), "--item", "B9", "WORKS", str(receipt), env=env)
    rows3 = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()] if ledger.exists() else []
    evs = journal(repo, d.get("run_id") or "")
    check("resume: the record's ledger still holds one row per case, and nothing was booked again",
          rc == 0 and len(rows3) == 9 and sorted(r["item"] for r in rows3) == sorted(by)
          and sum(1 for e in evs if e.get("kind") == "op" and str(e.get("key")).startswith("ledger-cases-") and e.get("state") == "complete") == booked_before,
          f"{len(rows3)} rows; {[(str(e.get('key')), e.get('state')) for e in evs if e.get('kind') == 'op' and str(e.get('key')).startswith('ledger-cases-')]}")

    budget_drill(repo, manifest, env, tmp)

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
