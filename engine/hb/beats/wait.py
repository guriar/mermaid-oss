"""hb.beats.wait - the one way a session waits on a run.

    hb wait [<run id>] [--timeout-min 110]

A run that waits on something outside the session says so in its account (hb.record.view.stage): CI at
the PR's tip, the owner's merge, the film. This verb blocks until that has happened and exits, so a
session that starts it in the background is woken by its host and reads the next verb, with nobody
asking. It reads; it books nothing, merges nothing and sends nothing. With no run id it waits on the run
of the worktree you stand in.

Exit 0: what it waited on happened, or the run waits on nothing. Exit 10: the timeout, still waiting.
"""
import argparse
import json
import time

from hb.gates import ci
from hb.record import view
from hb.rig.common import cfg, gh, out

# what a run can wait on that this verb can see happen
OUTSIDE = ("ci", "owner", "film")


def _pr_state(pr):
    rc, o, _ = gh(["pr", "view", str(pr), "--json", "state"], timeout=60)
    try:
        return json.loads(o).get("state") if rc == 0 and o.strip() else None
    except ValueError:
        return None


def happened(v, c):
    """What the run waited on has now happened, in a word, or None while it has not: CI concluded at the PR's
    tip, the owner merged or closed the PR. The film's last word is read off the run's own record (view)."""
    waiting, pr = v.get("waiting"), (v.get("landing") or {}).get("pr")
    if waiting == "ci":
        tip = (v.get("gates") or {}).get("tip") or v.get("tip")
        return "CI concluded at the tip" if tip and ci.concluded(c, tip) else None
    if waiting == "owner" and pr:
        state = _pr_state(pr)
        return f"the PR is {state.lower()}" if state in ("MERGED", "CLOSED") else None
    return None


def _film(run_id):
    """The film's record and its video files, for the session to show the owner."""
    d = view.root() / run_id / "evidence" / "demo"
    return {"launch": str(d / "launch.json"), "videos": sorted(str(p) for p in d.rglob("*.webm"))} if d.is_dir() else {}


def _next(v, word):
    pr = str((v.get("landing") or {}).get("pr") or "<N>").rstrip("/").split("/")[-1]
    if word and word.startswith("CI"):
        return "`hb land` reads CI at the tip, and merges where the product's config grants it"
    if word == "the PR is merged":
        return f"`hb closeout {v['id']} --pr {pr}`"
    if word == "the film":
        return "show the owner the film and its chapters"
    return v.get("next")


def cmd_wait(a):
    run_id = a.run_id
    if not run_id:
        from hb.beats.here import _here
        run_id = _here()[2].run_id
    c = cfg()
    v = view.run(run_id)
    if not v:
        out({"verdict": "no-such-run", "run_id": run_id}, 2)
    was = v.get("waiting")
    if was not in OUTSIDE or (was == "owner" and not (v.get("landing") or {}).get("pr")):
        out({"verdict": "nothing-to-wait-on", "run_id": run_id, "stage": v.get("stage"), "waiting": was,
             "next": v.get("next")}, 0)
    started, deadline = time.time(), time.time() + a.timeout_min * 60
    while True:
        v = view.run(run_id)
        word = "the film" if was == "film" and v.get("waiting") != "film" else happened(v, c)
        if word or v.get("waiting") != was:
            out({"verdict": "happened", "run_id": run_id, "waited_on": was, "what": word or "the run moved on",
                 "minutes": round((time.time() - started) / 60, 1), "stage": v.get("stage"),
                 "demo": dict(v.get("demo") or {}, **_film(run_id)) if was == "film" else None,
                 "next": _next(v, word)}, 0)
        if time.time() >= deadline:
            out({"verdict": "still-waiting", "run_id": run_id, "waiting": was, "minutes": a.timeout_min,
                 "next": f"`hb wait {run_id}` again"}, 10)
        # a line per poll, so no caller reads silence as a hang
        print(json.dumps({"waiting": was, "run_id": run_id, "minutes": round((time.time() - started) / 60, 1)}), flush=True)
        time.sleep(max(1.0, min(a.poll_s, deadline - time.time())))


def register(sub):
    s = sub.add_parser("wait", help="block until the run needs the session again: CI concluded at the tip, the owner "
                                    "merged, or the film is made; start it in the background and be woken")
    s.add_argument("run_id", nargs="?", help="the run (default: the run of the worktree you stand in)")
    s.add_argument("--timeout-min", dest="timeout_min", type=float, default=110,
                   help="how long to wait before answering still-waiting (exit 10); under most hosts' two-hour limit")
    s.add_argument("--poll-s", dest="poll_s", type=float, default=30, help=argparse.SUPPRESS)
