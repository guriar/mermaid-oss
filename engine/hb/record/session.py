"""hb.record.session - what the session driving a run is doing, read off its host's transcript.

A run keeps the id of the session that drives it (hb.beats.here). The host writes that session's
transcript as it works: one JSON line per message, each tool the session calls among them. This
module reads the tail of that file and says what the session is touching (files, the shell, helpers,
skills, the web, a browser, its memory, other tools), what it called last and how long ago, so the
page can show the inside of a session beside its run. It reads; it writes nothing, and it holds no
line of the transcript longer than one answer.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

# the last stretch of a transcript is what a session is doing now; a long session's file runs to megabytes
TAIL_BYTES = 1_500_000
KINDS = ("files", "shell", "agents", "skills", "web", "browser", "memory", "tools")
FILE_TOOLS = ("Read", "Edit", "Write", "Glob", "Grep", "NotebookEdit")
SHELL_TOOLS = ("Bash", "PowerShell")
AGENT_TOOLS = ("Agent", "Task", "Workflow")
BROWSER = re.compile(r"browser|preview|playwright|chrome|device", re.I)
SESSION_ID = re.compile(r"[0-9A-Za-z-]{8,64}")


def transcripts_dir():
    """Where the host keeps its sessions' transcripts, one folder per directory a session was started in."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def transcript(session_id):
    """The transcript file of `session_id`, or None when the host kept none here."""
    if not SESSION_ID.fullmatch(str(session_id or "")):
        return None
    found = sorted(transcripts_dir().glob(f"*/{session_id}.jsonl"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def kind_of(name, given):
    """(kind, a short word for what was touched) for one tool call."""
    given = given if isinstance(given, dict) else {}
    if name in FILE_TOOLS:
        path = str(given.get("file_path") or given.get("path") or given.get("pattern") or "")
        return ("memory" if "/memory/" in path.replace("\\", "/") else "files"), path.replace("\\", "/").split("/")[-1] or name
    if name in SHELL_TOOLS:
        return "shell", str(given.get("description") or given.get("command") or "")[:90]
    if name in AGENT_TOOLS or "delegate" in name:
        return "agents", str(given.get("description") or given.get("title") or given.get("name") or name)[:90]
    if name == "Skill":
        return "skills", str(given.get("skill") or "")
    if name in ("WebSearch", "WebFetch"):
        return "web", str(given.get("query") or given.get("url") or "")[:90]
    if name.startswith("mcp__"):
        server, _, tool = name[5:].partition("__")
        return ("browser" if BROWSER.search(name) else "tools"), f"{server}: {tool}"
    return "tools", name


def _when(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def read(session_id, now=None):
    """What the session is doing: {found, active, idle_s, mode, model, saying, now, kinds, window_min}. `kinds`
    holds, per kind of thing a session touches, how many calls the tail of its transcript shows, the last few
    and when the last one was. A session whose transcript is not on this machine reads `found: False`."""
    path = transcript(session_id)
    if not path:
        return {"session": session_id, "found": False}
    start = max(0, path.stat().st_size - TAIL_BYTES)
    with open(path, "rb") as f:
        f.seek(start)
        # a read that starts mid-file starts mid-line; that first piece is no message
        lines = f.read().decode("utf-8", errors="replace").splitlines()[1 if start else 0:]
    kinds = {k: {"count": 0, "recent": [], "last": None} for k in KINDS}
    seen = {"mode": None, "model": None, "saying": None, "now": None, "first": None, "last": None, "context_tokens": None}
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        ts = e.get("timestamp")
        if ts:
            seen["first"], seen["last"] = seen["first"] or ts, ts
        if e.get("type") == "mode":
            seen["mode"] = e.get("mode")
        m = e.get("message") if isinstance(e.get("message"), dict) else {}
        if e.get("type") != "assistant" or not isinstance(m.get("content"), list):
            continue
        seen["model"] = m.get("model") or seen["model"]
        use = m.get("usage") or {}
        used = sum(int(use.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        seen["context_tokens"] = used or seen["context_tokens"]
        for b in m["content"]:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and str(b.get("text") or "").strip():
                seen["saying"] = " ".join(str(b["text"]).split())[:240]
            if b.get("type") == "tool_use":
                kind, what = kind_of(str(b.get("name") or ""), b.get("input"))
                k = kinds[kind]
                k["count"] += 1
                k["recent"] = ([what] + [x for x in k["recent"] if x != what])[:5]
                k["last"] = ts
                seen["now"] = {"kind": kind, "tool": b.get("name"), "what": what, "at": ts}
    last, first = _when(seen["last"]), _when(seen["first"])
    idle = round(((now or datetime.now(timezone.utc)) - last).total_seconds()) if last else None
    return {"session": session_id, "found": True, "last": seen["last"], "idle_s": idle,
            # a session mid-turn writes a line every few seconds; two quiet minutes is a turn that ended or a long call
            "active": idle is not None and idle < 120,
            "mode": seen["mode"], "model": seen["model"], "context_tokens": seen["context_tokens"], "saying": seen["saying"],
            "now": seen["now"], "kinds": kinds,
            "window_min": round((last - first).total_seconds() / 60) if last and first else None}
