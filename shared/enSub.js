import { upChord } from "./chordCase.js";
const CHORD = /^[A-H][#b]?(m|maj|min|sus|dim|aug|add)?\d*(\/[A-H][#b]?)?$/;
const subKey = (l) => String(l || "").toLowerCase().replace(/\[[^\]]*\]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
function ukLines(body) {
  const out = [], seen = /* @__PURE__ */ new Set();
  let sec = "";
  for (const raw of String(body || "").split("\n")) {
    const t = raw.trim();
    const h = /^\[([^\]]+)\]$/.exec(t);
    if (h && !CHORD.test(upChord(h[1].trim()))) {
      sec = h[1].trim();
      continue;
    }
    const line = raw.replace(/\[[^\]\n]*\]/g, "").replace(/[|]/g, " ").replace(/\s+/g, " ").trim();
    const k = subKey(line);
    if (!k || !/\p{L}/u.test(k) || seen.has(k)) continue;
    seen.add(k);
    out.push({ sec, line });
  }
  return out;
}
const textHash = (s) => [...String(s || "")].reduce((h, c) => h * 31 + c.charCodeAt(0) | 0, 7).toString(36);
function subMap(sub) {
  const m = /* @__PURE__ */ new Map();
  for (const x of Array.isArray(sub?.lines) ? sub.lines : []) if (Array.isArray(x) && x[1]) m.set(x[3] ? `${x[3]}
${subKey(x[0])}` : subKey(x[0]), [String(x[1]), x[2] || "o"]);
  return m;
}
const enOf = (map, k, prev) => prev && map.get(`${prev}
${k}`) || map.get(k);
function noShout(text) {
  const s = String(text || "");
  if (!/(\p{L})(?:-\1){2,}/iu.test(s)) return s;
  return s.replace(/Glo+(?:-o+)+(?:,?\s*o+(?:-o+)+)*,?\s*(?:o-)*-?o*ria/gi, "Gloria").replace(/\(\s*(\p{L})(?:-\1){2,}\s*\)/giu, "").replace(/(?<![\p{L}-])o(?:-o){2,}(?![\p{L}-]),?/giu, "").replace(/(\p{L})(?:-\1){2,}/giu, "$1").replace(/\s{2,}/g, " ").replace(/[,\s]+$/, "").trim();
}
function slideEn(lines, map, before = "") {
  const all = [];
  let prev = subKey(before);
  for (const l of lines || []) {
    const k = subKey(l), e = enOf(map, k, prev);
    prev = k;
    if (e && subKey(all[all.length - 1]?.[0]) !== subKey(e[0])) all.push(e);
  }
  const tail = (e, a) => e[1] === "o" && /^\p{Ll}/u.test(e[0]) && !!a && ` ${subKey(a[0])}`.endsWith(` ${subKey(e[0])}`);
  const out = all.filter((e, i) => !tail(e, all[i - 1])).map((e) => noShout(e[0])).filter(Boolean);
  return out.length ? out : null;
}
function likeLine(a, b) {
  const x = subKey(a).split(" ").filter(Boolean), y = subKey(b).split(" ").filter(Boolean);
  if (x.join(" ") === y.join(" ")) return true;
  const left = [...y], hit = x.filter((w) => {
    const i = left.indexOf(w);
    if (i < 0) return false;
    left.splice(i, 1);
    return true;
  }).length;
  return hit >= 0.6 * Math.max(x.length, y.length);
}
function carrySub(sub, was, now) {
  if (!sub || !Array.isArray(sub.lines)) return sub;
  const A = ukLines(was.body), B = ukLines(now.body), have = new Map(sub.lines.filter((x) => Array.isArray(x) && x[1] && !x[3]).map((x) => [subKey(x[0]), x]));
  const ka = new Set(A.map((x) => subKey(x.line))), kb = new Set(B.map((x) => subKey(x.line)));
  const gone = A.filter((x) => !kb.has(subKey(x.line)) && have.has(subKey(x.line))), fresh = B.map((x, i) => ({ ...x, i })).filter((x) => !ka.has(subKey(x.line)) && !have.has(subKey(x.line)));
  const add = [], took = /* @__PURE__ */ new Set(), ren = /* @__PURE__ */ new Map(), put = (f, e) => {
    add.push([f.line, e[1], e[2]]);
    took.add(f.i);
  };
  gone.forEach((g, n) => {
    const k = subKey(g.line), e = have.get(k);
    const two = fresh.findIndex((f2, j) => fresh[j + 1]?.i === f2.i + 1 && !took.has(f2.i) && `${subKey(f2.line)} ${subKey(fresh[j + 1].line)}` === k);
    if (two >= 0) {
      const c = String(e[1]).split(" / "), h = Math.ceil(c.length / 2);
      put(fresh[two], [0, c.slice(0, h).join(" / "), e[2]]);
      if (c.length > 1) put(fresh[two + 1], [0, c.slice(h).join(" / "), e[2]]);
      return;
    }
    const next = gone[n + 1], one = next && fresh.find((f2) => !took.has(f2.i) && subKey(f2.line) === `${k} ${subKey(next.line)}`);
    if (one) {
      put(one, [0, `${e[1]} / ${have.get(subKey(next.line))[1]}`, e[2]]);
      return;
    }
    const like = fresh.filter((f2) => !took.has(f2.i) && likeLine(f2.line, g.line));
    const f = like.find((x) => x.sec === g.sec) || like[0];
    if (f) {
      put(f, e);
      ren.set(k, f.line);
    }
  });
  const enSet = (t) => [...new Set(String(t || "").split("\n").filter((l) => !/^\s*\[[^\]]*\]\s*$/.test(l)).map(subKey).filter(Boolean))].sort().join("\n");
  const hashUk = (L) => textHash(L.map((x) => x.line).join("\n")), en0 = String(was.en || "").trim(), en1 = String(now.en || "").trim();
  const here = sub.lines.map((x) => Array.isArray(x) && x[3] && (ren.has(subKey(x[0])) || ren.has(x[3])) ? [ren.get(subKey(x[0])) || x[0], x[1], x[2], ren.has(x[3]) ? subKey(ren.get(x[3])) : x[3]] : x);
  const out = { ...sub, lines: [...here, ...add] };
  if (sub.from === textHash(en0) && enSet(en0) === enSet(en1)) out.from = textHash(en1);
  if (sub.uk === hashUk(A) && ka.size === kb.size && [...ka].every((k) => kb.has(k))) out.uk = hashUk(B);
  return out;
}
const partsOf = (text) => {
  const out = [];
  for (const raw of String(text || "").split("\n")) {
    const h = /^\s*\[([^\]]+)\]\s*$/.exec(raw);
    if (h && !CHORD.test(upChord(h[1].trim()))) {
      out.push({ name: h[1].replace(/(\s*\([^)]*\))+\s*$/, "").trim().toLowerCase(), lines: [] });
      continue;
    }
    const line = raw.replace(/\[[^\]\n]*\]/g, "").replace(/[|]/g, " ").replace(/\s+/g, " ").trim();
    if (out.length && /\p{L}/u.test(line)) out[out.length - 1].lines.push(line);
  }
  return out;
};
function enToSub(sub, enWas, enNow, body) {
  const now = partsOf(enNow), text = (p) => p.lines.join("\n"), old = new Set(partsOf(enWas).map(text));
  const lines = Array.isArray(sub?.lines) ? sub.lines : [], map = subMap(sub), occ = [];
  let all = true;
  for (const p of partsOf(body)) {
    const u = p.lines.map((line, i) => {
      const k = subKey(line), prev = i ? subKey(p.lines[i - 1]) : "";
      return { k, prev, line, was: enOf(map, k, prev)?.[0] || "" };
    });
    occ.push(...u);
    const n = now.find((x) => x.name === p.name);
    if (!n || old.has(text(n))) continue;
    const slots = u.flatMap((x, i) => x.was ? x.was.split(" / ").map((t) => ({ i, t })) : [{ i, t: "" }]), N = n.lines;
    const eq = (a2, b2) => !!slots[a2].t && subKey(slots[a2].t) === subKey(N[b2]);
    const L = Array.from({ length: slots.length + 1 }, () => new Array(N.length + 1).fill(0));
    for (let a2 = slots.length - 1; a2 >= 0; a2--) for (let b2 = N.length - 1; b2 >= 0; b2--) L[a2][b2] = eq(a2, b2) ? L[a2 + 1][b2 + 1] + 1 : Math.max(L[a2 + 1][b2], L[a2][b2 + 1]);
    const got = slots.map((x) => x.t), gap = (a02, a1, b02, b1) => {
      if (b02 === b1) return;
      let ids = [];
      for (let a2 = a02; a2 < a1; a2++) ids.push(a2);
      if (ids.length !== b1 - b02) ids = ids.filter((a2) => !!slots[a2].t);
      if (ids.length !== b1 - b02) {
        all = false;
        return;
      }
      ids.forEach((a2, q) => {
        got[a2] = N[b02 + q];
      });
    };
    let a = 0, b = 0, a0 = 0, b0 = 0;
    while (a < slots.length && b < N.length) {
      if (eq(a, b)) {
        gap(a0, a, b0, b);
        a0 = ++a;
        b0 = ++b;
      } else if (L[a + 1][b] >= L[a][b + 1]) a++;
      else b++;
    }
    gap(a0, slots.length, b0, N.length);
    u.forEach((x, i) => {
      const v = got.filter((t, q) => slots[q].i === i && t).join(" / ");
      if (v && v !== x.was) x.now = v;
    });
  }
  let out = [...lines];
  for (const k of new Set(occ.filter((x) => x.now).map((x) => x.k))) {
    const here = occ.filter((x) => x.k === k), val = (x) => x.now || x.was, line = here[0].line;
    const same = here.every((x) => val(x) === val(here[0]));
    const base = same ? val(here[0]) : val(here.find((x) => !x.now) || here[0]);
    out = [...out.filter((x) => !(Array.isArray(x) && subKey(x[0]) === k)), ...base ? [[line, base, "h"]] : []];
    for (const x of here) if (val(x) && val(x) !== base) {
      if (!x.prev || here.some((y) => y.prev === x.prev && val(y) !== val(x))) {
        all = false;
        continue;
      }
      if (!out.some((y) => y[3] === x.prev && subKey(y[0]) === k)) out.push([line, val(x), "h", x.prev]);
    }
  }
  const from = all && sub?.from === textHash(String(enWas || "").trim()) ? textHash(String(enNow || "").trim()) : sub?.from;
  return { ...sub, ...from != null ? { from } : {}, lines: out };
}
export {
  carrySub,
  enOf,
  enToSub,
  likeLine,
  noShout,
  partsOf,
  slideEn,
  subKey,
  subMap,
  textHash,
  ukLines
};
