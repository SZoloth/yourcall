# yourcall specification

Version 0.1. One implementation exists.

The key words MUST, MUST NOT and MAY are used as in RFC 2119.

## 1. Parts

| Part | Schema id | File |
|---|---|---|
| Packet: what an agent hands over | `yourcall-packet/1` | [schemas/packet.schema.json](schemas/packet.schema.json) |
| Result: what it reads back | `yourcall-result/1` | [schemas/result.v1.schema.json](schemas/result.v1.schema.json) |
| Ledger line: what is kept | `yourcall-decision/1` | section 6 |

From the first release, a change to the shape of a part MUST raise the number in its id. A reader that meets a number it does not know MUST stop and say so.

## 2. Packet

A packet holds a `title` and 1 to 50 `decisions`. Each decision holds:

| Field | Meaning |
|---|---|
| `id` | Optional. Lowercase letters, digits and dashes, at most 48. Unique in the packet. |
| `question` | What was decided, as a question. |
| `impact` | `high`, `medium` or `low`. |
| `anchor` | What shows what was built: `file` and `diff` (with optional `line`), or `image` (with optional `before`), or `html`. |
| `chosen` | What was built: `label`, `tradeoff`, optional `why` and `image`. |
| `alternatives` | 1 to 9 options: `label`, `tradeoff`, optional `image`. |

`listed_by` is `author` (the default) or `separate pass`.

The schema file gives types and length limits. A reader also MUST refuse:

- a `tradeoff` that is missing or says nothing, such as `none` or `n/a`, on any option, the chosen one included;
- two options with the same label, or two decisions with the same `id`;
- a `diff` with no added or removed line;
- two different pictures of what was built;
- text with a NUL or a broken surrogate.

A reader reports every problem at once. A packet or diff file is at most 4 MB.

Decisions are shown by impact, high first. Ties keep the packet's order. The first 7 are shown before the fold. None are dropped.

### Anchors and the diff

The caller SHOULD diff against the commit the work started from, or commits made since are not seen. A diff that names no files is a wrong call (exit 2). `git diff` leaves untracked files out. The caller SHOULD include them, for example with `git add -N` on a copy of the index, or neither check can see them.

With `--diff`, each hunk's added and removed lines MUST appear in that file's changes. A decision that fails this is listed in `unverified_anchors`, and the page warns on it. Changed files that no decision points at are listed in `unlisted_files`. Neither check shows that the list of decisions is complete.

### Pictures and preview pages

Paths are relative to the packet's folder. A path and the file it links to MUST both end in an allowed type: `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.avif` or `.svg` for pictures, `.html` or `.htm` for pages. One file is at most 10 MB and all of them at most 100 MB. They are copied when the review is created, so later edits do not change what is shown.

## 3. Result

`review`, `resume` and `status ID` print a result as text. Agents SHOULD read the text: it is smaller, and it holds what they need to act. With `--json` the result is one object that matches the result schema, for programs.

| `status` | Exit | Fields beyond `schema`, `session`, `status`, `summary` |
|---|---|---|
| `pending` | 3 | none |
| `accepted` | 0 | the fields below, with `changes` empty |
| `changes` | 1 | `changes`, `missing`, `accepted`, `unlisted_files`, `unlisted_file_count`, `unverified_anchors`, `diff_checked`, `next_after` |

A decision is in `changes` when its verdict is not `accepted`, or when it has a note. A decision whose every option was rejected, with no note, carries `ask`. The caller MUST then ask the person what they want and MUST NOT guess.

When `diff_checked` is false, no diff was given. An `unlisted_file_count` of 0 then means nothing was checked, and the text says so. Output is capped. When `next_after` is a number, `status ID --after N` returns the rest.

A caller MUST NOT treat exit 3 as approval.

## 4. Exit codes

| Code | Meaning |
|---|---|
| 0 | Accepted, or the command succeeded and found nothing. |
| 1 | The person asked for changes, or `check` found a hunk that is not in the diff. |
| 2 | Wrong call. stderr names the fix. |
| 3 | No answer yet, or a failure: the page, the extractor, a damaged or linked state folder, an unsupported platform. |
| 130 | Interrupted. |

## 5. Other output

- `check --json` prints `yourcall-check/1`: `decisions` (`id`, `impact`), `shown_first`, `diff_checked`, `unverified_anchors`, `unlisted_files` (at most 20), `unlisted_file_count`.
- `status --json` with no id prints `yourcall-list/1`: `sessions` (`session`, `title`, `status`, `decided`, `decisions`, `page_open`), newest first, at most 20, and `truncated`. `status` is `pending`, `answered` or `unreadable`.
- `extract --json` prints `yourcall-extract/1`: `packet` (a path), `decisions` (a count), `unverified_anchors`.

Commands the tool prints are written for the way it was started: `yourcall` when installed on PATH, `uvx` with its source under uvx, otherwise a full path.

`demo` keeps its files and ledger in a new temporary folder unless `--dir` names one.

Text printed for a terminal shows control characters and bidirectional override characters as `\uXXXX`. JSON writes them as JSON escapes, so values are unchanged. The page shows them as `\uXXXX`.

## 6. Ledger

One JSON object per line, appended once per review and decision:

`schema`, `session`, `time`, `title`, `listed_by`, `id`, `decision`, `impact`, `anchor`, `chosen`, `alternatives` (`label`, `tradeoff`), `verdict` (`accepted`, `alternative`, `rejected`), `picked`, `note`.

A report of something left out is a line with `id: null`, `verdict: "missing"` and `note`.

A writer MUST only append to a file whose name ends in `.jsonl` and that is not a symbolic link. `--ledger` is resolved first, so it can name a link to such a file. It takes a lock, and writing the same review twice adds nothing.

## 7. State and the page server

`.yourcall/sessions/ID/` holds `session.json`, `answers.json`, the copied files, a lock and a log. The layout is internal and MAY change. Nothing under `.yourcall/` is written through a symbolic link.

One server process serves one review on `127.0.0.1`. It stops when the answer arrives, or after 24 hours. `resume` starts it again.

| Request | Returns |
|---|---|
| `GET /r/TOKEN` | The page. |
| `GET /r/TOKEN/state` | The review and the answers so far. |
| `POST /r/TOKEN/answers` | `{answers, missing, rev, submit}`, at most 1 MB. |
| `GET /a/KEY/N` | A copied picture or preview page, sandboxed. |
| `GET /page/FILE` | The page's script and style files. |
| `GET /ping/NONCE` | HMAC-SHA256 of the nonce under the token, so a caller can tell this server from another without sending the token. |

A request whose `Host` is not `127.0.0.1:PORT` or `localhost:PORT` MUST get 403. A `POST` with another `Origin` MUST get 403. A `submit` whose `rev` is behind MUST get 409.

## 8. Extraction

`extract` runs the caller's command with no shell, writes the prompt to its stdin and reads a packet from its stdout. The request and the diff sit between markers that carry a code made from their content. The model that reads them can still be misled by text in the diff. The limit is 400,000 characters of diff and 15 minutes.
