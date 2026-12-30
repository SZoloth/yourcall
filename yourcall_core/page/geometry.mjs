// Where things go. Pure numbers in, pure numbers out.

// How far pictures must shrink to stand beside each other, or 0 when that would cost too much of their size.
// Phone screens stand together; wide screens take turns in one place.
export const SMALLEST = 0.6;
export function sideBySide(sizes, width, gap) {
  if (sizes.length < 2) return 0;
  const k = Math.min(1, (width - gap * (sizes.length - 1)) / sizes.reduce((sum, s) => sum + s.width, 0));
  return k >= SMALLEST ? k : 0;
}

// How the stage is looked at: `scale` over the fitted size and the picture's offset from the middle.
export const FIT = { scale: 1, x: 0, y: 0 };
export const MAX_SCALE = 8;

// Zoom by `factor` and keep the point under (px, py), measured from the middle, where it is.
export function zoomAt(view, factor, px, py) {
  const scale = Math.min(MAX_SCALE, Math.max(1, view.scale * factor));
  const k = scale / view.scale;
  return { scale, x: px - (px - view.x) * k, y: py - (py - view.y) * k };
}

// Stop the picture leaving the window: centred while it fits, edge to edge once it does not.
export function hold(view, size, box) {
  const slack = (s, b) => Math.max(0, (s * view.scale - b) / 2);
  const clamp = (v, m) => Math.min(m, Math.max(-m, v)) + 0; // + 0 turns -0 into 0
  return { scale: view.scale, x: clamp(view.x, slack(size.width, box.width)), y: clamp(view.y, slack(size.height, box.height)) };
}

export function fitted(natural, box) {
  const k = Math.min(box.width / natural.width, box.height / natural.height, 3);
  return { width: natural.width * k, height: natural.height * k };
}
