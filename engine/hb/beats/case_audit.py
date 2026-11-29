"""hb.beats.case_audit - the factory's audit on a contract: each eyes case walked through its rule's
doors, each model case on the battery (factory-takes-a-contract plan, pieces 3 and 6).

The manifest ties states, doors and crops to a RULE, and a case carries only its when and then, so a
case is resolved through its rule. The eyes cases whose rules hold in one set of states ride one audit
seat: each state is built through the venue's door (`venue.state_build`) and asked through its check
(`venue.state_check`; a state with no check is graded by its door's exit code), the seat drives those
cases with the rule's words and its crop, and every state built is undone (`venue.state_undo`) before
the next set. A case whose state has no door, or whose door or check fails, reads UNMEASURED with the
reason; nothing is graded from prose. A model case takes its rule's row from the battery and from
nothing else (hb.contract.battery), so a runner that cannot run reads UNMEASURED by name. Each case's
row is written to its own receipt, which the landing copies into the record.

Groups share no state, so they walk side by side: up to `audit.lanes` lanes, each its own sealed venue,
up to that many venues and seats at once. A group whose last walk may be carried (hb.beats.carry)
is not walked again, save the one spot check; `--full` walks every group.
"""
import functools
import json
import re
import threading
import time
from pathlib import Path

from hb.beats import carry
from hb.contract.rules import EVERY_STATE
from hb.record.steps import AUDITED_KINDS
from hb.rig import gitops
from hb.rig.common import cfg
from hb.venue import adapter

# three venues side by side: Run B's walks took 5 to 28 minutes each and share nothing
DEFAULT_LANES = 3
# a door that died for memory is the host's failure, not the product's: Run B audit 3 read Errno 12 in a venue
OUT_OF_MEMORY = re.compile(r"Cannot allocate memory|Errno 12|ENOMEM|MemoryError|[Oo]ut of memory|OOMKilled")


def run(j, a, wt, slug, base_sha, ask, contract, evidence, seat_kw):
    """{"verdict", "rows", "walks", "restored", "carry"}: one row per eyes or model case on the list, in
    list order, each with `receipt_path`; `restored` is whether every state the walk built was undone."""
    from hb.venue import standin
    cases = [it for it in contract["items"] if it["kind"] in AUDITED_KINDS]
    if not cases:
        return {"verdict": "nothing-to-audit", "why": "no eyes or model case is on the list", "rows": [], "walks": []}
    rules = {r["item"]: r for r in contract["rules"]}
    model = [it for it in cases if it["kind"] == "model"]
    tip = gitops.head_of(wt)
    venues = {}

    def venue_of(lane):
        if lane not in venues:
            # a model case is measured on the real model only, so the stand-in is for an audit of screens alone
            venues[lane] = standin.venue_up(j, slug, wt, stand_in=getattr(a, "stand_in", False) and not model, attempt=lane + 1,
                                            key=f"venue-up-audit-{tip[:9]}" + (f"-l{lane}" if lane else ""))
        return venues[lane] if (venues[lane] or {}).get("venue") else None

    def shed():
        """Every lane's venue but lane 0's down, so a walk that ran out of memory walks again with room."""
        for lane in [k for k in venues if k]:
            lv = venues.pop(lane)
            if (lv or {}).get("venue"):
                standin.venue_down(j, lv["venue"], wt, key=f"venue-down-audit-{tip[:9]}-l{lane}")
    walks, plan = [], None
    v = venue_of(0)
    if not v:
        why = f"the venue did not stand: {str((venues[0] or {}).get('error') or (venues[0] or {}).get('why'))[:200]}"
        rows = [_row(it, "UNMEASURED", "stack-failed", why) for it in cases]
    else:
        try:
            got = {}

            def battery():
                got["rows"], got["battery"] = _battery_rows(j, model, rules, standin.venue_facts(v), wt, evidence, base_sha,
                                                            seat_kw["timeout_min"])
            eyes = [it for it in cases if it["kind"] == "eyes"]
            rows, walks, plan = _door_rows(j, wt, base_sha, slug, ask, eyes, rules, (venue_of, shed), seat_kw, battery,
                                           getattr(a, "full", False), tip)
            rows = got["rows"] + rows
        finally:
            if not a.keep_venue:
                for lane, lv in venues.items():
                    if (lv or {}).get("venue"):
                        standin.venue_down(j, lv["venue"], wt, key=f"venue-down-audit-{tip[:9]}" + (f"-l{lane}" if lane else ""))
    order = {it["item"]: n for n, it in enumerate(contract["items"])}
    rows = sorted((_with_receipt(r, evidence, walks) for r in rows), key=lambda r: order[r["item"]])
    return {"verdict": "ok", "rows": rows, "walks": walks, "carry": plan, "battery": got.get("battery") if v else None,
            "restored": all(u["ok"] for w in walks for u in w.get("undone") or [])}


def run_plain(j, a, wt, slug, ask, contract, evidence, seat_kw, base_sha):
    """The audit of a run with no contract: its list's steps, or the ask, as one group on one venue, walked
    or carried like a contract's group. Each row carries its step's words, so a landing on a reworded list
    never closes a step with another step's row."""
    from hb.venue import standin
    tip = gitops.head_of(wt)
    items = [dict(it, kind="screen") for it in contract["items"]]
    group = {"named": (), "group": items, "items": items, "sig": carry.signature((), items)}
    venues = {}

    def venue_of(lane):
        # one group walks on one lane: a second venue would stand for nothing
        if lane not in venues:
            venues[lane] = standin.venue_up(j, slug, wt, stand_in=getattr(a, "stand_in", False), key=f"venue-up-audit-{tip[:9]}")
        return venues[lane] if (venues[lane] or {}).get("venue") else None
    try:
        walk = functools.partial(_walk_one, j, wt, base_sha, slug, ask, None, seat_kw)
        rows, walks, plan = _carry_and_walk(j, wt, tip, [group], (venue_of, None), walk, None, getattr(a, "full", False))
    finally:
        v = venues.get(0) or {}
        if v.get("venue") and not a.keep_venue:
            standin.venue_down(j, v["venue"], wt, key=f"venue-down-audit-{tip[:9]}")
    if venues and not v.get("venue"):
        return {"verdict": "venue-failed", "why": v.get("why") or v.get("error") or "the venue did not stand", "rows": []}
    words = {it["item"]: it["text"] for it in items}
    rows = [_with_receipt(dict(r, text=words.get(r["item"])), evidence, walks) for r in rows]
    return {"verdict": "ok", "rows": rows, "walks": walks, "carry": plan, "venue": standin.venue_facts(v).get("origin")}


def _row(it, state, substate, why):
    return {"item": it["item"], "rule": it.get("rule"), "state": state, "substate": substate, "observed": why, "seen": why}


def _battery_rows(j, model, rules, venue_facts, wt, evidence, base_sha, timeout_min):
    """(each model case's row from its rule's battery run, run once per rule: the battery's number, or its
    UNMEASURED naming why no number exists; what the venue measured the battery running, like a walk's, so a
    later commit voids these rows only where it reached, or None when coverage measured nothing)."""
    from hb.beats import review
    if not model:
        return [], None
    c = cfg()
    name = str(venue_facts.get("name") or "")
    measured = adapter.offers("coverage") and adapter.coverage("reset", name)
    named = list(dict.fromkeys(it["rule"] for it in model))
    scores = review.run_battery(j, c, [rules[r] for r in named], venue_facts, wt, evidence, base_sha, timeout_min)
    cov = adapter.coverage("read", name) if measured else None
    ran = {"cases": [it["item"] for it in model], "walked_at": str(venue_facts.get("served_sha") or gitops.head_of(wt)),
           "exercised": cov.get("files"), "sees": cov.get("sees")} if cov else None
    return [dict(scores[it["rule"]][0], item=it["item"], rule=it["rule"]) for it in model], ran


def _door_rows(j, wt, base_sha, slug, ask, eyes, rules, venues, seat_kw, first, full, tip):
    """(rows, walks, plan): the eyes cases grouped by the states their rules hold in, in list order; each
    group carried, or walked on the first free lane (its states built and checked through the venue's
    doors, driven by one seat, every state undone). `first` runs on lane 0 before it walks (the battery)."""
    from hb.contract import rehearsal
    # The branch's own catalog and doors build its states, as `hb state` does, never the canon checkout's.
    catalog = rehearsal.catalog(tree=wt) if adapter.offers("states") else None
    blind, eyes = no_picture(eyes, rules, wt)
    byname = {}
    for it in eyes:
        byname.setdefault(tuple(s for s in rules[it["rule"]]["states"] if s != EVERY_STATE), []).append(it)
    groups = []
    for named, group in byname.items():
        items = [_seat_item(it, rules[it["rule"]], named) for it in group]
        groups.append({"named": named, "group": group, "items": items, "sig": carry.signature(named, items)})
    walk = functools.partial(_walk_one, j, wt, base_sha, slug, ask, catalog, seat_kw)
    rows, walks, plan = _carry_and_walk(j, wt, tip, groups, venues, walk, first, full)
    return blind + rows, walks, plan


def no_picture(eyes, rules, wt):
    """(rows, the cases left to walk): a case whose rule cites a picture the worktree does not hold reads
    UNMEASURED naming the file, and is never driven, since its look could be compared with nothing."""
    gone = lambda it: rules[it["rule"]].get("crop") and not (Path(wt) / rules[it["rule"]]["crop"]).is_file()
    rows = [_row(it, "UNMEASURED", "not-driven",
                 f"the rule's picture {rules[it['rule']]['crop']} is not in the worktree, so the look had nothing to be "
                 "compared with; commit the picture beside the contract and audit again")
            for it in eyes if gone(it)]
    return rows, [it for it in eyes if not gone(it)]


def _carry_and_walk(j, wt, tip, groups, venues, walk, first, full):
    """(rows, walks, plan): each group carried from its last walk when hb.beats.carry allows it, the rest
    and the spot check walked on the lanes; a spot check caught broken walks every carried group too."""
    prev = carry.last_walks(j)
    why, carried = {}, {}
    for g in groups:
        g["minutes"] = (prev.get(g["sig"]) or {}).get("minutes")
        crops = [i["crop"] for i in g["items"] if i.get("crop")]
        why[g["sig"]], g["changed"] = ("--full", []) if full else carry.why_not(prev.get(g["sig"]), wt, crops)
        if why[g["sig"]] is None:
            carried[g["sig"]] = dict(g, prev=prev[g["sig"]])
    spot = carry.spot(carried, tip)
    if spot:
        why[spot] = "the spot check: one carried group is walked anyway"
        carried[spot]["spot"] = True
    done = _lanes([g for g in groups if g["sig"] not in carried or g["sig"] == spot], venues, walk, first)
    outcome = None
    if spot:
        outcome = carry.note_spot(j.run_id, tip, carried.pop(spot)["prev"], done.get(spot, ([], None))[0])
        if outcome == "broke":
            # a carry the spot check caught broken voids every carry of this audit
            for sig in carried:
                why[sig] = "voided: the spot check found a carried group broken"
            done.update(_lanes([g for g in groups if g["sig"] in carried], venues, walk, None))
            carried = {}
    rows, walks = [], []
    for g in groups:
        if g["sig"] in carried:
            w = carried[g["sig"]]["prev"]
            rows += [carry.carried_row(r, w, g["changed"]) for r in w["rows"]]
            j.append(carry.WALK, **{k: w.get(k) for k in ("sig", "states", "cases", "rows", "walked_at", "exercised", "sees")},
                     age=int(w.get("age") or 0) + 1)
            walks.append({"states": list(g["named"]), "cases": [it["item"] for it in g["group"]], "sig": g["sig"],
                          "carried_from": w["walked_at"], "changed": g["changed"][:50]})
            continue
        if g["sig"] not in done:
            # no lane's venue stood: lane 0's failed after the queue was handed out
            rows += [_row(it, "UNMEASURED", "stack-failed", "no venue stood to walk this group") for it in g["group"]]
            walks.append({"states": list(g["named"]), "cases": [it["item"] for it in g["group"]], "sig": g["sig"],
                          "why": "no venue stood", "why_walked": why[g["sig"]]})
            continue
        got, record = done[g["sig"]]
        rows += got
        walks.append(dict(record, why_walked=why[g["sig"]], spot=g["sig"] == spot))
    plan = {"walked": sum(1 for w in walks if "carried_from" not in w), "carried": len(carried), "full": bool(full),
            "spot": {"group": next((w["states"] for w in walks if w.get("spot")), None), "outcome": outcome} if spot else None,
            "trust": carry.trust()}
    return rows, walks, plan


def _lanes(groups, venues, walk, first):
    """{sig: the walk's (rows, record)}: up to `audit.lanes` lanes take the groups longest first (the last
    walk's minutes, else its count of states), each on its own venue. A lane whose venue does not stand
    takes nothing; lane 0's already stands, so every group walks. A walk that ran out of memory walks
    again on lane 0 once every other lane's venue is down (`venues` is (venue_of, shed))."""
    from hb.beats import review
    venue_of, shed = venues
    # the longest first, so no lane picks up a forty-minute group while the others go idle
    todo = sorted(groups, key=lambda g: (-(g.get("minutes") or 0), -len(g["named"])))
    done, lock = {}, threading.Lock()
    n = max(1, min(int((cfg().get("audit") or {}).get("lanes") or DEFAULT_LANES), len(groups)))

    def lane(k):
        if k == 0 and first:
            first()
        # a lane that finds the queue empty stands no venue
        v = venue_of(k) if todo else None
        while v:
            with lock:
                if not todo:
                    return
                g = todo.pop(0)
            done[g["sig"]] = walk(k, v, g)
    review._at_once(*[functools.partial(lane, k) for k in range(n)])
    starved = [g for g in groups if (done.get(g["sig"]) or (None, {}))[1].get("oom")]
    if starved and venue_of(0):
        if shed:
            shed()
        for g in starved:
            done[g["sig"]] = walk(0, venue_of(0), g)
    return done


def _walk_one(j, wt, base_sha, slug, ask, catalog, seat_kw, lane, v, g):
    """One group on lane `lane`'s venue: coverage zeroed, its states built and checked, its seat, what the
    venue measured the walk running read back, every state undone; the walk journaled for the next audit."""
    from hb.venue import standin
    facts = standin.venue_facts(v)
    name = str(facts.get("name") or "")
    measured = adapter.offers("coverage") and adapter.coverage("reset", name)
    built, why, t0 = [], None, time.time()
    for sid in g["named"]:
        why = _wear(sid, catalog, name, built, wt)
        if why:
            break
    door_s = round(time.time() - t0, 1)
    oom = bool(why and OUT_OF_MEMORY.search(why))
    if oom:
        rows = [_row(it, "UNMEASURED", "stack-failed", f"the venue ran out of memory building its state: {why}")
                for it in g["group"]]
    elif why:
        rows = [_row(it, "UNMEASURED", "not-driven", f"no door: {why}") for it in g["group"]]
    else:
        evidence = Path(seat_kw["evidence"]) / "lanes" / f"l{lane}"
        evidence.mkdir(parents=True, exist_ok=True)
        rows = _drive(j, wt, base_sha, slug, ask, g, catalog or {}, v, dict(seat_kw, evidence=evidence))
    cov = adapter.coverage("read", name) if measured and not why else None
    undone = [_undo(sid, name, wt) for sid in reversed(built)]
    served = str(facts.get("served_sha") or gitops.head_of(wt))
    rows = [dict(r, walked_at=served) for r in rows]
    minutes = round((time.time() - t0) / 60, 1)
    if not oom:
        j.append(carry.WALK, sig=g["sig"], states=list(g["named"]), cases=[it["item"] for it in g["group"]], rows=rows,
                 walked_at=served, exercised=(cov or {}).get("files"), sees=(cov or {}).get("sees"), age=0, lane=lane,
                 minutes=minutes)
    return rows, {"states": list(g["named"]), "cases": [it["item"] for it in g["group"]], "built": built, "why": why,
                  "undone": undone, "sig": g["sig"], "lane": lane, "walked_at": served, "door_s": door_s,
                  "minutes": minutes, "oom": oom, "exercised": len(cov["files"]) if cov else None}


def _wear(sid, catalog, name, built, wt):
    """Build state `sid` through its door and ask its check: None when it holds, else why it does not. A
    state whose build was tried is in `built`, so a half-built state is undone too."""
    if catalog is None:
        return f"state {sid}: {adapter.not_offered('states')}"
    entry = catalog.get(sid)
    if entry is None:
        return f"state {sid} is not in the venue's states catalog"
    if entry.get("external") is True:
        return f"state {sid} is external: a person builds it"
    built.append(sid)
    ok, tail = adapter.state("build", sid, name, tree=wt)
    if not ok:
        return f"the door for state {sid} failed: {tail}"
    if entry.get("check"):
        ok, tail = adapter.state("check", sid, name, tree=wt)
        if not ok:
            return f"state {sid} did not hold after its door: {tail}"
    return None


def _undo(sid, name, wt):
    ok, tail = adapter.state("undo", sid, name, tree=wt)
    return {"state": sid, "ok": ok, "tail": None if ok else tail}


def _seat_item(it, rule, named):
    """What the seat drives for one case: the case's words, its rule's words, the states, the rule's crop."""
    case = next(c for c in rule["cases"] if c["id"] == it["item"])
    return {"item": case["id"], "kind": "screen", "rule": rule["item"], "rule_says": rule["then"],
            "when": case["when"], "then": case["then"], "states": list(named) or [EVERY_STATE],
            "crop": rule.get("crop"), "doors": rule.get("doors") or []}


def _drive(j, wt, base_sha, slug, ask, g, catalog, v, seat_kw):
    """One seat drives the group's cases on the venue the doors built; a case the seat left out reads UNMEASURED."""
    from hb.beats import drive
    from hb.venue import standin
    named, items = g["named"], g["items"]
    situation = ("the venue in " + ", ".join(f"{s} ({(catalog.get(s) or {}).get('says') or s})" for s in named)
                 + ", built through its doors and checked") if named else "the venue as it stood: the rule holds in every state"
    # the picture as a file the seat can open: the worktree's copy
    shown = [dict(i, crop=(Path(wt) / i["crop"]).as_posix()) if i.get("crop") else i for i in items]
    facts = {"Contract items": shown, "The venue": standin.venue_facts(v), "Goal": ask, "The venue's state": situation,
             "Mode": "audit: drive each case below once, blind to the diff; the harness built the venue's state and "
                     "undoes it after you; where a case names a `crop`, open that file and compare the screen with it"}
    res = drive.run(j, facts, v, wt, base_sha, slug, seat_kw, cfg(), [i["item"] for i in items], scores={})
    got = {str(r.get("item")): r for r in (res.get("report") or {}).get("items") or []}
    return [dict(got[i["item"]], item=i["item"], rule=i.get("rule"), situation=got[i["item"]].get("situation") or situation)
            if i["item"] in got else _row(i, "UNMEASURED", "verifier-failed", "the audit seat left this case out of its report")
            for i in items]


def _with_receipt(row, evidence, walks):
    """The row with its own receipt on disk: the row and the door walk its case rode."""
    walk = next((w for w in walks if row["item"] in w["cases"]), None)
    path = Path(evidence) / "audit" / row["item"] / "audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps({"row": row, "walk": walk}, indent=1, ensure_ascii=False, default=str).encode("utf-8"))
    return dict(row, receipt_path=str(path))
