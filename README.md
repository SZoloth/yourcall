# yourcall

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/SZoloth/yourcall/main/docs/card/yourcall-dark-phone.png">
  <source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/SZoloth/yourcall/main/docs/card/yourcall-light-phone.png">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/SZoloth/yourcall/main/docs/card/yourcall-dark.png">
  <img alt="An owl. yourcall shows you the choices your agent made without asking. Tool Facts. Reads your agent's list. Serving size: 1 review, yourcall demo. A first review of the nine-choice sample adds 1,221 tokens to your agent, plus the list it writes. Model calls, network calls and dependencies: 0. Writes 1 log and 1 folder. Ingredients: Python. MIT license." src="https://raw.githubusercontent.com/SZoloth/yourcall/main/docs/card/yourcall-light.png">
</picture>

`yourcall` is one of the [Primitives](https://primitives.szoloth.com), small, modular tools for you and your agents.

A coding agent makes choices nobody asked for: a default, what happens on failure, where a button sits. `yourcall` puts those choices in front of a person. The person keeps each one, picks another option, or rejects them all. The agent gets the answer as text or JSON and an exit code.

It needs Python 3.9 or later and nothing else. It is tested on macOS. Linux should work but has not been run yet. Windows is not supported.

```sh
uv tool install yourcall      # or: pipx install yourcall
yourcall demo                 # a sample review opens in your browser
```

`uvx yourcall demo` tries it without installing. The demo keeps its files in a new temporary folder, so its made-up rulings stay out of your project. Every command `yourcall` prints is written for the way you started it.

## How it works

1. The agent writes a packet: one JSON file that lists each decision, the code or picture that shows it, what was built and at least one other option. Every option names what it costs, the built one too.
2. `yourcall review` opens a page served from your own machine. The commands are below.
3. The person rules on each decision and presses Send.
4. The command prints what to change.

```sh
BASE=main        # the commit the work started from; not main if the agent commits there
T=$(mktemp -d)   # outside the repo; write packet.json here
(cp -p "$(git rev-parse --git-path index)" $T/i && export GIT_INDEX_FILE=$T/i && git add -N . &&
git diff --no-color --no-ext-diff $BASE -- . ':!.decisions.jsonl') > $T/c.diff
yourcall review $T/packet.json --diff $T/c.diff
```

`BASE` matters. If the agent commits on `main`, `git diff main` hides those commits, so have it note `git rev-parse HEAD` before it starts. Plain `git diff` also leaves new files out. These lines work on a copy of git's index: new files are marked there, so the diff shows them, and your own index does not change. Ignored files and the ruling log, `.decisions.jsonl`, stay out. Without `--diff`, the result says that nothing was checked against the code.

Agents should read the text the command prints. `--json` gives the same result for programs.

The command waits 100 seconds by default. The page stays open after that. `yourcall resume ID` waits again.

This is what the agent reads back:

```text
1 of 9 listed items changed or noted; 8 accepted
[toolbar] Where does the toolbar sit? (src/app.css:11)
  use: Fixed to the top (not: Fixed to the bottom)
  note: Keep it plain.
1 changed file had no listed decision: src/sync/upload.ts
```

| Exit | Meaning |
|---|---|
| 0 | Every listed item was accepted. That is not approval of the whole change. |
| 1 | Something was changed, rejected, noted or reported as missing. |
| 2 | The command was called wrong. The message says how to fix it. |
| 3 | No answer yet, or something failed. Never read 3 as a yes. |

`yourcall guide` prints a short guide for an agent, including the packet shape. [SPEC.md](https://github.com/SZoloth/yourcall/blob/main/SPEC.md) defines the packet, the result and the page's protocol. The schemas are in [schemas/](https://github.com/SZoloth/yourcall/tree/main/schemas).

## Commands

| Command | What it does |
|---|---|
| `review PACKET` | Open the page, wait, print the result. |
| `resume ID` | Wait again. Reopens the page if it stopped. |
| `status [ID]` | Read one review, or list them, without waiting. |
| `check PACKET` | Validate a packet. Opens nothing. |
| `extract DIFF --request FILE --with CMD` | Have a separate process write the packet. |
| `demo` | A sample review, in a temporary folder. |

An agent that lists its own decisions can leave one out. `extract` sends the request and the diff to a command you name, for example `--with 'claude -p'`, so a fresh context writes the list. That is a stronger check. It does not prove the list is complete. `--print-prompt` prints the prompt so you can run it yourself. Make the diff with the `git` lines above, so new files are in it. Run `git status -uall` first, which names each untracked file. Every untracked file that git does not ignore goes into the diff, and `extract` sends the diff to your command, so move scratch files and credentials out of the way.

## What it keeps

| Path | Holds |
|---|---|
| `.yourcall/` in your project | One folder per review: the packet, the pictures and the answers. It ignores itself in git. |
| `.decisions.jsonl` in your project | One line per ruling: the question, the options, the code shown and your note. |

Both are created readable by you alone. Read the ledger before you commit it or share it.

## Security

The page server listens on `127.0.0.1` only. It checks the `Host` and `Origin` headers, and the page address holds a random token. Packet text is put on the page as text, never as markup. A preview page from a packet runs in a sandbox. `yourcall` itself makes no network calls. The command you give `extract` may.

Limits you should know:

- **It is not a lock on the agent.** A program that runs as you can read the token and answer the review, or edit the files. `yourcall` records what a person decided. It does not stop a program that sets out to fake it.
- **A packet can name files outside the project.** Pictures and preview pages are copied into `.yourcall/` and shown to you. They are limited to picture and HTML file types.
- **Preview pages run their own scripts.** The sandbox keeps them away from the review and blocks their ordinary requests. It is not a network jail: in Chromium, a preview page can still send data out over WebRTC. Do not open a packet with preview pages from a source you do not trust.

[SECURITY-RECEIPT.md](https://github.com/SZoloth/yourcall/blob/main/SECURITY-RECEIPT.md) records what was tried against it, what happened, and what remains open.

## License

MIT
