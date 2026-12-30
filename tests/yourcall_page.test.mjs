// The page's logic, run by tests/test_yourcall.py through `node --test`. No packages.
import test from "node:test";
import assert from "node:assert/strict";
import { Sync } from "../yourcall_core/page/sync.mjs";
import { sideBySide, zoomAt, hold, FIT } from "../yourcall_core/page/geometry.mjs";

const blank = () => ({ rev: 0, answers: {}, missing: "", status: "pending" });

// A stand-in for the review server with the same rules: one revision, field by field, a stale Send is refused.
function server(saved = blank()) {
  const s = { saved, bodies: [], down: 0, hold: null };
  s.write = (body) => {
    const answers = { ...s.saved.answers };
    for (const [id, a] of Object.entries(body.answers ?? {})) answers[id] = { verdict: null, pick: null, note: "", ...answers[id], ...a };
    s.saved = { ...s.saved, rev: s.saved.rev + 1, answers, missing: body.missing ?? s.saved.missing };
  };
  s.post = async (body) => {
    body = JSON.parse(JSON.stringify(body));
    s.bodies.push(body);
    if (s.hold) await s.hold;
    if (s.down-- > 0) throw new Error("unreachable");
    if (s.saved.status === "answered") return { status: 409, body: { error: "sent", done: true } };
    if (body.submit && body.rev !== s.saved.rev) return { status: 409, body: { error: "stale", saved: s.saved } };
    s.write(body);
    if (body.submit) s.saved.status = "answered";
    return { status: 200, body: { saved: s.saved, ...(body.submit ? { summary: "ok" } : {}) } };
  };
  return s;
}
function start(s) {
  const seen = { sent: [], trouble: [], changed: 0 };
  const sync = new Sync(s.saved, { post: s.post, wait: async () => {}, on: { sent: (x) => seen.sent.push(x), trouble: (x) => seen.trouble.push(x), changed: () => seen.changed++ } });
  return { sync, seen };
}
const idle = () => new Promise((r) => setTimeout(r, 5));
const gate = () => { let open; const shut = new Promise((r) => (open = r)); return { shut, open }; };

test("a ruling and its note are saved as separate fields", async () => {
  const s = server(), { sync } = start(s);
  sync.rule("a", "accepted");
  await idle();
  sync.note("a", "thinner");
  await idle();
  assert.deepEqual(s.bodies.map((b) => b.answers), [{ a: { verdict: "accepted", pick: null } }, { a: { note: "thinner" } }]);
  assert.equal(sync.unsaved, false);
});

test("an answer reads back at once, while saving and after", async () => {
  const s = server(), { sync } = start(s), g = gate();
  s.hold = g.shut;
  sync.rule("a", "alternative", 1);
  assert.equal(sync.answer("a").pick, 1);
  await idle();
  assert.equal(sync.answer("a").pick, 1);
  assert.equal(sync.unsaved, true, "closing the tab now would lose it");
  g.open();
  await idle();
  assert.equal(sync.answer("a").pick, 1);
  assert.equal(sync.unsaved, false);
});

test("nothing is lost while the server is away, and newer edits win", async () => {
  const s = server(), { sync, seen } = start(s), g = gate();
  s.down = 3;
  s.hold = g.shut;
  sync.leftOut("one");
  await idle();
  sync.leftOut("one two");
  g.open();
  await idle();
  assert.equal(s.saved.missing, "one two");
  assert.ok(seen.trouble.includes("offline"));
  assert.equal(seen.trouble.at(-1), null);
});

test("Send during a save carries what was typed after the save began", async () => {
  const s = server(), { sync, seen } = start(s), g = gate();
  s.hold = g.shut;
  sync.leftOut("one");
  await idle();
  sync.leftOut("one two");
  sync.submit();
  g.open();
  await idle();
  assert.equal(s.saved.missing, "one two");
  assert.deepEqual(seen.sent, ["ok"]);
});

for (const when of ["before the save", "during the save", "after the save"]) {
  test(`Send stops when another tab wrote ${when}, and says so`, async () => {
    const s = server(), { sync, seen } = start(s), g = gate();
    const other = () => s.write({ answers: { a: { note: "but thinner" } } });
    if (when === "before the save") other();
    s.hold = g.shut;
    sync.rule("a", "accepted");
    await idle();
    if (when === "during the save") other();
    if (when === "after the save") { g.open(); await idle(); other(); }
    sync.submit();
    g.open();
    await idle();
    assert.deepEqual(seen.sent, []);
    assert.match(seen.trouble.at(-1), /Another tab/);
    assert.equal(sync.answer("a").note, "but thinner", "the page now shows the other tab's note");
    sync.submit();
    await idle();
    assert.deepEqual(seen.sent, ["ok"]);
    assert.equal(s.saved.answers.a.note, "but thinner");
  });
}

test("a refused edit is reported once, not retried for ever", async () => {
  const s = server(), { sync, seen } = start(s);
  s.post = null;
  let calls = 0;
  const bad = new Sync(blank(), { post: async () => (calls++, { status: 400, body: { error: "a note is too long", saved: blank() } }), wait: async () => {}, on: { sent() {}, changed() {}, trouble: (x) => seen.trouble.push(x) } });
  bad.note("a", "x");
  await idle();
  assert.equal(calls, 1);
  assert.deepEqual(seen.trouble, ["a note is too long"]);
  assert.equal(bad.unsaved, true);
});

test("an edit made while Send cannot get through calls the Send off", async () => {
  const s = server(), { sync, seen } = start(s), g = gate();
  s.down = 1;
  s.hold = g.shut;
  sync.submit();
  await idle();
  sync.note("a", "half a thou");
  g.open();
  await idle();
  assert.deepEqual(seen.sent, []);
  assert.equal(s.saved.answers.a.note, "half a thou");
});

test("the warning about another tab stays up after the edits are saved", async () => {
  const s = server(), { sync, seen } = start(s);
  s.write({ missing: "theirs" });
  sync.note("a", "mine");
  sync.submit();
  await idle();
  assert.match(seen.trouble.at(-1), /Another tab/);
  assert.equal(sync.missing(), "theirs");
  assert.equal(s.saved.answers.a.note, "mine");
});

test("a lost reply to Send still ends on the sent screen", async () => {
  const s = server(), real = s.post;
  let first = true;
  s.post = async (b) => { const r = await real(b); if (b.submit && first) { first = false; throw new Error("reply lost"); } return r; };
  const { sync, seen } = start(s);
  sync.rule("a", "accepted");
  await idle();
  sync.submit();
  await idle();
  assert.deepEqual(seen.sent, [null]);
});

test("an id that names a built-in is an ordinary id", async () => {
  const s = server(), { sync } = start(s);
  assert.equal(sync.answer("constructor").verdict, null);
  sync.rule("constructor", "accepted");
  await idle();
  assert.equal(s.bodies[0].answers.constructor.verdict, "accepted");
});

test("phone screens stand together and wide screens take turns", () => {
  const phones = Array(3).fill({ width: 260, height: 560 }), wide = Array(2).fill({ width: 860, height: 560 });
  assert.equal(sideBySide(phones, 940, 28), 1);
  assert.ok(sideBySide(phones, 580, 28) > 0.6, "a little smaller beats one at a time");
  assert.equal(sideBySide(phones, 320, 28), 0);
  assert.equal(sideBySide(wide, 940, 28), 0);
  assert.equal(sideBySide([phones[0]], 940, 28), 0);
});

test("zoom keeps the point under the pointer and stays on the picture", () => {
  const v = zoomAt(FIT, 2, 100, 50);
  assert.deepEqual(v, { scale: 2, x: -100, y: -50 });
  assert.deepEqual(zoomAt(v, 0.5, 100, 50), FIT);
  assert.equal(zoomAt(FIT, 99, 0, 0).scale, 8);
  assert.deepEqual(hold({ scale: 2, x: 900, y: -900 }, { width: 400, height: 300 }, { width: 500, height: 500 }), { scale: 2, x: 150, y: -50 });
  assert.deepEqual(hold({ scale: 1, x: 40, y: 40 }, { width: 400, height: 300 }, { width: 500, height: 500 }), FIT);
});
