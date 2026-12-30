# Security receipt

What was tried against `yourcall` 0.1.0, what happened, and what remains open. One author did this work with an AI agent, with a second automated code review. It is not an independent audit.

- **Code tested:** commit `c80499e` of the source repository, whose history is not part of this copy. One later commit fixed what a second reading found: a diff that names no files is refused, a piped diff is kept so that the printed next command runs, long lists say how many files they leave out, and the guide compares with the commit the work started from. The tests below were rerun after it. The browser and `uvx` checks were not.
- **Date:** 2026-12-30.
- **Machine:** macOS on arm64. Linux was not run. Windows is not supported.

## Commands run

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests` in the exported copy, Python 3.9.6 and 3.15.3, network limited to loopback | 76 passed on each |
| The same yourcall tests in the source repo, Python 3.9.6 and 3.15.3 | 76 passed on each |
| The page's own tests, `node --test` | 14 passed |
| `python3 primcheck.py --strict yourcall` (the source repo's command-line contract checker) | 0 failed |
| The steps of the CI job's wheel check, run by hand on Python 3.15.3 | passed |
| `uv build` from the exported copy | wheel and sdist built |
| Install the wheel into an empty environment, Python 3.9.6 and 3.15.3, then two demo reviews answered over HTTP with the page's requests | only `yourcall` installed; all accepted exit 0, one override exit 1 |
| `uvx --from` with the wheel and with a `git+...#subdirectory=` source, `yourcall` not on `PATH`: the guide's diff and `review` commands and the printed `resume` command, run as printed | the new file was in the diff, the index was unchanged, both waited with exit 3 |
| A review saved by the previous version, resumed by this one, with the old server running and after it stopped | same address, answered and collected |
| The demo review and a packet with long costs in Chromium at 1280 and 390 pixels wide | nothing overlaps, no sideways scroll |
| A hostile packet in Chromium, answered by keyboard | nothing ran, preview fetch, image and navigation blocked (WebRTC is not, see below), no page errors |

The CI and publish workflows have not run.

## Attacks that did not succeed

These already failed before the security fixes. All were run again at `c80499e`, with markup in every text field on the page, the built option's cost included.

| Attack | Result |
|---|---|
| Another or a missing `Host` header (DNS rebinding) | 403 |
| `POST` with a foreign or `null` origin | 403 |
| Wrong token | 404 |
| Path traversal on the page and picture routes | 404 |
| Negative `Content-Length`, a 2 MB body | refused |
| Deeply nested JSON, broken surrogates in a note or id | 400 |
| Eight Sends at once | one 200, seven 409 |
| Five `resume` runs at once | one ledger line |
| Markup and script in packet text fields, in Chromium | shown as text, nothing ran |
| A script inside an SVG picture, in Chromium | nothing ran |
| A preview page reading the review page or storage, fetching, loading an image or navigating away, in Chromium | blocked |
| A killed server, then `resume` | same address, answers kept |

## Defects found and fixed

Each has a test in `tests/test_yourcall.py` that failed before the fix.

| Defect | Test |
|---|---|
| The liveness check sent the token to whatever held the old port, and believed its answer | `test_the_liveness_check_never_sends_the_token` |
| A link named like a picture copied any file into the review | `test_a_link_cannot_pass_another_file_off_as_a_picture` |
| A linked ledger, `--ledger` or an edited session appended rulings to any file, such as a shell startup file | `test_the_ledger_is_only_ever_a_jsonl_file` |
| A linked `.yourcall/` sent writes into another folder | `test_a_linked_state_folder_is_refused` |
| A linked `server.log` emptied the file it pointed to | `test_a_linked_log_is_not_written_through` |
| Other local users could list reviews and, under a common umask, read the ledger | `test_only_the_owner_can_read_what_is_kept` |
| Escape and bidirectional characters reached the terminal, and a question could forge a result line | `test_control_and_bidi_characters_never_reach_a_terminal` |
| Bidirectional characters could reorder code on the page | `test_the_page_shows_reordering_characters_instead_of_obeying_them` |
| A closed stderr ended with exit 120 | `test_a_closed_stderr_never_reads_as_changes_asked_for` |
| Without POSIX locks the command exited 1, which means "changes asked for" | `test_without_posix_locks_it_says_unsupported` |
| Output from the browser command broke `--json` | `test_a_browser_that_prints_does_not_break_the_json` |
| A malformed session file crashed the list of reviews | `test_a_damaged_review_is_named_and_hides_nothing_else` |
| On Python 3.9, a deeply nested ledger line kept the agent from reading the answer | `test_a_bad_ledger_line_does_not_hold_the_answer_hostage` |
| A very long diff header line hung the command | `test_a_huge_diff_header_does_not_hang` |
| Text in a diff could close the extractor's input markers | `test_the_diff_cannot_close_its_own_marker` |
| The page could be framed, and a second copy was served without its policy | `test_the_page_cannot_be_framed_or_fetched_without_its_token` |
| A non-ASCII `Content-Length` dropped the connection | `test_a_length_that_is_not_ascii_digits_is_refused` |
| The printed `resume` command failed when `python` was not on `PATH` | `test_the_printed_resume_command_runs_without_a_path_to_python` |

Review of the fixes caught one new fault before release: a path that ended like a review id reached a review outside `--dir` (`test_a_path_that_ends_like_an_id_is_not_an_id`).

## Gaps a first-time user would hit, fixed

A second read of the tool found these. Each has a test that failed before its fix.

| Gap | Test |
|---|---|
| `git diff` left new files out, so an unlisted new file was never named | `test_the_guides_diff_command_shows_new_files_and_leaves_the_index_alone` |
| Printed commands could not be run under `uvx` or away from `PATH` | `test_under_uvx_every_printed_command_outlives_it`, `test_an_installed_yourcall_is_named_plainly_and_any_other_copy_by_its_path` |
| Rejecting every option with no note gave the agent nothing to act on | `test_rejecting_everything_without_a_note_says_to_ask` |
| The built option showed no cost, which favored keeping it | `test_the_built_option_must_name_its_cost`, `test_a_review_saved_before_costs_were_required_still_resumes` |
| A result with no diff looked like one with full coverage | `test_a_result_says_whether_a_diff_was_checked` |
| The demo wrote made-up rulings into the project's ledger | `test_the_demo_leaves_the_project_alone`, `test_a_demo_that_cannot_start_leaves_no_folder` |
| The guide sent agents to the larger JSON output | `test_agents_are_told_to_read_the_text_result` |

Review of these fixes caught three faults in the first version of the diff command: it staged deleted files, it left new files marked in the person's index, and a copy of the index could hide an edit (`test_the_guides_diff_command_sees_an_edit_made_in_the_same_tick_as_the_index`).

What changed for callers: `chosen.tradeoff` is required in a packet; a result has `diff_checked`, and `ask` on a bare rejection; a ledger must be a `.jsonl` file and not a link. Nothing had been published, so the schema numbers are unchanged.

## What remains open

- **The agent can answer its own review.** Any program running as you can read the token, which is also printed to stderr, or edit the files. `yourcall` records a decision. It is not a control on a program that means to fake one.
- **A preview page can send data out.** In Chromium, a preview page's script sent a UDP packet to an address it chose, through WebRTC, which the page policy does not cover. A hostile page could use that to send out what it holds and to reveal your address. Turning preview scripts off would close this and would remove interactive previews.
- **A packet can name any picture or HTML file you can read.** It is copied into `.yourcall/` and shown to you.
- **A cloned repo can ship a prepared `.yourcall/`.** `status` reports what it says, and `resume` can append to a `.jsonl` file that it names. Trust only the ids your own run printed.
- **Another local user.** A tab left open after its server stops keeps sending to the old port, so a user who takes that port receives the token and the answers. Where the browser is started with the address as a command argument, the token can show in the process list. Neither was tested with a second account. The server does not limit connections.
- **Permissions are set on what `yourcall` creates.** An existing folder or ledger keeps its own.
- **New files reach the diff, and `extract` sends the diff to your command.** The guide's command includes every untracked file that git does not ignore. Check `git status -uall` first.
- **Printed commands depend on where the tool lives.** Under `uvx` they name the source you gave it, which must still be reachable. From a checkout, `guide` run inside the tool's own folder prints a relative path.
- **`extract` reads untrusted text with a model.** Markers cannot be forged, but the model can still be steered. `--print-prompt` prints the diff as it is.
- **Not tested:** Linux, Safari, Firefox, phone browsers, DNS prefetch from a preview page.

## How the card's numbers were measured

The wheel ran `yourcall demo` in macOS `sandbox-exec`, with every address but this machine's blocked and writes limited to one folder. `curl` and `touch` were tried first, to prove that the blocks worked. A browser answered the nine choices: eight kept, one changed with a note.

- **149 tokens:** the text that `yourcall resume ID` printed.
- **880 tokens:** the text that `yourcall guide` prints.
- **192 tokens:** the address and `resume` hints on stderr.
- **1,221 tokens:** the three together, which is the number on the card.
- **Not counted:** the packet the agent writes.

The counts come from the estimator in [`hcp`](https://github.com/SZoloth/hcp), which is built to run high. They are not from a model's own tokenizer.

## Scan of the exported tree, wheel and sdist

- `gitleaks dir`: no leaks in any of the three.
- Search for the owner's account names, employer and client names, private folder names, home paths, email addresses and key prefixes: the matches are the author name and the project's public addresses, which are intended, and a made-up address in the tests.
- Imports: Python standard library and the package itself only.
- The public copy starts with no git history.
