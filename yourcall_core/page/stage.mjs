// The stage shows what a decision is about: pictures, a live page or code. Pictures share one spot, one zoom and one
// position, and switching is a cut, not a fade: a difference jumps out when two pictures alternate in place.
import { $, make, press, page, diff } from "./dom.mjs";
import { FIT, zoomAt, hold, fitted, sideBySide } from "./geometry.mjs";

const box = $("#stage"), plate = $("#plate");
const MARGIN = 40, GAP = 28, CAPTION = 24; // CAPTION leaves room for the key under pictures that stand side by side
let about = {}, pictures = [], kind = "", now = 0, view = FIT, tell = () => {};

const size = () => ({ width: plate.clientWidth, height: plate.clientHeight });

// Opens on `option`: its picture, or for what was built, the page or code that stands for it. Code that is not in the
// diff comes first, because that warning must be seen. `onLook(option)` runs when a picture on the stage is pointed at.
export function show(content, option, onLook) {
  [about, now, view, tell, kind] = [content, Math.max(0, content.shots.findIndex((s) => s.option === option)), FIT, onLook, ""];
  const kinds = [content.shots.length && "Pictures", content.html && "Page", content.before && "Before", content.code && "Code"].filter(Boolean);
  $("#views").replaceChildren(...(kinds.length > 1 ? kinds : []).map((k) => make("button", { textContent: k, onclick: () => flip(k) })));
  if (content.code?.missing) turn("Code"); else if (!look(option)) look(0);
}

// Someone asked for a view by name, or for the next one.
export function flip(to) {
  const kinds = [...$("#views").children].map((b) => b.textContent);
  turn(kinds.includes(to) ? to : kinds[(kinds.indexOf(kind) + 1) % kinds.length] ?? kind);
  if (kind === "Pictures") tell(pictures[now].option); else if (kind !== "Before") tell(null);
}
function turn(to) {
  if (to === kind) return;
  kind = to;
  for (const b of $("#views").children) press(b, b.textContent === kind);
  const options = kind === "Pictures", drawn = options || kind === "Before";
  box.className = drawn ? "pictures" : kind === "Page" ? "page" : "code";
  $("#zoom").hidden = !drawn;
  pictures = options ? about.shots : drawn ? [about.before] : [];
  plate.classList.remove("beside", "zoomed");
  plate.replaceChildren(...(drawn ? pictures.map((p) => make("div", { className: "shot" }, make("img", { src: p.src, alt: p.label, draggable: false, onload: () => place(), onerror: (e) => { e.target.replaceWith(make("p", { className: "lost", textContent: `${p.name} can’t be shown` })); place(); } }), make("kbd", { textContent: p.key ?? "" }))) :
    kind === "Page" ? [page(about.html.src, "What was built")] :
    [about.code.missing ? make("div", { className: "warn", textContent: "This code isn’t in the diff. Check the file before you keep it." }) : null, diff(about.code.hunk)].filter(Boolean)));
  plate.scrollTop = 0;
  if (drawn) place(); else title("Built", (kind === "Page" ? about.html : about.code).name);
}

// The bar always says whose picture this is.
function title(whose, file) { $("#name").replaceChildren(make("b", { textContent: whose }), file); }

// Put an option on the stage. False when there is nothing to show for it, so what is there stays, under its own name.
// Brushing past with the pointer does not close code or a page someone chose to read.
export function look(option, brushing = false) {
  const i = about.shots.findIndex((s) => s.option === option);
  if (i < 0 && option !== 0) return false;
  const to = i >= 0 ? "Pictures" : about.html ? "Page" : "Code";
  if (brushing && to !== kind) return false;
  if (i >= 0) now = i;
  if (to !== kind) turn(to); else if (i >= 0) place();
  return true;
}

export function place(ease = false) {
  if (!pictures.length) return;
  const { width, height } = size(), at = Math.min(now, pictures.length - 1), shots = [...plate.children];
  const natural = ({ firstChild: i }) => i.naturalWidth ? { width: i.naturalWidth, height: i.naturalHeight } : i.className === "lost" ? { width: 480, height: 320 } : null;
  const fit = (n, spare) => natural(n) && fitted(natural(n), { width: width - MARGIN, height: height - MARGIN - spare });
  const row = shots.map((n) => fit(n, CAPTION + 14));
  const shrink = view.scale === 1 && row.every(Boolean) ? sideBySide(row, width - MARGIN, GAP) : 0, beside = shrink > 0;
  if (beside) row.forEach((s) => { s.width *= shrink; s.height *= shrink; });
  const sizes = beside ? row : shots.map((n) => fit(n, 0));
  shots.forEach((n, i) => { n.classList.toggle("now", i === at); n.classList.toggle("seen", beside || i === at); });
  title(pictures[at].label, pictures[at].name);
  if (!sizes[at]) return;
  view = hold(view, sizes[at], { width, height });
  let x = beside ? -(row.reduce((sum, s) => sum + s.width, GAP * (row.length - 1))) / 2 : 0;
  shots.forEach((n, i) => {
    if (!sizes[i]) return;
    n.style.width = sizes[i].width + "px";
    n.style.height = sizes[i].height + "px";
    n.style.transform = beside ? `translate(${x + sizes[i].width / 2}px, ${-CAPTION / 2}px)` : `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
    if (beside) x += sizes[i].width + GAP;
  });
  plate.classList.toggle("ease", ease === true);
  plate.classList.toggle("beside", beside);
  plate.classList.toggle("zoomed", view.scale > 1);
  $("#percent").textContent = view.scale === 1 ? "Fit" : Math.round(view.scale * 100) + "%";
  $("#out").disabled = view.scale === 1;
}

new ResizeObserver(() => place()).observe(plate);

// ---- zoom and pan

function zoom(factor, x = 0, y = 0, ease = true) { if (pictures.length) { view = zoomAt(view, factor, x, y); place(ease); } }
export const larger = () => zoom(1.5), smaller = () => zoom(1 / 1.5), fit = () => { view = FIT; place(true); };
$("#in").onclick = larger;
$("#out").onclick = smaller;
$("#percent").onclick = fit;

const pointers = new Map();
let moved = 0;
const middle = (e) => { const r = plate.getBoundingClientRect(); return [e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2]; };
const under = (e) => [...plate.children].findIndex((n) => { const r = n.getBoundingClientRect(); return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom; });

plate.onpointerdown = (e) => {
  if (e.button || !pictures.length) return;
  plate.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, e);
  if (pointers.size === 1) moved = 0;
};
plate.onpointermove = (e) => {
  const last = pointers.get(e.pointerId);
  if (!last) {
    if (plate.classList.contains("beside")) { const i = under(e); if (i >= 0 && i !== now) tell(pictures[i].option); }
    return;
  }
  const [dx, dy] = [e.clientX - last.clientX, e.clientY - last.clientY];
  moved += Math.abs(dx) + Math.abs(dy);
  if (pointers.size === 2) { // pinch: zoom about the finger that stays
    const other = [...pointers.values()].find((p) => p.pointerId !== e.pointerId);
    const apart = (p) => Math.hypot(p.clientX - other.clientX, p.clientY - other.clientY);
    zoom(apart(e) / Math.max(1, apart(last)), ...middle(other), false);
  } else if (view.scale > 1 && moved > 4) { view = { ...view, x: view.x + dx, y: view.y + dy }; place(); }
  pointers.set(e.pointerId, e);
};
plate.onpointerup = (e) => {
  if (!pointers.delete(e.pointerId) || pointers.size || moved > 4) return;
  if (view.scale > 1) return fit();
  if (!plate.classList.contains("beside")) return zoom(2.5, ...middle(e));
  const i = under(e);
  if (i >= 0) { tell(pictures[i].option); zoom(2.5); }
};
plate.onpointercancel = (e) => pointers.delete(e.pointerId);
plate.addEventListener("wheel", (e) => {
  if (!pictures.length) return;
  if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom(Math.exp(-e.deltaY * 0.01), ...middle(e), false); }
  else if (view.scale > 1) { e.preventDefault(); view = { ...view, x: view.x - e.deltaX, y: view.y - e.deltaY }; place(); }
}, { passive: false });
