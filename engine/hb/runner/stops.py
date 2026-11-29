"""hb.run.stops - every stop a run records has a stable id.

Ids: a review finding keeps its own (`F1`); a gate stop is `G-` plus a hash of the gate's name;
any other stop is `S-` plus a hash of its text. The session
answers a stop itself and asks again; nothing routes an answer.
"""
import hashlib


def short_hash(*parts):
    return hashlib.sha1("\n".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:4]


def gate_id(name):
    return "G-" + short_hash(name)


def other_id(text):
    return "S-" + short_hash(text)


def line(sid, text):
    """The stop as the report and the phase file read it: the id first."""
    return f"[{sid}] {text}"


def raise_stop(j, stops, kind, sid, text):
    """Append the stop to `stops` as its id line and journal it."""
    j.append("stop", id=sid, stop_kind=kind, text=text)
    stops.append(line(sid, text))
    return True


def gates(j, stops, red, why):
    """One stop per red gate, each with its own id, so an answer can rerun exactly it."""
    for g in red:
        raise_stop(j, stops, "gate", gate_id(g["name"]), f"{why}: {g['name']}")


def open_lines(stops):
    """The report's "Yours to rule" rows for the stops."""
    return [f"- {s}" for s in stops or []]
