#!/usr/bin/env python
"""Drill of the contract bundle: a sitting hands a factory one thing, the contract and the pictures it
cites, and it rides the run's own PR. A sitting's check names a picture that is nowhere and the card names
the rules by eyes that cite none (B1). An open on a draft the checkout never committed carries the contract
and its pictures into the worktree as the run's first commit, names the picture that is nowhere, and leaves
no draft behind in the checkout (B2). A second open returns the same worktree (B3). A case whose rule cites
a picture the worktree lacks reads UNMEASURED and is never driven (B4). A change to what the owner signed is
refused, and taken with the owner's ruling, which prints in the PR and under the run's own measures (B5). Run:

    python drills/beats/contract_rides_the_run.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))
from fixture.common import FAIL, HB, PASS, check, journal, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CARD = "docs/manifests/looks/crops/card.png"
GONE = "docs/manifests/looks/crops/drawer.png"


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=d@d", "-c", "user.name=d", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout.strip()


def hb(cwd, *args):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd), encoding="utf-8",
                       errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-600:], "_err": p.stderr[-600:]}, p.stdout


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-bundle-drill-"))
    try:
        repo = make_repo(tmp)
        (repo / CARD).parent.mkdir(parents=True)
        (repo / CARD).write_bytes(b"\x89PNG the card")
        rule = lambda rid, says, case, **more: dict(
            {"id": rid, "rev": 1, "says": says, "proof": "eyes", "states": ["all"],
             "cases": [{"id": case, "by": "owner", "when": f"the {case} screen is open", "then": says}]}, **more)
        manifest = repo / "docs" / "manifests" / "looks.json"
        manifest.write_text(json.dumps({
            "schema": "contract/v2", "rulings": ["1 (the sitting's notes): 'the card is quiet'"],
            "crops": [{"id": "card", "path": CARD, "sha256": hashlib.sha256((repo / CARD).read_bytes()).hexdigest()},
                      {"id": "drawer", "path": GONE}],
            "rules": [rule("R-1", "The card shows one total.", "C-1", crop="card"),
                      rule("R-2", "The drawer opens from the right.", "C-2", crop="drawer"),
                      rule("R-3", "The empty state says so in words.", "C-3")]}, indent=1), encoding="utf-8")

        print("drill B1 - a sitting's check names a picture that is nowhere, and the card names the rules with none")
        rc, d, text = hb(repo, "contract", "card", "looks")
        check("check: the picture that is nowhere is a problem the sitting fixes before it signs",
              rc == 1 and any(GONE in p for p in d.get("problems") or []) and not any(CARD in p for p in d.get("problems") or []),
              str(d.get("problems")))
        check("card: the rule by eyes that cites no picture is named for the owner's yes",
              "1 rules proven by eyes cite no picture" in text and "R-3" in text.split("cite no picture")[1].split("\n")[0]
              and d.get("eyes_without_picture") == ["R-3"], text[:500])

        print("drill B2 - an open on a draft carries the contract and its pictures into the worktree, as the run's first commit")
        rc, d, _ = hb(repo, "worktree", "open", "looks", "--contract", "docs/manifests/looks.json", "--no-venue")
        wt = Path(d.get("worktree") or tmp)
        check("open: the run opens, and says what it carried and which picture is nowhere",
              rc == 0 and d.get("verdict") == "open" and sorted(d.get("carried") or []) == sorted(["docs/manifests/looks.json", CARD])
              and d.get("pictures_missing") == [GONE], str(d)[:600])
        subject = git(wt, "log", "-1", "--format=%s")
        ridden = git(wt, "diff", "--name-only", d.get("base_sha") or "HEAD", "HEAD").splitlines()
        check("open: the bundle is one commit on the run's branch, inside the diff its PR carries",
              subject.startswith("docs(contract): the signed contract looks") and sorted(ridden) == sorted(["docs/manifests/looks.json", CARD])
              and not git(wt, "status", "--porcelain", "--untracked-files=no"), f"{subject} | {ridden}")
        check("open: the draft the checkout never committed is gone from it",
              not manifest.exists() and not (repo / CARD).exists(), git(repo, "status", "--porcelain"))

        print("drill B3 - a second open of the slug returns the same worktree")
        rc, again, _ = hb(repo, "worktree", "open", "looks", "--contract", "docs/manifests/looks.json", "--no-venue")
        check("again: the same worktree, taken once", rc == 0 and again.get("worktree") == d.get("worktree")
              and git(wt, "rev-list", "--count", f"{d.get('base_sha')}..HEAD") == "1", str(again)[:300])

        print("drill B4 - a case whose rule cites a picture the worktree lacks reads UNMEASURED, and is never driven")
        from hb.beats import case_audit
        rules_ = {"R-1": {"crop": CARD}, "R-2": {"crop": GONE}, "R-3": {"crop": None}}
        eyes = [{"item": "C-1", "rule": "R-1"}, {"item": "C-2", "rule": "R-2"}, {"item": "C-3", "rule": "R-3"}]
        rows, rest = case_audit.no_picture(eyes, rules_, wt)
        check("picture: only the case with no picture to open is UNMEASURED, naming the file",
              [r["item"] for r in rows] == ["C-2"] and rows[0]["state"] == "UNMEASURED" and GONE in rows[0]["observed"]
              and [it["item"] for it in rest] == ["C-1", "C-3"], str(rows))

        print("drill B5 - what the owner signed moves only with their ruling, which the PR prints")
        doc = json.loads((wt / "docs" / "manifests" / "looks.json").read_text(encoding="utf-8"))
        doc["rules"][0]["says"] = "The card shows one total, to one decimal."
        (wt / "docs" / "manifests" / "looks.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        rc, refused, _ = hb(wt, "amend", "--why", "the total reads to one decimal")
        check("amend: a change to a rule's words is refused, and the refusal names the way with a ruling",
              rc == 2 and refused.get("verdict") == "refused" and "--ruled" in str(refused.get("next")), str(refused)[:400])
        rc, taken, _ = hb(wt, "amend", "--why", "the total reads to one decimal",
                          "--ruled", "the owner, in the thread: one decimal everywhere")
        check("amend: with the owner's ruling the change is taken", rc == 0 and taken.get("verdict") == "amended", str(taken)[:400])
        git(wt, "commit", "-qam", "the contract as ruled")
        rc, landed, _ = hb(wt, "land", "--shadow", "--changelog", "The card shows one total.")
        facts = json.loads((repo / ".context" / "harness" / "runs" / "here-looks" / "phase.json").read_text(encoding="utf-8"))
        body = (repo / ".context" / "harness" / "runs" / "here-looks" / "evidence" / "pr-body.md").read_text(encoding="utf-8")
        check("amend: the ruling prints in the PR and under the run's own measures, which hold a granted merge",
              "one decimal everywhere" in body and any("signed part moved" in m for m in facts.get("measures") or []),
              str(facts.get("measures")))
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f[:900])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
