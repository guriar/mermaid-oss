#!/usr/bin/env python
"""Drill for what a run tells the owner it changed: the note's `for_user` and `underneath`
lines reach the PR's first block, the PR body prints the changelog lines under `## Changelog`,
the release reads them back off a body, and the release section goes in above the older
sections in the file's own line endings. Run:

    python engine/hb.py rig drill --here --only record/manager_notes.py

Throwaway folder per run; never touches real state.
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from hb.record import firstscreen  # noqa: E402
from hb.record import manager_notes  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail[:300]})" if detail and not cond else ""))


told = {"for_user": ["Search reads the dates you mean.", "Long lists come a page at a time."],
        "underneath": ["Readers take two dates.", "Risky: pages of 25."],
        "changelog_lines": ["Search reads every report by exact dates.", "Long lists come a page at a time."]}

fs = firstscreen.build({"items": []}, [], told, None, [], headline="the title")
check("the PR's first block carries the sentences, not only the title",
      fs["for_user"] == told["for_user"] and fs["underneath"] == told["underneath"], str(fs["for_user"]))

body = "\n".join(firstscreen.markdown(fs))
first, second = told["changelog_lines"]
check("the PR body prints the changelog lines under the one heading",
      f"## {manager_notes.CHANGELOG_HEADING}\n\n- {first}\n- {second}\n" in body, body[:600])
check("the release reads back exactly the lines the PR body printed",
      manager_notes.lines_under(body) == told["changelog_lines"], str(manager_notes.lines_under(body)))
check("a body with no Changelog block has no lines",
      manager_notes.lines_under("## What this is\n\n- not a changelog line\n") == [])
check("the block ends at the next heading",
      manager_notes.lines_under("## Changelog\n\n- One.\n\n## Needs your ruling\n\n- Not one.\n") == ["One."])

prs = [(41, ["Search reads every report by exact dates."]), (43, ["Long lists come a page at a time.", "A third line."])]
with tempfile.TemporaryDirectory() as tmp:
    cl = Path(tmp) / "CHANGELOG.md"
    older = "# Changelog\n\nIntro.\n\n## Unreleased: hotfixes\n\n- An older line.\n"
    cl.write_bytes(older.encode("utf-8"))
    manager_notes.write_release(cl, "Release 2026-11-10", prs)
    text = cl.read_text(encoding="utf-8")
    check("the release section goes above the older ones, each line with its PR, the older ones left as they were",
          text == "# Changelog\n\nIntro.\n\n## Release 2026-11-10\n\n- Search reads every report by exact dates. (#41)\n"
                  "- Long lists come a page at a time. (#43)\n- A third line. (#43)\n\n"
                  "## Unreleased: hotfixes\n\n- An older line.\n", text)
    check("an LF file stays LF on every host", b"\r\n" not in cl.read_bytes(), "the writer put CRLF into an LF file")
    cl.write_bytes(older.replace("\n", "\r\n").encode("utf-8"))
    manager_notes.write_release(cl, "Release 2026-11-10", prs)
    raw = cl.read_bytes()
    check("a CRLF file stays CRLF", raw.count(b"\r\n") == raw.count(b"\n") and b"## Release 2026-11-10\r\n" in raw,
          str(raw[:200]))

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
print(f"TRUE_EXIT={1 if FAIL else 0}")
sys.exit(1 if FAIL else 0)
