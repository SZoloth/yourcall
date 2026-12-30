// Keeps the page and the review file in step. One loop does all the talking, so a save, a retry and a Send
// can never overlap. The page reads `answer()` and `missing()`: unsaved edits laid over what the server holds.
//
// An edit is one field: "id" is a ruling, "id/note" its note, "" the text for "anything left out".

export const RETRY_MS = 2000;
const ELSEWHERE = "Another tab changed these answers. Check them, then send again.";

export class Sync {
  #saved; #edits = new Map(); #sending = new Map(); #busy = false; #submit = false; #passing = false; #post; #wait; #on;

  // post(body) resolves to {status, body} and rejects only when the server cannot be reached.
  constructor(saved, { post, on, wait = (ms) => new Promise((r) => setTimeout(r, ms)) }) {
    this.#saved = saved;
    this.#post = post;
    this.#on = on;
    this.#wait = wait;
  }

  #read(key, stored) {
    return this.#edits.has(key) ? this.#edits.get(key) : this.#sending.has(key) ? this.#sending.get(key) : stored;
  }
  answer(id) {
    const stored = Object.hasOwn(this.#saved.answers, id) ? this.#saved.answers[id] : { verdict: null, pick: null, note: "" };
    return { ...this.#read(id, { verdict: stored.verdict, pick: stored.pick }), note: this.#read(id + "/note", stored.note) };
  }
  missing() { return this.#read("", this.#saved.missing); }
  get unsaved() { return this.#edits.size + this.#sending.size > 0; }

  rule(id, verdict, pick = null) { this.#edit(id, { verdict, pick }); }
  note(id, text) { this.#edit(id + "/note", text); }
  leftOut(text) { this.#edit("", text); }
  submit() { this.#submit = true; return this.#run(); }

  // An edit calls off a Send that has not gone out: what is sent is what was on screen when Send was pressed.
  #edit(key, value) { this.#submit = false; this.#edits.set(key, value); this.#run(); }

  #body() {
    const body = { rev: this.#saved.rev, submit: this.#submit, answers: Object.create(null) };
    for (const [key, value] of this.#sending) {
      const [id, note] = key.split("/");
      if (!id) body.missing = value;
      else Object.assign((body.answers[id] ??= {}), note ? { note: value } : value);
    }
    return body;
  }
  #restore() { // back under anything typed since
    this.#edits = new Map([...this.#sending, ...this.#edits]);
    this.#sending = new Map();
  }

  async #run() {
    if (this.#busy) return;
    this.#busy = true;
    await null; // edits made in the same tick travel together
    while (this.#edits.size || this.#submit) {
      this.#sending = this.#edits;
      this.#edits = new Map();
      const sent = this.#body();
      let reply;
      try {
        reply = await this.#post(sent);
      } catch {
        this.#restore();
        this.#passing = true; // clears itself once a save gets through
        this.#on.trouble("offline");
        await this.#wait(RETRY_MS);
        continue;
      }
      const { status, body } = reply;
      if (status === 200 && body.summary) { this.#sending = new Map(); this.#busy = false; return this.#on.sent(body.summary); }
      if (body.done) { this.#busy = false; this.#edits.clear(); this.#sending = new Map(); return this.#on.sent(null); }
      if (status === 200) this.#sending = new Map(); else this.#restore();
      const elsewhere = body.saved && body.saved.rev !== sent.rev + (status === 200 ? 1 : 0);
      if (body.saved) this.#saved = body.saved;
      if (elsewhere) this.#on.changed();
      if (elsewhere && this.#submit) { this.#submit = this.#passing = false; this.#on.trouble(ELSEWHERE); continue; }
      if (status !== 200) { this.#submit = false; this.#passing = true; this.#on.trouble(body.error); break; } // the next edit tries again
      if (this.#passing) { this.#passing = false; this.#on.trouble(null); }
    }
    this.#busy = false;
  }
}
