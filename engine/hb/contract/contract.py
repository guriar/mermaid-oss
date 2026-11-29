"""hb.contract.contract - a contract file as the run's contract.

`whole(slug, root)` reads `docs/manifests/<slug>.json` (hb.contract.rules) and returns every
rule as one item, checked as signable:

  {"items": [{"item": "R-1", "when": "...", "then": "...", "kind": "...", "cases": [...]}],
   "problems": [...], "manifest": "<path>", "manifest_sha256": "...", "states": [...],
   "studio": {...}, "manifest_rulings": [...], "mocks": [...]}

`problems` non-empty means the file cannot run (it does not sign, or a golden id it cites
is not written) and the run stops in one line before any seat starts.
"""
from hb.rig.common import cfg_or_empty
from hb.contract import battery, rules
from hb.contract.manifest import proof_of


def _shape(item_id, when, then, kind=None, raw=None):
    raw = raw or {}
    it = {"item": str(item_id), "when": str(when or "").strip(), "then": str(then or "").strip(),
          "kind": kind or raw.get("kind") or "behaviour",
          "files": raw.get("files") or raw.get("touches") or raw.get("paths") or [],
          "fixture_recipe_id": raw.get("fixture_recipe_id"),
          # filed grey: not drivable on any stand-in, so UNMEASURED by nature never blocks
          "drivable": raw.get("drivable", True) is not False,
          # the words' revision: the ledger books it and a re-drive names the rev it graded
          "rev": raw.get("rev") or 1,
          # the model the item's path runs, from its fixture recipe
          "model": raw.get("model"),
          # who holds the behaviour; a model-held item is graded by its battery (hb.run.battery)
          "held_by": raw.get("held_by"),
          "pass_rate": raw.get("pass_rate"),
          # the golden case set that grades the item, and tries per case when the item names them (hb.run.battery)
          "battery": raw.get("battery"), "k": raw.get("k"),
          # the golden cases the item is proven by, cited by id; under scope new the only ones its battery runs
          "golden": raw.get("golden") or [],
          # the golden cases the run writes, absent at the open and present at the landing
          "golden_owed": raw.get("golden_owed") or [],
          # a rule's cases, the states it holds in, and the one picture it cites (hb.run.rules)
          "cases": raw.get("cases") or [], "states": raw.get("states") or [], "crop": raw.get("crop"),
          # a rule about what must never happen, held by a check in code (hb.contract.rules)
          "wall": bool(raw.get("wall")),
          # the venue doors a tester wears for this item (hb.run.doors)
          "doors": raw.get("doors") or [],
          "mock": raw.get("mock") or raw.get("artifact")}
    it["proof"] = proof_of({**raw, **it})
    return it


def whole(slug, root):
    """Every rule of `docs/manifests/<slug>.json` as a run's contract, with every reason it cannot run."""
    doc, why = rules.read(slug, root)
    if doc is None:
        return {"items": [], "problems": [why or f"no {rules.path_for(slug, root)}"]}
    rows = rules.as_items(doc)
    items = [_shape(r["id"], r["when"], r["then"], r["kind"], r) for r in rows]
    problems = rules.check(doc, root) + battery.unknown_golden_ids(root, cfg_or_empty(), items)
    return {"items": items, "problems": problems, "manifest": doc["_path"],
            "manifest_sha256": doc["_sha256"], "states": rules.states_for(doc, rows),
            "studio": doc.get("studio"), "manifest_rulings": doc.get("rulings") or [],
            "mocks": [r["crop"] for r in rows if r.get("crop")]}
