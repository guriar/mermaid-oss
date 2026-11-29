"""hb.runner.usage - what a run's seats spent, by role, for the PR's time and cost.

Only a seat that ended counts; a working seat's spend is unknown until then. A seat's helpers spend
under the seat (A17): their calls, tokens and minutes ride its seat line and the run's total, and the
skills a seat invoked ride beside them (Q6).
"""
import json

from hb.runner import adapters

HELPER_TOOLS = ("Agent", "Task")
SKILL_TOOL = "Skill"


def helpers(stream):
    """{"calls", "tokens", "minutes", "skills_invoked"} the seat's helpers spent and the skills
    the seat itself invoked, read off its stream-json, or None when it did neither. Each helper's
    result carries its own totals; a stream without them sums the helper's turns, which carry a
    `parent_tool_use_id`, and leaves minutes unknown."""
    calls, tokens, ms, turn_tokens = set(), 0, 0, 0
    skills = []
    try:
        f = open(stream, encoding="utf-8", errors="replace")
    except (OSError, TypeError):
        return None
    with f:
        for line in f:
            if '"tool_use' not in line and '"parent_tool_use_id"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            # a user turn's message can be a bare string, not a dict
            message = o.get("message") if isinstance(o.get("message"), dict) else {}
            content = message.get("content") or []
            if o.get("type") == "assistant" and o.get("parent_tool_use_id"):
                u = message.get("usage") or {}
                turn_tokens += adapters.context_of(u) + int(u.get("output_tokens") or 0)
                continue
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                if block.get("name") in HELPER_TOOLS:
                    calls.add(block.get("id"))
                elif block.get("name") == SKILL_TOOL:
                    name = str((block.get("input") or {}).get("skill") or "").strip()
                    if name and name not in skills:
                        skills.append(name)
            done = o.get("tool_use_result")
            results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"] if isinstance(content, list) else []
            ids = {b.get("tool_use_id") for b in results}
            if isinstance(done, dict) and ids & calls:
                tokens += int(done.get("totalTokens") or 0)
                ms += int(done.get("totalDurationMs") or 0)
    if not calls and not skills:
        return None
    return {"calls": len(calls), "tokens": tokens or turn_tokens or None,
            "minutes": round(ms / 60000, 1) if ms else None, "skills_invoked": skills}


# the seat roles on the new shape (Q9): a fix round is the builder's, the second reader is the
# review's, an old run's drive is the audit's; there is no fix or verify line
SEAT_ROLES = ("build", "review", "discovery", "audit", "merge")
ROLE_OF = {"fix": "build", "codex": "review", "verify": "audit"}


def label_role(label):
    """The role a seat label names: `verify.2` and `merge-8` are a verify and a merge seat."""
    return str(label or "").split(".")[0].split("-")[0]


def seat_role(label):
    """The role a seat's cost counts under."""
    return ROLE_OF.get(label_role(label), label_role(label))


def ended_seats(evs):
    """The seat lines that count toward spend: a seat that ended, never a merged duplicate."""
    return [e for e in evs if e.get("kind") == "seat" and e.get("state") not in ("started", None) and not e.get("merged")]


def spent(evs):
    """The one sum of what a run's seats spent, read by the PR: {"minutes", "usd", "by_role" (minutes),
    "peak_context_tokens", "helpers" (calls, tokens, minutes), "skills" (by role)}; a Codex seat's
    minutes are not Claude's and are left out."""
    minutes = usd = 0.0
    by_role, skills, peak = {}, {}, 0
    helped = {"calls": 0, "tokens": 0, "minutes": 0.0}
    for e in ended_seats(evs):
        u = e.get("usage") if isinstance(e.get("usage"), dict) else {}
        role = seat_role(e.get("seat"))
        peak = max(peak, int(u.get("peak_context_tokens") or 0))
        for k in helped:
            helped[k] += (u.get("helpers") or {}).get(k) or 0
        for name in (u.get("helpers") or {}).get("skills_invoked") or []:
            if name not in skills.setdefault(role, []):
                skills[role].append(name)
        if e.get("runtime") == "codex":
            continue
        m, cost = float(e.get("minutes") or 0), float(u.get("cost_usd") or 0)
        minutes, usd = minutes + m, usd + cost
        by_role[role] = by_role.get(role, 0) + m
    return {"minutes": round(minutes, 1), "usd": round(usd, 2),
            "by_role": {k: round(v) for k, v in by_role.items()}, "peak_context_tokens": peak or None,
            "helpers": dict(helped, minutes=round(helped["minutes"], 1)), "skills": skills}
