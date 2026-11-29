"""hb.versions - the harness version a run opened on, and the drill stamp of a commit.

A product repo holds no copy of the engine: the plugin is the install, one folder per version, never
edited in place. A run records the version of the engine each of its verbs ran on: the installed
plugin's version, or `working` with the commit when the engine ran from a git checkout, which a pull
changes under a run. A commit is drilled once, wherever it is drilled, and the result is kept under the
versions home as its stamp.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

from hb.rig.common import now_iso

SHA_LEN = 12
ENV_HOME = "HB_VERSIONS_DIR"


def harness_version():
    """The engine this process runs: the installed plugin's version, or `working at <commit>` from a git
    checkout, whose files move when it is pulled."""
    root = tree_root()
    try:
        version = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        version = None
    if (root / ".git").exists():
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "--short=9", "HEAD"], capture_output=True, text=True)
        return f"working at {r.stdout.strip()}" if r.returncode == 0 and r.stdout.strip() else "working"
    return str(version or "working")


def tree_root():
    """The root of the tree this engine runs from (the plugin root or the checkout)."""
    return Path(__file__).resolve().parents[3]


def remove_tree(path):
    """Remove a tree whose git objects are read-only files, which a plain rmtree leaves behind on Windows."""
    def writable(func, p, _exc):
        os.chmod(p, 0o700)
        func(p)
    shutil.rmtree(path, onerror=writable)


def home():
    return Path(os.environ.get(ENV_HOME) or Path.home() / ".mermaid")


def full_sha(src, ref):
    r = subprocess.run(["git", "-C", str(src), "rev-parse", f"{ref}^{{commit}}"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def drill_checkout(src, sha):
    """A throwaway git checkout of the commit for the drills to run in. They need a real
    repository (the install's own drill reads history), which a laid-out version is not.
    Returns (dir, problem); the caller removes it."""
    dst = home() / "drilling" / str(sha)[:SHA_LEN]
    if dst.exists():
        remove_tree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    for cmd in (["git", "clone", "-q", "--shared", "--no-checkout", str(src), str(dst)],
                ["git", "-C", str(dst), "checkout", "-q", "--detach", sha]):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            return None, f"{' '.join(cmd[:4])} failed: {(r.stderr or '')[:200]}"
    return dst, None


def stamp_path(sha):
    return home() / "drilled" / f"{str(sha)[:SHA_LEN]}.json"


def read_stamp(sha):
    try:
        return json.loads(stamp_path(sha).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_stamp(sha, green, rows):
    p = stamp_path(sha)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"commit": sha, "green": bool(green), "ts": now_iso(),
           "drills": [{"drill": r.get("drill"), "TRUE_EXIT": r.get("TRUE_EXIT"), "tail": str(r.get("tail") or "")[-200:]}
                      for r in rows]}
    p.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc
