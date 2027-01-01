import { latChords } from "./latChords.js";
const STRICT = /^[A-H][#b]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+|-)?\d{0,2}(?:(?:sus|add|maj|no|[#b+-])\d{1,2})*(?:\/[A-H][#b]?)?$/;
const plain = (c) => String(c || "").replace(/[()]/g, "").replace(/♯/g, "#").replace(/♭/g, "b");
function upChord(c) {
  const t = String(c ?? "");
  const s = t.trim();
  if (!/^\(?[a-h]/.test(s)) return t;
  const u = s.replace(/^(\(?)([a-h])/, (_, p, x) => p + x.toUpperCase()).replace(/\/([a-h])/, (_, x) => `/${x.toUpperCase()}`);
  return STRICT.test(plain(u)) ? u : t;
}
const upChords = (text) => String(text ?? "").replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
  const u = upChord(c);
  return u === c ? m : `[${u}]`;
});
const isStrictChord = (c) => STRICT.test(plain(upChord(String(c ?? "").trim())));
const CH = /^\(?[A-H][#b♯♭]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+)?\d{0,2}(?:sus\d|add\d{1,2}|maj\d)?(?:\/[A-H][#b♯♭]?)?\)?$/;
const BAR = /^(?:\||\/+|\.+|%|-|–|[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\([xXхХ×]?\d{1,2}[xXхХ×]?\)|N\.?C\.?)$/;
const WITH_H = /^\(?H|\/H/;
function germanNotes(text) {
  const s = latChords(String(text ?? ""));
  if (!/[Hh]/.test(s)) return false;
  for (const [, c] of s.matchAll(/\[([^\]\n]{1,24})\]/g)) {
    const u = upChord(c.trim());
    if (WITH_H.test(u) && STRICT.test(plain(u))) return true;
  }
  for (const l of s.split("\n")) {
    if (l.includes("[") || !l.includes("H")) continue;
    const t = l.trim().split(/\s+/).filter(Boolean);
    if (t.every((x) => BAR.test(x) || CH.test(x)) && t.some((x) => WITH_H.test(x))) return true;
  }
  return false;
}
const PARTS = /^(\(?)([A-H])([#b]?)([^/]*?)(?:\/([A-H])([#b]?))?(\)?)$/;
const swap = (ch, one) => {
  const m = PARTS.exec(String(ch ?? ""));
  return m ? m[1] + one(m[2], m[3]) + m[4] + (m[5] ? "/" + one(m[5], m[6]) : "") + m[7] : ch;
};
const deToEn = (ch) => swap(ch, (r, a) => r === "H" ? "B" + a : r === "B" && !a ? "Bb" : r + a);
const enToDe = (ch) => swap(ch, (r, a) => r === "B" && !a ? "H" : r === "B" && a === "b" || r === "A" && a === "#" ? "B" : r + a);
function canonChords(text, de = germanNotes(text)) {
  return String(text ?? "").replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
    const u = upChord(c);
    if (!isStrictChord(u)) return m;
    const out = de ? deToEn(u.trim()) : u;
    return out === c ? m : `[${out}]`;
  });
}
export {
  canonChords,
  deToEn,
  enToDe,
  germanNotes,
  isStrictChord,
  upChord,
  upChords
};
