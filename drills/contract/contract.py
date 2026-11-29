#!/usr/bin/env python
"""Drills for hb.contract: the contract file a factory run takes, its checker and its card.

Offline: the contract and its crop are written into a temp tree.
Run: python drills/contract/contract.py
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
FIXTURE = ROOT / "drills" / "fixture"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT / "drills"))

PASS, FAIL = [], []


# the interpreter the drill runs under, forward slashes as a command string is written
PY = sys.executable.replace(chr(92), '/')

def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(f"{name}{(': ' + detail) if detail and not cond else ''}")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def make_tree(tmp):
    root = tmp / "repo"
    write(root / "design" / "t" / "mock.html", "<html>mock</html>\n")
    # the engine reads every path from the product's config, so the tree is a repo that carries one
    import subprocess
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    write_config(root)
    os.chdir(root)
    return root


PATHS = {"manifest_dir": "docs/manifests", "ledger_file": "docs/ledger/delivery.jsonl",
         "worktrees_dir": ".claude/worktrees", "changelog_file": "CHANGELOG.md"}


def write_config(root, venue=None):
    """The harness config the drill tree carries; `venue` is its venue block, none by default."""
    import json
    cfg = {"repo": "drill/drill", "state_dir": ".context/harness", "paths": PATHS}
    if venue:
        cfg["venue"] = venue
    write(root / ".claude" / "harness-config.json", json.dumps(cfg))


def venue_block(states_path):
    """A venue block whose commands are python one-liners: it declares `states` and names the catalog."""
    say = lambda text: f'{PY} -c "print(\'{text}\')"'
    return {"capabilities": say('["states"]'), "up": say("ok"), "down": say("ok"),
            "state_build": say("ok"), "state_check": say("ok"), "state_undo": say("ok"), "states": states_path}


def main():
    from hb.contract import contract as C
    tmp = Path(tempfile.mkdtemp(prefix="hb-contract-drill-"))
    root = make_tree(tmp)

    # 1. three proofs: each item is proven by eyes, on the model, or by the builder's test
    from hb.contract.manifest import proof_of
    from hb.contract import policy
    check("proofs: a model-held item is proven on the model; a declared proof wins",
          proof_of({"kind": "chat-verb", "held_by": "model"}) == "model"
          and proof_of({"kind": "api", "proof": "eyes"}) == "eyes"
          and proof_of({"kind": "screen", "drivable": False}) == "test")

    # 2. a contract of rules with states: the owner signs rules, the lines are their cases
    import json as _json
    from hb.contract import rules as R
    from hb.contract.manifest import _manifest_read
    doc = {"schema": "contract/v2", "rulings": ["the provider decides worked hours"],
           "states": [{"id": "sales-only", "says": "the provider for sales only", "steps": ["connect the provider with the sales scopes"]}],
           "crops": [{"id": "drawer", "path": "design/t/mock.html", "sha256": sha(root / "design" / "t" / "mock.html")}],
           "rules": [{"id": "R-CB-7", "rev": 2, "says": "The same week shows the same hours on every screen.",
                      "proof": "test", "states": ["all"], "crop": None,
                      "cases": [{"id": "CB-08", "when": "the week is read on Home and Schedule", "then": "the hours are the same number"}]},
                     {"id": "R-RL-1", "rev": 1, "says": "Role editing opens in a drawer from the right.",
                      "proof": "eyes", "states": ["sales-only"], "crop": "drawer",
                      "cases": [{"id": "RL-01", "when": "a user opens a role", "then": "its editor is in a right drawer"}]}]}
    write(root / "docs" / "manifests" / "r.json", _json.dumps(doc))
    check("rules: a well formed file is signable", R.check(doc, root) == [], str(R.check(doc, root)))
    c11 = C.whole("r", root)
    got = {it["item"]: it for it in c11["items"]}
    check("rules: each rule is one item carrying its proof, states, cases and crop",
          not c11["problems"] and got.get("R-CB-7", {}).get("proof") == "test" and got["R-CB-7"]["rev"] == 2
          and got.get("R-RL-1", {}).get("crop") == "design/t/mock.html" and got["R-RL-1"]["states"] == ["sales-only"]
          and got["R-RL-1"]["cases"][0]["id"] == "RL-01" and "the provider for sales only" in got["R-RL-1"]["when"],
          str(c11)[:500])
    check("rules: the states the rules name ride the contract for the tester", [x["id"] for x in c11.get("states") or []] == ["sales-only"],
          str(c11.get("states")))
    older, err = _manifest_read("r", root)
    check("rules: the ledger's reader sees the same rules as items", not err and [i["id"] for i in older["items"]] == ["R-CB-7", "R-RL-1"], str(err))
    note = {"tests": [{"path": "tests/test_hours.py", "pins": "R-CB-7: the same hours"}]}
    rows = policy.proven_by_test(c11["items"], note)
    check("proofs: a test item the note pins is WORKS by test; one it does not pin is left to the drive",
          [(r["item"], r["state"], r["by"]) for r in rows] == [("R-CB-7", "WORKS", "test")], str(rows))
    bad = _json.loads(_json.dumps(doc))
    bad["rules"] += [dict(bad["rules"][0], id=f"R-X-{n}", cases=[]) for n in range(10)]
    check("rules: a rule signs with no case; its coverage is the builder's, and the landing asks for it",
          not any("R-X-0" in x for x in R.check(bad, root)), str(R.check(bad, root))[:300])
    walled = _json.loads(_json.dumps(doc))
    walled["paid_calls"] = 40
    walled["rules"][0].update(wall=True)
    walled["rules"][0]["cases"][0]["by"] = "owner"
    walled["rules"][0]["cases"].append({"id": "CB-09", "when": "a week has no hours", "then": "both read zero", "by": "builder"})
    check("hand-off: a wall proven by a test, an owner's example, a builder's case and a budget sign",
          R.check(walled, root) == [], str(R.check(walled, root)))
    walled["rules"][1].update(wall=True)
    walled["rules"][0]["cases"][1]["by"] = "session"
    walled["paid_calls"] = "lots"
    said = " | ".join(R.check(walled, root))
    check("hand-off: a wall held by eyes, a case by anyone else, and a budget that is not a count are refused",
          "R-RL-1: a wall is held by a check in code" in said and "`by` is 'session'" in said and "`paid_calls` is 'lots'" in said,
          said[:400])
    check("hand-off: `wall: 0` and `wall: 1` are refused; a wall is exactly true or false",
          all(any(f"`wall` is {v!r}" in x for x in R.check(dict(doc, rules=[dict(doc["rules"][0], wall=v)]), root)) for v in (0, 1)),
          str([R.check(dict(doc, rules=[dict(doc["rules"][0], wall=v)]), root) for v in (0, 1)])[:300])
    walled["rules"][1].pop("wall")
    walled["rules"][0]["cases"][1]["by"] = "builder"
    signed = R.signed(walled)
    walled["rules"][0]["cases"][1]["then"] = "both read zero hours"
    check("hand-off: the signed part moves with an owner's example, never with a builder's case",
          R.signed(walled) == signed and signed["rules"]["R-CB-7"]["cases"] == [walled["rules"][0]["cases"][0]]
          and signed["rules"]["R-CB-7"]["wall"] is True and signed["paid_calls"] == "lots", str(signed)[:300])
    from hb.beats.here import _signed_moves
    base = _json.loads(_json.dumps(walled))
    base["paid_calls"] = 40
    base["rules"][1].update(proof="model", pass_rate="4/5")
    moves = {}
    for name, change in (("says", lambda r: r.update(says="other words")), ("wall", lambda r: r.update(wall=False)),
                         ("crop", lambda r: r.update(crop="other")), ("states", lambda r: r.update(states=["sales-only"])),
                         ("owner case", lambda r: r["cases"][0].update(then="another then")),
                         ("proof away from test", lambda r: r.update(proof="eyes"))):
        moved = _json.loads(_json.dumps(base))
        change(moved["rules"][0])
        moves[name] = _signed_moves(base, moved)
    check("hand-off: a model rule's bar lowered, raised or removed is a signed change",
          all(_signed_moves(base, dict(base, rules=[base["rules"][0], dict(base["rules"][1], pass_rate=bar)])) == ["R-RL-1"]
              for bar in ("1/2", "2/2", None)), "")
    budget = dict(_json.loads(_json.dumps(base)), paid_calls=41)
    to_test = _json.loads(_json.dumps(base))
    to_test["rules"][1]["proof"] = "test"
    builders = _json.loads(_json.dumps(base))
    builders["rules"][0]["cases"][1]["then"] = "a builder's rewording"
    builders["rules"][0]["doors"] = ["sales"]
    check("hand-off: each signed field moved is named for the amend's refusal; the budget too",
          all(v == ["R-CB-7"] for v in moves.values()) and _signed_moves(base, budget) == ["paid_calls"], str(moves))
    check("hand-off: a proof moved to test, a builder's case and the doors are the builder's to change",
          _signed_moves(base, to_test) == [] and _signed_moves(base, builders) == [], "")
    one_more = _json.loads(_json.dumps(base))
    one_more["rules"][1]["states"] = one_more["rules"][1]["states"] + ["another-setup"]
    one_fewer = _json.loads(_json.dumps(one_more))
    one_fewer["rules"][1]["states"] = ["another-setup"]
    check("hand-off: a state added to a rule is the builder's to add; a signed state taken away is a signed change",
          _signed_moves(base, one_more) == [] and _signed_moves(one_more, one_fewer) == ["R-RL-1"],
          str((_signed_moves(base, one_more), _signed_moves(one_more, one_fewer))))
    shapes = _json.loads((ROOT / "drills" / "fixture" / "contract_shapes.json").read_text(encoding="utf-8"))
    check("hand-off: a wall held in part outside the build, a rule ruled not a wall, and a rule with no case all sign",
          R.check(shapes, root) == [] and [r.get("wall", False) for r in shapes["rules"]] == [True, False, False, False]
          and not shapes["rules"][3]["cases"], str(R.check(shapes, root)))
    walled["_path"] = str(root / "docs" / "manifests" / "w.json")
    card = R.card(walled)
    check("hand-off: the card names the walls, the owner's examples apart from the builder's cases, and the budget",
          "(wall)" in card and "| CB-08 | 1 |" in card and "The golden battery may run lots paid real-model calls." in card and "by hand" not in card, card[:600])
    bad["rules"][1]["states"] = ["nowhere"]
    bad["rules"][0]["proof"] = "vibes"
    said = " | ".join(R.check(bad, root))
    check("rules: an unknown state and an unknown proof are each refused",
          "'nowhere' is not in `states`" in said and "'vibes'" in said, said[:400])
    moved = _json.loads(_json.dumps(doc))
    moved["crops"][0]["sha256"] = "0" * 64
    check("rules: a crop that changed since it was pinned is refused", any("changed since it was pinned" in x for x in R.crop_problems(moved, root)))
    card = R.card(dict(doc, _path=str(root / "docs" / "manifests" / "r.json")))
    check("card: the rules by proof kind with their states, the proof split counted",
          card.startswith("# r: the filing card") and "2 rules: 1 by eyes, 0 by model, 1 by test; walls: 0." in card
          and card.index("## Proven by eyes") < card.index("| R-RL-1 | Role editing opens in a drawer from the right. | sales-only | RL-01 | 0 |")
          < card.index("## Proven by test") < card.index("| R-CB-7 |") and "## Proven by model" not in card, card[:400])

    # 3. the studio a factory run starts from, and the venue doors each eyes or model rule wears
    check("studio: a studio branch and a 7 to 40 hex commit are accepted",
          R.check(dict(doc, studio={"branch": "studio/roles", "commit": "a1b2c3d"}), root) == [])
    said = " | ".join(R.check(dict(doc, studio={"branch": "roles", "commit": "xyz"}), root))
    check("studio: a branch outside studio/ and a commit that is no sha are each refused",
          "is not studio/<slug>" in said and "7 to 40 hex" in said, said[:300])
    from hb.contract import doors as D
    import contextlib
    import io
    doored = _json.loads(_json.dumps(doc))
    doored["rules"][1]["doors"] = ["sales", "brief"]
    said = " | ".join(R.check(doored, root))
    check("catalog: with no venue.states a rule that names doors is refused, naming where doors are kept",
          "names no states catalog (venue.states)" in said, said[:300])
    # the product's states catalog, named under venue.states, is the one list of doors
    catalog = root / "venue" / "states.json"
    write_config(root, venue_block("venue/states.json"))
    write(catalog, _json.dumps({"schema": "venue-states/v1", "doors": [
        {"id": "sales", "kind": "face"}, {"id": "brief", "kind": "verb", "run": "python tools/venue.py brief --name {name}"}]}))
    known, why = D.vocabulary()
    check("catalog: the vocabulary is the catalog's doors, a verb the engine never listed among them",
          why is None and known == ["sales", "brief"], f"{known} {why}")
    doored["rules"][1]["doors"] = ["sales", "brief"]
    check("catalog: a door in the catalog is accepted", R.check(doored, root) == [], str(R.check(doored, root)))
    doored["rules"][1]["doors"] = ["sales", "org --bare"]
    said = " | ".join(R.check(doored, root))
    check("catalog: a door not in the catalog is refused, naming what it holds and where a door is added",
          "R-RL-1: door 'org --bare' is not a venue door; the venue knows: sales, brief; "
          "a door is added to venue/states.json with the work that builds it" in said, said[:400])
    write(catalog, "{not json")
    heard = io.StringIO()
    refused = False
    with contextlib.redirect_stdout(heard):
        try:
            R.check(doored, root)
        except SystemExit as ex:
            refused = ex.code == 2
    check("catalog: a catalog that cannot be read is a refusal naming venue.states, never a silent empty list",
          refused and "venue.states names venue/states.json and it cannot be read" in heard.getvalue(), heard.getvalue()[:300])
    write(catalog, _json.dumps({"doors": []}))
    check("catalog: a catalog naming no doors is a problem", "names no doors" in " | ".join(R.check(doored, root)))
    write(catalog, _json.dumps({"schema": "venue-states/v1", "doors": [
        {"id": "sales", "kind": "face"}, {"id": "failing-labor", "kind": "face"}]}))
    required = dict(_json.loads(_json.dumps(doc)), doors_required=True)
    said = " | ".join(R.check(required, root))
    check("doors: with doors_required an eyes rule with no doors is refused; a test rule needs none",
          "R-RL-1: proof eyes names no `doors`" in said and "R-CB-7" not in said, said[:300])
    check("doors: without the flag an older file with no doors is unaffected", R.check(doc, root) == [])
    write(root / "docs" / "manifests" / "r.json", _json.dumps(dict(required, studio={"branch": "studio/r", "commit": "a1b2c3d4"})))
    c12 = C.whole("r", root)
    check("doors: the contract stops on the missing door, naming the rule",
          any("R-RL-1" in p and "doors" in p for p in c12["problems"]), str(c12["problems"])[:300])
    required["rules"][1]["doors"] = ["failing-labor"]
    write(root / "docs" / "manifests" / "r.json", _json.dumps(dict(required, studio={"branch": "studio/r", "commit": "a1b2c3d4"})))
    c13 = C.whole("r", root)
    got = {it["item"]: it for it in c13["items"]}
    check("doors: each item carries its doors and the contract its studio",
          not c13["problems"] and got["R-RL-1"]["doors"] == ["failing-labor"]
          and c13.get("studio") == {"branch": "studio/r", "commit": "a1b2c3d4"},
          str(c13)[:400])
    from hb.runner import seating
    vf = seating.facts_common(dict(c13, goal="g"))
    check("doors: the tester's facts list each item's doors beside the item",
          vf.get("Venue states each item needs, worn before it is driven") == {"R-RL-1": ["failing-labor"]}, str(vf.keys()))

    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
