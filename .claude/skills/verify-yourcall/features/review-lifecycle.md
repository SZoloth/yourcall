# Review lifecycle

`yourcall review` creates a pending session, starts a loopback review server, accepts rulings over HTTP, persists them to `.decisions.jsonl`, and returns exit `0` when all items are accepted or exit `1` when any item is changed, rejected, noted, or marked missing.

## Sub-features

- `review-start` creates a pending session, starts the loopback server, prints the tokenized URL on stderr, and exits `3` when unanswered.
- `review-state` serves the HTML review page and JSON `/state` at the tokenized URL while rejecting wrong `Host` or missing token.
- `review-submit` persists rulings via `POST /answers` with `submit: true` and shuts down the server cleanly.
- `review-collect` reports the text and `--json` result via `resume` and `status` with the matching exit code and ledger lines.

## How to get to it (user POV)

- Run `yourcall review PACKET [--diff FILE] [--no-open] [--wait SEC]`.
- Open the printed `http://127.0.0.1:<port>/r/<token>` URL in a browser or drive its `/state` and `/answers` endpoints.
- Run `yourcall resume ID` or `yourcall status ID` after answering.

## Driving it with CLI and HTTP

Preconditions:

- `$VERIFY_DIR` and `$EVIDENCE_DIR` are initialized and Doctor passed for `$SESSION_ID` and `$REVIEW_URL`.

- **Inspect initial state.** Fetch `$REVIEW_URL/state` and save it to `$EVIDENCE_DIR/state-before.json`. HTTP status is `200`, `id == $SESSION_ID`, `saved.status == "pending"`, and `decisions` has 9 items for the demo packet.
- **Submit rulings.** `POST $REVIEW_URL/answers` with `Origin: http://127.0.0.1:<port>`, `rev: 0`, `submit: true`, accepting 8 items and picking alternative `0` with a note on the first decision; save the response to `$EVIDENCE_DIR/submit-response.json`. HTTP status is `200` and `saved.status == "answered"`.
- **Collect result via resume.** Run `python3 yourcall.py resume "$SESSION_ID" --dir "$VERIFY_DIR" > "$EVIDENCE_DIR/resume.stdout.txt" 2> "$EVIDENCE_DIR/resume.stderr.txt"`; capture exit code in `$EVIDENCE_DIR/resume.exit`. Exit code is `1` and stdout shows `1 of 9 listed items changed or noted; 8 accepted`.
- **Read back via status and ledger.** Run `python3 yourcall.py status "$SESSION_ID" --dir "$VERIFY_DIR" --json > "$EVIDENCE_DIR/status.json"` (exit `1`) and copy `$VERIFY_DIR/.decisions.jsonl` to `$EVIDENCE_DIR/decisions.jsonl`. `status.json` has `status: "changes"` and `decisions.jsonl` has 9 JSON lines with matching verdicts.

## Gotchas

- `POST /answers` returns `403` if `Origin` does not match `http://127.0.0.1:<port>`.
- Submitting with a stale `rev` returns `409`; always read `saved.rev` from `/state` first.
- A review where all listed items are accepted exits `0`, whereas even a single note or `missing` string exits `1`.
