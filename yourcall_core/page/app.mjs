import { $, make, press } from "./dom.mjs";
import { Sync } from "./sync.mjs";
import * as stage from "./stage.mjs";

const base = location.pathname;
const REST = 260; // long enough to see the ruling land before the next question
let S, sync, at = 0, unfolded = false, timer = 0, screen = "";

// ---- what the review says

const decision = () => S.decisions[at];
const answer = (d) => sync.answer(d.id);
const ruled = (d) => answer(d).verdict !== null;
const changed = (d) => ruled(d) && (answer(d).verdict !== "accepted" || answer(d).note.trim() !== "");
const undecided = () => S.decisions.findIndex((d) => !ruled(d));
const options = (d) => [d.chosen, ...d.alternatives];
const picked = (d) => ({ accepted: 0, alternative: answer(d).pick + 1 })[answer(d).verdict] ?? -1;
const src = (asset) => S.assets + asset;

// ---- moving around

function show(name) {
  screen = name;
  for (const id of ["decide", "finish", "sent"]) $("#" + id).hidden = id !== name;
  $("header").hidden = name === "sent";
  scrollTo(0, 0);
}
function go(n) {
  clearTimeout(timer);
  const way = Math.sign(n - at);
  at = Math.max(0, Math.min(n, S.decisions.length - 1));
  if (at >= S.top) unfolded = true;
  show("decide");
  draw();
  if (way && !matchMedia("(prefers-reduced-motion: reduce)").matches)
    $("#decide").animate([{ opacity: 0, translate: `${way * 8}px` }, {}], { duration: 150, easing: "ease-out" });
  $("#decide h1").focus({ preventScroll: true });
}
function forward() {
  const later = S.decisions.findIndex((d, i) => i > at && !ruled(d));
  const n = later < 0 ? undecided() : later;
  n < 0 ? finish() : go(n);
}
function rule(option) { // 0 keeps what was built, 1 and up pick an alternative, -1 rejects them all
  sync.rule(decision().id, option === 0 ? "accepted" : option > 0 ? "alternative" : "rejected", option > 0 ? option - 1 : null);
  look(option);
  settle();
  clearTimeout(timer);
  if (option < 0) $("#note").focus(); else timer = setTimeout(forward, REST);
}

// ---- one decision

function draw() {
  const d = decision();
  $("#count").textContent = `${at + 1} of ${S.decisions.length}`;
  $("#back").disabled = at === 0;
  $("#skip").disabled = at === S.decisions.length - 1;
  $("#decide h1").textContent = d.question;
  const shots = d.pictures.map((asset, option) => ({ option, asset })).filter((s) => s.asset != null)
    .map(({ option, asset }) => ({ option, key: option ? String(option) : "Y", src: src(asset), name: S.names[asset], label: options(d)[option].label }));
  const pictured = shots.some((s) => s.option);
  $("#options").replaceChildren(...options(d).map((o, i) => {
    const words = make("b", { textContent: o.label });
    if (i === 0) words.append(" ", make("span", { className: "tag", textContent: "Built" }));
    if (d.before != null && d.pictures[i] === d.before) words.append(" ", make("span", { className: "tag", textContent: "Before" }));
    return row(i, i || "Y", words, o.tradeoff || o.why, o.tradeoff && o.why ? `Why: ${o.why}` : null, pictured && d.pictures[i] != null ? src(d.pictures[i]) : null);
  }), row(-1, "N", make("b", { textContent: "None of these" })));
  $("#options").classList.toggle("pictures", pictured);
  $("#options").scrollTop = 0;
  $("#note").value = answer(d).note;
  stage.show({
    shots, html: d.html != null ? { src: src(d.html), name: S.names[d.html] } : null,
    before: d.before != null && !d.pictures.includes(d.before) ? { src: src(d.before), name: S.names[d.before], label: "Before" } : null,
    code: d.anchor.diff ? { hunk: d.anchor.diff, name: d.anchor.file + (d.anchor.line ? ":" + d.anchor.line : ""), missing: S.unverified.includes(d.id) } : null,
  }, Math.max(0, picked(d)), look);
  mark(Math.max(0, picked(d)));
  settle();
}
// Looking is free: pointing at an answer, or stepping to it with the arrow keys, puts its picture on the stage.
function row(option, key, words, cost, reason, picture) {
  const b = make("button", { className: "option" + (option ? " changes" : ""), onclick: () => rule(option), onfocus: () => look(option), onpointermove: (e) => brush(option, e.currentTarget) },
    make("kbd", { textContent: key, ariaHidden: "true" }), words, cost && make("small", { textContent: cost }), reason && make("small", { textContent: reason }), picture && make("img", { src: picture, alt: "", onerror: (e) => e.target.remove() }));
  b.dataset.option = option;
  return b;
}
function look(option) {
  if (option === null) { if (onOption()) document.activeElement.blur(); mark(0); } // the page or the code: what was built
  else if (stage.look(option)) mark(option);
}
function brush(option, b) {
  if (!b.classList.contains("now") && stage.look(option, true)) mark(option);
}
const onOption = () => document.activeElement.classList.contains("option");
function mark(option) {
  for (const b of $("#options").children) {
    b.classList.toggle("now", +b.dataset.option === option);
    // Enter acts on the focused answer, so it must be the one on show.
    if (+b.dataset.option === option && onOption() && b !== document.activeElement) b.focus({ preventScroll: true });
  }
}
function step(way) {
  const rows = [...$("#options").children], from = rows.indexOf(document.activeElement);
  rows[from < 0 ? Math.max(0, rows.findIndex((b) => b.classList.contains("now"))) + (rows[0].parentNode.classList.contains("pictures") ? way : 0) : from + way]?.focus();
}

// Everything that depends on the answer, and nothing else, so ruling never rebuilds what you are looking at.
function settle() {
  const d = decision(), { verdict } = answer(d), chosen = verdict === "rejected" ? -1 : verdict ? picked(d) : null;
  for (const b of $("#options").children) press(b, +b.dataset.option === chosen);
  $("#note").placeholder = verdict === "rejected" ? "What should it be?" : "Add a note";
  $("#next span").textContent = undecided() < 0 ? "Finish" : "Next";
  $("#next").disabled = !ruled(d);
  grow($("#note"));
  track();
}
function track() {
  const shown = unfolded ? S.decisions : S.decisions.slice(0, S.top);
  $("#track").replaceChildren(...shown.map((d, i) => {
    const state = changed(d) ? "changed" : ruled(d) ? "kept" : "";
    const b = make("button", { className: `mark ${state}`, title: d.question, onclick: () => go(i) }, make("i"));
    b.setAttribute("aria-label", `${i + 1}. ${d.question} ${state || "Undecided"}`);
    if (i === at && screen === "decide") b.setAttribute("aria-current", "step");
    return b;
  }), ...(shown.length < S.decisions.length ? [make("button", { id: "more", textContent: `${S.decisions.length - shown.length} more`, onclick: () => { unfolded = true; track(); } })] : []));
}
// ---- finish and send

function finish() {
  clearTimeout(timer);
  unfolded = true;
  sending(false);
  show("finish");
  track();
  $("#count").textContent = "Summary";
  $("#back").disabled = false;
  $("#skip").disabled = true;
  const edits = S.decisions.filter(changed).length, kept = S.decisions.length - edits;
  $("#finish h1").textContent = !edits ? (kept === 1 ? "The one listed item accepted" : `All ${kept} listed items accepted`) : kept ? `${kept} accepted, ${edits} changed` : `${edits} changed`;
  $("#list").replaceChildren(...S.decisions.map((d, i) => {
    const said = options(d)[picked(d)]?.label ?? "None of these", note = answer(d).note.trim();
    return make("button", { className: changed(d) ? "changed" : "", onclick: () => go(i) }, make("i"), make("span", { textContent: d.question }),
      make("small", { textContent: note ? `${said}\n“${note}”` : said }));
  }));
  $("#source").textContent = (S.separate ? "A separate pass over the diff made this list." : "The agent that made the change also made this list.")
    + (S.diff_checked ? "" : " No diff was given, so nothing was checked against the code.");
  $("#files").hidden = !S.unlisted_files.length;
  $("#files summary").textContent = S.unlisted_files.length === 1 ? "1 changed file has no listed decision" : `${S.unlisted_files.length} changed files have no listed decision`;
  $("#files ul").replaceChildren(...S.unlisted_files.map((f) => make("li", { textContent: f })));
  if ($("#missing").value !== sync.missing()) $("#missing").value = sync.missing();
  if (document.activeElement !== $("#missing")) $("#finish h1").focus({ preventScroll: true });
  grow($("#missing"));
}
function send() {
  if (undecided() >= 0) return go(undecided());
  trouble(null);
  sending(true);
  sync.submit();
}
function sending(on) { $("#send").disabled = $("#missing").readOnly = on; }
function sent(summary) {
  clearTimeout(timer);
  trouble(null);
  show("sent");
  $("#sent p").textContent = (summary ? summary[0].toUpperCase() + summary.slice(1) + "." : "This review was already sent.") + " You can close this tab.";
  document.title = "Sent";
  $("#sent h1").focus();
}
function trouble(text) {
  sending(false);
  $("#alert").hidden = !text;
  $("#alert").replaceChildren(!text ? "" : text === "offline"
    ? make("p", {}, "This page lost its server. Your answers are kept while this tab is open. To reconnect, run ", make("code", { textContent: S.resume }))
    : make("p", { textContent: text }));
}
function grow(t) {
  if (CSS.supports("field-sizing", "content")) return;
  t.style.height = "auto";
  t.style.height = t.scrollHeight + 2 + "px";
}

// ---- input

$("#note").oninput = (e) => { clearTimeout(timer); sync.note(decision().id, e.target.value); settle(); };
$("#note").onfocus = () => clearTimeout(timer);
$("#missing").oninput = (e) => { grow(e.target); sync.leftOut(e.target.value); };
$("#next").onclick = forward;
$("#back").onclick = () => go(screen === "finish" ? S.decisions.length - 1 : at - 1);
$("#skip").onclick = () => go(at + 1);
$("#send").onclick = send;
addEventListener("beforeunload", (e) => { if (sync?.unsaved && screen !== "sent") e.preventDefault(); });
// Keys go to a preview page while it has focus; take them back when the pointer leaves it.
$("#stage").addEventListener("mouseleave", () => { if (document.activeElement.tagName === "IFRAME") { document.activeElement.blur(); focus(); } });

addEventListener("keydown", (e) => {
  if (e.isComposing || !sync || screen === "sent") return;
  if (screen === "finish" && e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); return send(); }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.target.tagName === "TEXTAREA") {
    if (e.key === "Escape") e.target.blur();
    if (e.key === "Enter" && !e.shiftKey && e.target.id === "note") { e.preventDefault(); if (e.repeat) return; e.target.blur(); if (ruled(decision())) forward(); }
    return;
  }
  if (e.repeat && (e.key === "Enter" || e.key === " ") && e.target.closest?.("button")) return e.preventDefault();
  const act = keys(e.key.toLowerCase(), e.target);
  if (act) { e.preventDefault(); if (!e.repeat) act(); } // a held key rules once
});
function keys(k, target) {
  if (k === "arrowleft") return () => $("#back").click();
  if (screen !== "decide") return null;
  if (/^[1-9]$/.test(k) && +k <= decision().alternatives.length) return () => rule(+k);
  if (target.closest?.(".diff") && k.startsWith("arrow") && k !== "arrowleft" && k !== "arrowright") return null; // those scroll the code
  if (k === "enter") return target.closest?.("button, summary") || !ruled(decision()) ? null : forward;
  return { arrowdown: () => step(1), arrowup: () => step(-1), v: () => stage.flip(), "+": stage.larger, "=": stage.larger, "-": stage.smaller, 0: stage.fit, y: () => rule(0), n: () => rule(-1), c: () => $("#note").focus(), arrowright: () => $("#skip").click() }[k];
}

// ---- start

async function post(body) {
  const r = await fetch(base + "/answers", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
}
try {
  S = await (await fetch(base + "/state")).json();
  sync = new Sync(S.saved, { post, on: { sent, trouble, changed: () => screen === "decide" ? ($("#note").value = answer(decision()).note, settle()) : undecided() < 0 ? finish() : go(undecided()) } });
  $("#title").textContent = document.title = S.title;
  if (!/Mac|iP/.test(navigator.platform)) $("#send kbd").textContent = "Ctrl ↵";
  $("#note").maxLength = $("#missing").maxLength = S.max_note;
  if (S.saved.status === "answered") sent(null);
  else undecided() < 0 ? finish() : go(undecided());
} catch {
  $("#alert").hidden = false;
  $("#alert").replaceChildren(make("p", { textContent: "This page could not load the review. Reload it, or ask the agent that opened it to resume the review." }));
}
