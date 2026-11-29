#!/usr/bin/env python
"""Drill of `hb changelog`, the release's changelog read off the merged PRs' bodies.
Pins: each `Merge pull request #N` between the base and the head is read through gh, its body's
`## Changelog` lines go into one `## Release <date>` section above the older ones, each with
` (#N)`; a PR with no block is named in `no_lines`, a held PR stays out, and a second write
lists nothing twice. Run:

    python engine/hb.py rig drill --here --only record/release_changelog.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "drills"))

from fixture.common import HB, PASS, FAIL, check, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
GH_STUB = str(ROOT / "drills" / "fixture" / "gh_stub.py")
OLDER = "# Changelog\n\n## Unreleased: Older\n\n- An older line.\n"


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-changelog-drill-"))
    repo = make_repo(tmp)
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    (repo / "CHANGELOG.md").write_bytes(OLDER.encode("utf-8"))
    g("add", "CHANGELOG.md"); g("commit", "-qm", "changelog")
    g("branch", "main"); g("push", "-q", "origin", "main", "dev")
    for pr, name in ((21, "one"), (22, "two")):
        g("checkout", "-qb", name)
        (repo / f"{name}.txt").write_text(name, encoding="utf-8")
        g("add", f"{name}.txt"); g("commit", "-qm", f"{name}: work")
        g("checkout", "-q", "dev")
        g("merge", "-q", "--no-ff", "-m", f"Merge pull request #{pr} from drill/{name}", name)
    g("push", "-q", "origin", "dev")
    prs = {"21": {"body": "**Ready.** 1 of 1 items work.\n\n## What this is\n\n- Not a changelog line.\n\n"
                          "## Changelog\n\n- Breaks are counted once.\n- The total reads the same twice.\n\n"
                          "## Needs your ruling\n\nNothing.\n"},
           "22": {"body": "A PR written by hand, with no block.\n"}}
    prs_file = tmp / "prs.json"
    prs_file.write_text(json.dumps(prs), encoding="utf-8")
    env = {"HB_GH_STUB": GH_STUB, "HB_GH_STUB_PRS": str(prs_file)}
    lines = ["Breaks are counted once.", "The total reads the same twice."]

    print("drill CL1 - without --write it prints what it would write and touches nothing")
    rc, d = hb(repo, "changelog", "--date", "2026-11-10", env=env)
    check("dry run: the PR with a block gives its lines, in order", rc == 0 and d.get("prs") == [{"pr": 21, "lines": lines}], str(d)[:400])
    check("dry run: the PR with no block is named, never dropped in silence", d.get("no_lines") == [22], str(d)[:400])
    check("dry run: the section it would write carries each line with its PR",
          d.get("section") == "## Release 2026-11-10\n\n- Breaks are counted once. (#21)\n- The total reads the same twice. (#21)\n",
          str(d.get("section")))
    check("dry run: the file is untouched", (repo / "CHANGELOG.md").read_bytes() == OLDER.encode("utf-8"))

    print("drill CL2 - a held PR's lines stay out")
    rc, d = hb(repo, "changelog", "--hold", "21", env=env)
    check("hold: the held PR is named and its lines are not in the section",
          rc == 0 and d.get("held") == [21] and d.get("prs") == [] and "(#21)" not in str(d.get("section")), str(d)[:400])

    print("drill CL3 - --write puts the section above the older ones, once")
    rc, d = hb(repo, "changelog", "--write", "--date", "2026-11-10", env=env)
    text = (repo / "CHANGELOG.md").read_bytes().decode("utf-8")
    check("write: the release section goes in above the older section, which stays as it was",
          rc == 0 and d.get("verdict") == "written"
          and text == "# Changelog\n\n## Release 2026-11-10\n\n- Breaks are counted once. (#21)\n"
                      "- The total reads the same twice. (#21)\n\n## Unreleased: Older\n\n- An older line.\n", text)
    rc, d = hb(repo, "changelog", "--write", "--date", "2026-11-11", env=env)
    check("write: a second write lists nothing twice and names the PR already released",
          rc == 0 and d.get("already") == [21] and d.get("verdict") == "nothing to write"
          and (repo / "CHANGELOG.md").read_bytes().decode("utf-8") == text, str(d)[:400])

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
