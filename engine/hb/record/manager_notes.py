"""hb.run.manager_notes - what a run tells the owner it changed, and its changelog lines.

The session writes one `changelog` line per change the product's user sees. A landing prints
them in the PR body under the one `## Changelog` heading and never edits the product's
changelog, so open PRs never conflict on it. `hb changelog`, run by `/promote`, reads those
blocks off the PRs merged since the last release and writes one release section into the
product's changelog (`paths.changelog_file`).

    hb changelog [--base origin/main] [--head origin/dev] [--date YYYY-MM-DD] [--hold N] [--write]
"""
import datetime as dt
import json
import re
from pathlib import Path

from hb.rig import gitops
from hb.rig.common import cfg, die, doc_root, gh, out

# the one heading a PR body carries its changelog lines under; the landing writes it, the release reads it
CHANGELOG_HEADING = "Changelog"


def lines_under(body):
    """The `- ` lines under `## Changelog` in a PR body, up to the next `## ` heading; [] when it has none."""
    found, inside = [], False
    for line in str(body or "").splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() == CHANGELOG_HEADING
        elif inside and line.startswith("- ") and line[2:].strip():
            found.append(line[2:].strip())
    return found


def release_section(title, prs):
    """The section `## <title>` listing each (pr number, lines) pair's lines as `- <line> (#N)`."""
    return [f"## {title}", ""] + [f"- {line} (#{pr})" for pr, lines in prs for line in lines] + [""]


def write_release(path, title, prs):
    """Insert the release section above the file's first `## ` heading, newest first, in the file's
    own line endings: text mode on Windows would write CRLF into an LF file."""
    path = Path(path)
    # bytes, because text mode reads CRLF as LF and the file's own endings would be lost
    text = path.read_bytes().decode("utf-8")
    body = text.splitlines()
    first = next((i for i, line in enumerate(body) if line.startswith("## ")), len(body))
    body[first:first] = release_section(title, prs)
    newline = "\r\n" if "\r\n" in text else "\n"
    path.write_text("\n".join(body) + ("\n" if text.endswith("\n") or not text else ""), encoding="utf-8",
                    newline=newline)


def merged_prs(base, head):
    """The PR numbers merged on the first-parent line from `base` to `head`, oldest first."""
    rc, subjects, err = gitops.git(doc_root(), "log", "--merges", "--first-parent", "--reverse", "--format=%s",
                                   f"{base}..{head}")
    if rc != 0:
        die(f"git log {base}..{head} failed: {err.strip()[:200]}", 2)
    return [int(m.group(1)) for m in (re.match(r"Merge pull request #(\d+)", s) for s in subjects.splitlines()) if m]


def pr_lines(pr):
    """The Changelog lines of one PR's body, read through gh; a body gh cannot read is a refusal."""
    rc, o, e = gh(["pr", "view", str(pr), "--json", "body"])
    try:
        view = json.loads(o or "{}") if rc == 0 else None
    except ValueError:
        view = None
    if not isinstance(view, dict):
        die(f"PR {pr} cannot be read through gh: {(e or o or '').strip()[:200]}", 2)
    return lines_under(view.get("body"))


def cmd_changelog(a):
    path = (cfg().get("paths") or {}).get("changelog_file")
    if not path:
        die("harness-config.json paths.changelog_file is not set", 2)
    target = doc_root() / path
    if not target.exists():
        die(f"{path} does not exist in this checkout", 2)
    text = target.read_text(encoding="utf-8")
    prs, no_lines, already, held = [], [], [], []
    for pr in merged_prs(a.base, a.head):
        if pr in (a.hold or []):
            held.append(pr)
            continue
        # a PR the file already lists was released by an earlier run of this verb
        if f"(#{pr})" in text:
            already.append(pr)
            continue
        lines = pr_lines(pr)
        if lines:
            prs.append((pr, lines))
        else:
            no_lines.append(pr)
    title = f"Release {a.date or dt.date.today().isoformat()}"
    section = release_section(title, prs)
    written = bool(a.write and prs)
    if written:
        write_release(target, title, prs)
    out({"verdict": "written" if written else "nothing to write" if not prs else "dry run",
         "file": path, "prs": [{"pr": pr, "lines": lines} for pr, lines in prs], "no_lines": no_lines,
         "already": already, "held": held, "section": "\n".join(section)})


def register(sub):
    s = sub.add_parser("changelog", help="the release section of the product's changelog, from the merged PRs' Changelog blocks")
    s.add_argument("--base", default="origin/main", help="the release's base (default origin/main)")
    s.add_argument("--head", default="origin/dev", help="the release's head (default origin/dev)")
    s.add_argument("--date", help="the release date, YYYY-MM-DD (default today)")
    s.add_argument("--hold", action="append", type=int, metavar="N",
                   help="a PR the owner held back from this release, whose lines stay out (repeatable)")
    s.add_argument("--write", action="store_true", help="insert the section into paths.changelog_file; without it, print it")
