"""Sessions and the ledger on disk. One writer per file: the command writes session.json once, the review
server owns answers.json, and the ledger is appended under a lock."""
from __future__ import annotations

import datetime
import errno
import fcntl
import json
import os
import re
import secrets
from pathlib import Path

from . import verdict

STATE_DIR = ".yourcall"
LEDGER = ".decisions.jsonl"
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml"}
HTML_TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8"}
MAX_ASSET = 10 * 1024 * 1024
MAX_ASSETS = 100 * 1024 * 1024
SESSION_RE = re.compile(r"[0-9]{8}-[a-z0-9]{6}\Z")
SCHEMA = "yourcall-session/2"
EMPTY = {"rev": 0, "status": "pending", "answered_at": None, "answers": {}, "missing": ""}


class BadAsset(ValueError):
    pass


class OtherVersion(RuntimeError):
    pass


class Damaged(RuntimeError):
    pass


class Linked(RuntimeError):
    """A cloned repo can ship links. Nothing is written through one."""


def root(start: Path) -> Path:
    """The repo the sessions belong to, so `resume` works from any subfolder; outside a repo, this folder.
    A stray .yourcall/ further up must not capture another project."""
    return next((folder for folder in (start, *start.parents) if (folder / ".git").exists()), start)


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(path: Path, data: bytes) -> None:
    """Whole file or nothing, readable by its owner only."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, value) -> None:
    write(path, verdict.as_json(value, indent=1).encode())


def private(path, flags: int) -> int:
    """An `opener`: a new file is readable by its owner only, and a link is not followed."""
    return os.open(path, flags | os.O_NOFOLLOW, 0o600)


def private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink():
        raise Linked(f"{path} is a link; yourcall writes only into a real folder")
    return path


def open_ledger(path: str | Path):
    """The ledger, ready to append. Rulings are only ever added to a .jsonl file that is not a link, so neither
    a flag, a link in a cloned repo nor an edited session can aim them at a script or a config."""
    if os.path.islink(path):
        raise OSError(errno.ELOOP, "the ledger is a link; name the real file with --ledger", str(path))
    if not str(path).endswith(".jsonl"):
        raise OSError(errno.EPERM, "a ledger must be a .jsonl file", str(path))
    return open(path, "a+b", opener=private)


def _pin_assets(decisions: list[dict], base: Path) -> tuple[list[dict], list[tuple[str, bytes, str]]]:
    """Replace every picture and page path with the number of a copy, so the review shows what was handed
    over even if the file changes later."""
    assets: list[tuple[str, bytes, str]] = []
    numbers: dict[str, int] = {}
    problems: list[str] = []

    def pin(name: str, types: dict, where: str):
        path = base / os.path.expanduser(name)
        key = os.path.realpath(path)
        kind = types.get(path.suffix.lower())
        if kind is None or types.get(os.path.splitext(key)[1].lower()) is None:  # also what a link points at
            problems.append(f"{where}: {name} must be, and link only to, a file ending in {', '.join(types)}")
        elif key not in numbers:
            try:
                if not path.is_file():
                    raise OSError("no such file")
                if path.stat().st_size > MAX_ASSET:
                    raise OSError(f"over {MAX_ASSET // 1024 // 1024} MB")
                data = path.read_bytes()
            except OSError as e:
                problems.append(f"{where}: cannot use {name}: {e.strerror or e}")
                return None
            numbers[key] = len(assets)
            assets.append((name, data, kind))
        return numbers.get(key)

    out = []
    for d in decisions:
        a, options = d["anchor"], [d["chosen"], *d["alternatives"]]
        pictures = [pin(o["image"], IMAGE_TYPES, d["id"]) if "image" in o else None for o in options]
        if pictures[0] is None and "image" in a:
            pictures[0] = pin(a["image"], IMAGE_TYPES, d["id"])
        out.append({**d, "pictures": pictures,
                    "before": pin(a["before"], IMAGE_TYPES, d["id"]) if "before" in a else None,
                    "html": pin(a["html"], HTML_TYPES, d["id"]) if "html" in a else None})
    if sum(len(data) for _, data, _ in assets) > MAX_ASSETS:
        problems.append(f"pictures and pages add up to over {MAX_ASSETS // 1024 // 1024} MB")
    if problems:
        raise BadAsset("; ".join(problems))
    return out, assets


def state_dir(project: Path) -> Path:
    state = private_dir(project / STATE_DIR)
    if not (state / ".gitignore").exists():
        write(state / ".gitignore", b"*\n")
    return state


def create(project: Path, packet: dict, base: Path, *, ledger: Path, against: dict | None) -> Path:
    """Write a new pending session and return its folder."""
    decisions, assets = _pin_assets(packet["decisions"], base)
    with open_ledger(ledger):  # find out now, not after the person has answered
        pass
    sessions_dir = private_dir(state_dir(project) / "sessions")
    ident = f"{datetime.date.today():%Y%m%d}-{secrets.token_hex(3)}"
    folder = sessions_dir / ident
    folder.mkdir(mode=0o700)
    for n, (_, data, _) in enumerate(assets):
        write(folder / f"asset-{n}", data)
    write_json(folder / "answers.json", EMPTY)
    # Last, because a folder counts as a session once this file exists.
    write_json(folder / "session.json", {
        "schema": SCHEMA, "id": ident, "created": now(), "title": packet["title"],
        "listed_by": packet["listed_by"], "ledger": str(ledger), "decisions": decisions,
        "assets": [{"name": name, "type": kind} for name, _, kind in assets],
        "diff_checked": against is not None, "unverified": against["unverified"] if against else [],
        "unlisted_files": against["unlisted_files"] if against else [],
        "token": secrets.token_urlsafe(18), "asset_key": secrets.token_urlsafe(18)})
    return folder


def _read(folder: Path, name: str, keys: set) -> dict:
    try:
        value = json.loads((folder / name).read_text("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("not an object")
        if name == "session.json" and value.get("schema", SCHEMA) != SCHEMA:
            raise OtherVersion(f"review {folder.name} was written by another version of yourcall ({verdict.line(str(value['schema']))[:60]})")
        if not keys <= set(value):
            raise ValueError(f"{', '.join(sorted(keys - set(value)))} missing")
    except (ValueError, RecursionError) as e:
        raise Damaged(f"review {folder.name} is damaged: {name}: {str(e)[:120]}") from None
    return value


def load(folder: Path) -> tuple[dict, dict]:
    session = _read(folder, "session.json", {"schema", "id", "title", "listed_by", "ledger", "decisions", "assets",
                                             "unverified", "unlisted_files", "token", "asset_key"})
    return session, answers(folder)


def answers(folder: Path) -> dict:
    return _read(folder, "answers.json", set(EMPTY))


def _real(folder: Path) -> bool:
    """A session folder yourcall could have made: a name of ours, and no link on the way to it."""
    return bool(SESSION_RE.match(folder.name)) and not any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent))


def find(project: Path, ident: str) -> Path | None:
    folder = project / STATE_DIR / "sessions" / ident
    return folder if SESSION_RE.match(ident) and _real(folder) and (folder / "session.json").is_file() else None


def sessions(project: Path) -> list[Path]:
    found = (project / STATE_DIR / "sessions").glob("*/session.json")
    return [p.parent for p in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True) if _real(p.parent)]


def record(session: dict, saved: dict) -> None:
    """Append an answered session to the ledger once. Safe to repeat after a crash."""
    base = {"schema": "yourcall-decision/1", "session": session["id"], "time": saved["answered_at"],
            "title": session["title"], "listed_by": session["listed_by"]}
    lines = []
    for d, r in zip(session["decisions"], verdict.rows(session["decisions"], saved)):
        lines.append({**base, "id": d["id"], "decision": d["question"], "impact": d["impact"], "anchor": d["anchor"],
                      "chosen": d["chosen"]["label"],
                      "alternatives": [{"label": a["label"], "tradeoff": a["tradeoff"]} for a in d["alternatives"]],
                      "verdict": r["verdict"], "picked": r["picked"], "note": r["note"]})
    if saved["missing"].strip():
        lines.append({**base, "id": None, "verdict": "missing", "note": saved["missing"].strip()})
    with open_ledger(session["ledger"]) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        old = f.read()
        encoded = [verdict.as_json(line).encode() for line in lines]
        tail = old[old.rfind(b"\n") + 1:]
        if tail and any(line != tail and line.startswith(tail) for line in encoded):
            f.truncate(len(old) - len(tail))  # our own append was cut short; the line is written again below
            old = old[:-len(tail)]
        elif tail:
            f.write(b"\n")  # someone else's last line, whole or not: keep it
        have = set()
        for line in old.splitlines():
            try:
                entry = json.loads(line)
                have.add((entry["session"], entry["id"]))
            except (ValueError, KeyError, TypeError, RecursionError):
                pass  # not ours to judge
        f.write(b"".join(raw + b"\n" for line, raw in zip(lines, encoded) if (line["session"], line["id"]) not in have))
        f.flush()
        os.fsync(f.fileno())
