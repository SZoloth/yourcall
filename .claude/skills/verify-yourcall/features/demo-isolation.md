# Demo isolation

`yourcall demo` opens the bundled nine-decision sample review in a fresh temporary directory so demo rulings never touch the current project's `.yourcall/` or `.decisions.jsonl`.

## Sub-features

- `demo-temp-dir` creates a temporary directory outside the working repo and prints its path on stderr.
- `demo-explicit-dir` uses `--dir` when explicitly supplied.

## How to get to it (user POV)

- Run `yourcall demo [--no-open] [--wait SEC] [--dir DIR]`.

## Driving it with CLI

Preconditions:

- An empty disposable repo folder `$VERIFY_DIR/repo` with `.git` initialized.

- **Run demo without --dir.** Set `REPO_ROOT="$PWD"`, then run `(cd "$VERIFY_DIR/repo" && python3 "$REPO_ROOT/yourcall.py" demo --no-open --wait 0) 2> "$EVIDENCE_DIR/demo.stderr.txt"`. Exit code is `3`, stderr prints `yourcall-demo-` temp folder and a `resume ... --dir <temp>` command, and `$VERIFY_DIR/repo` contains neither `.yourcall` nor `.decisions.jsonl`.
- **Clean up demo server and temp dir.** Extract the demo temp folder from `demo.stderr.txt`, kill only the server PID for that temp folder, and remove the temp folder.

## Gotchas

- Because `demo` allocates its own temp folder when `--dir` is omitted, you must clean up both that temp folder and its `_serve` process after verification.
