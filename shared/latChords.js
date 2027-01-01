const LOOK = { А: "A", В: "B", С: "C", Е: "E", Н: "H", м: "m", М: "M", а: "a", і: "i", о: "o", с: "s", х: "x" };
const CH = /^\(?[A-H][#b♯♭]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+)?\d{0,2}(?:sus\d|add\d{1,2}|maj\d)?(?:\/[A-H][#b♯♭]?)?\)?$/;
const BAR = /^(?:\||\/+|\.+|%|-|–|[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\([xXхХ×]?\d{1,2}[xXхХ×]?\)|N\.?C\.?)$/;
const lat = (t) => t.replace(/[АВСЕНмМаіосх]/g, (c) => LOOK[c]);
const CYR = /[АВСЕН]|[A-H][#b♯♭]?м/;
function row(line) {
  const t = line.trim().split(/\s+/);
  if (!t.every((x) => BAR.test(x) || CH.test(lat(x)))) return line;
  const ch = t.filter((x) => !BAR.test(x));
  if (!ch.length || ch.length === 1 && t.length === 1 && ch[0] === "А") return line;
  return line.replace(/\S+/g, (x) => BAR.test(x) ? x : lat(x));
}
function latChords(text) {
  const s = String(text ?? "");
  if (!CYR.test(s)) return s;
  return s.split("\n").map((l) => !CYR.test(l) ? l : l.includes("[") ? l.replace(/\[([^\]\n]{1,12})\]/g, (m, c) => CH.test(lat(c)) ? `[${lat(c)}]` : m) : l.trim() ? row(l) : l).join("\n");
}
export {
  latChords
};
