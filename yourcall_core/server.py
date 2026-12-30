"""The review page's server: one process per session, on this machine only."""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import http.client
import json
import os
import secrets
import shlex
import shutil
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from . import packet, store, verdict

HOST = "127.0.0.1"
LIFETIME = 24 * 3600  # an abandoned review stops; `resume` brings it back
START_TIMEOUT = 20
MAX_BODY = 1024 * 1024
SCRIPT = Path(__file__).resolve().parents[1] / "yourcall.py"
PAGE = Path(__file__).with_name("page")
PAGE_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".mjs": "text/javascript; charset=utf-8"}
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# A preview page may run its own scripts. It gets its own origin, so it cannot read the review, and this
# policy refuses its requests. It is not a network jail (WebRTC gets out): see SECURITY-RECEIPT.md.
HTML_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "img-src data: blob:; font-src data:; media-src data: blob:; frame-ancestors 'self'")


class ServerFailed(RuntimeError):
    pass


def proof(token: str, nonce: str) -> str:
    """Shows that the answering process knows the token, without either side sending it."""
    return hmac.new(token.encode(), nonce.encode("latin-1", "replace"), hashlib.sha256).hexdigest()


def shown(value):
    """What the page is sent: a character that would reorder text on screen arrives as its escape."""
    if isinstance(value, str):
        return verdict.visible(value.replace("\r\n", "\n"))
    if isinstance(value, list):
        return [shown(v) for v in value]
    if isinstance(value, dict):
        return {k: shown(v) for k, v in value.items()}
    return value


def command(anywhere: bool = True) -> list[str]:
    """The words that start this yourcall again, for the way it was started."""
    if f"{os.sep}archive-v0{os.sep}" in sys.prefix:  # uvx: its copy leaves PATH when it exits
        return _uvx()
    ran, found = sys.argv[0], shutil.which("yourcall")
    if found and not found.startswith(sys.prefix + os.sep) and os.path.realpath(found) == os.path.realpath(ran):
        return ["yourcall"]  # installed by uv tool or pipx: on PATH, and it stays there
    if ran.endswith(".py"):  # a checkout. Full paths, unless help is read in the tool's own folder
        here = not anywhere and ran == SCRIPT.name and Path.cwd() == SCRIPT.parent
        return ["python3", ran] if here else [sys.executable, str(SCRIPT)]
    return [os.path.abspath(ran)]  # an environment that may not be on the next shell's PATH


def _uvx() -> list[str]:
    from importlib import metadata  # slow to import, and only uvx needs it

    uvx = "uvx" if shutil.which("uvx") else os.path.join(os.path.dirname(os.environ.get("UV", "")), "uvx")
    try:
        me = metadata.distribution("yourcall")
        origin = json.loads(me.read_text("direct_url.json") or "{}")
    except (metadata.PackageNotFoundError, ValueError):
        return [sys.executable, str(SCRIPT)]
    if not origin:
        return [uvx, f"yourcall@{me.version}"]  # from the package index
    url = origin["url"]
    if "vcs_info" in origin:
        url = f"{origin['vcs_info']['vcs']}+{url}@{origin['vcs_info']['commit_id']}"
    elif url.startswith("file:"):
        url = url2pathname(urlsplit(url).path)
    if origin.get("subdirectory"):
        url = f"{url}#subdirectory={origin['subdirectory']}"
    return [uvx, "--from", url, "yourcall"]


def resume_command(folder: Path) -> str:
    """A command that reopens this review from any folder."""
    return shlex.join([*command(), "resume", folder.name, "--dir", str(folder.parents[2])])


class Review:
    """The session a server is showing. Every change is on disk before the page hears it was saved."""

    def __init__(self, folder: Path, resume: str | None = None):
        self.folder = folder
        self.resume = resume or resume_command(folder)  # worked out by the command the person or agent ran
        self.session, self.saved = store.load(folder)
        self.lock = threading.Lock()
        self.done = threading.Event()
        # Read once: an upgrade while this review is open must not mix two versions of the page.
        self.page = {p.name: (p.read_bytes(), PAGE_TYPES[p.suffix]) for p in PAGE.iterdir() if p.suffix in PAGE_TYPES}

    def state(self) -> dict:
        s = self.session
        decisions = [{k: d[k] for k in ("id", "question", "anchor", "chosen", "alternatives", "pictures", "before", "html")}
                     for d in s["decisions"]]
        return {"id": s["id"], "names": shown([os.path.basename(a["name"]) for a in s["assets"]]), "title": shown(s["title"]),
                "separate": s["listed_by"] != packet.LISTED_BY[0], "unverified": s["unverified"],
                "unlisted_files": shown(s["unlisted_files"]), "decisions": shown(decisions), "top": packet.TOP, "assets": f"/a/{s['asset_key']}/",
                "diff_checked": bool(s.get("diff_checked")), "max_note": packet.MAX_NOTE, "resume": self.resume, "saved": self.saved}

    def apply(self, patch) -> tuple[int, dict]:
        with self.lock:
            if self.saved["status"] == "answered":
                return 409, {"error": "This review was already sent.", "done": True}
            try:
                merged = verdict.merge(self.session["decisions"], self.saved, patch)
            except verdict.BadAnswer as e:
                return 400, {"error": str(e), "saved": self.saved}
            merged["rev"] = self.saved["rev"] + 1
            sending = patch.get("submit") is True
            if sending:
                if patch.get("rev") != self.saved["rev"]:  # sent from a tab that has not seen the latest answers
                    return 409, {"error": "Another tab changed these answers. Check them, then send again.", "saved": self.saved}
                left = verdict.unanswered(self.session["decisions"], merged)
                if left:
                    return 400, {"error": f"{len(left)} still to decide", "saved": self.saved}
                merged = {**merged, "status": "answered", "answered_at": store.now()}
            store.write_json(self.folder / "answers.json", merged)
            self.saved = merged
            if not sending:
                return 200, {"saved": merged}
            try:
                store.record(self.session, merged)
            except OSError:
                pass  # the answer is safe; the command that collects it retries the ledger and reports a failure
            return 200, {"saved": merged, "summary": verdict.result(self.session, merged)["summary"]}


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "yourcall"
    sys_version = ""

    def log_message(self, *args):
        pass

    def reply(self, code: int, body: bytes, kind: str, **headers):
        self.send_response(code)
        base = {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
        for key, value in {**base, **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, value):
        self.reply(code, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def ours(self) -> bool:
        """Refuse other names for this address, which is how a web page would reach a local server."""
        port = self.server.server_address[1]
        self.host = self.headers.get("Host", "")
        if self.host in (f"{HOST}:{port}", f"localhost:{port}"):
            return True
        self.json(403, {"error": "wrong host"})
        return False

    def do_GET(self):
        if not self.ours():
            return
        review = self.server.review
        base = f"/r/{review.session['token']}"
        path = self.path.split("?")[0]
        if path.startswith("/ping/"):
            self.json(200, {"proof": proof(review.session["token"], path[6:])})
        elif path == base:
            self.reply(200, *review.page["index.html"], Content_Security_Policy=PAGE_CSP)
        elif path.startswith("/page/") and path[6:] in review.page and path[6:] != "index.html":
            self.reply(200, *review.page[path[6:]])
        elif path == base + "/state":
            self.json(200, review.state())
        else:
            self.asset(review, path)

    def asset(self, review: Review, path: str):
        prefix = f"/a/{review.session['asset_key']}/"
        number = path[len(prefix):]
        if not path.startswith(prefix) or not number.isascii() or not number.isdigit() or int(number) >= len(review.session["assets"]):
            return self.json(404, {"error": "not found"})
        kind = review.session["assets"][int(number)]["type"]
        self.reply(200, (review.folder / f"asset-{int(number)}").read_bytes(), kind,
                   Content_Security_Policy=HTML_CSP, Cache_Control="private, max-age=86400")

    def do_POST(self):
        if not self.ours():
            return
        if self.path != f"/r/{self.server.review.session['token']}/answers":
            return self.json(404, {"error": "not found"})
        if self.headers.get("Origin", f"http://{self.host}") != f"http://{self.host}":
            return self.json(403, {"error": "wrong origin"})
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()) or int(length) > MAX_BODY:
            return self.json(413, {"error": "too large"})
        try:
            patch = json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            return self.json(400, {"error": "not JSON"})
        try:
            code, body = self.server.review.apply(patch)
        except OSError as e:
            return self.json(500, {"error": f"could not save: {e.strerror}"})
        try:
            self.json(code, body)
        finally:  # the tab may close before it hears the reply
            if self.server.review.saved["status"] == "answered":
                self.server.review.done.set()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """Bind without HTTPServer's socket.getfqdn(host), avoiding reverse DNS lookups that stall on macOS CI."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        pass  # a closed tab is not an error


def _lock(folder: Path):
    """The session's server lock, or None while another process serves it. Freed by the system on a crash."""
    f = open(folder / "server.lock", "a", opener=store.private)
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def serving(folder: Path) -> bool:
    if not (folder / "server.lock").exists():
        return False
    held = _lock(folder)
    if held:
        held.close()
    return held is None


def serve(folder: Path, resume: str | None = None) -> int:
    held = _lock(folder)
    for _ in range(20):  # a waiting command tests the lock for an instant; do not take that for a server
        if held:
            break
        time.sleep(0.05)
        held = _lock(folder)
    if not held:
        return 0
    review = Review(folder, resume)
    if review.saved["status"] == "answered":
        return 0
    try:
        port = int(json.loads((folder / "server.json").read_text())["port"]) % 65536
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        port = 0
    try:
        server = Server((HOST, port), Handler)  # the old port, so a tab left open reconnects
    except OSError:
        server = Server((HOST, 0), Handler)
    server.review = review
    store.write_json(folder / "server.json", {"port": server.server_address[1]})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if review.done.wait(LIFETIME):
        time.sleep(1)  # let the page hear that its answer arrived
    server.shutdown()
    return 0


def _ping(folder: Path, session: dict) -> str | None:
    try:
        port = json.loads((folder / "server.json").read_text())["port"]
        conn = http.client.HTTPConnection(HOST, port, timeout=2)
        try:
            nonce = secrets.token_hex(16)
            conn.request("GET", f"/ping/{nonce}")
            said = str(json.loads(conn.getresponse().read(4096)).get("proof"))
            ok = hmac.compare_digest(said.encode("utf-8", "replace"), proof(session["token"], nonce).encode())
        finally:
            conn.close()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, http.client.HTTPException):
        return None
    return f"http://{HOST}:{port}/r/{session['token']}" if ok else None


def ensure(folder: Path, session: dict) -> str:
    """The page's address, starting a server if none is running. The server is its own session leader, so
    it outlives the shell call that started it."""
    deadline = time.monotonic() + START_TIMEOUT
    child, log = None, folder / "server.log"
    while time.monotonic() < deadline:
        if serving(folder):
            url = _ping(folder, session)
            if url:
                return url
        elif child is None or child.poll() == 0:  # 0: it lost the race for the lock, and the winner may be gone too
            with open(log, "wb", opener=store.private) as out:
                child = subprocess.Popen([sys.executable, str(SCRIPT), "_serve", str(folder), resume_command(folder)], stdin=subprocess.DEVNULL,
                                         stdout=out, stderr=out, start_new_session=True, cwd=os.path.sep)
        elif child.poll() is not None:
            said = log.read_text("utf-8", "replace").strip().splitlines()
            raise ServerFailed(f"the review page could not start: {said[-1] if said else f'exit {child.returncode}'}")
        time.sleep(0.05)
    raise ServerFailed(f"the review page did not start in {START_TIMEOUT} seconds; see {log}")


def wait(folder: Path, seconds: float) -> bool:
    """True once the answer is in, False when time runs out or the server is gone."""
    deadline = time.monotonic() + seconds
    checks = 0
    while True:
        if store.answers(folder)["status"] == "answered":
            return True
        if time.monotonic() >= deadline:
            return False
        checks += 1
        if checks % 8 == 0 and not serving(folder):
            if store.answers(folder)["status"] == "answered":
                return True
            raise ServerFailed("the review page's server stopped; the answers so far are saved")
        time.sleep(0.25)
