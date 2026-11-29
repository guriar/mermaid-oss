"""Runs app/server.py with every repo file it executes or reads recorded, for the venue's coverage verbs.

    python tools/measured.py <root> <coverage.json> <script> [script args...]

The set is written to <coverage.json> every 0.2 s; a `<coverage.json>.reset` file empties it.
"""
import builtins
import io
import json
import runpy
import sys
import threading
import time
from pathlib import Path

root, out, script = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), sys.argv[3]
seen = set()


def note(path):
    # a frozen module names itself `<frozen ...>`; this wrapper is the harness's, not the product's
    if str(path).startswith("<") or Path(str(path)).name == "measured.py":
        return
    try:
        rel = Path(path).resolve().relative_to(root).as_posix()
    except (ValueError, OSError, TypeError):
        return
    if not rel.startswith(".venue/"):
        seen.add(rel)


def profile(frame, event, _arg):
    if event == "call":
        note(frame.f_code.co_filename)


real_open = io.open


def measured_open(file, *a, **k):
    note(file)
    return real_open(file, *a, **k)


def flush():
    reset = out.with_name(out.name + ".reset")
    while True:
        if reset.exists():
            seen.clear()
            reset.unlink()
        out.write_text(json.dumps(sorted(seen)), encoding="utf-8")
        time.sleep(0.2)


io.open = builtins.open = measured_open
threading.Thread(target=flush, daemon=True).start()
sys.setprofile(profile)
threading.setprofile(profile)
sys.argv = [script] + sys.argv[4:]
runpy.run_path(script, run_name="__main__")
