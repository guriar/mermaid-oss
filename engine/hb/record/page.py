"""hb.record.page - the live map, served on this machine.

    hb page [--port 4950] [--detach | --install | --uninstall]

One small server over the read model (hb.record.view) for every product on the machine: the map, which
shows each open factory run with the stage it is at, what it waits on and what its session is doing; one
run's record; the inside of a session (hb.record.session); and the files a run left in its evidence
folder. The page reads; it does not steer: the owner talks to the session in the chat. Each request reads
the journals now, and the open page asks again on a timer. It listens on loopback only and serves no file
outside a run's own evidence folder. A run's open starts it when nothing answers on the port (`--detach`
does the same by hand); `--install` hands it to a scheduled task so it outlives every chat
(hb.record.pagehost).
"""
import contextlib
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote

from hb.rig.common import canon, now_iso, out, state_dir
from hb.record import pagehost
from hb.record import session
from hb.record import view

PAGE = Path(__file__).with_name("page.html")


@contextlib.contextmanager
def _in(product):
    """Stand in one product while its runs are read: its config, its runs folder, its file addresses. The
    server answers one request at a time, so nothing else reads from the wrong product meanwhile."""
    was = os.getcwd()
    os.chdir(product["root"])
    try:
        with view.at(product["runs"], f"/file/{product['name']}"):
            yield
    finally:
        os.chdir(was)


def _products():
    """The machine's products; the one this server was started in is always among them."""
    rows = pagehost.products()
    if not rows:
        pagehost.note_product(canon())
        rows = pagehost.products()
    return rows


def the_map():
    """Every product's open runs as cards, with what the machine says about its host."""
    rows = []
    for p in _products():
        try:
            with _in(p):
                rows.append({"name": p["name"], "root": p["root"], **view.home()})
        except OSError as ex:
            rows.append({"name": p["name"], "root": p["root"], "live": [], "quiet": 0, "finished": [], "why": str(ex)[:200]})
    return {"at": now_iso(), "products": rows, "thread_url": pagehost.machine_settings().get("thread_url")}


def _evidence_file(run_id, rel):
    """A file under the run's own evidence folder, or None: nothing outside it is served."""
    base = (view.root() / run_id / "evidence").resolve()
    p = (base / rel).resolve()
    return p if p.is_file() and base in p.parents else None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parts = [x for x in unquote(self.path.split("?")[0]).split("/") if x]
        if not parts:
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if parts == ["api", "ping"]:
            return self._send(200, {"engine": str(pagehost.entry_path())})
        if parts == ["api", "map"]:
            return self._send(200, the_map())
        if parts[:2] == ["api", "session"] and len(parts) == 3:
            return self._send(200, session.read(parts[2]))
        product = next((p for p in _products() if len(parts) >= 3 and p["name"] == parts[2 if parts[0] == "api" else 1]), None)
        if product and parts[:2] == ["api", "run"] and len(parts) == 4:
            with _in(product):
                v = view.run(parts[3])
            return self._send(200 if v else 404, dict(v, product=product["name"]) if v else {"why": "no such run"})
        if product and parts[0] == "file" and len(parts) >= 4:
            with _in(product):
                p = _evidence_file(parts[2], "/".join(parts[3:]))
            if p:
                ctype = mimetypes.guess_type(p.name)[0] or "text/plain; charset=utf-8"
                return self._send(200, p.read_bytes(), ctype)
        return self._send(404, {"why": "not found"})


def cmd_page(a):
    if a.install or a.uninstall:
        r = (pagehost.install if a.install else pagehost.uninstall)(pagehost.page_port(a.port))
        out(r, 0 if r["verdict"] in ("installed", "uninstalled", "not-windows") else 1)
    if sys.stdout is None:
        # pythonw, as the scheduled task starts it, has no console: what it says goes to the log
        sys.stdout = sys.stderr = open(state_dir() / "page.out", "a", encoding="utf-8", buffering=1)
    if a.detach:
        r = pagehost.ensure_running(a.port)
        out({"verdict": "running" if r.get("up", True) else "not-up", **r}, 0 if r.get("up", True) else 1)
    port = pagehost.page_port(a.port)
    pagehost.note_product(canon())
    # one request at a time: reading a product means standing in it
    server = HTTPServer(("127.0.0.1", port), Handler)
    print(json.dumps({"page": f"http://127.0.0.1:{port}/", "ok": True}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        out({"verdict": "stopped"}, 0)


def register(sub):
    s = sub.add_parser("page", help="the live map: every product's open factory runs, where each stands and what its session "
                                    "is doing, at http://127.0.0.1:4950/")
    s.add_argument("--port", type=int)
    s.add_argument("--detach", action="store_true", help="start the server as its own process unless the port already answers")
    s.add_argument("--install", action="store_true", help="Windows: a scheduled task keeps the page up at logon and restarts it within a minute")
    s.add_argument("--uninstall", action="store_true", help="remove that task and stop the page")
