"""hb.beats.carry - which audit groups a new audit may carry instead of walking again.

A group's walk is journaled (`audit-walk`) with the sha the venue served, the files the venue measured
the walk exercising (`venue.coverage_read`: `files`, and `sees`, the globs its measurement can see, `!glob` excepted) and
its rows. A later audit carries the group only when every row was WORKS, the walk was measured, its
sha is in the tip's history, it was carried fewer than MAX_CARRIES times running, and the diff since
touches no exercised file and nothing outside `sees`. Everything else walks. Of two or more carried
groups one is walked anyway (the spot check); one caught broken voids every carry of that audit, and each spot
check is kept in `<state_dir>/audit-carry.jsonl`, so the trust in carrying is a measured rate.
"""
import fnmatch
import hashlib
import json
import random

from hb.rig import gitops
from hb.rig.common import now_iso, state_dir

# a group is walked fresh at least every third audit: coverage cannot see data, env or time
MAX_CARRIES = 2
WALK = "audit-walk"


def signature(states, items):
    """What a group asks: its states and its seat items' words; a reworded case is a new group."""
    text = json.dumps([list(states), items], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def last_walks(j):
    """{signature: the latest journaled walk of that group}."""
    return {e["sig"]: e for e in j.events() if e.get("kind") == WALK and e.get("sig")}


def why_not(walk, wt, watched=()):
    """(None, changed paths) when `walk` may be carried to the tree's tip, else (why not, changed)."""
    if not walk:
        return "never walked", []
    if any(r.get("state") != "WORKS" for r in walk.get("rows") or []) or not walk.get("rows"):
        return "a row was not WORKS", []
    files, sees = walk.get("exercised"), walk.get("sees")
    if not isinstance(files, list) or not sees:
        return "its walk was not measured", []
    if int(walk.get("age") or 0) >= MAX_CARRIES:
        return f"carried {MAX_CARRIES} audits running", []
    if not gitops.in_history(wt, walk.get("walked_at")):
        return f"{str(walk.get('walked_at'))[:9]} is not in the tip's history", []
    changed = gitops.changed_paths(wt, walk["walked_at"])
    unseen = [p for p in changed if not seen_by(p, sees)]
    if unseen:
        return f"the diff changes what coverage cannot see: {', '.join(unseen[:5])}", changed
    hit = sorted(set(changed) & (set(files) | set(watched)))
    if hit:
        return f"the diff changes exercised files: {', '.join(hit[:5])}", changed
    return None, changed


def seen_by(path, sees):
    """Whether the venue's measurement captures `path`: a glob of `sees` matches it and no `!glob` does."""
    hit = lambda g: fnmatch.fnmatch(path, g)
    return any(hit(g) for g in sees if not g.startswith("!")) and not any(hit(g[1:]) for g in sees if g.startswith("!"))


def carried_row(row, walk, changed):
    """A carried row says where it was walked and that the diff since touches none of what it ran."""
    sha = str(walk["walked_at"])[:9]
    said = (f"carried from {sha}, its {len(walk['exercised'])} exercised files unchanged; the diff since "
            f"changes {len(changed)} files: {', '.join(changed[:12]) or 'none'}")
    return dict(row, carried_from=walk["walked_at"], walked_at=walk["walked_at"], observed=f"{said}. Walked then: {row.get('observed')}")


def spot(carried, tip):
    """The one carried signature walked anyway, chosen by the tip so a resumed audit picks the same. A lone
    carry is not spot checked: walking it would spend the whole saving, and its age bounds it."""
    return random.Random(tip).choice(sorted(carried)) if len(carried) >= 2 else None


def trust_path():
    return state_dir() / "audit-carry.jsonl"


def note_spot(run_id, tip, walk, rows):
    """Keep the spot check's outcome: held (every row WORKS), broke (a row BROKEN) or inconclusive."""
    states = {r.get("state") for r in rows}
    held = "broke" if "BROKEN" in states else ("held" if states == {"WORKS"} else "inconclusive")
    p = trust_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now_iso(), "run_id": run_id, "tip": tip, "group": walk.get("states"),
                            "carried_from": walk.get("walked_at"), "outcome": held}) + "\n")
    return held


def trust():
    """{checked, broke, rate}: spot checks that came back conclusive, and how many found a carry broken."""
    try:
        lines = [json.loads(x) for x in trust_path().read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        lines = []
    done = [x for x in lines if x.get("outcome") in ("held", "broke")]
    broke = sum(1 for x in done if x["outcome"] == "broke")
    return {"checked": len(done), "broke": broke, "rate": round(broke / len(done), 3) if done else None}
