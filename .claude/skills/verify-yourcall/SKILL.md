---
name: verify-yourcall
description: Verify the yourcall CLI and local loopback review server end to end with isolated disposable state, HTTP API and CLI checks, and preserved evidence. Use when proving behavior after changes to yourcall.py, yourcall_core/, schemas/, or tests/.
---

# Verify yourcall

`yourcall` has two user-facing surfaces: a Python 3.9+ CLI (`yourcall.py`) and a per-session loopback HTTP server (`127.0.0.1`) serving the browser review UI (`yourcall_core/page/`). Both surfaces can be driven deterministically without modifying the repository or touching any user ledger.

Multiple instances run safely side by side because every run uses its own disposable `--dir`, ephemeral loopback port (`127.0.0.1:0`), and independent `.yourcall/sessions/<id>/server.lock`.

## Launch

Create an isolated run directory and a separate evidence directory outside the repository, then start a review session with `--no-open --wait 0`:

```sh
export RUN_ID="yc-$(date +%Y%m%d-%H%M%S)-$$"
export VERIFY_DIR="$(mktemp -d "${TMPDIR:-/tmp}/yourcall-run-${RUN_ID}-XXXXXX")"
export EVIDENCE_DIR="${TMPDIR:-/tmp}/yourcall-evidence-${RUN_ID}"
mkdir -p "$EVIDENCE_DIR"
```

Start the review server for a packet (for example, the bundled demo packet and diff):

```sh
code=0
python3 yourcall.py review yourcall_core/demo/packet.json \
  --diff yourcall_core/demo/change.diff \
  --dir "$VERIFY_DIR" --no-open --wait 0 --json \
  > "$EVIDENCE_DIR/start.stdout.json" \
  2> "$EVIDENCE_DIR/start.stderr.txt" || code=$?
echo "$code" > "$EVIDENCE_DIR/start.exit"
```

Ready means:
1. `start.exit` is `3` (pending, never `0` or `1`).
2. `start.stdout.json` parses as JSON with `"status": "pending"` and a `session` id.
3. `start.stderr.txt` contains `review <id> is open at http://127.0.0.1:<port>/r/<token>`.

Capture the session id, URL, and server PID for doctor and cleanup:

```sh
export SESSION_ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["session"])' "$EVIDENCE_DIR/start.stdout.json")"
export REVIEW_URL="$(python3 -c 'import sys; print(open(sys.argv[1]).read().split("open at ")[1].split()[0])' "$EVIDENCE_DIR/start.stderr.txt")"
export VERIFY_REAL="$(cd "$VERIFY_DIR" && pwd -P)"
export SERVER_PID=""
[ -n "$SESSION_ID" ] && export SERVER_PID="$(pgrep -f "yourcall.py _serve ${VERIFY_REAL}/.yourcall/sessions/${SESSION_ID}" | head -n 1 || true)"
```

## Doctor

Read-only check proving the server process is up, belongs to this run's session folder, serves the real token-protected `/state` JSON, and holds `server.lock`:

```sh
python3 - "$VERIFY_DIR" "$SESSION_ID" "$REVIEW_URL" "$SERVER_PID" <<'PY'
import json, os, sys, urllib.request
from pathlib import Path

verify_dir, sid, url, pid = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], int(sys.argv[4])
os.kill(pid, 0)
folder = verify_dir / ".yourcall" / "sessions" / sid
assert (folder / "session.json").is_file(), "missing session.json"
assert (folder / "server.lock").is_file(), "missing server.lock"
with urllib.request.urlopen(url + "/state", timeout=5) as resp:
    assert resp.status == 200, f"HTTP {resp.status}"
    state = json.loads(resp.read().decode("utf-8"))
assert state["id"] == sid, f"session mismatch: {state['id']} != {sid}"
assert state["saved"]["status"] == "pending", f"unexpected status: {state['saved']['status']}"
print(f"doctor ok: pid={pid} session={sid} decisions={len(state['decisions'])} url={url}")
PY
```

## Drive

Use the feature recipes in [features/README.md](./features/README.md):

- [Review lifecycle](./features/review-lifecycle.md): start a review, fetch `/state`, submit rulings via `POST <REVIEW_URL>/answers` with `Origin: http://127.0.0.1:<port>`, collect the result with `resume` and `status`, and verify `.decisions.jsonl`.
- [Packet check](./features/packet-check.md): validate packets with `check` and verify `--diff` detects unverified hunks (exit `1`) and unlisted files.
- [Demo isolation](./features/demo-isolation.md): run `demo` without `--dir` and confirm the working repo has no `.yourcall/` or `.decisions.jsonl`.
- [Extract workflow](./features/extract-workflow.md): verify `extract --print-prompt` and `extract --with CMD` packet creation and reply recovery.

Key stable handles:
- HTTP endpoints: `GET /r/<token>` (HTML page), `GET /r/<token>/state` (session JSON), `POST /r/<token>/answers` (requires matching `Origin`), `GET /page/app.mjs`, `GET /a/<asset_key>/<n>`, `GET /ping/<nonce>`.
- Page DOM handles (`yourcall_core/page/index.html`): `#decide`, `#options`, `#note`, `#next`, `#finish`, `#missing`, `#send`, `#sent`, `#alert`.

## Evidence

Store all evidence under `$EVIDENCE_DIR` (outside `$VERIFY_DIR` and outside the git repo) so cleanup never deletes proof:
- CLI command invocations with stdout, stderr, and exit codes (`*.stdout.*`, `*.stderr.txt`, `*.exit`).
- HTTP state before and after submission (`state-before.json`, `submit-response.json`).
- Persisted side effects copied before teardown (`decisions.jsonl`, `status.json`).

Proof standards:
- Drive real CLI invocations and real loopback HTTP requests, not internal Python setters.
- Capture both the action (`POST /answers` with `submit: true`) and the independent read-back (`resume`, `status`, and `.decisions.jsonl`).
- Never treat exit `3` as approval.

## Cleanup

Stop only the server PID started by this run and delete only `$VERIFY_DIR`. Leave `$EVIDENCE_DIR` intact:

```sh
if [ -n "${SERVER_PID:-}" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
  kill "$SERVER_PID" 2>/dev/null || true
fi
rm -rf "$VERIFY_DIR"
ls -la "$EVIDENCE_DIR"
```

## Helpers

Run the full automated unit and page-logic test suite alongside any live feature verification:

```sh
python3 -m unittest discover -s tests -v
node --test tests/yourcall_page.test.mjs
```
