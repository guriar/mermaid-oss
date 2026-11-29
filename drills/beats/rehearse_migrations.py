#!/usr/bin/env python
"""Drill of `hb rehearse-migrations`: a change's migrations go up, down to the base's head and up on a
fresh venue, and the data snapshot must read the same after the round trip. Pins: the green path and its
receipt closing a step; a down that loses data named by step and first differing line; an irreversible
migration not rehearsed down and owed as an Obligation on the PR body; "not offered" without the capability."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))

import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from fixture.common import HB, PASS, FAIL, check, journal, last_json, make_repo, stub_venue  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
GH_STUB = str(ROOT / "drills" / "fixture" / "gh_stub.py")
# a text "database" per venue name: a fresh one holds a seed row; up adds the migration's line, down
# removes every migration line past its target (down-lossy drops the seed too), snapshot prints the lines
DB = '''import json, sys
from pathlib import Path
verb, name, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
db = Path(__file__).parent / f"db-{name}.txt"
lines = db.read_text().splitlines() if db.exists() else ["seed"]
heads = [l for l in lines if l.startswith("m")]
if verb == "status":
    print(json.dumps({"head": heads[-1] if heads else "base"}))
elif verb == "up":
    lines += [] if "m0003" in lines else ["m0003"]
elif verb.startswith("down"):
    keep = heads[:heads.index(rest[0]) + 1] if rest[0] in heads else []
    lines = [l for l in lines if (l in keep or not l.startswith("m")) and not (verb == "down-lossy" and l == "seed")]
elif verb == "snapshot":
    print("\\n".join(lines))
db.write_text("\\n".join(lines) + "\\n")
'''


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", "HB_VENUE_STUB": "1", "HB_GH_STUB": GH_STUB, **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}, p.stdout


def configure(repo, capabilities, down="down", irreversible=None):
    stub_venue(repo, capabilities=capabilities, commit=False)
    path = repo / ".claude" / "harness-config.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    db = f"{Path(sys.executable).as_posix()} {(repo.parent / 'stubs' / 'db.py').as_posix()}"
    c["venue"].update({"migrate_status": f"{db} status {{name}}", "migrate_up": f"{db} up {{name}}",
                       "migrate_down": f"{db} {down} {{name}} {{target}}", "data_snapshot": f"{db} snapshot {{name}}"})
    c["migrations"] = {"dir": "migrations", "down_marker": r"^-- down", **({"irreversible_marker": irreversible} if irreversible else {})}
    path.write_text(json.dumps(c, indent=2), encoding="utf-8")


def open_with_migration(repo, slug, text, *extra):
    rc, d, _ = hb(repo, "worktree", "open", slug, "--no-venue", *extra)
    wt = Path(d.get("worktree") or "")
    (wt / "migrations").mkdir(exist_ok=True)
    (wt / "migrations" / "0003_add.sql").write_text(text, encoding="utf-8")
    g = ["git", "-C", str(wt), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(g + ["add", "migrations/0003_add.sql"], capture_output=True)
    subprocess.run(g + ["commit", "-qm", "a migration", "--", "migrations/0003_add.sql"], capture_output=True)
    return wt, d


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-rehearse-drill-"))
    repo = make_repo(tmp)
    (tmp / "stubs").mkdir()
    (tmp / "stubs" / "db.py").write_text(DB, encoding="utf-8")

    print("drill M1 - without the capability the rehearsal reads not offered and measures nothing")
    configure(repo, ("ui",))
    wt, _ = open_with_migration(repo, "no-capability", "create table t;\n-- down\ndrop table t;\n")
    rc, r, text = hb(wt, "rehearse-migrations")
    check("not offered: the receipt says so and no TRUE_EXIT line claims a measurement",
          rc == 0 and r.get("why") == "not offered: migrations" and r.get("true_exit") is None and "TRUE_EXIT=" not in text, text[-300:])

    print("drill M2 - the green path: up, down to the base's head, up, the snapshot equal both times")
    configure(repo, ("migrations",))
    brief = tmp / "BRIEF.md"
    brief.write_text("1. The migration rehearses up, down and up.\n", encoding="utf-8")
    wt, d = open_with_migration(repo, "green-path", "create table t;\n-- down\ndrop table t;\n", "--brief", str(brief))
    rc, r, text = hb(wt, "rehearse-migrations")
    check("green: TRUE_EXIT=0 with every step run in order", rc == 0 and "TRUE_EXIT=0" in text
          and [s["step"] for s in r.get("steps") or []] == ["status", "up", "snapshot", "down", "up again", "snapshot again"]
          and r.get("head_before") == "base" and r.get("migrations") == ["migrations/0003_add.sql"], text[-500:])
    evs = journal(repo, d.get("run_id") or "")
    check("green: a fresh venue stood and came down", any(str(e.get("key", "")).startswith("venue-up-rehearse") for e in evs)
          and any(str(e.get("key", "")).startswith("venue-down-rehearse") for e in evs),
          str(sorted({e.get("key") for e in evs if e.get("kind") == "op"})))
    rc, ld, _ = hb(wt, "land", "--shadow", "--item", "B1", "WORKS", str(r.get("receipt")))
    check("green: the receipt closes the step at the landing", rc == 0 and ld.get("gaps") == [], str(ld)[:300])

    print("drill M3 - a down that loses data is named by its step and the first differing line")
    configure(repo, ("migrations",), down="down-lossy")
    wt, _ = open_with_migration(repo, "lossy-down", "create table t;\n-- down\ndrop table t;\n")
    rc, r, text = hb(wt, "rehearse-migrations")
    check("differs: TRUE_EXIT=1 naming the step and the first line that changed", rc == 1 and "TRUE_EXIT=1" in text
          and (r.get("failed") or {}).get("step") == "snapshot again" and "'seed' is gone" in str((r.get("failed") or {}).get("why")),
          text[-500:])

    print("drill M4 - an irreversible migration is not rehearsed down, and the landing owes an Obligation line")
    configure(repo, ("migrations",), irreversible="no-downgrade")
    wt, d = open_with_migration(repo, "one-way", "alter table t drop column c;\n-- no-downgrade: the column's data is gone\n")
    rc, r, text = hb(wt, "rehearse-migrations")
    check("irreversible: up runs, down never does, and the receipt names the migration with its reason",
          rc == 0 and "TRUE_EXIT=0" in text and [s["step"] for s in r.get("steps") or []] == ["status", "up", "snapshot"]
          and [m["path"] for m in r.get("irreversible") or []] == ["migrations/0003_add.sql"]
          and "no-downgrade" in r["irreversible"][0]["why"], text[-500:])
    hb(wt, "land", "--shadow")
    body_path = repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x") / "evidence" / "pr-body.md"
    body = body_path.read_text(encoding="utf-8") if body_path.exists() else ""
    check("irreversible: the PR body prints the Obligation: the deploy order and that it cannot be taken back",
          "## Obligations" in body and "Obligation: deploy the backend first, then the rest; the migration "
          "migrations/0003_add.sql cannot be taken back" in body, body[:600])

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
