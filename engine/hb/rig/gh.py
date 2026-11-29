"""hb.gh - the mutex-guarded gh passthrough verb."""

import sys

from hb.rig.common import die, gh


def cmd_gh(a):
    """Passthrough: `hb gh -- <gh args>` runs gh under the mutex. The migration
    seam for command files' direct gh calls (P3 migrates them onto this).
    Streams gh's stdout/stderr verbatim and mirrors its exit code, callers keep
    their existing output parsing."""
    args = list(a.ghargs)
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        die("usage: hb gh -- <gh args>")
    rc, o, e = gh(args, timeout=300)
    if o:
        print(o)
    if e:
        print(e, file=sys.stderr)
    sys.exit(rc)
