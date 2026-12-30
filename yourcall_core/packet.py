"""The packet: what an agent hands over for review. Pure parsing and checks, no I/O."""
from __future__ import annotations

import json
import re

SCHEMA = "yourcall-packet/1"
LISTED_BY = ("author", "separate pass")
TOP = 7  # decisions shown before the "more" fold
IMPACTS = ("high", "medium", "low")
MAX_DECISIONS = 50
MAX_ALTERNATIVES = 9  # one digit key each
MAX_DIFF = 20_000
MAX_NOTE = 2_000
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
# A trade-off that says nothing makes the alternative a straw man.
EMPTY_TRADEOFF = {"none", "n/a", "na", "no", "-", "tbd", "todo", "unknown", "no tradeoff", "no trade-off"}
SHAPE = ('{"title","decisions":[{"question","impact":"high|medium|low","anchor":{"file","line"?,"diff"} or '
         '{"image","before"?} or {"html"},"chosen":{"label","tradeoff","why"?,"image"?},'
         '"alternatives":[{"label","tradeoff","image"?}]}]}')


class BadPacket(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


class _Check:
    """Collects every problem, so a caller fixes the packet in one pass."""

    def __init__(self):
        self.problems: list[str] = []

    def obj(self, value, where: str, keys: set) -> dict:
        if not isinstance(value, dict):
            self.problems.append(f"{where} must be an object")
            return {}
        for key in sorted(set(value) - keys):
            self.problems.append(f"{where} has an unknown key {key[:40]!r} (known: {', '.join(sorted(keys))})")
        return value

    def text(self, holder: dict, key: str, where: str, cap: int, required: bool = True, hint: str = "") -> str | None:
        value = holder.get(key)
        if not required and (value is None or isinstance(value, str) and not value.strip()):
            return None  # models write "" for "nothing to say"
        if not isinstance(value, str) or not value.strip():
            self.problems.append(f"{where}.{key} must be non-empty text{hint}")
            return None
        if len(value) > cap:
            self.problems.append(f"{where}.{key} is {len(value)} characters; the limit is {cap}")
        if "\0" in value:
            self.problems.append(f"{where}.{key} holds a NUL character")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            self.problems.append(f"{where}.{key} holds a broken surrogate character")
        return value if key == "diff" else value.strip()


def _drop_none(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


def _anchor(c: _Check, raw, where: str) -> dict:
    a = c.obj(raw, where, {"file", "line", "diff", "image", "before", "html"})
    out = {k: c.text(a, k, where, cap, required=False)
           for k, cap in (("file", 500), ("diff", MAX_DIFF), ("image", 1000), ("before", 1000), ("html", 1000))}
    line = a.get("line")
    if line is not None and (isinstance(line, bool) or not isinstance(line, int) or line < 1):
        c.problems.append(f"{where}.line must be a whole number from 1")
    out["line"] = line
    if out["diff"] and not changed_lines(out["diff"]):
        c.problems.append(f"{where}.diff has no added or removed lines; paste the hunk itself")
    if bool(out["file"]) != bool(out["diff"]):
        c.problems.append(f"{where} needs both file and diff, or neither")
    if out["before"] and not out["image"]:
        c.problems.append(f"{where}.before needs an image to compare with")
    if not (out["diff"] or out["image"] or out["html"]):
        c.problems.append(f"{where} shows nothing: give file and diff, an image, or html")
    return _drop_none(out)


def _tradeoff(c: _Check, option: dict, where: str) -> str | None:
    """What an option costs or gains. The built one needs it too, or the review tilts towards yes."""
    value = c.text(option, "tradeoff", where, 600, hint=": say what this option costs or gains")
    if value and value.casefold().rstrip(".") in EMPTY_TRADEOFF:
        c.problems.append(f"{where}.tradeoff says nothing; name what this option costs or gains")
    return value


def _decision(c: _Check, raw, n: int) -> dict:
    where = f"decisions[{n}]"
    d = c.obj(raw, where, {"id", "question", "impact", "anchor", "chosen", "alternatives"})
    ident = d.get("id", f"d{n + 1}")
    if not isinstance(ident, str) or not ID_RE.match(ident):
        c.problems.append(f"{where}.id must be lowercase letters, digits and dashes, at most 48")
        ident = f"d{n + 1}"
    impact = d.get("impact")
    if impact not in IMPACTS:
        c.problems.append(f"{where}.impact must be high, medium or low")
    chosen = c.obj(d.get("chosen"), f"{where}.chosen", {"label", "tradeoff", "why", "image"})
    label = c.text(chosen, "label", f"{where}.chosen", 160)
    cost = _tradeoff(c, chosen, f"{where}.chosen")
    anchor = _anchor(c, d.get("anchor"), f"{where}.anchor")
    built = c.text(chosen, "image", f"{where}.chosen", 1000, required=False)
    if built and anchor.get("image", built) != built:
        c.problems.append(f"{where} gives two pictures of what was built: anchor.image and chosen.image must match")
    alternatives = d.get("alternatives")
    if not isinstance(alternatives, list) or not 1 <= len(alternatives) <= MAX_ALTERNATIVES:
        c.problems.append(f"{where}.alternatives must list 1 to {MAX_ALTERNATIVES} real options")
        alternatives = []
    alts, seen = [], {(label or "").casefold()}
    for i, raw_alt in enumerate(alternatives):
        at = f"{where}.alternatives[{i}]"
        alt = c.obj(raw_alt, at, {"label", "tradeoff", "image"})
        name = c.text(alt, "label", at, 160)
        tradeoff = _tradeoff(c, alt, at)
        if name and name.casefold() in seen:
            c.problems.append(f"{at}.label repeats another option")
        seen.add((name or "").casefold())
        alts.append(_drop_none({"label": name, "tradeoff": tradeoff,
                                "image": c.text(alt, "image", at, 1000, required=False)}))
    return {
        "id": ident,
        "question": c.text(d, "question", where, 300),
        "impact": impact,
        "anchor": anchor,
        "chosen": _drop_none({"label": label, "tradeoff": cost,
                              "why": c.text(chosen, "why", f"{where}.chosen", 600, required=False),
                              "image": built}),
        "alternatives": alts,
    }


def parse(raw) -> dict:
    """A valid packet with its decisions ordered by impact, or BadPacket naming every problem."""
    schema = raw.get("schema", SCHEMA) if isinstance(raw, dict) else SCHEMA
    if schema != SCHEMA:
        raise BadPacket([f"packet.schema is {str(schema)[:60]!r}; this yourcall reads {SCHEMA}. Upgrade it, or write that version"])
    c = _Check()
    top = c.obj(raw, "packet", {"schema", "title", "listed_by", "decisions"})
    listed_by = top.get("listed_by", LISTED_BY[0])
    if listed_by not in LISTED_BY:
        c.problems.append(f"packet.listed_by must be {' or '.join(LISTED_BY)}")
    title = c.text(top, "title", "packet", 200)
    items = top.get("decisions")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_DECISIONS:
        c.problems.append(f"packet.decisions must list 1 to {MAX_DECISIONS} decisions")
        items = []
    decisions = [_decision(c, d, n) for n, d in enumerate(items)]
    ids = [d["id"] for d in decisions]
    for ident in sorted({i for i in ids if ids.count(i) > 1}):
        c.problems.append(f"id {ident!r} is used twice")
    if c.problems:
        raise BadPacket(c.problems)
    decisions.sort(key=lambda d: IMPACTS.index(d["impact"]))  # stable: ties keep the packet's order
    return {"schema": SCHEMA, "title": title, "listed_by": listed_by, "decisions": decisions}


def loads(text: str) -> dict:
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError) as e:
        raise BadPacket([f"packet is not JSON: {e}"]) from None
    return parse(raw)


# ---- diffs

HUNK_RE = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


SAME_RE = re.compile(r"diff --git (?:[abciow]/)?(.+) (?:[abciow]/)?\1$")
MAX_HEADER = 8_200  # two paths of the longest length; SAME_RE takes quadratic time on a longer line
MAX_PATH_SHOWN = 500


def changed_lines(hunk: str) -> list[str]:
    """Added and removed lines of a pasted hunk, with any file header left out."""
    lines = hunk.split("\n")
    start = next((i for i, line in enumerate(lines) if line.startswith("@@")), 0)
    return [line.rstrip("\r") for line in lines[start:] if line[:1] in ("+", "-") and line[1:].strip()]


def _path(raw: str, prefixed: bool = True) -> str:
    raw = raw.split("\t")[0].strip()
    if raw.startswith('"') and raw.endswith('"'):  # git quotes non-ASCII paths as octal bytes
        raw = raw[1:-1].encode("latin-1", "replace").decode("unicode_escape", "replace").encode("latin-1", "replace").decode("utf-8", "replace")
    return re.sub(r"^[abciow]/", "", raw) if prefixed else raw


def diff_files(diff: str) -> dict[str, set]:
    """Changed files of a unified diff, each with its set of added and removed lines."""
    files: dict[str, set] = {}
    current, old = None, ""
    minus = plus = 0
    for line in diff.split("\n"):
        line = line.rstrip("\r")
        if minus > 0 or plus > 0:  # inside a hunk, so a removed "-- x" line is not a header
            mark = line[:1]
            if mark == "\\":
                continue
            if mark in ("+", "-") and current is not None:
                files[current].add(line)
            minus -= mark != "+"
            plus -= mark != "-"
            continue
        hunk = HUNK_RE.match(line)
        if hunk:
            minus, plus = (int(g) if g is not None else 1 for g in hunk.groups())
        elif line.startswith("diff --git "):
            # Binary files and mode changes have no +++ line. A rename does not match; "rename to" names it.
            same = SAME_RE.match(line) if len(line) <= MAX_HEADER else None
            current = _path(line[line.rindex(' "') + 1:]) if line.endswith('"') and ' "' in line else same and same.group(1)
            if current:
                files.setdefault(current, set())
        elif line.startswith("rename to "):
            current = _path(line[len("rename to "):], prefixed=False)
            files.setdefault(current, set())
        elif line.startswith("--- "):
            old = _path(line[4:])
        elif line.startswith("+++ "):
            new = _path(line[4:])
            current = old if new == "/dev/null" else new
            files.setdefault(current, set())
    return files


def check_against_diff(decisions: list[dict], diff: str) -> dict:
    """Which anchors are not in the diff, and which changed files no decision points at."""
    files = diff_files(diff)
    missing, anchored = [], set()
    for d in decisions:
        path = d["anchor"].get("file")
        if path is None:
            continue
        path = path[2:] if path.startswith("./") else path
        anchored.add(path)
        if not set(changed_lines(d["anchor"]["diff"])) <= files.get(path, set()):
            missing.append(d["id"])
    return {"unverified": missing, "unlisted_files": sorted(f[:MAX_PATH_SHOWN] for f in set(files) - anchored)}
