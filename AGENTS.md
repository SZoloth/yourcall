# AGENTS.md

`yourcall` is a zero-dependency Python 3.9+ CLI and local loopback review server (`127.0.0.1`) with a vanilla ESM browser UI (`yourcall_core/page/`).

## Build and test

- Run the full Python and page logic test suite (requires Python 3.9+ and Node.js on `PATH`):
  ```sh
  python3 -m unittest discover -s tests -v
  ```
- Run only the browser page logic tests directly:
  ```sh
  node --test tests/yourcall_page.test.mjs
  ```
- Build and smoke-test the wheel in an isolated virtual environment (requires `build`, matching `.github/workflows/ci.yml`):
  ```sh
  (
    set -e
    T=$(mktemp -d)
    trap 'pid=$(pgrep -f "yourcall.py _serve ${DEMO_DIR:-/nonexistent}/" | head -n 1 || true); [ -n "$pid" ] && kill "$pid" || true; rm -rf "$T"' EXIT
    mkdir -p "$T/demo"
    DEMO_DIR=$(cd "$T/demo" && pwd -P)
    python3 -m build --wheel --outdir "$T/dist"
    python3 -m venv "$T/venv"
    "$T/venv/bin/pip" install --no-index "$T/dist"/*.whl
    "$T/venv/bin/yourcall" --help
    code=0
    "$T/venv/bin/yourcall" demo --no-open --wait 0 --dir "$DEMO_DIR" || code=$?
    test "$code" -eq 3
  )
  ```

## Verification skill

Use `.claude/skills/verify-yourcall/SKILL.md` to drive a real `yourcall` review session end to end (CLI + loopback HTTP server + ledger persistence) and collect proof artifacts.

## Constraints

- Standard library only: keep `dependencies = []` in `pyproject.toml` and no npm packages in `yourcall_core/page/`.
- Zero network calls: `yourcall` binds `127.0.0.1` only and must not make outbound network or DNS calls (only an explicit `extract --with CMD` subprocess may touch the network).
- Platform support: macOS and Linux (POSIX `fcntl` file locks). Windows is unsupported and exits `3`.
- Exit codes are part of the contract (`SPEC.md`): `0` all listed items accepted, `1` changes/notes/missing or unverified hunk in `check`, `2` usage/packet error, `3` pending or failure (never treated as approval).
