#!/usr/bin/env python
"""Drill of the film's throwaway tree: after a local film the launcher removes the tree it stood the venue
from, a linked folder inside it goes as a link, and what the link points at is untouched (F1). Run:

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
