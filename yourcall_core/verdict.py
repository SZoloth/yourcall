"""Answers and the result an agent reads back. Pure."""
from __future__ import annotations

import json
import re

from .packet import MAX_NOTE

VERDICTS = ("accepted", "alternative", "rejected")
MAX_OUT = 48_000
# A rejection with no note leaves an agent nothing to act on, and a guess would be one more unasked decision.
ASK = "Every option was rejected and there is no note. Ask the person what they want instead. Do not guess."


# Characters that repaint a terminal or reorder the text around them. They are shown, never obeyed.
UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def visible(text: str) -> str:
    return UNSAFE.sub(lambda m: f"\\u{ord(m[0]):04x}", text)


def line(text: str) -> str:
    """For a value printed on one line, so it cannot start a line of its own."""
    return visible(text).replace("\n", " ")


def as_json(value, indent: int | None = None) -> str:
    """JSON that is safe to print or `cat`: the characters are written as escapes, so the values are unchanged."""
    return visible(json.dumps(value, ensure_ascii=False, indent=indent))


class BadAnswer(ValueError):
    pass


def _note(value) -> str:
    if not isinstance(value, str) or len(value) > MAX_NOTE:
        raise BadAnswer(f"a note must be text of at most {MAX_NOTE} characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise BadAnswer("a note holds a broken surrogate character") from None
    return value


def merge(decisions: list[dict], saved: dict, patch) -> dict:
    """`saved` with the page's changes applied. Only the fields sent change, so a tab that is behind
    cannot wipe a ruling or a note made in another one."""
    if not isinstance(patch, dict) or not isinstance(patch.get("answers", {}), dict):
        raise BadAnswer("send {answers, missing, submit}")
    by_id = {d["id"]: d for d in decisions}
    answers = dict(saved["answers"])
    for ident, answer in patch.get("answers", {}).items():
        if ident not in by_id or not isinstance(answer, dict):
            raise BadAnswer("answer for an unknown decision")
        new = dict(answers.get(ident, {"verdict": None, "pick": None, "note": ""}))
        if "verdict" in answer:
            new["verdict"], new["pick"] = answer["verdict"], None
            if new["verdict"] not in VERDICTS:
                raise BadAnswer("unknown verdict")
            if new["verdict"] == "alternative":
                pick = new["pick"] = answer.get("pick")
                if isinstance(pick, bool) or not isinstance(pick, int) or not 0 <= pick < len(by_id[ident]["alternatives"]):
                    raise BadAnswer("unknown alternative")
        if "note" in answer:
            new["note"] = _note(answer["note"])
        answers[ident] = new
    missing = _note(patch["missing"]) if "missing" in patch else saved["missing"]
    return {**saved, "answers": answers, "missing": missing}


def unanswered(decisions: list[dict], saved: dict) -> list[str]:
    return [d["id"] for d in decisions if not saved["answers"].get(d["id"], {}).get("verdict")]


def place(anchor: dict) -> str:
    if "file" in anchor:
        return f"{anchor['file']}:{anchor['line']}" if "line" in anchor else anchor["file"]
    return anchor.get("image") or anchor["html"]


def rows(decisions: list[dict], saved: dict) -> list[dict]:
    """One finished row per decision, in review order."""
    out = []
    for d in decisions:
        a = saved["answers"][d["id"]]
        picked = {"accepted": d["chosen"]["label"], "rejected": None}.get(
            a["verdict"], d["alternatives"][a["pick"]]["label"] if a["pick"] is not None else None)
        out.append({"id": d["id"], "question": d["question"], "verdict": a["verdict"], "chosen": d["chosen"]["label"],
                    "picked": picked, "note": a["note"].strip(), "at": place(d["anchor"])})
        if a["verdict"] == "rejected" and not out[-1]["note"]:
            out[-1]["ask"] = ASK
    return out


def result(session: dict, saved: dict, after: int = 0) -> dict:
    base = {"schema": "yourcall-result/1", "session": session["id"]}
    decisions = session["decisions"]
    if saved["status"] != "answered":
        left = len(unanswered(decisions, saved))
        return {**base, "status": "pending", "summary": f"no answer yet: {len(decisions) - left} of {len(decisions)} decided, nothing sent"}
    done = rows(decisions, saved)
    changes = [r for r in done if r["verdict"] != "accepted" or r["note"]]
    missing = saved["missing"].strip()
    plain = len(done) - len(changes)
    if changes or missing:
        summary = f"{len(changes)} of {len(done)} listed items changed or noted; {plain} accepted"
        if missing:
            summary += "; something was missing from the list"
    else:
        summary = f"{plain} listed item{'s' if plain != 1 else ''} accepted"
    out = {**base, "status": "changes" if changes or missing else "accepted", "summary": summary, "changes": [],
           "missing": missing, "accepted": [r["id"] for r in done if r not in changes],
           "unlisted_files": session["unlisted_files"][:20], "unlisted_file_count": len(session["unlisted_files"]),
           "unverified_anchors": session["unverified"], "diff_checked": bool(session.get("diff_checked")), "next_after": None}
    size = len(as_json(out).encode())
    for n, change in enumerate(changes[after:], after):
        size += len(as_json(change).encode()) + 2
        if size > MAX_OUT and out["changes"]:
            out["next_after"] = n
            break
        out["changes"].append(change)
    return out


def exit_code(res: dict) -> int:
    """3 for no answer yet, so a caller can never read silence as a yes."""
    return {"accepted": 0, "changes": 1, "pending": 3}[res["status"]]


def text(res: dict, status: str | None = None) -> str:
    """For a person or an agent to read. `status` is the command that shows the rest of a long result."""
    lines = [res["summary"]]
    for c in res.get("changes", []):
        lines.append(f"[{c['id']}] {line(c['question'])} ({line(c['at'])})")
        if c["verdict"] == "alternative":
            lines.append(f"  use: {line(c['picked'])} (not: {line(c['chosen'])})")
        elif c["verdict"] == "rejected":
            lines.append(f"  rejected: {line(c['chosen'])}, and every listed alternative")
        else:
            lines.append(f"  keep: {line(c['chosen'])}")
        if "ask" in c:
            lines.append("  no note: ask them what they want instead; do not guess")
        if c["note"]:
            lines.append("  note: " + visible(c["note"]).replace("\n", "\n    "))
    if res.get("missing"):
        lines.append("missing from the list: " + visible(res["missing"]).replace("\n", "\n  "))
    if res.get("unverified_anchors"):
        lines.append("code not found in the diff: " + ", ".join(res["unverified_anchors"]))
    if res.get("diff_checked") is False:
        lines.append("no diff was given: code and changed files were not checked")
    if res.get("unlisted_file_count"):
        n = res["unlisted_file_count"]
        more = f" and {n - len(res['unlisted_files'])} more" if n > len(res["unlisted_files"]) else ""
        lines.append(f"{n} changed file{'s' if n > 1 else ''} had no listed decision: {', '.join(map(line, res['unlisted_files']))}" + more)
    if res.get("next_after") is not None:
        lines.append(f"truncated: continue with {status or 'yourcall status ' + res['session']} --after {res['next_after']}")
    return "\n".join(lines) + "\n"
