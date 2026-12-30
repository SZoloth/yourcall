export const $ = (q) => document.querySelector(q);
export const make = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter((k) => k != null));
  return node;
};
export const press = (node, on) => (node.setAttribute("aria-pressed", String(on)), node);

export function page(src, title) {
  const frame = make("iframe", { title });
  frame.setAttribute("sandbox", "allow-scripts");
  frame.src = src;
  return frame;
}

// A hunk as numbered lines. Everything is set as text, never as HTML.
export function diff(hunk) {
  const box = make("div", { className: "diff", tabIndex: 0 });
  const numbered = /^@@ -\d/m.test(hunk);
  let inside = !/^@@/m.test(hunk), before = 0, after = 0;
  const line = (kind, no, sign, text) => box.append(make("div", { className: kind },
    make("span", { className: "no", textContent: no }), make("span", { className: "sign", textContent: sign }), make("span", { textContent: text })));
  for (const raw of hunk.replace(/\n$/, "").split("\n")) {
    const head = raw.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)/);
    if (head) {
      if (box.childNodes.length || head[3]) line("gap", "", "", head[3] || "⋯");
      [before, after, inside] = [+head[1], +head[2], true];
    } else if (raw.startsWith("@@")) inside = true;
    else if (inside && !raw.startsWith("\\")) {
      const sign = raw[0] === "+" || raw[0] === "-" ? raw[0] : "";
      const no = sign === "-" ? before++ : after++;
      if (!sign) before++;
      line({ "+": "add", "-": "del" }[sign] || "", numbered ? no : "", sign === "-" ? "−" : sign, raw.slice(1));
    }
  }
  return box;
}
