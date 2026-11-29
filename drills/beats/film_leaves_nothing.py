#!/usr/bin/env python
"""Drill of the film's throwaway tree: after a local film the launcher removes the tree it stood the venue
from, a linked folder inside it goes as a link, and what the link points at is untouched (F1). A folder git
no longer holds a record of, with a path deeper than a plain path may be, is removed too (F2). The venue is
taken down from the tree it was stood in (F3). Run:

    python drills/beats/film_leaves_nothing.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))
from fixture.common import FAIL, PASS, check, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def link(at, target):
    """A linked folder the way a product's worktree holds its shared packages: a junction on Windows."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(target)], capture_output=True, check=True)
    else:
        os.symlink(target, at, target_is_directory=True)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-film-drill-"))
    here = os.getcwd()
    try:
        repo = make_repo(tmp)
        os.chdir(repo)
        from hb.beats import demo
        tree = repo / ".context" / "demo-trees" / "here-x"
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(tree), "HEAD"], capture_output=True, check=True)
        shared = tmp / "shared-packages"
        shared.mkdir()
        (shared / "kept.txt").write_text("the only copy\n", encoding="utf-8")
        link(tree / "node_modules", shared)

        print("drill F1 - the film's tree is removed, its linked folder goes as a link, and the target is untouched")
        left = demo.local_down(None, tree)
        listed = subprocess.run(["git", "-C", str(repo), "worktree", "list"], capture_output=True, text=True).stdout
        check("film: the throwaway tree is gone and nothing is reported left", left is None and not tree.exists()
              and "demo-trees" not in listed, f"{left} | {listed}")
        check("film: what the linked folder pointed at still holds its file", (shared / "kept.txt").read_text(encoding="utf-8") == "the only copy\n")

        print("drill F2 - a folder git left behind, with a path deeper than a plain path may be, is removed too")
        husk = repo / ".context" / "demo-trees" / "here-y"
        deep = husk / "node_modules"
        for n in range(14):
            deep = deep / ("a-package-with-a-long-name-" + str(n))
        made = ("\\\\?\\" + str(deep.resolve())) if os.name == "nt" else str(deep)
        os.makedirs(made)
        with open(os.path.join(made, "index.js"), "w", encoding="utf-8") as f:
            f.write("module.exports = 1\n")
        check("film: the fixture's path is deeper than a plain path may be", len(str(deep)) > 300, str(len(str(deep))))
        left = demo.local_down(None, husk)
        check("film: the folder git holds no record of is gone, long paths and all", left is None and not husk.exists(), str(left))

        print("drill F3 - the film's venue is taken down from the tree it was stood in")
        stood = repo / ".context" / "demo-trees" / "here-z"
        stood.mkdir(parents=True)
        asked = []
        demo.adapter.call = lambda key, cwd=None, **kw: (asked.append((key, str(cwd) if cwd else None, kw.get("name"))), (0, None, ""))[1]
        left = demo.local_down({"name": "demo-here-z"}, stood)
        check("film: down runs in the venue's own tree, by its name, before the tree goes",
              asked == [("down", str(stood), "demo-here-z")] and left is None and not stood.exists(), f"{asked} {left}")
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        os.chdir(here)
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f[:800])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
