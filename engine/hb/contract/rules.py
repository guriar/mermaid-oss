"""hb.contract.rules - the contract as rules with states.

A sitting's contract is a data file, `docs/manifests/<slug>.json`, written by an agent and
checked here, never edited by hand:

    {"schema": "contract/v2",
     "rulings": ["..."],                                          # the owner's rulings, his words and where each came from
     "paid_calls": 40,                                            # optional: the paid real-model calls the golden battery may run
     "studio": {"branch": "studio/<slug>", "commit": "<sha>"},   # optional: the frozen screens
     "doors_required": true,                                      # optional: set by the sitting
     "states": [{"id": "one-open-draft", "says": "one draft is open", "steps": ["..."]}],
     "crops":  [{"id": "role-drawer", "path": "docs/manifests/<slug>/crops/role-drawer.png", "sha256": "..."}],
     "rules":  [{"id": "R-CB-7", "rev": 1, "says": "one sentence the owner signs", "wall": false,
                 "proof": "eyes|model|test", "states": ["all"], "crop": null, "doors": ["sales"],
                 "cases": [{"id": "CB-08", "when": "...", "then": "...", "by": "owner|builder"}]}]}

The owner signs rules: one sentence each, the states it must hold in, and how it is
proven. A `wall` is a rule about what must never happen, held by a check in code, so its proof
is `test`. The cases under a rule are what a tester or a test checks, state by state. A case `by:
owner` is a must-pass example the owner picked and signed; `by: builder` is the factory's own
coverage, added and changed through `hb amend`; a case with no `by` was signed before the field
and reads as signed. A rule may sign with no case, and the landing refuses it still without one
(hb.beats.here). `signed(doc)` is the part only a sitting changes. A crop
is a picture of one part of a screen, cited only where the look of that part is the
decision. Its `path` is a file in the product's repository, beside the contract, so the
contract and its pictures travel as one bundle into the run's worktree and its PR; a whole
mock is never a builder's input (the product as it stands is where a build starts). `studio` names the frozen studio commit a factory run starts from; `doors`
are the venue states (hb.contract.doors, read from the product's states catalog) a tester wears
for the rule, required of every eyes and model rule once `doors_required` is set. A file that fails
`check` is a problem a run stops on before any seat. The whole file is the run's unit, so a key
this module does not name (an older file's `wave`, `slices`, a rule's `slice`, a case's `boundary`) is read past,
never refused. A case names `kind: "measure"` when its proof is a number written down rather than its rule's proof.
"""
import hashlib
import json
import re
from pathlib import Path

SCHEMA = "contract/v2"
PROOFS = ("eyes", "model", "test")
EVERY_STATE = "all"
# a case measured by a number written down, not a pass or fail; absent, a case is proven as its rule is
CASE_KINDS = ("measure",)
# who wrote a case: the owner's signed example, or the builder's coverage; absent, signed before the field
AUTHORS = ("owner", "builder")
STUDIO_BRANCH = re.compile(r"studio/[\w.-]+")
STUDIO_COMMIT = re.compile(r"[0-9a-f]{7,40}")


def path_for(slug, root):
    return Path(root) / "docs" / "manifests" / f"{slug}.json"


def read(slug, root):
    """(doc, problem): the parsed file, or why it could not be read. Absent is (None, None)."""
    p = path_for(slug, root)
    if not p.exists():
        return None, None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        return None, f"{p} could not be read as JSON: {ex}"
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return None, f"{p} is not a {SCHEMA} file"
    doc["_path"] = str(p)
    doc["_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return doc, None


def check(doc, root=None):
    """Every reason the file cannot be signed or run, as plain sentences."""
    problems = []
    states = {s.get("id"): s for s in doc.get("states") or [] if isinstance(s, dict)}
    crops = {c.get("id"): c for c in doc.get("crops") or [] if isinstance(c, dict)}
    problems += studio_problems(doc.get("studio"))
    budget = doc.get("paid_calls")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int) or budget < 0):
        problems.append(f"`paid_calls` is {budget!r}; it is the whole number of paid real-model calls the golden battery may run")
    seen_rules, seen_cases = set(), {}
    for n, r in enumerate(doc.get("rules") or []):
        if not isinstance(r, dict) or not str(r.get("id") or "").strip():
            problems.append(f"rules[{n}]: no id")
            continue
        rid = r["id"]
        if rid in seen_rules:
            problems.append(f"{rid}: two rules share this id")
        seen_rules.add(rid)
        if not isinstance(r.get("rev"), int):
            problems.append(f"{rid}: `rev` is not a whole number")
        says = str(r.get("says") or "").strip()
        if not says:
            problems.append(f"{rid}: no `says`")
        if r.get("proof") not in PROOFS:
            problems.append(f"{rid}: `proof` is {r.get('proof')!r}, not one of {PROOFS}; a rule nobody can prove is not filed")
        named = r.get("states") or []
        if not named:
            problems.append(f"{rid}: no `states`; name the states it holds in, or [\"{EVERY_STATE}\"]")
        for s in named:
            if s != EVERY_STATE and s not in states:
                problems.append(f"{rid}: state {s!r} is not in `states`")
        if r.get("proof") == "model":
            cited = [r.get("golden") or [], r.get("golden_owed") or []]
            ids = cited[0] + cited[1] if all(isinstance(g, list) for g in cited) else []
            if not (ids and all(isinstance(g, str) and g.strip() for g in ids)
                    and re.fullmatch(r"\d+/\d+", str(r.get("pass_rate") or ""))):
                problems.append(f"{rid}: proof model needs `golden` (the ids of the golden cases it is proven by) "
                                "or `golden_owed` (the ids of the cases the run writes), and `pass_rate` \"N/M\"")
            if r.get("say"):
                problems.append(f"{rid}: proof model carries `say`; the manager's words live once, in the golden "
                                "file, and the rule cites them by id under `golden`")
        if r.get("crop") and r["crop"] not in crops:
            problems.append(f"{rid}: crop {r['crop']!r} is not in `crops`")
        # isinstance, never `in (True, False)`: 0 and 1 equal False and True and are not a ruling's yes or no
        if "wall" in r and not isinstance(r["wall"], bool):
            problems.append(f"{rid}: `wall` is {r['wall']!r}; it is true or false")
        elif r.get("wall") is True and r.get("proof") != "test":
            problems.append(f"{rid}: a wall is held by a check in code, so its proof is test, not {r.get('proof')!r}")
        for c in r.get("cases") or []:
            cid = (c or {}).get("id")
            if not cid or not str(c.get("when") or "").strip() or not str(c.get("then") or "").strip():
                problems.append(f"{rid}: a case needs an id, a when and a then")
            elif cid in seen_cases:
                problems.append(f"{cid}: a case of both {seen_cases[cid]} and {rid}; a case sits under one rule")
            else:
                seen_cases[cid] = rid
            if "by" in (c or {}) and c["by"] not in AUTHORS:
                problems.append(f"{rid} case {cid}: `by` is {c['by']!r}; a case is by owner (a signed example) or "
                                "by builder (the factory's coverage)")
            if "kind" in (c or {}) and c["kind"] not in CASE_KINDS:
                problems.append(f"{rid} case {cid}: `kind` is {c['kind']!r}; a case's kind is absent (its rule's proof) "
                                f"or one of {', '.join(CASE_KINDS)}")
    from hb.contract import doors
    return problems + doors.check(doc, root)


def crop_problems(doc, root):
    """Each picture the contract cites that cannot be read at `root` (a checkout, or a run's worktree), and why.
    A sitting fixes these before it signs. A run opens without a picture and its audit reads the case
    UNMEASURED, because a picture nobody can open proves nothing about a look."""
    problems = []
    for c in doc.get("crops") or []:
        if not isinstance(c, dict):
            continue
        f = Path(root) / str(c.get("path") or "")
        if not f.is_file():
            problems.append(f"crop {c.get('id')}: {c.get('path')} is not in the repository; a contract's pictures sit beside it")
        elif c.get("sha256") and hashlib.sha256(f.read_bytes()).hexdigest() != c["sha256"]:
            problems.append(f"crop {c.get('id')}: {c.get('path')} changed since it was pinned")
    return problems


def without_picture(doc):
    """The ids of the rules proven by eyes that cite no picture: a tester judges each by its words alone."""
    return [r.get("id") for r in doc.get("rules") or [] if isinstance(r, dict) and r.get("proof") == "eyes" and not r.get("crop")]


def signed(doc):
    """The part of the file only a sitting changes: the rulings, the paid-call budget, and each rule's words,
    wall, crop, states, proof, bar (`pass_rate`) and every case not by the builder. A factory's amendment that moves it is refused
    (hb.beats.here), save a proof moved to `test` and a state added to a rule; the doors and the golden ids a rule
    cites stay the builder's."""
    return {"rulings": doc.get("rulings") or [], "paid_calls": doc.get("paid_calls"),
            "rules": {r.get("id"): {"says": r.get("says"), "wall": r.get("wall"), "crop": r.get("crop"),
                                    "states": r.get("states") or [], "proof": r.get("proof"),
                                    "pass_rate": r.get("pass_rate"),
                                    "cases": [c for c in r.get("cases") or [] if (c or {}).get("by") != "builder"]}
                      for r in doc.get("rules") or [] if isinstance(r, dict)}}


def studio_problems(studio):
    """`studio` is absent, or {"branch": "studio/<slug>", "commit": 7 to 40 hex}."""
    if studio is None:
        return []
    if not isinstance(studio, dict):
        return ["`studio` is {\"branch\": \"studio/<slug>\", \"commit\": \"<sha>\"}"]
    out = []
    if not STUDIO_BRANCH.fullmatch(str(studio.get("branch") or "")):
        out.append(f"studio: branch {studio.get('branch')!r} is not studio/<slug>")
    if not STUDIO_COMMIT.fullmatch(str(studio.get("commit") or "")):
        out.append(f"studio: commit {studio.get('commit')!r} is not a sha of 7 to 40 hex characters")
    return out


def as_items(doc):
    """Every rule in the shape a run's contract carries: one item per rule, its cases and states beside it."""
    states = {s.get("id"): s for s in doc.get("states") or [] if isinstance(s, dict)}
    crops = {c.get("id"): c for c in doc.get("crops") or [] if isinstance(c, dict)}
    rows = []
    for r in doc.get("rules") or []:
        named = list(r.get("states") or [])
        where = "every venue state" if EVERY_STATE in named else \
            "the venue is in: " + "; ".join(str(states.get(s, {}).get("says") or s) for s in named)
        rows.append({"id": r["id"], "rev": r.get("rev") or 1, "when": where, "then": r.get("says"),
                     "kind": "chat-verb" if r.get("proof") == "model" else "behavior", "proof": r.get("proof"),
                     "held_by": "model" if r.get("proof") == "model" else "server",
                     "pass_rate": r.get("pass_rate"), "battery": r.get("battery"), "k": r.get("k"),
                     "golden": r.get("golden") or [], "golden_owed": r.get("golden_owed") or [],
                     "files": r.get("files") or [], "wall": bool(r.get("wall")),
                     # every rule of one state rides one tester, who builds that state once
                     "fixture_recipe_id": "+".join(sorted(named)) or None,
                     "states": named, "cases": r.get("cases") or [], "doors": r.get("doors") or [],
                     "crop": (crops.get(r.get("crop")) or {}).get("path")})
    return rows


def states_for(doc, items):
    """The definitions of the states these items name, for a tester's brief."""
    used = {s for it in items for s in it.get("states") or []}
    return [s for s in doc.get("states") or [] if isinstance(s, dict) and (s.get("id") in used or EVERY_STATE in used)]


def card(doc):
    """The filing card: what the owner reads and signs, the rules grouped by how each is proven."""
    rules = doc.get("rules") or []
    counts = ", ".join(f"{sum(1 for r in rules if r.get('proof') == p)} by {p}" for p in PROOFS)
    walls = sum(1 for r in rules if r.get("wall"))
    budget = doc.get("paid_calls")
    lines = [f"# {Path(doc['_path']).stem}: the filing card", "", f"{len(rules)} rules: {counts}; walls: {walls}.",
             f"The golden battery may run {budget} paid real-model calls." if budget is not None else
             "No golden-case budget: the golden battery runs the cases the run adds or changes, within its dollar ceiling.", ""]
    bare = without_picture(doc)
    if bare:
        lines += [f"{len(bare)} rules proven by eyes cite no picture, so a tester judges each by its words alone. "
                  f"A yes to this card accepts that for: {', '.join(bare)}.", ""]
    for proof in PROOFS:
        mine = [r for r in rules if r.get("proof") == proof]
        if not mine:
            continue
        lines += [f"## Proven by {proof}", "", "| Rule | Says | States | The owner's examples | Builder's cases |",
                  "| --- | --- | --- | --- | --- |"]
        lines += [f"| {r['id']}{' (wall)' if r.get('wall') else ''} | {r.get('says')} | {', '.join(r.get('states') or [])} | "
                  f"{', '.join(c.get('id') for c in r.get('cases') or [] if c.get('by') != 'builder') or 'none'} | "
                  f"{sum(1 for c in r.get('cases') or [] if c.get('by') == 'builder')} |"
                  for r in mine]
        lines.append("")
    return "\n".join(lines)


def cmd_contract(a):
    """hb contract check|card <slug>: is the file signable, and what the owner signs."""
    from hb.rig.common import doc_root, out
    root = doc_root()
    doc, why = read(a.slug, root)
    if doc is None:
        out({"verdict": "unreadable" if why else "absent", "why": why or f"no {path_for(a.slug, root)}"}, 2)
    problems = check(doc, root) + crop_problems(doc, root)
    if a.op == "card":
        print(card(doc))
    rules = doc.get("rules") or []
    out({"verdict": "signable" if not problems else "problems", "problems": problems, "rules": len(rules),
         "cases": sum(len(r.get("cases") or []) for r in rules),
         "by_builder": sum(1 for r in rules for c in r.get("cases") or [] if c.get("by") == "builder"),
         "walls": sum(1 for r in rules if r.get("wall")), "paid_calls": doc.get("paid_calls"),
         "eyes_without_picture": without_picture(doc),
         "proofs": {p: sum(1 for r in rules if r.get("proof") == p) for p in PROOFS}}, 0 if not problems else 1)


def register(sub):
    s = sub.add_parser("contract", help="a rules-with-states contract: check it is signable, or print its filing card")
    s.add_argument("op", choices=("check", "card"))
    s.add_argument("slug", help="the contract's name: docs/manifests/<slug>.json")
