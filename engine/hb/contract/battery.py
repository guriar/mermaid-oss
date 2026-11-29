"""hb.run.battery - the battery is the drive for a chat item (ruling 14).

Every contract item `held_by: model` is graded here and nowhere else. One that names
`battery: <case set id>` takes its number from the golden set run k times and graded by code
on the call, the card and the venue state, never from a tester's prose. The harness reads the
battery through one contract (docs/battery-contract.md): the runner command the product's
`harness-config.json` names under `battery.command`, given the case set, the venue and k,
prints one JSON line per case try and one summary line. The harness checks that output
against the contract (every case, exactly k tries each, every case the set held last time)
and grades pass^k against the item's bar (`pass_rate`, default DEFAULT_RATE). A factory's audit hands the runner k=1 and
only the cited cases its change adds or rewrites (`changed_ids`), each once in the run: a golden case
is one try on the owner's start, never repeated automatically.

A runner crash, a rate limit, a timeout or malformed output is an environment signature
(hb.run.verdict, `battery-runner`), never BROKEN. A model item with no `battery:`, no runner
on the product, or a case set the runner does not know reads UNMEASURED `no-battery` by name;
the tester seat runs the discovery brief for every model item, and its verdict there is
`found` (new case sentences) or nothing new, never a pass rate. The battery's row is the
item's row whatever the tester seat did: a seat that crashed or left the item out never
erases it, and a find on a WORKS row turns it BROKEN naming the find, since a find is a
product red until the golden set holds it. Every run, score and find is a journal event the
reducer folds; scores live in the record (`battery-scores.json`), and the previous score is
read only from a record with the same case set, k and cases, on this branch's lineage.
"""
import fnmatch
import json
import re
import shlex
import time
from pathlib import Path

from hb.rig import gitops
from hb.runner import hbcall

NO_BATTERY = "no battery:"
RUNNER_FAILED = "battery runner"
SCORES_FILE = "battery-scores.json"
# the runner's exit codes, as the contract names them; 2 is argparse's usage error, never a set's
EXIT_RAN, EXIT_ENVIRONMENT, EXIT_UNKNOWN_SET = 0, 3, 4
# a model item that declares no rate is held to the floor the sittings file
DEFAULT_RATE = "4/5"
# a golden case is one try, never repeated automatically
ONE_TRY = 1


def is_model(item):
    return str((item or {}).get("held_by") or "").strip() == "model"


def case_set(item):
    return str((item or {}).get("battery") or "").strip()


def rate_of(item):
    return (item or {}).get("pass_rate") or DEFAULT_RATE


def parse_rate(rate):
    """(N, M) from "N/M", or None when the text is not a rate."""
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", str(rate or ""))
    if not m:
        return None
    n, total = int(m.group(1)), int(m.group(2))
    return (n, total) if 0 < n <= total else None


def bar(item):
    """The item's bar as a fraction of cases that must pass all k tries."""
    n, m = parse_rate(rate_of(item)) or parse_rate(DEFAULT_RATE)
    return n / m


def command(c):
    """The runner command as argv, or None when the product names none."""
    cmd = str(((c or {}).get("battery") or {}).get("command") or "").strip()
    return shlex.split(cmd) if cmd else None


def try_ok(row):
    """One try passes when the call, the card and the venue state were right and the reply's
    words were not judged off. A missing key is malformed output, not a failed try."""
    for key in ("call_ok", "card_ok", "state_ok"):
        if not isinstance(row.get(key), bool):
            raise ValueError(f"case {row.get('case')} try {row.get('try')}: `{key}` is not a boolean")
    return row["call_ok"] and row["card_ok"] and row["state_ok"] and row.get("reply_judge") != "off"


def parse_output(text):
    """(case rows, summary) from the runner's stdout; a line that is not JSON is skipped,
    since a runner may print its own progress. Raises ValueError when no summary line came."""
    cases, summary = [], None
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if "case" in row:
            cases.append(row)
        elif "cases" in row and "k" in row:
            summary = row
    if summary is None:
        raise ValueError("no summary line")
    return cases, summary


def validate(cases, summary, k, known):
    """{case: [try ok, ...]} once the output holds what the contract promises: at least one
    case, as many as the summary says, exactly k tries each (`k` asked, else the summary's),
    no try the runner marked rate limited, and every case of `known` (the cases it was handed, or the set's cases on its
    last record). Raises ValueError naming what is missing; a runner that drops an errored
    case would otherwise raise pass^k."""
    by_case = {}
    for row in cases:
        if row.get("rate_limited"):
            raise ValueError(f"case {row.get('case')} try {row.get('try')} was rate limited, not measured")
        by_case.setdefault(str(row.get("case")), []).append(try_ok(row))
    if not by_case:
        raise ValueError("zero case lines")
    if summary.get("cases") != len(by_case):
        raise ValueError(f"the summary says {summary.get('cases')} cases and {len(by_case)} were printed")
    want = int(k or summary.get("k") or 0)
    short = sorted(cid for cid, tries in by_case.items() if len(tries) != want)
    if want < 1 or short:
        raise ValueError(f"k is {want} and these cases ran another count of tries: {', '.join(short[:5]) or 'all'}")
    dropped = sorted(set(known or []) - set(by_case))
    if dropped:
        raise ValueError(f"cases the runner was handed, or the set held on its last record, are missing: {', '.join(dropped[:5])}")
    return by_case


def grade(by_case, cases, summary, item, k):
    """{pass_k, k, cases, case_ids, failed, says} from the validated case lines: a case passes
    when every try passed; pass^k is the share of cases that did. The summary's own pass_k is
    the runner's word and is kept beside, never graded from."""
    says = {str(r.get("case")): str(r["say"]) for r in cases if r.get("say")}
    failed = sorted(cid for cid, tries in by_case.items() if not all(tries))
    total = len(by_case)
    return {"set": case_set(item), "k": int(k or summary.get("k")), "cases": total, "case_ids": sorted(by_case),
            "failed": failed, "pass_k": round((total - len(failed)) / total, 4), "bar": rate_of(item), "says": says,
            "ask_rate": summary.get("ask_rate"), "extra_calls": summary.get("extra_calls"),
            "runner_pass_k": summary.get("pass_k")}


def _row(item, state, substate, observed, venue, **extra):
    return {"item": item["item"], "state": state, "substate": substate, "observed": observed, "seen": observed,
            "situation": f"the golden case set {case_set(item) or '(none named)'} on the venue",
            "paths_tried": ["battery"], "scenario": None, "capture": None, "video": None, "plan": None,
            "tenant_id": (venue or {}).get("tenant_id"), "no_venue": None if (venue or {}).get("tenant_id") else "the battery runner signed in itself",
            "evidence": [], **extra}


def _no_battery(j, item, venue, code, why, evidence=None, exit_code=None):
    """The UNMEASURED no-battery row; `code` is the journal's short reason, `why` the row's sentence."""
    j.append("battery-run", item=item["item"], set=case_set(item) or None, state="no-battery", why=code, exit=exit_code)
    return _row(item, "UNMEASURED", "no-battery", f"{NO_BATTERY} {why}; the tester seat drove discovery only", venue,
                evidence=evidence or []), {}


def cited_ids(item, owed=True):
    """The golden case ids a model item cites: under `golden` the cases it is proven by, and under
    `golden_owed` the ones the run writes; the only ones the battery may run for it."""
    item = item or {}
    return [str(i) for i in list(item.get("golden") or []) + list(item.get("golden_owed") or [] if owed else [])]


def unknown_golden_ids(wt, c, items, owed_ok=True):
    """One problem line per model item citing a golden id the product's golden file does not
    hold; none when the product names no golden file. A case the run owes may be absent while the
    run is open (`owed_ok`), and the landing asks again with it False."""
    path = golden_path(wt, c)
    if not path or not path.is_file():
        return []
    known = {case.get("id") for case in golden_cases(path, wt, c)}
    return [f"{it.get('item') or it.get('id')} cites golden case {i}, which is not in {path.name} or its territories"
            + (" yet; the run owes it" if i in (it.get("golden_owed") or []) else "")
            for it in items for i in cited_ids(it, owed=not owed_ok) if i not in known]


def _argv(cmd, item, venue, k, out_dir):
    argv = list(cmd) + ["--set", case_set(item), "--out", str(out_dir)]
    if item.get("ids"):
        argv += ["--ids", ",".join(item["ids"])]
    for flag, key in (("--origin", "origin"), ("--env-file", "env_file"), ("--tenant-id", "tenant_id")):
        if (venue or {}).get(key):
            argv += [flag, str(venue[key])]
    if k:
        argv += ["--k", str(k)]
    return argv


def _names_unknown_set(text, set_id):
    """True when the runner's last JSON line names the set it does not know."""
    return str(hbcall.last_json(text).get("unknown_set") or "") == set_id


def run_one(j, c, item, venue, wt, evidence, timeout_min, base_sha):
    """(receipt row, {case: say}) for one model item: the runner run once,
    its output kept under the evidence folder, checked against the contract, graded, and the
    `battery-run` event written."""
    if not case_set(item):
        return _no_battery(j, item, venue, "no case set", "the item names no golden case set (`battery:`)")
    cmd = command(c)
    if not cmd:
        return _no_battery(j, item, venue, "no runner", f"the product names no battery runner (harness-config `battery.command`); "
                                           f"case set {case_set(item)} was not run")
    if item.get("ids") is not None and not item["ids"]:
        return _no_battery(j, item, venue, "no cited cases", f"the item cites no golden case of set {case_set(item)} "
                           "(`golden:`); the battery runs only the cases an item cites")
    out_dir = Path(evidence or j.dir / "evidence") / "battery" / item["item"]
    out_dir.mkdir(parents=True, exist_ok=True)
    k = item.get("k") or ((c or {}).get("battery") or {}).get("k")
    t0 = time.time()
    rc, o, e = hbcall.call(_argv(cmd, item, venue, k, out_dir), cwd=wt, timeout=timeout_min * 60)
    (out_dir / "runner.out").write_text(o or "", encoding="utf-8")
    (out_dir / "runner.err").write_text(e or "", encoding="utf-8")
    took = round((time.time() - t0) / 60, 2)
    evidence_paths = [str(out_dir / "runner.out")]
    if rc == EXIT_UNKNOWN_SET and _names_unknown_set(o, case_set(item)):
        return _no_battery(j, item, venue, "unknown case set", f"the runner does not know case set {case_set(item)}",
                           evidence=evidence_paths, exit_code=rc)

    def failed(why, **facts):
        j.append("battery-run", item=item["item"], set=case_set(item), state="runner-failed", why=why, minutes=took, **facts)
        return _row(item, "UNMEASURED", "battery-runner", f"{RUNNER_FAILED} {why}", venue, evidence=evidence_paths), {}
    if rc != EXIT_RAN:
        kind = {EXIT_ENVIRONMENT: "rate limited or the venue unreachable", 124: "timed out", 2: "refused its arguments"}.get(rc, "crashed")
        return failed(f"{kind} (exit {rc}): {(e or o)[-200:]}", exit=rc)
    # a run of the cited cases owes every case it was handed; a whole set owes the cases its last record held
    known = item["ids"] if item.get("ids") else (last_record(wt, case_set(item), base_sha) or {}).get("case_ids")
    try:
        cases, summary = parse_output(o)
        score = grade(validate(cases, summary, k, known), cases, summary, item, k)
    except ValueError as ex:
        return failed(f"output malformed: {ex}")
    score["previous"] = previous_score(wt, score, base_sha)
    score["minutes"] = took
    passed = score["pass_k"] >= bar(item)
    observed = (f"battery {score['set']}: pass^k {score['pass_k']} over {score['cases']} cases, k {score['k']}, "
                f"bar {score['bar']}" + (f"; failed: {', '.join(score['failed'])}" if score["failed"] else ""))
    row = _row(item, "WORKS" if passed else "BROKEN", None if passed else "failed", observed, venue,
               evidence=evidence_paths, battery={k_: v for k_, v in score.items() if k_ != "says"})
    j.append("battery-run", item=item["item"], set=score["set"], state=row["state"], pass_k=score["pass_k"], k=score["k"],
             cases=score["cases"], failed=score["failed"], bar=score["bar"], previous=score["previous"], minutes=took)
    return row, score["says"]


def run_all(j, c, items, venue, wt, evidence, timeout_min, base_sha):
    """{item id: (row, says)} for every model item, each run once before any tester sits, so
    the discovery brief can list the golden cases the battery holds."""
    return {it["item"]: run_one(j, c, it, venue, wt, evidence, timeout_min, base_sha)
            for it in items or [] if is_model(it)}


def fold(rows, items, scores, j, finds=None):
    """The rows with the battery's row standing for every model item of `items`, whatever the
    tester seat wrote, crashed on or left out. The tester's `found` rides the row and is
    journaled as `tester-find`; a find on a WORKS row makes it BROKEN naming the find.
    `finds` are the discovery seat's; each model item's row carries how many it proposed."""
    model = [it for it in items or [] if is_model(it)]
    tester = {str(r.get("item")): r for r in rows or []}
    ours = {it["item"]: dict(_measured(it, tester.get(it["item"]), scores, j),
                             proposed=sum(1 for f in finds or [] if f.get("item") == it["item"])) for it in model}
    out = [ours.get(str(r.get("item")), r) for r in rows or []]
    return out + [ours[it["item"]] for it in model if it["item"] not in tester]


def _measured(item, tester_row, scores, j):
    found = [str(f) for f in ((tester_row or {}).get("found") or []) if str(f).strip()]
    row, _ = scores.get(item["item"]) or (None, {})
    if row is None:
        row = _row(item, "UNMEASURED", "no-battery", f"{NO_BATTERY} the battery did not run for this item", None)
    if tester_row is not None:
        j.append("tester-find", item=item["item"], set=case_set(item) or None, found=found)
    row = dict(row, found=found)
    if found and row["state"] == "WORKS":
        row.update(state="BROKEN", substate="failed",
                   observed=f"{row['observed']}; the tester broke the act in a case the golden set does not hold: {found[0]}")
    return row


# ── the golden file: frozen cases and proposed ones (Q4) ─────────────────────


def golden_path(wt, c):
    """The product's golden file, named under `battery.golden`, or None."""
    rel = str(((c or {}).get("battery") or {}).get("golden") or "").strip()
    return Path(wt) / rel if rel else None


def _read_golden(path):
    """(parsed, text with LF newlines, the newline the file uses)."""
    raw = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    return json.loads(text), text, newline


def golden_cases(path, wt=None, c=None):
    """Every frozen case: the golden file's own `cases`, those of each territory file beside it under
    `territories/`, and those of each file `battery.cases` names (a glob from the repo root), which is
    where a product that keeps its cases beside their code puts them."""
    golden, _, _ = _read_golden(path)
    cases = list(golden.get("cases") or [])
    files = sorted((path.parent / "territories").glob("*.json"))
    files += sorted(Path(wt).glob(_cases_glob(c))) if wt and _cases_glob(c) else []
    for f in files:
        cases += json.loads(f.read_text(encoding="utf-8")).get("cases") or []
    return cases


def _cases_glob(c):
    return str(((c or {}).get("battery") or {}).get("cases") or "").strip()


def changed_ids(wt, c, base_sha):
    """The ids of the golden cases this change adds or rewrites: every case of the golden file and its
    territories that reads otherwise at the base. None when the product names no golden file, so
    nothing tells a kept case from a new one."""
    path = golden_path(wt, c)
    if not path or not path.is_file():
        return None
    rel = Path(str(((c or {}).get("battery") or {}).get("golden"))).as_posix()
    before = []
    names = [rel] + _listed(wt, base_sha, f"{Path(rel).parent.as_posix()}/territories/")
    if _cases_glob(c):
        rc, tracked, _ = gitops.git(wt, "ls-tree", "-r", "--name-only", base_sha)
        names += [n.strip() for n in (tracked or "").splitlines() if rc == 0 and fnmatch.fnmatch(n.strip(), _cases_glob(c))]
    for name in names:
        rc, text, _ = gitops.git(wt, "show", f"{base_sha}:{name}")
        try:
            before += (json.loads(text) if rc == 0 else {}).get("cases") or []
        except ValueError:
            continue
    labels = set(((c or {}).get("battery") or {}).get("labels") or [])

    def checked(case):  # a label (`battery.labels`) describes a case; changing it changes nothing the case checks
        return {k: v for k, v in case.items() if k not in labels} if isinstance(case, dict) else case

    was = {case.get("id"): checked(case) for case in before}
    return {case.get("id") for case in golden_cases(path, wt, c) if was.get(case.get("id")) != checked(case)}


def _listed(wt, sha, folder):
    rc, names, _ = gitops.git(wt, "ls-tree", "--name-only", sha, folder)
    return [n.strip() for n in (names or "").splitlines() if n.strip().endswith(".json")] if rc == 0 else []


# ── scores in the record ─────────────────────────────────────────────────────


def write_scores(evidence, receipts, tip, run_id, base_sha=None):
    """battery-scores.json beside the record: one entry per case set measured on this run,
    with what a later comparison must agree on (k, the case ids) and where it stood."""
    scores = {}
    for r in receipts or []:
        b = r.get("battery")
        if b and b.get("set"):
            scores[b["set"]] = {**{k: b.get(k) for k in ("pass_k", "k", "cases", "case_ids", "failed", "bar")},
                                "tip": tip, "base": base_sha, "run_id": run_id}
    if scores:
        (Path(evidence) / SCORES_FILE).write_text(json.dumps(scores, indent=2), encoding="utf-8")
    return scores


def _records(wt, set_id):
    """(commit, entry) for every record commit that scored `set_id`, newest first."""
    rc, o, _ = gitops.git(wt, "log", "--all", "--format=%H", "--name-only", "--", f"evidence/*/{SCORES_FILE}")
    if rc != 0 or not o.strip():
        return
    sha = None
    for line in o.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.endswith(SCORES_FILE):
            sha = line
            continue
        rc, text, _ = gitops.git(wt, "show", f"{sha}:{line}")
        try:
            hit = (json.loads(text) if rc == 0 else {}).get(set_id)
        except ValueError:
            hit = None
        if hit:
            yield sha, hit


def _on_lineage(wt, tip, base_sha):
    """True when the record's tip is in this branch's history at or before the PR's base."""
    if not tip or not base_sha:
        return False
    rc, _, _ = gitops.git(wt, "merge-base", "--is-ancestor", str(tip), str(base_sha))
    return rc == 0


def last_record(wt, set_id, base_sha):
    """The newest record of `set_id` on this branch's lineage, whatever its k: the cases the set
    held last time, which a run must not drop."""
    for sha, hit in _records(wt, set_id):
        if _on_lineage(wt, hit.get("tip"), base_sha):
            return dict(hit, commit=sha)
    return None


def previous_score(wt, score, base_sha):
    """The score this one is compared with: the newest record of the same set, k and cases
    whose tip is on this branch's lineage (an ancestor of the PR's base), never a sibling
    branch's, another k's or a grown set's."""
    for sha, hit in _records(wt, score["set"]):
        if (hit.get("k") == score["k"] and sorted(hit.get("case_ids") or []) == score["case_ids"]
                and _on_lineage(wt, hit.get("tip"), base_sha)):
            return dict(hit, commit=sha)
    return None


def report_lines(receipts):
    """The record's battery section: pass^k per item against the last comparable score, the
    model items with no battery by name, and every tester find as a proposed golden case."""
    scores, finds = [], []
    for r in receipts or []:
        b = r.get("battery")
        if b:
            prev = b.get("previous") or {}
            last = (f"last {prev.get('pass_k')} at {str(prev.get('tip') or '')[:9]}" if prev else "no comparable earlier score")
            scores.append(f"{r.get('item')} {b.get('set')}: pass^k {b.get('pass_k')} (k {b.get('k')}, {b.get('cases')} cases, "
                          f"bar {b.get('bar')}), {last}" + (f"; failed {', '.join(b.get('failed') or [])}" if b.get("failed") else ""))
        elif str(r.get("observed") or "").startswith(NO_BATTERY):
            scores.append(f"{r.get('item')}: {r.get('observed')}")
        for f in r.get("found") or []:
            finds.append(f"{r.get('item')}: {f}")
    sections = []
    if scores:
        sections.append(("Battery, pass^k against the last comparable score", scores))
    if finds:
        sections.append(("Proposed golden cases (tester finds, for the golden file)", finds))
    return sections
