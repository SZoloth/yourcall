# Packet check

`yourcall check` validates a packet without opening a server or writing `.yourcall/`, and with `--diff` verifies each code hunk against the diff and lists changed files with no decision.

## Sub-features

- `check-valid` validates schema fields, required tradeoffs, and anchor structure, exiting `0`.
- `check-unverified` flags a hunk absent from `--diff` and exits `1`.
- `check-invalid` reports all packet errors at once on stderr and exits `2`.

## How to get to it (user POV)

- Run `yourcall check PACKET|- [--diff FILE] [--json]`.

## Driving it with CLI

Preconditions:

- `$VERIFY_DIR` and `$EVIDENCE_DIR` exist.

- **Validate demo packet against diff.** Run `python3 yourcall.py check yourcall_core/demo/packet.json --diff yourcall_core/demo/change.diff --json > "$EVIDENCE_DIR/check-ok.json"`. Exit code is `0`, `diff_checked` is `true`, and `unverified_anchors` is `[]`.
- **Trigger unverified hunk.** Pipe a packet whose `anchor.diff` line is absent from `yourcall_core/demo/change.diff` into `python3 yourcall.py check - --diff yourcall_core/demo/change.diff`. Exit code is `1` and stdout names the decision id as not in the diff.
- **Trigger invalid packet.** Pipe `{"title": "Bad", "decisions": []}` into `python3 yourcall.py check -`. Exit code is `2` and stderr names the problem and packet shape.

## Gotchas

- Passing an empty diff or one with no changed files exits `2` rather than succeeding silently.
- Only one of `PACKET` and `--diff` may be `-` (stdin).
