#!/usr/bin/env python3
"""yourcall: show a person the decisions an agent made, get a yes, a no or another option for each."""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime
import json
import math
import os
import select
import shlex
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

try:
    import fcntl  # noqa: F401  the page and the ledger are guarded by POSIX file locks
except ImportError:
    print("yourcall: this needs macOS or Linux; Windows is not supported", file=sys.stderr)
    raise SystemExit(3) from None

from yourcall_core import extract, packet, server, store, verdict

DEMO = Path(__file__).resolve().parent / "yourcall_core" / "demo"
MAX_INPUT = 4 * 1024 * 1024
STDIN_TIMEOUT = 30
WAIT = 100  # under the two minutes many agent shells allow

HELP = """usage: @yc review PACKET|- [--diff FILE] [--wait SEC] [--no-open] [--ledger FILE] [--json]
       @yc resume ID [--wait SEC] [--no-open] [--after N] [--json]
       @yc status [ID] [--after N] [--json]
       @yc check PACKET|- [--diff FILE] [--json]
       @yc extract DIFF|- --request FILE (--with CMD | --print-prompt) [--json]
       @yc demo | guide
review opens a page on this machine where a person rules on each decision, then prints what to change.
  --diff FILE       flag code that is not in this diff, and changed files no decision mentions.
                    plain git diff leaves new files out; the guide has a command that keeps them
  --wait SEC        how long to wait for the answer (default 100); the page stays open after that
  --no-open         print the address, open no browser (or set BROWSER to your own command)
  --ledger FILE     the .jsonl file rulings are logged in (default .decisions.jsonl in the project)
resume waits again, reopening the page if it stopped. status reads a review, or lists them, without waiting.
check validates a packet and opens nothing. demo keeps its files in a new temporary folder.
extract has a separate process list the decisions from the request and the diff, and writes a packet.
  --with CMD        reads a prompt on stdin, prints the packet, e.g. 'claude -p' or 'codex exec -'
  --print-prompt    print that prompt instead, to run in any fresh context
Every command takes --dir DIR, the project that keeps .yourcall/ (default: this repo, or this folder).
Exit: 0 listed items accepted, 1 something changed, noted or missing, 2 bad call,
      3 no answer yet, or the page or extractor failed. 3 is never a yes.
"""

GUIDE = """yourcall: get a person's ruling on the taste and design decisions you made unasked.
1. List each decision the request left open in T/packet.json (T: a temp folder outside the repo):
{"schema":"yourcall-packet/1","title":"Settings","decisions":[{"id":"save",
 "question":"When do changes save?","impact":"high|medium|low",
 "anchor":{"file":"src/form.tsx","line":40,"diff":"@@ -40 +40 @@\\n-  onSubmit\\n+  onChange"},
 "chosen":{"label":"On every change","tradeoff":"No lost edits, but no way to cancel"},
 "alternatives":[{"label":"Save button","tradeoff":"Clear moment to commit, but edits can be lost"}]}]}
 Or anchor {"image":"after.png","before":"before.png"} or {"html":"page.html"} (one file, no network).
 Paths start at T.
 Visual choice: a same-size "image" per option.
2. At the repo root. BASE: the commit you started from. The index copy adds new files; yours is untouched.
 (cp -p "$(git rev-parse --git-path index)" T/i && export GIT_INDEX_FILE=T/i && git add -N . &&
 git diff --no-color --no-ext-diff BASE -- . ':!.decisions.jsonl') > T/c.diff
 @yc review T/packet.json --diff T/c.diff
3. Exit 1: "use" replaces what you built, "keep" keeps it; follow each note and "missing".
 Rejected with no note: ask what they want. Do not guess.
 Exit 0: listed items accepted, not the whole change.
 Exit 3: a failure, or no answer yet (run stderr's resume command until 0 or 1). Never a yes.
Stronger: a fresh context writes the packet (minutes).
It sees every new file: check git status -uall.
 @yc extract T/c.diff --request request.md --with 'claude -p'
"""


def me() -> str:
    """How to type this command again, from here."""
    return shlex.join(server.command(anywhere=False))


class Stop(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def usage(message: str) -> Stop:
    return Stop(2, f"{message} (see {me()} --help)")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise usage(message)


def seconds(raw: str) -> float:
    value = float(raw)
    if not (math.isfinite(value) and 0 <= value <= 86400):
        raise argparse.ArgumentTypeError("must be from 0 to 86400 seconds")
    return value


def cursor(raw: str) -> int:
    value = int(raw)
    if value < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return value


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = Parser(prog="yourcall", add_help=False, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", parser_class=Parser)

    def command(name: str, run, **flags):
        p = commands.add_parser(name, add_help=False, allow_abbrev=False)
        for flag, spec in {"json": {"action": "store_true"}, "dir": {}, **flags}.items():
            p.add_argument(("" if spec.pop("bare", False) else "--") + flag.replace("_", "-"), **spec)
        p.set_defaults(run=run)

    page = {"wait": {"type": seconds, "default": WAIT}, "no_open": {"action": "store_true"}}
    command("review", review, packet={"bare": True}, diff={}, ledger={}, **page)
    command("resume", resume, id={"bare": True}, after={"type": cursor, "default": 0}, **copy.deepcopy(page))
    command("status", status, id={"bare": True, "nargs": "?"}, after={"type": cursor, "default": 0})
    command("check", check, packet={"bare": True}, diff={})
    command("extract", extract_packet, diff={"bare": True}, request={"required": True}, **{"with": {}}, print_prompt={"action": "store_true"})
    command("demo", demo, ledger={}, **copy.deepcopy(page))
    command("_serve", lambda o: server.serve(Path(o.folder), o.resume), folder={"bare": True}, resume={"bare": True})  # internal: the page's own process
    o = parser.parse_args(argv)
    if o.command is None:
        raise usage("give a command: review, resume, status, check, extract, demo or guide")
    if o.dir and not os.path.isdir(o.dir):
        raise usage(f"--dir {o.dir} is not a folder")
    o.project = Path(o.dir).resolve() if o.dir else store.root(Path.cwd())
    return o


def read_stdin() -> bytes:
    """All of stdin. A closed stdin is empty; a pipe nobody fills is an error, not a hang."""
    if sys.stdin is None:
        return b""
    fd, chunks, size = sys.stdin.fileno(), [], 0
    deadline = time.monotonic() + STDIN_TIMEOUT
    while size <= MAX_INPUT:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise Stop(3, f"nothing finished arriving on stdin in {STDIN_TIMEOUT} seconds")
        chunk = os.read(fd, 65_536)
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


def read_text(name: str, what: str, lossy: bool = False) -> str:
    try:
        if name == "-":
            data = read_stdin()
        else:
            with open(name, "rb") as f:
                data = f.read(MAX_INPUT + 1)
    except OSError as e:
        raise usage(f"cannot read the {what} {name}: {e.strerror}") from None
    if len(data) > MAX_INPUT:
        raise usage(f"the {what} is over {MAX_INPUT // 1024 // 1024} MB; split it")
    if not data.strip():
        raise usage(f"the {what} is empty")
    try:
        return data.decode("utf-8", "replace" if lossy else "strict")
    except UnicodeDecodeError:
        raise usage(f"the {what} is not UTF-8 text") from None


def emit(value: str) -> None:
    try:
        sys.stdout.write(value)
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader hung up (`| head`): point stdout at /dev/null so exit does not trace.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def as_json(value) -> str:
    return verdict.as_json(value) + "\n"


def say(message: str) -> None:
    """Tell the person, if anyone is listening. A closed stderr must not change the exit code."""
    if sys.stderr is None:
        return
    try:
        print(f"yourcall: {verdict.visible(message)}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        os.dup2(os.open(os.devnull, os.O_WRONLY), 2)  # or the flush at exit turns the code into 120


def open_page(url: str) -> None:
    """Whatever the browser command prints stays out of the result on stdout."""
    keep, quiet = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(quiet, 1)
        webbrowser.open(url)
    finally:
        os.dup2(keep, 1)
        os.close(keep)
        os.close(quiet)


def bad_packet(e: packet.BadPacket) -> Stop:
    shown = "\n".join(f"  {p}" for p in e.problems[:20])
    more = f"\n  and {len(e.problems) - 20} more" if len(e.problems) > 20 else ""
    return Stop(2, f"the packet needs fixing:\n{shown}{more}\nshape: {packet.SHAPE}\nsee {me()} guide or {me()} --help")


def load_packet(name: str) -> dict:
    try:
        return packet.loads(read_text(name, "packet"))
    except packet.BadPacket as e:
        raise bad_packet(e) from None


def against_diff(found: dict, name: str | None) -> dict | None:
    return packet.check_against_diff(found["decisions"], read_diff(name)) if name else None


def read_diff(name: str) -> str:
    """A diff that names no files would count as checked with nothing left out, so it is refused."""
    diff = read_text(name, "diff", lossy=True)
    if not packet.diff_files(diff):
        raise usage("the diff names no changed files. Make it with git diff --no-color --no-ext-diff, from the commit the work started at")
    return diff


def find(project: Path, ident: str) -> Path:
    folder = store.find(project, ident)
    if folder is None:
        raise usage(f"no review {ident!r} under {project}; list them with {me()} status --dir {shlex.quote(str(project))}")
    return folder


# ---- commands

def review(o) -> int:
    if o.packet == "-" and o.diff == "-":
        raise usage("only one of the packet and --diff can come from stdin")
    found = load_packet(o.packet)
    base = Path.cwd() if o.packet == "-" else Path(o.packet).resolve().parent
    ledger = Path(o.ledger).resolve() if o.ledger else o.project / store.LEDGER
    try:
        folder = store.create(o.project, found, base, ledger=ledger, against=against_diff(found, o.diff))
    except store.BadAsset as e:
        raise usage(str(e)) from None
    except OSError as e:
        raise usage(f"cannot write {e.filename or ledger}: {e.strerror}") from None
    return show(o, folder)


def demo(o) -> int:
    """The sample review, in a project of its own: its made-up rulings have no place in a real ledger."""
    o.packet, o.diff, o.after = str(DEMO / "packet.json"), str(DEMO / "change.diff"), 0
    if o.dir:
        return review(o)
    o.project = Path(tempfile.mkdtemp(prefix="yourcall-demo-")).resolve()
    say(f"the demo keeps its files in {o.project}; your own ledger is not touched")
    try:
        return review(o)
    except Stop:
        with contextlib.suppress(OSError):
            o.project.rmdir()  # only if nothing was written
        raise


def resume(o) -> int:
    return show(o, find(o.project, o.id))


def show(o, folder: Path) -> int:
    """Open the page if the review still needs an answer, wait, then print the result."""
    session, saved = store.load(folder)
    if saved["status"] != "answered":
        again = server.resume_command(folder)
        already = server.serving(folder)
        url = server.ensure(folder, session)
        say(f"review {session['id']} is open at {url}")
        if not o.no_open and not already:
            open_page(url)
        try:
            answered = server.wait(folder, o.wait)
        except server.ServerFailed as e:
            raise Stop(3, f"{e}. Reopen it: {again}") from None
        except KeyboardInterrupt:
            say(f"stopped waiting; the page is still open. Pick it up with: {again}")
            raise
        if not answered:
            say(f"no answer yet; the page stays open. Keep waiting with: {again}")
    session, saved = store.load(folder)
    if saved["status"] == "answered":
        try:
            store.record(session, saved)
        except OSError as e:
            say(f"the answers are saved but the ledger {session['ledger']} could not be written: {e.strerror}")
    return report(o, session, saved)


def report(o, session: dict, saved: dict) -> int:
    res = verdict.result(session, saved, getattr(o, "after", 0))
    again = shlex.join([*server.command(), "status", session["id"], "--dir", str(o.project)])
    emit(as_json(res) if o.json else verdict.text(res, again))
    return verdict.exit_code(res)


def status(o) -> int:
    if o.id:
        return report(o, *store.load(find(o.project, o.id)))
    folders = store.sessions(o.project)
    listed = []
    for folder in folders[:20]:
        try:
            session, saved = store.load(folder)
            listed.append({"session": folder.name, "title": str(session["title"]), "status": saved["status"],
                           "decided": len(session["decisions"]) - len(verdict.unanswered(session["decisions"], saved)),
                           "decisions": len(session["decisions"]), "page_open": server.serving(folder)})
        except Exception:  # whatever is wrong with one review, the others are still listed
            listed.append({"session": folder.name, "title": "", "status": "unreadable", "decided": 0, "decisions": 0, "page_open": False})
    if o.json:
        emit(as_json({"schema": "yourcall-list/1", "sessions": listed, "truncated": len(folders) > 20}))
    else:
        rows = [f"{s['session']}  {s['status']}  {s['decided']}/{s['decisions']}  {verdict.line(s['title'])}" for s in listed]
        if len(folders) > 20:
            rows.append(f"truncated: {len(folders) - 20} older reviews in {o.project / store.STATE_DIR / 'sessions'}")
        emit("\n".join(rows or ["no reviews yet"]) + "\n")
    return 0


def check(o) -> int:
    if o.packet == "-" and o.diff == "-":
        raise usage("only one of the packet and --diff can come from stdin")
    found = load_packet(o.packet)
    against = against_diff(found, o.diff)
    n = len(found["decisions"])
    unverified = against["unverified"] if against else []
    unlisted = against["unlisted_files"] if against else []
    if o.json:
        emit(as_json({"schema": "yourcall-check/1", "decisions": [{"id": d["id"], "impact": d["impact"]} for d in found["decisions"]],
                      "shown_first": min(n, packet.TOP), "diff_checked": bool(o.diff), "unverified_anchors": unverified,
                      "unlisted_files": unlisted[:20], "unlisted_file_count": len(unlisted)}))
    else:
        lines = [f"packet is valid: {n} decision{'s' if n != 1 else ''}, {min(n, packet.TOP)} shown first"]
        lines += [f"[{i}] its hunk is not in the diff; copy it from the diff exactly" for i in unverified]
        if unlisted:
            names = ", ".join(map(verdict.line, unlisted[:20]))
            lines.append(f"{len(unlisted)} changed file{'s have' if len(unlisted) > 1 else ' has'} no listed decision: {names}")
        emit("\n".join(lines) + "\n")
    return 1 if unverified else 0


def extract_packet(o) -> int:
    command = getattr(o, "with")
    if bool(command and command.strip()) == o.print_prompt:
        raise usage("extract needs either --with CMD or --print-prompt")
    if o.request == "-":
        raise usage("--request must be a file; only the diff can come from stdin")
    try:
        argv = shlex.split(command or "")
    except ValueError as e:
        raise usage(f"--with is not a command: {e}") from None
    request, diff = read_text(o.request, "request"), read_diff(o.diff)
    if len(diff) > extract.MAX_DIFF:
        raise usage(f"the diff is {len(diff)} characters; the limit is {extract.MAX_DIFF}. Review it in parts")
    prompt = extract.build_prompt(request, diff)
    if o.print_prompt:
        emit(prompt)
        return 0
    state = store.state_dir(o.project)  # refused now, not after a reply has been paid for
    say("a separate process is listing the decisions; this can take minutes")
    stamp = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    try:
        found = extract.run(argv, prompt)
    except extract.ExtractFailed as e:
        if not e.reply.strip():
            raise
        kept = state / f"reply-{stamp}.txt"
        store.write(kept, e.reply.encode("utf-8", "replace"))
        raise Stop(3, f"{e}\nThe reply is kept in {kept}. Fix it there, then run {me()} review on it") from None
    out = state / f"packet-{stamp}.json"
    store.write_json(out, found)
    unverified = packet.check_against_diff(found["decisions"], diff)["unverified"]
    if o.json:
        emit(as_json({"schema": "yourcall-extract/1", "packet": str(out), "decisions": len(found["decisions"]), "unverified_anchors": unverified}))
    else:
        then = shlex.join([*server.command(), "review", str(out), "--dir", str(o.project), "--diff"])
        kept = os.path.abspath(o.diff)
        if o.diff == "-":
            kept = state / f"diff-{stamp}.diff"
            store.write(kept, diff.encode("utf-8", "replace"))
        diff_file = shlex.quote(str(kept))
        emit(f"{len(found['decisions'])} decisions in {out}\nnext: {then} {diff_file}\n")
    return 0


def main(argv: list[str]) -> int:
    if argv and argv[0] in ("-h", "--help") or len(argv) == 2 and argv[1] in ("-h", "--help"):
        emit(HELP.replace("@yc", me()))
        return 0
    if argv == ["guide"]:
        emit(GUIDE.replace("@yc", me()))
        return 0
    o = parse_args(argv)
    return o.run(o)


def cli() -> int:
    """The only way in, so no failure can leave with exit 1, which means the person asked for changes."""
    try:
        if sys.stdout is not None:
            sys.stdout.reconfigure(encoding="utf-8")  # JSON is UTF-8 whatever the locale says
        return main(sys.argv[1:])
    except Stop as e:
        say(str(e))
        return e.code
    except (extract.ExtractFailed, server.ServerFailed, store.OtherVersion, store.Damaged, store.Linked) as e:
        say(str(e))
    except OSError as e:
        say(f"cannot use {e.filename or 'a file'}: {e.strerror or e}")
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        say(f"failed unexpectedly: {type(e).__name__}: {e}")
    return 3


if __name__ == "__main__":
    sys.exit(cli())
