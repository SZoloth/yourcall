# yourcall verification map

Maintained index of user-facing `yourcall` behaviors. Read this index first, then run the matching feature recipe using the setup and cleanup steps from [SKILL.md](../SKILL.md).

## Baseline preconditions

- Python 3.9+ and Node.js are on `PATH`.
- Run commands from the repository root (`yourcall.py` present).
- Every run uses a fresh `$VERIFY_DIR` (`--dir`) and a separate `$EVIDENCE_DIR` outside `$VERIFY_DIR` and outside the repo.
- Never kill servers by global process name; kill only `$SERVER_PID` started by this run.

## Driving conventions

- Pass `--no-open --wait 0` when starting reviews programmatically so no system browser launches and the CLI returns immediately with exit `3`.
- Include the matching `Origin` header (`http://127.0.0.1:<port>`) on `POST <REVIEW_URL>/answers`.
- Record stdout, stderr, exit code, and persisted `.decisions.jsonl` contents in `$EVIDENCE_DIR`.

## Proof and skip reporting

- Capture both the user action and the read-back state (`resume` / `status` + `.decisions.jsonl`).
- Confirm `$EVIDENCE_DIR` still holds all proof artifacts after `$VERIFY_DIR` is removed.
- If a feature path cannot run because a precondition is missing, report it as failed or unverified rather than weakening the check.

## Features

- [Review lifecycle](./review-lifecycle.md) covers `review`, loopback `/state` and `/answers` submission, `resume`, `status`, and `.decisions.jsonl`.
- [Packet check](./packet-check.md) covers `check` validation, `--diff` anchor verification, and unlisted file reporting.
- [Demo isolation](./demo-isolation.md) covers `demo` temp-folder isolation and `--dir` override.
- [Extract workflow](./extract-workflow.md) covers `extract --print-prompt`, `--with CMD`, and malformed reply preservation.
