# Extract workflow

`yourcall extract` builds a prompt combining a request and diff with content-derived markers, prints it with `--print-prompt`, or pipes it into `--with CMD` to generate and save a packet.

## Sub-features

- `extract-prompt` emits deterministic markers derived from request and diff content.
- `extract-with` executes `--with CMD`, validates the returned JSON packet, and writes `.yourcall/packet-*.json`.
- `extract-preserve-reply` saves malformed model output under `.yourcall/reply-*.txt` and exits `3` so paid output is not lost.

## How to get to it (user POV)

- Run `yourcall extract DIFF|- --request FILE --print-prompt`.
- Run `yourcall extract DIFF|- --request FILE --with CMD [--dir DIR] [--json]`.

## Driving it with CLI

Preconditions:

- `$VERIFY_DIR` contains a request file `ask.md` and `yourcall_core/demo/change.diff`.

- **Print prompt.** Run `python3 yourcall.py extract yourcall_core/demo/change.diff --request "$VERIFY_DIR/ask.md" --print-prompt > "$EVIDENCE_DIR/extract-prompt.txt"`. Exit code is `0` and output contains matching `----- ORIGINAL REQUEST <hash> -----` and `----- DIFF <hash> -----` markers.
- **Extract with stub command.** Run `python3 yourcall.py extract yourcall_core/demo/change.diff --request "$VERIFY_DIR/ask.md" --with "cat yourcall_core/demo/packet.json" --dir "$VERIFY_DIR" --json > "$EVIDENCE_DIR/extract-ok.json"`. Exit code is `0`, `decisions` is `9`, and the printed `packet` path exists under `$VERIFY_DIR/.yourcall/`.

## Gotchas

- `--request` must be a file path; only `DIFF` may be `-` (stdin).
- `extract` refuses a symlinked `.yourcall/` directory before invoking `--with CMD`.
