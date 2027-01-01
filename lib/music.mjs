// Зібрано автоматично

var WORD = /[\p{L}\p{N}]/u;
function chordWords(sec) {
  const res = [], words = [];
  (sec?.lines || []).forEach((segs) => {
    let cur = null;
    for (const g of segs) {
      const parts = g.text.match(/\S+\s*|\s+/g) || [];
      if (g.chord && !WORD.test(parts[0] || "")) res.push(null);
      parts.forEach((t, i) => {
        let at = 0;
        if (cur && !/\s$/.test(cur.text) && /^\S/.test(t)) {
          at = cur.text.length;
          cur.text += t;
        } else {
          cur = { text: t };
          words.push(cur);
        }
        if (!i && g.chord && WORD.test(t)) res.push({ x: cur, at });
      });
    }
  });
  let n = 0;
  for (const w of words) w.k = WORD.test(w.text) ? n++ : -1;
  return res.map((r) => r ? { w: r.x.k, f: r.at / Math.max(1, r.x.text.trim().length) } : null);
}
var same = (a, b) => String(a).trim() === String(b).trim();
function unsqueeze(rec) {
  const c = rec?.c || [], eye = new Set(rec?.rt?.t || []), bad = /* @__PURE__ */ new Set();
  for (let i = 0; i < c.length; ) {
    let j = i;
    while (j < c.length && eye.has(c[j][0]) && (j === i || c[j][0] - c[j - 1][0] < 0.3)) j++;
    if (j - i >= 3) for (let k = i; k < j; k++) bad.add(c[k]);
    i = Math.max(j, i + 1);
  }
  return bad.size ? c.filter((x) => !bad.has(x)) : c;
}
var ownFirst = (c, x, t0) => {
  const n = c[c.indexOf(x) + 1];
  return !!n && n[2] === 0 && String(n[1]).trim() === String(x[1]).trim() && n[0] < t0 + 0.7;
};
function ahead(c, x, p, eq = same) {
  const d = p ? p.t0 - x[0] : 0;
  if (!(d > 0 && d <= 2.5) || x[2] !== 0 || !eq(p.toks[0] ?? "", x[1]) || ownFirst(c, x, p.t0)) return false;
  const n = d > 0.7 ? c[c.indexOf(x) + 1] : null;
  return d <= 0.7 || !!n && n[2] === 1 && n[0] >= p.t0 - 0.3 && eq(p.toks[1] ?? "", n[1]);
}
var PICKUP = 4;
var isHand = (hc, t) => Array.isArray(hc) && hc.some((h) => Math.abs(Number(h) - t) < 0.03);
function pickup(c, i, p, hc, prev = null, eq = same) {
  const x = c[i];
  if (!p?.toks?.length || !x || x[2] !== 0 || !(x[0] < p.t0 && x[0] >= p.t0 - PICKUP) || !eq(p.toks[0], x[1]) || !isHand(hc, x[0])) return false;
  let j = i + 1;
  while (c[j] && (!c[j][1] || /^x\d+$/i.test(c[j][1]) || c[j][0] >= p.t0 - 0.3 && !Number.isInteger(c[j][2]))) j++;
  const n = c[j], alone = !prev?.length || !eq(prev[0], x[1]);
  if (!n || n[0] >= p.t1 - 0.3) return p.toks.length === 1 || alone;
  if (alone && n[2] === 0) return n[0] >= p.t0 + 0.7;
  return n[0] >= p.t0 - 0.3 && n[2] > 0 && eq(p.toks[n[2]] ?? "", n[1]);
}

var SKIP_HEARD = 0.05;
var SKIP_TEXT = 0.4;
function fillHints(hint, t0, t1) {
  const out = [];
  let prev = t0, from = -1;
  hint.forEach((h, j) => {
    out.push(h == null ? null : Math.max(prev, Math.min(t1, h)));
    if (h != null) prev = out[j];
  });
  for (let j = 0; j <= out.length; j++) {
    if (j < out.length && out[j] == null) continue;
    const a = from < 0 ? t0 : out[from], b = j < out.length ? out[j] : t1, lead = from < 0 ? 0 : 1;
    for (let i = from + 1; i < j; i++) out[i] = a + (b - a) * (i - from - 1 + lead) / (j - from - 1 + lead);
    from = j;
  }
  return out;
}
function placePass(evs, toks, hint, t0, t1, like) {
  const est = fillHints(hint, t0, t1), out = [];
  const segment = (free2, lo2, hi, from2, to) => {
    const n = free2.length, k = hi - lo2;
    if (k <= 0) return;
    const score = (i, j) => {
      const e = evs[free2[i]], s = like(toks[lo2 + j], e.ch), d = Math.abs(e.t - est[lo2 + j]);
      return s ? s + (hint[lo2 + j] != null ? d <= 0.8 ? 2 : d <= 1.6 ? 0.5 : -2 * (d - 1.6) : 1 - d * 0.5) : -Infinity;
    };
    const F = Array.from({ length: n + 1 }, (_, i) => Array.from({ length: k + 1 }, (_2, j) => i ? 0 : -SKIP_TEXT * j));
    const way = Array.from({ length: n + 1 }, () => new Array(k + 1).fill(0));
    for (let i = 1; i <= n; i++) {
      F[i][0] = -SKIP_HEARD * i;
      for (let j = 1; j <= k; j++) {
        const both = F[i - 1][j - 1] + score(i - 1, j - 1), heard = F[i - 1][j] - SKIP_HEARD, text = F[i][j - 1] - SKIP_TEXT;
        F[i][j] = Math.max(both, heard, text);
        way[i][j] = F[i][j] === both ? 2 : F[i][j] === heard ? 1 : 0;
      }
    }
    const at = new Array(k).fill(-1);
    for (let i = n, j = k; i && j; ) {
      if (way[i][j] === 2) at[--j] = --i;
      else if (way[i][j] === 1) i--;
      else j--;
    }
    let prev = from2;
    for (let j = 0; j < k; j++) {
      if (at[j] < 0 && hint[lo2 + j] == null) continue;
      if (at[j] >= 0) {
        prev = evs[free2[at[j]]].t;
        out.push({ t: prev, tok: lo2 + j, i: free2[at[j]] });
        continue;
      }
      let b = j;
      while (b < k && at[b] < 0) b++;
      const next = b < k ? evs[free2[at[b]]].t : to, t = j || lo2 ? Math.max(est[lo2 + j], prev + 0.3) : est[lo2 + j];
      if (t <= next - 0.25) {
        out.push({ t: Math.round(t * 100) / 100, tok: lo2 + j, i: -1 });
        prev = t;
      }
    }
  };
  const known = evs.filter((e) => e.at >= 0), lone = (e) => {
    const k = known.indexOf(e);
    return !e.hand && hint[e.at] != null && Math.abs(e.t - est[e.at]) > 3 && known[k - 1]?.at !== e.at - 1 && known[k + 1]?.at !== e.at + 1;
  };
  let free = [], lo = 0, from = t0;
  evs.forEach((e, i) => {
    if (e.at < 0 || lone(e)) {
      free.push(i);
      return;
    }
    segment(free, lo, e.at >= lo ? e.at : toks.length, from, e.t);
    out.push({ t: e.t, tok: e.at, i });
    free = [];
    lo = e.at + 1;
    from = e.t;
  });
  segment(free, lo, toks.length, from, t1);
  return out.concat(moreLoops(evs, toks, out, t0, t1, like));
}
function moreLoops(evs, toks, out, t0, t1, like) {
  const last = out[out.length - 1], n = toks.length, res = [];
  if (!last || last.tok !== n - 1 || new Set(toks).size < 2 || last.t - t0 > (t1 - t0) * 0.6) return res;
  const rest = evs.map((e, i) => ({ ...e, i })).filter((e) => e.t > last.t + 0.05 && e.at < 0 && toks.some((x) => like(x, e.ch)));
  while (rest.length >= n && toks.every((x, j) => like(x, rest[j].ch))) rest.splice(0, n).forEach((e, j) => res.push({ t: e.t, tok: j, i: e.i }));
  return res;
}

var norm = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
var wordLines = (sectionWords2, sec) => {
  const out = [];
  let at = -1;
  sectionWords2(sec).forEach((w, i) => {
    if (w.line !== at) {
      at = w.line;
      out.push({ txt: "", w0: i, n: 0 });
    }
    const L = out[out.length - 1];
    L.txt += norm(w.text);
    L.n++;
  });
  return out;
};
var lineOf = (O, w) => {
  let k = -1;
  O.forEach((x, i) => {
    if (w >= x.w0) k = i;
  });
  return k;
};
function sungRows(O, { ln, l, wa, wd }) {
  if (ln?.length) return ln.map((x) => ({ t: Number(x[0]), li: Number(x[2]) })).sort((a, b) => a.t - b.t);
  const ev = [...l?.length ? l : [...wa || [], ...wd || []]].map((x) => ({ t: Number(x[0]), w: Number(x[2]), li: lineOf(O, Number(x[2])) })).sort((a, b) => a.t - b.t);
  return ev.filter((x, i) => !i || x.li !== ev[i - 1].li || x.w <= ev[i - 1].w);
}
function candidates(O, N) {
  const c = O.map((o) => N.flatMap((x, i) => x.txt === o.txt ? [i] : []));
  const taken = new Set(c.flat());
  O.forEach((o, i) => {
    if (c[i].length) return;
    let a = i - 1;
    while (a >= 0 && !c[a].length) a--;
    const j = (a >= 0 ? Math.max(...c[a]) : -1) + (i - a);
    if (N[j] && !taken.has(j) && N[j].n === o.n) c[i] = [j];
  });
  return c;
}
function follow(rows, cand) {
  let st = null;
  rows.forEach((r) => {
    const cs = cand[r.li] || [];
    if (!cs.length) return;
    st = cs.map((j) => {
      if (!st) return { j, cost: j * 0.1, prev: null, r };
      const from = st.map((s) => ({ s, cost: s.cost + (j > s.j ? (j - s.j - 1) * 0.1 : 1 + j * 0.1) })).sort((a, b) => a.cost - b.cost)[0];
      return { j, cost: from.cost, prev: from.s, r };
    });
  });
  const to = /* @__PURE__ */ new Map();
  for (let s = st && [...st].sort((a, b) => a.cost - b.cost)[0]; s; s = s.prev) to.set(s.r, s.j);
  return to;
}
function remapRows(sectionWords2, oldSec, newSec, ent, starts = []) {
  const N = wordLines(sectionWords2, newSec);
  let O, to;
  if (oldSec) {
    O = wordLines(sectionWords2, oldSec);
    if (!O.length || O.length === N.length && (O.every((o, i) => o.txt === N[i].txt) || !O.every((o) => N.some((x) => x.txt === o.txt)))) return null;
    to = follow(sungRows(O, ent), candidates(O, N));
  } else {
    const w0 = [...new Set((ent.l || []).map((x) => Number(x[2])))].sort((a, b) => a - b);
    O = w0.map((w) => ({ w0: w, n: Math.max(...ent.l.filter((x) => Number(x[2]) === w).map((x) => Number(x[4]) || 0)) - w }));
    if (!O.length || O.length >= N.length) return null;
    const rows2 = sungRows(O, ent), st = [...starts].sort((a, b) => a - b), pass = /* @__PURE__ */ new Map();
    for (const r of rows2) {
      const p = st.filter((t) => r.t >= t - 0.3).length;
      if (!pass.has(p)) pass.set(p, []);
      pass.get(p).push(r);
    }
    to = /* @__PURE__ */ new Map();
    for (const rs of pass.values()) {
      if (rs.length !== N.length || rs.some((r, i) => O[r.li]?.n !== N[i].n)) return null;
      rs.forEach((r, i) => to.set(r, i));
    }
  }
  const rows = [...to.keys()].sort((a, b) => a.t - b.t);
  const at = (t, li, slack) => {
    const same2 = rows.filter((r2) => r2.li === li), r = same2.filter((x) => x.t <= t + slack).pop() || same2[0];
    return r ? to.get(r) : null;
  };
  const word = (x, slack) => {
    const w = Number(x[2]), li = lineOf(O, w), j = at(Number(x[0]), li, slack);
    return j == null || w - O[li].w0 >= N[j].n ? null : N[j].w0 + w - O[li].w0;
  };
  const was = oldSec && sectionWords2(oldSec), now = oldSec && sectionWords2(newSec);
  const heard = (x) => {
    const w = word(x, 0.6);
    return w == null || was && norm(was[Number(x[2])]?.text) !== norm(now[w]?.text) ? null : w;
  };
  return {
    ln: (ent.ln || []).map((x) => at(Number(x[0]), Number(x[2]), 0.05)),
    l: (ent.l || []).map((x) => {
      const w = word(x, 0.6), n = (Number(x[4]) || 0) - Number(x[2]);
      return w == null ? null : [w, n > 0 ? w + n : 0];
    }),
    wa: (ent.wa || []).map(heard),
    wd: (ent.wd || []).map(heard)
  };
}
function rowsFix(sectionWords2, rec, secOf) {
  const KEYS = ["ln", "l", "wa", "wd"], out = Object.fromEntries(KEYS.map((k) => [k, (Array.isArray(rec[k]) ? rec[k] : []).map((x) => [...x])]));
  const hit = /* @__PURE__ */ new Set();
  for (const si of new Set(KEYS.flatMap((k) => out[k].map((x) => Number(x[1]))))) {
    const s = secOf(si);
    if (!s?.neu) continue;
    const mine = Object.fromEntries(KEYS.map((k) => [k, out[k].filter((x) => x && Number(x[1]) === si)]));
    const r = remapRows(sectionWords2, s.old || null, s.neu, mine, (rec.m || []).filter((x) => Number(x[1]) === si).map((x) => Number(x[0])));
    if (!r) continue;
    hit.add(si);
    for (const k of KEYS) mine[k].forEach((x, i) => {
      const v = r[k][i];
      if (v == null) x.gone = true;
      else if (k === "l") {
        x[2] = v[0];
        if (x.length > 4) x[4] = v[1];
      } else x[2] = v;
    });
  }
  if (!hit.size) return null;
  const fix = Object.fromEntries(KEYS.filter((k) => Array.isArray(rec[k])).map((k) => [k, out[k].filter((x) => !x.gone).map((x) => [...x])]));
  return { fix, hit };
}

var beatsOf = (time) => {
  const m = /^(\d+)\s*\/\s*(\d+)$/.exec(String(time || "").trim());
  if (!m) return 4;
  const n = Number(m[1]);
  return Number(m[2]) === 8 && n % 3 === 0 ? n / 3 : n || 4;
};

var round = (x) => Math.round(x * 100) / 100;
function loopsIn(len, n, bar, reps = 1) {
  if (!(bar > 0) || !(len > 0) || !n) return Math.max(1, reps);
  return Math.max(1, reps, Math.min(8, Math.round(len / (n * bar))));
}
function fillPass(hits, n, t0, t1) {
  const at = Array(n).fill(null);
  let last = -1, prev = -Infinity;
  for (const h of hits) if (h.tok > last && h.t > prev) {
    at[h.tok] = h.t;
    last = h.tok;
    prev = h.t;
  }
  if (at.every((x) => x !== null)) return null;
  if (at[0] === null) at[0] = t0;
  for (let i = 1; i < n; i++) {
    if (at[i] !== null) continue;
    let j = i;
    while (j < n && at[j] === null) j++;
    const a = at[i - 1], b = j < n ? at[j] : t1;
    for (let k = i; k < j; k++) at[k] = a + (b - a) * (k - i + 1) / (j - i + 1);
  }
  return at.map((t, tok) => ({ t: round(t), tok }));
}
function circleTail(ts, t1) {
  if (!(t1 > 0) || ts.length < 3) return false;
  const gaps = ts.slice(1).map((t, i) => t - ts[i]).filter((g) => g > 0).sort((a, b) => a - b);
  const med = gaps[gaps.length >> 1];
  return med > 0 && t1 - ts[ts.length - 1] <= med * 1.5;
}
function noHoles(ts, n, t0, t1) {
  if (ts.length < n || ts.length < 3 || !circleTail(ts, t1)) return false;
  const gaps = ts.slice(1).map((t, i) => t - ts[i]), med = [...gaps].sort((a, b) => a - b)[gaps.length >> 1];
  return med > 0 && ts[0] - t0 <= med * 0.5 && Math.min(...gaps) > 0.3 && Math.max(...gaps) <= med * 1.5;
}

var LOOK = { А: "A", В: "B", С: "C", Е: "E", Н: "H", м: "m", М: "M", а: "a", і: "i", о: "o", с: "s", х: "x" };
var CH = /^\(?[A-H][#b♯♭]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+)?\d{0,2}(?:sus\d|add\d{1,2}|maj\d)?(?:\/[A-H][#b♯♭]?)?\)?$/;
var BAR = /^(?:\||\/+|\.+|%|-|–|[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\([xXхХ×]?\d{1,2}[xXхХ×]?\)|N\.?C\.?)$/;
var lat = (t) => t.replace(/[АВСЕНмМаіосх]/g, (c) => LOOK[c]);
var CYR = /[АВСЕН]|[A-H][#b♯♭]?м/;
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

var STRICT = /^[A-H][#b]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+|-)?\d{0,2}(?:(?:sus|add|maj|no|[#b+-])\d{1,2})*(?:\/[A-H][#b]?)?$/;
var plain = (c) => String(c || "").replace(/[()]/g, "").replace(/♯/g, "#").replace(/♭/g, "b");
function upChord(c) {
  const t = String(c ?? "");
  const s = t.trim();
  if (!/^\(?[a-h]/.test(s)) return t;
  const u = s.replace(/^(\(?)([a-h])/, (_, p, x) => p + x.toUpperCase()).replace(/\/([a-h])/, (_, x) => `/${x.toUpperCase()}`);
  return STRICT.test(plain(u)) ? u : t;
}
var upChords = (text) => String(text ?? "").replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
  const u = upChord(c);
  return u === c ? m : `[${u}]`;
});
var isStrictChord = (c) => STRICT.test(plain(upChord(String(c ?? "").trim())));
var CH2 = /^\(?[A-H][#b♯♭]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+)?\d{0,2}(?:sus\d|add\d{1,2}|maj\d)?(?:\/[A-H][#b♯♭]?)?\)?$/;
var BAR2 = /^(?:\||\/+|\.+|%|-|–|[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\([xXхХ×]?\d{1,2}[xXхХ×]?\)|N\.?C\.?)$/;
var WITH_H = /^\(?H|\/H/;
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
    if (t.every((x) => BAR2.test(x) || CH2.test(x)) && t.some((x) => WITH_H.test(x))) return true;
  }
  return false;
}
var PARTS = /^(\(?)([A-H])([#b]?)([^/]*?)(?:\/([A-H])([#b]?))?(\)?)$/;
var swap = (ch, one) => {
  const m = PARTS.exec(String(ch ?? ""));
  return m ? m[1] + one(m[2], m[3]) + m[4] + (m[5] ? "/" + one(m[5], m[6]) : "") + m[7] : ch;
};
var deToEn = (ch) => swap(ch, (r, a) => r === "H" ? "B" + a : r === "B" && !a ? "Bb" : r + a);
var enToDe = (ch) => swap(ch, (r, a) => r === "B" && !a ? "H" : r === "B" && a === "b" || r === "A" && a === "#" ? "B" : r + a);
function canonChords(text, de = germanNotes(text)) {
  return String(text ?? "").replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
    const u = upChord(c);
    if (!isStrictChord(u)) return m;
    const out = de ? deToEn(u.trim()) : u;
    return out === c ? m : `[${out}]`;
  });
}

var INSTRUMENTS = [["vocal", "Вокал"], ["guitar", "Гітара"], ["keys", "Клавіші"], ["bass", "Бас"], ["drums", "Барабани"]];
var NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
var SHARPS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
var FLATS = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
var NEUTRAL = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];
var MAJOR_KEY = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
var MINOR_KEY = ["Cm", "C#m", "Dm", "Ebm", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm"];
var SHARP_KEYS = /* @__PURE__ */ new Set(["G", "D", "A", "E", "B", "F#", "C#", "Em", "Bm", "F#m", "C#m", "G#m", "D#m"]);
var FLAT_KEYS = /* @__PURE__ */ new Set(["F", "Bb", "Eb", "Ab", "Db", "Gb", "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm"]);
var RARE = { H: 11, "B#": 0, "E#": 5, Cb: 11, Fb: 4 };
var noteIdx = (r) => {
  if (r in RARE) return RARE[r];
  const i = SHARPS.indexOf(r);
  return i >= 0 ? i : FLATS.indexOf(r);
};
function keyName(key, n = 0) {
  const m = /^([A-H][#b]?)(m(?!aj))?/.exec(String(key || "").trim());
  if (!m) return key;
  const i = noteIdx(m[1]);
  if (i < 0) return key;
  const j = ((i + n) % 12 + 12) % 12;
  return (m[2] ? MINOR_KEY : MAJOR_KEY)[j];
}
function shiftKey(key, n) {
  const m = /^([A-H][#b]?)(m(?!aj))?(.*)$/.exec(String(key || "").trim());
  if (!m || noteIdx(m[1]) < 0) return null;
  return keyName(m[1] + (m[2] || ""), n) + m[3];
}
var spellingFor = (key) => SHARP_KEYS.has(key) ? SHARPS : FLAT_KEYS.has(key) ? FLATS : NEUTRAL;
function tr(ch, n, names = NOTES) {
  if (!ch || !n) return ch;
  ch = ch.replace(/♯/g, "#").replace(/♭/g, "b");
  const one = (r) => {
    const i = noteIdx(r);
    return i < 0 ? r : names[((i + n) % 12 + 12) % 12];
  };
  const m = /^([A-H][#b]?)([^/]*)(\/([A-H][#b]?))?$/.exec(ch);
  return m ? one(m[1]) + m[2] + (m[4] ? "/" + one(m[4]) : "") : ch;
}
var REP_TOKEN = /^(?:[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\(\s*[xXхХ×]?\s*\d{1,2}\s*[xXхХ×]?\s*\))$/;
var CHORD_RE = /^(?:\(?[A-H][#b♯♭]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+)?\d{0,2}(?:sus\d|add\d{1,2}|maj\d)?(?:\/[A-H][#b♯♭]?)?\)?|\||\/+|\.+|%|-|–|[xXхХ×]\d{1,2}|\d{1,2}[xXхХ×]|\([xXхХ×]?\d{1,2}[xXхХ×]?\)|N\.?C\.?)$/;
var SECTION_WORDS = "куплет|приспів|передприспів|перед приспівом|перед приспів|пре-приспів|після приспіву|після приспів|пост-приспів|постприспів|пост приспів|заспів|рефрен|програш|брідж|бридж|міст|вступ|інтро|аутро|кода|кінцівка|тег|вамп|брейкдаун|інструментал|соло|verse|chorus|pre-chorus|pre chorus|prechorus|post-chorus|post chorus|postchorus|refrain|bridge|breakdown|vamp|turnaround|solo|intro|outro|tag|interlude|instrumental|ending|coda";
var SEC_REP = "(?:[xх×]\\s*\\d{1,2}|\\d{1,2}\\s*[xх×])";
var SECTION_RE = new RegExp(`^\\s*(\\d+\\s*)?(${SECTION_WORDS})(?:\\s*:)?(\\s*\\d+(?:\\.\\d+)?)?\\s*(${SEC_REP})?\\s*[:.]?\\s*(\\(.*\\)|${SEC_REP})?\\s*$`, "i");
var repLabel = (s) => {
  const m = /^\(?\s*[xх×]?\s*(\d{1,2})\s*[xх×]?\s*\)?$/i.exec(String(s || "").trim());
  return m && /[xх×]/i.test(s) ? `(×${m[1]})` : String(s || "").trim();
};
var SECTION_HEAD = new RegExp(`^(\\d+\\s*)?(${SECTION_WORDS})\\b`, "i");
var isChordLine = (line) => {
  const t = line.trim().split(/\s+/).filter(Boolean);
  return t.length > 0 && t.every((x) => CHORD_RE.test(x)) && t.some((x) => /[A-H]/.test(x));
};
var normChord = (c) => c.replace(/[()]/g, "").replace(/♯/g, "#").replace(/♭/g, "b").replace(/^H/, "B").replace(/\/H/, "/B");
var normDe = (c) => deToEn(c.replace(/[()]/g, "").replace(/♯/g, "#").replace(/♭/g, "b"));
var bareChords = (line, de = false) => line.trim().split(/\s+/).map((t) => REP_TOKEN.test(t) ? `[x${t.match(/\d+/)[0]}]` : /[A-H]/.test(t) ? `[${(de ? normDe : normChord)(t)}]` : t).join(" ");
function looksChordsOverLyrics(body) {
  const lines = upChords(latChords(body || "")).split("\n");
  if (lines.some((l) => /\[[A-H][#b]?[^\]]{0,6}\]/.test(l))) {
    const words = (l) => !!l && /\S+\s+\S+/.test(l.trim()) && !isChordLine(l) && !SECTION_RE.exec(l) && !/\[/.test(l);
    return lines.filter((l, i) => l.trim() && isChordLine(l) && words(lines[i + 1])).length >= 2;
  }
  return lines.filter((l) => l.trim() && isChordLine(l)).length >= 2;
}
var GLYPH_W = {
  "24.1": "ij",
  "24.7": "l",
  "25.1": "ії",
  "25.3": "|",
  "26.2": "I",
  "27.1": "ІЇ",
  "27.5": " ",
  "29.1": "',.:;’ʼ‘",
  "29.9": "/",
  "30.5": "!",
  "35.6": "f",
  "35.7": "t",
  "37.5": "r",
  "37.6": "()[]",
  "45.3": "“”",
  "45.8": "гґ1",
  "46.6": "*-",
  "47.2": '"',
  "49.8": "т",
  "50.7": "?",
  "51.1": "ь",
  "51.8": "s",
  "51.9": "x",
  "52.1": "з",
  "52.5": "я",
  "52.8": "х",
  "53.2": "J",
  "53.3": "z",
  "53.6": "v",
  "53.7": "ky",
  "53.8": "к",
  "54.2": "в",
  "54.6": "a",
  "54.7": "у",
  "55.4": "c",
  "55.6": "а",
  "56.1": "ГҐ",
  "56.2": "L",
  "56.3": "єсчэ7",
  "56.5": "e",
  "56.6": "F",
  "57.2": "л",
  "57.5": "её",
  "57.8": "nu_–",
  "58.3": "h",
  "58.5": "o",
  "58.7": "п",
  "59": "E",
  "59.2": "н",
  "59.5": "о",
  "59.8": "2",
  "59.9": "ий",
  "60": "ЕЁб",
  "60.4": "gpq",
  "60.5": "ъ",
  "60.7": "Зд",
  "60.8": "bd",
  "61.2": "5",
  "61.4": "рц",
  "62.1": "3",
  "62.4": "0#+<=>~",
  "62.8": "T",
  "62.9": "БP",
  "63.1": "S69",
  "63.3": "8",
  "63.4": "Ь",
  "63.8": "ТУ4",
  "63.9": "Р",
  "64.7": "R",
  "64.9": "Y",
  "65.1": "B",
  "65.3": "K",
  "65.6": "Z«»",
  "66.1": "В",
  "66.3": "К",
  "66.6": "Я",
  "66.8": "AV",
  "67.3": "X",
  "67.8": "А",
  "68.3": "Х",
  "68.8": "Ч",
  "70": "Л",
  "70.6": "&",
  "71": "C",
  "72": "С",
  "72.1": "D",
  "72.4": "ы",
  "72.9": "ЄЭ",
  "73.1": "U",
  "73.4": "ф",
  "73.6": "ДПHN",
  "74.1": "G",
  "74.6": "ИЙН",
  "74.7": "м",
  "76.2": "Ъ",
  "76.5": "Ц",
  "76.6": "OQ",
  "76.9": "w",
  "77.5": "О",
  "77.9": "ж",
  "79": "ю",
  "79.9": "…",
  "81.2": "ш",
  "82.4": "Ф",
  "84": "щ",
  "86.4": "m",
  "86.8": "M—",
  "87.8": "М",
  "88.9": "Ы",
  "91.2": "@",
  "91.9": "%",
  "95.7": "Ш",
  "96.2": "W",
  "98.5": "Щ",
  "100.9": "Ю",
  "101.4": "Ж"
};
var glyphW = new Map(Object.entries(GLYPH_W).flatMap(([w, s]) => [...s].map((ch) => [ch, Number(w)])));
var KERN = {
  "-19": "’,’.",
  "-14": "’/",
  "-13": "Г«Ґ«Т«У,У.T«,’.’’А’A»T",
  "-12": `’J’#'J"J`,
  "-11": "Ж-К-Т-K--Ж-Т",
  "-10": `А’А'А"ГАГжГлГяҐАҐжҐлҐяР,Р.A’P,P.TaTcTdTeTgToTqV,V.W,W.Y,Y.bTeToTpT,V,W,Y.V.W.Y'А"А`,
  "-9": `ГдГхГчҐдҐхҐчТчЬТг,г.ґ,ґ.LTLYL'L"Y«,',".'."','.",".»Y`,
  "-8": `ГеГєГзГоГсГфГ,Г.ҐеҐєҐзҐоҐсҐфҐ,Ґ.ЖчКтКчТдТлТтТяТ,Т.УАATA'A"F,F.L-TAT,T.T/YaYcYdYeYgYoYqY-bYeYoYpYuT,Т,T.Т.T-Y’«'A"A`,
  "-7": "АТГаГуГ-ҐаҐуҐ-ЖтТАТФТаТеТєТоТсТфТхУДУлУ-ФТAYAvAwAyLVLWLvLyL?L’TJTmTnTpTrTsTuT-V/W/YAYJYsY/aTaYhThYmTmYnTnYsTsYvAv,v.wAw,w.yAy,y.,Ч,v,w,y.Ч.v.w.y-T«Т»Т",
  "-6": "АчГФГтҐФҐтЖуКФРАТвТгТґТжТзТиТкТмТнТпТрТуТцТшТщТьТюУ«Х-AVA?KvKwKyLwL«TvTwTxTyTzVAVJV:V;WJX-YuY:Y;Y»cTfJr,r.vJvTwTxTyJyTzTz-,ч,C,G,O,Q.ч.C.G.O.Q?A:V:Y;V;Y-Х-X’л’c’d’e’g’o’q’s’-«Y»V",
  "-5": "АуА?ГДГЛГвГгГґГиГкГмГнГпГрГцГшГщГьГюГ»ҐДҐЛҐвҐгҐґҐиҐкҐмҐнҐпҐрҐцҐшҐщҐьҐюҐ»ЖЄЖОЖСЖФЖ«КЄКОКСКЧКуК«ТЛТ»УЛУФУдУеУєУжУоУсУфУяУ»ФЖХтХчж-т,т.у,у.ьтAWFJF/J/K«PJP/T»U/VaVcVdVeVgVoVqV-V«WAWaWcWdWeWgWoWqW:W;W-W«YmYnYpYraVaWbVbWeVeWf,f.hVhWkTk«mVmWnVnWoVoWpVpWrJrTuYv/wJy/,т.т?А:Т:W;Т;W-З-У-ж-V-W’Л’а’д’a’:’;«T»Ж»W",
  "-4": `АЧАтГЯГ:Г;ҐЯҐ:Ґ;Є,Є.ЖТЖЧЖбЖеЖєЖзЖоЖсЖфКЯКбКеКєКоКсКфО,О.РЖРлС,С.ТйТ:Т;УЄУОУСУЯУаУвУгУґУзУиУйУкУмУнУпУрУтУхУцУчУшУщУьУюХуХ«Ю,Ю.втглг«ґлґ«етзтD,D.D/KCKGKOKQKcKdKeKgKoKqO,O.O/PAQ,Q.Q/T:T;VsX«YzZ-cYf«k-rAr-sVv«y«zYz«,Є,З,О,С,U.Є.З.О.С.U:T;T’Д’u'Л"Л»Х»X/,/.`,
  "-3": `АЄАОАСГЄГОГСГйҐЄҐОҐСҐйЄТЖУЖЯКзОАОЖОТРЛРдСТТЄТЗТОТСТЯУЖЬ'Ь"ЮАЮЖЮТбтжтотртфтх«ютACAGAOAQA«A»DADYFAFaFzKuOAOYQAQYWsXcXdXeXgXoXqYCYGYOYQYvYwYxYyZ«bXfAkYoXpXr/sWtTvYwYw«xYx«yY’я«A»А»Л»х»A»Z»v»w»x»y`,
  "4": "ДДЦДЩД,д,/.д./",
  "6": "r’"
};
var kernW = new Map(Object.entries(KERN).flatMap(([k, s]) => (s.match(/[\s\S]{2}/g) || []).map((p) => [p, Number(k)])));
var leftsOf = (s) => {
  const r = [0];
  for (let i = 0; i < s.length; i++) {
    if (i) r[i] += kernW.get(s[i - 1] + s[i]) || 0;
    r.push(r[i] + (glyphW.get(s[i]) ?? 55));
  }
  return r;
};
function underChord(chordLine, at, lyric) {
  const cx = leftsOf(chordLine.slice(0, at + 1)), x = (cx[at] + cx[at + 1]) / 2;
  const lx = leftsOf(lyric);
  let k = 0;
  while (k < lyric.length && lx[k + 1] <= x) k++;
  return k;
}
var looksProportional = (lines) => lines.some((l, k) => isChordLine(l) && lines[k + 1]?.trim() && !isChordLine(lines[k + 1]) && l.trimEnd().length > lines[k + 1].trimEnd().length + 2);
function chordsOverLyricsToInline(body, { mono = false, proportional: prop, de = germanNotes(body) } = {}) {
  const nc = de ? normDe : normChord;
  const lines = (de ? canonChords(latChords(body || ""), true) : latChords(body || "")).replace(/\t/g, "    ").replace(/\r/g, "").split("\n");
  const out = [];
  const proportional = prop ?? (!mono && looksProportional(lines));
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].replace(/\s+$/, "");
    if (!line.trim()) {
      out.push("");
      continue;
    }
    const sec = SECTION_RE.exec(line);
    if (sec) {
      const word = sec[2][0].toUpperCase() + sec[2].slice(1).toLowerCase();
      const num = (sec[1] || sec[3] || "").trim();
      const tail = [sec[4], sec[5]].filter(Boolean).map(repLabel).join(" ");
      out.push(`[${word}${num ? " " + num : ""}${tail ? " " + tail : ""}]`);
      continue;
    }
    if (isChordLine(line)) {
      const chords = [];
      const re = /\S+/g;
      let m;
      while (m = re.exec(line)) if (/[A-H]/.test(m[0])) chords.push({ at: m.index + (m[0][0] === "(" ? 1 : 0), ch: nc(m[0]) });
      const next = (lines[i + 1] || "").replace(/\s+$/, "");
      if (next.trim() && !isChordLine(next) && !SECTION_RE.exec(next)) {
        const text = next.trimStart(), lead = next.length - text.length;
        let pos = proportional ? chords.map((c) => Math.max(0, underChord(line, c.at, next) - lead)) : chords.map((c) => Math.max(0, c.at - lead));
        pos = pos.map((p) => {
          let q = p;
          while (q < text.length && /\s/.test(text[q])) q++;
          return q < text.length ? q : p;
        });
        let res = "", from = 0;
        const tail = [];
        chords.forEach((c, k) => {
          const at = Math.max(from, pos[k]);
          if (at >= text.length && k > 0 && pos[k] >= text.length) {
            tail.push(c.ch);
            return;
          }
          res += text.slice(from, at) + `[${c.ch}]`;
          from = at;
        });
        const rep = line.trim().split(/\s+/).filter((t) => REP_TOKEN.test(t)).map(repLabel);
        out.push(res + text.slice(from) + tail.map((ch) => ` [${ch}]`).join("") + rep.map((r) => ` ${r}`).join(""));
        i++;
      } else if (/(^|\s)(\||\/+|%)(?=\s|$)/.test(line)) {
        out.push(line.trim().split(/\s+/).map((t) => /[A-H]/.test(t) ? `[${nc(t)}]` : REP_TOKEN.test(t) ? `[x${t.replace(/\D/g, "")}]` : t).join(" "));
      } else out.push([...chords.map((c) => `[${c.ch}]`), ...line.trim().split(/\s+/).filter((t) => REP_TOKEN.test(t)).map((t) => `[x${t.replace(/\D/g, "")}]`)].join(" "));
      continue;
    }
    out.push(line.trim());
  }
  return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}
var headRe = (t) => {
  const h = /^\[([^\]A-G#b/m0-9][^\]]*)\]$/.exec(t);
  return h && !(/^[A-H]/.test(h[1].trim()) && isChord(h[1])) ? h : null;
};
function secHeadOf(line) {
  const t = upChords(latChords(line || "")).trim();
  const h = headRe(t);
  if (h) return h[1];
  return /^\[[^\]]+\]$/.test(t) && SECTION_HEAD.test(t.slice(1, -1)) ? t.slice(1, -1) : null;
}
function parseSong(body) {
  body = latChords(body || "");
  const de = germanNotes(body);
  body = canonChords(body, de);
  if (looksChordsOverLyrics(body)) body = chordsOverLyricsToInline(body, { de });
  const secs = [];
  let cur = null;
  for (const raw of String(body || "").split("\n")) {
    const line0 = raw.trimEnd();
    if (!line0) {
      if (cur && !cur.name && cur.lines.length) cur = null;
      continue;
    }
    const h = headRe(line0.trim());
    if (h || /^\[[^\]]+\]$/.test(line0.trim()) && SECTION_HEAD.test(line0.trim().slice(1, -1))) {
      cur = { name: h ? h[1] : line0.trim().slice(1, -1), lines: [] };
      secs.push(cur);
      continue;
    }
    if (!cur) {
      cur = { name: "", lines: [] };
      secs.push(cur);
    }
    const segs = [];
    const re = /\[([^\]]+)\]/g;
    let last = 0, chord = "", mm;
    const line = !raw.includes("[") && isChordLine(line0) ? bareChords(line0, de) : line0;
    while (mm = re.exec(line)) {
      if (mm.index > last || segs.length || chord) segs.push({ chord, text: line.slice(last, mm.index) });
      chord = mm[1];
      last = re.lastIndex;
    }
    segs.push({ chord, text: line.slice(last) });
    cur.lines.push(segs.filter((s) => s.chord || s.text));
  }
  return secs;
}
var SEC_TYPES = [
  ["pre", /перед\s*-?\s*приспів|передприспів|пре-?\s*приспів|pre-?\s*chorus|prechorus/i],
  ["chorus", /приспів|рефрен|chorus|refrain/i],
  ["verse", /куплет|заспів|verse/i],
  ["bridge", /брідж|бридж|міст|bridge/i],
  ["inst", /інтро|вступ|програш|аутро|кода|кінцівк|фінал|інструментал|соло|тег|intro|outro|interlude|instrumental|ending|coda|tag|solo|turnaround/i]
];
var secType = (name) => (SEC_TYPES.find(([, re]) => re.test(name || "")) || ["other"])[0];
var noTimes = (x) => String(x || "").replace(/\(\s*[×xх*]\s*\d+\s*\)/gi, " ");
var secKey = (name) => {
  const s = noTimes(name).toLowerCase().replace(/бридж/g, "брідж").replace(/перед\s*-?\s*приспів|пре-?\s*приспів/g, "передприспів");
  return { w: s.replace(/[^a-zа-яіїєґ]/g, ""), n: (s.match(/\d+/) || [""])[0] };
};
function findSec(sheet, name) {
  const k = secKey(name), t = secType(name);
  const low = (x) => noTimes(x).toLowerCase().replace(/\s+/g, " ").trim();
  const exact = low(name);
  return sheet.find((s) => low(s.name) === exact) || sheet.find((s) => {
    const q = secKey(s.name);
    return q.w === k.w && q.n === k.n;
  }) || (t !== "other" ? sheet.find((s) => secType(s.name) === t && secKey(s.name).n === k.n) : null) || (!k.n ? sheet.find((s) => secKey(s.name).w === k.w || t !== "other" && secType(s.name) === t) : null) || (k.n === "1" ? sheet.find((s) => !secKey(s.name).n && (secKey(s.name).w === k.w || t !== "other" && secType(s.name) === t)) : null);
}
function orderSecs(sheet, order) {
  const nm = (x) => noTimes(x).toLowerCase().replace(/\s+/g, " ").trim();
  const used = /* @__PURE__ */ new Set();
  return order.map((o) => {
    let sec = findSec(sheet, o.name);
    if (sec && used.has(sec)) sec = sheet.find((x) => !used.has(x) && x !== sec && nm(x.name) === nm(sec.name)) || sec;
    const repeat = !!sec && used.has(sec);
    if (sec) used.add(sec);
    return { sec, repeat };
  });
}
function parseOrder(text) {
  return String(text || "").split(/[,;\n→]+/).map((x) => x.trim()).filter(Boolean).map((x) => {
    const m = /^(.*?)\s*(?:[×xх*]\s*(\d+)|(\d+)\s*(?:[×xх*]|рази?|разів|times)|\(\s*[×xх*]?\s*(\d+)\s*(?:[×xх*]|рази?|разів|times)?\s*\))$/i.exec(x);
    const name = (m ? m[1] : x).trim();
    return name ? { name, times: Math.min(20, Number(m?.[2] || m?.[3] || m?.[4]) || 1) } : null;
  }).filter(Boolean);
}
var parseDur = (s) => {
  const m = /^(\d{1,2})[:.]([0-5]\d)$/.exec(String(s || "").trim());
  return m ? Number(m[1]) * 60 + Number(m[2]) : 0;
};
var fmtDur = (sec) => {
  const t = Math.round(sec);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
};
var DEFAULT_BPM = 72;
var hasWords = (segs) => segs.some((g) => /[^\s|/%.\-–]/.test(g.text));
var barsOf = (segs) => Math.max(0, segs.map((g) => g.text).join("").split("|").length - 2);
var repChord = (c) => /^x(\d+)$/i.exec(c || "");
var lineReps = (segs) => {
  for (const g of segs) {
    const m = repChord(g.chord) || /\(×(\d+)\)\s*$/.exec(g.text || "");
    if (m) return Number(m[1]) || 1;
  }
  return 1;
};
var secRepeats = (name) => Number(/[(\s][×xхX*]\s*(\d)\)?\s*$/.exec(name || "")?.[1]) || 1;
var lineSecs = (segs, spb, beats) => lineReps(segs) * (hasWords(segs) ? beats <= 3 ? 4 : 2 : barsOf(segs) || Math.max(2, segs.filter((g) => g.chord && !repChord(g.chord)).length)) * beats * spb;
var secPrint = (s) => {
  const words = s.lines.filter(hasWords).map((l) => l.map((g) => g.text).join("")).find(Boolean);
  return String(words || s.lines.flatMap((l) => l.map((g) => g.chord)).filter(Boolean).join(" ")).toLowerCase().replace(/[^a-zа-яіїєґ0-9#]/g, "").slice(0, 24);
};
var sheetPrints = (sheet) => sheet.map((s) => [s.name || "", secPrint(s)]);
var baseName = (n) => String(n || "").toLowerCase().replace(/\([^)]*\)|[×x]\s*\d+|\d+/g, "").replace(/[^a-zа-яіїєґ]/g, "");
function fixRenamed(M, A, B) {
  const full = (s) => sectionWords(s).join(" ").toLowerCase(), fb = B.map(full), out = [...M];
  M.forEach((j, a) => {
    const fa = j >= 0 ? full(A[a]) : "";
    if (!fa || fb[j] === fa || noTimes(A[a].name).toLowerCase().trim() !== noTimes(B[j].name).toLowerCase().trim()) return;
    const k = B.findIndex((y, q) => q !== j && fb[q] === fa && baseName(y.name) === baseName(A[a].name) && !out.some((v, i) => v === q && full(A[i]) === fa));
    if (k >= 0) out[a] = k;
  });
  return out;
}
function mapSections(saved, sheet) {
  const cur = sheetPrints(sheet);
  const nm = (x) => noTimes(x).toLowerCase().replace(/\s+/g, " ").trim();
  const count = (arr) => arr.reduce((o, x) => {
    const k = nm(x[0]);
    if (k) o[k] = (o[k] || 0) + 1;
    return o;
  }, {});
  const cs = count(saved), cc = count(cur), out = saved.map(() => -1);
  const base = (n) => String(n || "").toLowerCase().replace(/\([^)]*\)|[×x]\s*\d+|\d+/g, "").replace(/[^a-zа-яіїєґ]/g, "");
  saved.forEach((x, i) => {
    const k = nm(x[0]);
    if (k && cs[k] === 1 && cc[k] === 1) out[i] = cur.findIndex((y) => nm(y[0]) === k);
  });
  saved.forEach((x, i) => {
    if (out[i] >= 0 || !x[1]) return;
    const c = cur.map((y, j) => y[1] === x[1] && base(y[0]) === base(x[0]) ? j : -1).filter((j) => j >= 0);
    if (c.length) out[i] = c.find((j) => !out.includes(j)) ?? c[0];
  });
  const ra = saved.map((_, i) => i).filter((i) => out[i] < 0), used = new Set(out), rb = cur.map((_, j) => j).filter((j) => !used.has(j));
  if (ra.length && rb.length) matchRest(ra.map((i) => saved[i]), rb.map((j) => cur[j]), rb.map((j) => sheet[j])).forEach((v, k) => {
    if (v >= 0) out[ra[k]] = rb[v];
  });
  return out;
}
function matchRest(saved, cur, sheet) {
  const key = (x) => x[1] || `#${String(x[0]).toLowerCase()}`;
  const a = saved.map(key), b = cur.map(key);
  if (saved.length === cur.length && a.every((x, i) => x === b[i])) return saved.map((_, i) => i);
  const L = a.map(() => new Array(b.length + 1).fill(0));
  L.push(new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = a.map(() => -1);
  for (let i = 0, j = 0; i < a.length && j < b.length; ) {
    if (a[i] === b[j]) out[i++] = j++;
    else if (L[i + 1][j] >= L[i][j + 1]) i++;
    else j++;
  }
  for (let i = 0; i < a.length; i++) {
    if (out[i] >= 0) continue;
    let e = i;
    while (e < a.length && out[e] < 0) e++;
    const j0 = i > 0 ? out[i - 1] + 1 : 0, j1 = e < a.length ? out[e] : b.length;
    if (j1 - j0 === e - i) {
      for (let k = 0; k < e - i; k++) if (!b.includes(a[i + k]) && !out.includes(j0 + k) && secType(saved[i + k][0]) === secType(cur[j0 + k][0])) out[i + k] = j0 + k;
    }
    i = e;
  }
  const base = (n) => String(n || "").toLowerCase().replace(/\([^)]*\)|[×x]\s*\d+|\d+/g, "").replace(/[^a-zа-яіїєґ]/g, "");
  const taken = new Set(out.filter((v) => v >= 0));
  const fits = (i, j) => base(saved[i][0]) === base(cur[j][0]) || !taken.has(j) && secType(saved[i][0]) === secType(cur[j][0]);
  out.forEach((v, i) => {
    if (v >= 0) return;
    const j = b.indexOf(a[i]);
    if (j >= 0 && saved[i][1] && fits(i, j)) {
      out[i] = j;
      taken.add(j);
      return;
    }
    const f = saved[i][0] ? findSec(sheet, saved[i][0]) : null, fj = f ? sheet.indexOf(f) : -1;
    if (fj >= 0 && secKey(saved[i][0]).w === secKey(cur[fj][0]).w && fits(i, fj)) {
      out[i] = fj;
      taken.add(fj);
    }
  });
  return out;
}
function remapTiming(timing, oldBody, newBody) {
  if (!timing || typeof timing !== "object") return null;
  const A = parseSong(oldBody), B = parseSong(newBody);
  const M0 = mapSections(sheetPrints(A), B), M = fixRenamed(M0, A, B);
  const pB = sheetPrints(B), split = (j) => pB[j]?.[1] && pB.some((x, k) => k !== j && x[1] === pB[j][1] && !M.includes(k) && baseName(x[0]) === baseName(pB[j][0]));
  const fix = {};
  for (const [src, rec0] of Object.entries(timing)) {
    if (!Array.isArray(rec0?.m)) continue;
    const saved = Array.isArray(rec0.s) ? rec0.s : [], cur = mapSections(saved, A);
    const rows = rowsFix(sectionWords, rec0, (i) => {
      const a = cur[i] ?? -1, j = M[a] ?? -1;
      return { old: A[a], neu: A[a] && !split(j) ? B[j] : null };
    });
    const rec = rows ? { ...rec0, ...rows.fix } : rec0;
    const prints = sheetPrints(B), gone = {};
    const to = (i) => {
      if (i < 0) return i;
      const j = M[cur[i] ?? -1] ?? -1;
      if (j >= 0) return j;
      if (gone[i] == null) {
        gone[i] = prints.length;
        prints.push(saved[i] || ["", ""]);
      }
      return gone[i];
    };
    const m = rec.m.map(([t, i]) => [t, to(Number(i))]);
    const claimed = new Set(M.filter((j) => j >= 0));
    const grp = {};
    const nmA = sheetPrints(A), nt = (x) => noTimes(x).toLowerCase().replace(/\s+/g, " ").trim(), same2 = (x, y) => nt(x) === nt(y);
    claimed.forEach((j) => {
      if (M.some((x, i) => x === j && same2(nmA[i]?.[0], prints[j]?.[0]))) return;
      if (M.some((x, i) => x === j && M0[i] !== j)) return;
      const sib = B.map((_, k) => k).filter((k) => k !== j && !claimed.has(k) && prints[k]?.[1] && prints[k][1] === prints[j]?.[1] && baseName(prints[k][0]) === baseName(prints[j][0]));
      if (sib.length) grp[j] = [j, ...sib].sort((a, b) => a - b);
    });
    const span = [];
    if (Object.keys(grp).length) {
      const occ = {};
      m.forEach((x, k) => {
        const j = x[1];
        if (!grp[j]) return;
        if (k === 0 || m[k - 1][1] !== j && !(span.length && span[span.length - 1].k === k - 1 && span[span.length - 1].j === j)) occ[j] = (occ[j] ?? -1) + 1;
        const to2 = grp[j][Math.min(occ[j] ?? 0, grp[j].length - 1)];
        span.push({ k, j, a: x[0], b: m[k + 1]?.[0] ?? Infinity, to: to2 });
        x[1] = to2;
      });
    }
    const lines = (j) => B[j]?.lines?.length ?? Infinity;
    const toAt = (t, i) => {
      const j = to(i), s = span.find((x) => x.j === j && t >= x.a - 0.3 && t < x.b);
      return s ? s.to : j;
    };
    const l = Array.isArray(rec.l) ? rec.l.map((x) => [x[0], toAt(Number(x[0]), Number(x[1])), ...x.slice(2)]) : null;
    const ln = Array.isArray(rec.ln) ? rec.ln.map((x) => [x[0], toAt(Number(x[0]), Number(x[1])), ...x.slice(2)]).filter((x) => x[1] < 0 || x[1] >= B.length || x[2] < lines(x[1])) : null;
    const word = (sh, i, w) => (sectionWords(sh[i])[w]?.text || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
    const words = (a) => Array.isArray(a) ? a.map((x) => [x[0], toAt(Number(x[0]), Number(x[1])), ...x.slice(2)]).filter((x, k) => {
      const i = cur[Number(a[k][1])] ?? -1;
      return x[1] >= 0 && x[1] < B.length && i >= 0 && (rows?.hit.has(Number(a[k][1])) ? !!word(B, x[1], x[2]) : word(A, i, x[2]) && word(A, i, x[2]) === word(B, x[1], x[2]));
    }) : null;
    const wd = words(rec.wd), wa = words(rec.wa);
    fix[src] = { m, s: prints, ...l ? { l } : {}, ...ln ? { ln } : {}, ...wd ? { wd } : {}, ...wa ? { wa } : {}, ...rows ? { rows: 1 } : {}, at: rec.at || "", au: rec.au || "" };
  }
  return Object.keys(fix).length ? { fix } : null;
}
function goneByOrder(marks, saved, sheet, order) {
  if (!order || !marks.some((m) => m.gone)) return marks;
  const wordless = (i) => sheet[i] && !sheet[i].lines.some(hasWords), chordsOnly = (p) => !p || /^([a-h][#b]?(m|maj|min|sus|dim|aug|add|\d)*)+$/.test(p);
  const seq = orderSecs(sheet, parseOrder(order)).map((x) => sheet.indexOf(x.sec)).filter((x, i, a) => i === 0 || x !== a[i - 1]);
  const out = [];
  marks.forEach((m, k) => {
    const prev = out[out.length - 1], next = marks[k + 1];
    if (!m.gone || !prev || prev.gone || !next || next.gone || next.end || !chordsOnly(saved[m.old]?.[1])) return void out.push(m);
    const mid = /* @__PURE__ */ new Set();
    seq.forEach((s, i) => {
      if (s !== prev.si) return;
      if (seq[i + 1] === next.si) mid.add(-1);
      else if (seq[i + 2] === next.si && wordless(seq[i + 1])) mid.add(seq[i + 1]);
    });
    const si = mid.size === 1 ? [...mid][0] : null;
    if (si == null) out.push(m);
    else if (si >= 0) out.push({ ...m, si, gone: false, name: sheet[si].name || "" });
  });
  return out;
}
function bareByOrder(marks, sheet, order) {
  const bare = (i) => !!sheet[i] && !sheet[i].lines.some(hasWords) && sheet[i].lines.some((l) => l.some((g) => g.chord));
  if (!order || !marks.some((m) => !m.gone && bare(m.si))) return marks;
  const seq = orderSecs(sheet, parseOrder(order)).map((x) => sheet.indexOf(x.sec));
  return marks.map((m, k) => {
    const prev = marks[k - 1], next = marks[k + 1];
    if (m.gone || m.end || !bare(m.si) || !prev || prev.gone || prev.end || bare(prev.si) || !next || next.gone || next.end || bare(next.si)) return m;
    const mid = new Set(seq.filter((s, i) => i > 0 && bare(s) && seq[i - 1] === prev.si && seq[i + 1] === next.si));
    const si = mid.size === 1 ? [...mid][0] : m.si;
    return si === m.si ? m : { ...m, si, was: m.si, name: sheet[si].name || m.name };
  });
}
function twinByOrder(marks, sheet, order) {
  if (!order) return marks;
  const txt = sheet.map((s) => s.lines.map((l) => l.map((g) => g.text || "").join("").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "")).join("|").replace(/^\|+|\|+$/g, ""));
  const nm = (i) => noTimes(sheet[i].name).toLowerCase().replace(/\s+/g, " ").trim(), chs = sheet.map((s) => s.lines.flatMap((l) => l.map((g) => g.chord).filter(Boolean)));
  const twin = (a, b) => /\p{L}/u.test(txt[a] || "") && txt[a] === txt[b] && nm(a) !== nm(b) && chs[a].length === chs[b].length && chs[a].filter((c, i) => !sameChord(c, chs[b][i])).length <= chs[a].length * 0.2;
  if (!marks.some((m) => !m.gone && !m.end && txt.some((_, i) => i !== m.si && twin(m.si, i)))) return marks;
  const seq = orderSecs(sheet, parseOrder(order)).map((x) => sheet.indexOf(x.sec));
  return marks.map((m, k) => {
    const prev = marks[k - 1], next = marks[k + 1];
    if (m.gone || m.end || !prev || prev.gone || prev.end || !next || next.gone || next.end) return m;
    const mid = new Set(seq.filter((s, i) => i > 0 && seq[i - 1] === prev.si && seq[i + 1] === next.si));
    const si = mid.size === 1 ? [...mid][0] : m.si;
    return si === m.si || !twin(m.si, si) ? m : { ...m, si, was: m.si, name: sheet[si].name || m.name };
  });
}
function timingOf(meta, sheet, prefer = "") {
  const all = meta?.timing;
  if (!all || typeof all !== "object") return null;
  const key = prefer || (all.mt ? "mt" : all.live ? "live" : Object.keys(all).sort((a, b) => String(all[b]?.at || "").localeCompare(String(all[a]?.at || "")))[0]);
  const rec = all[key];
  if (!Array.isArray(rec?.m) || rec.m.length < 2) return null;
  const saved = Array.isArray(rec.s) ? rec.s : [], map = mapSections(saved, sheet);
  const marks = twinByOrder(bareByOrder(goneByOrder(rec.m.map(([t, old]) => {
    const si = old < 0 ? -1 : map[old] ?? -1;
    return { t: Number(t) || 0, old, si, end: old < 0, gone: old >= 0 && si < 0, name: old < 0 ? "" : saved[old]?.[0] || "" };
  }), saved, sheet, meta?.order), sheet, meta?.order), sheet, meta.order);
  const runs = [];
  marks.forEach((m, k) => {
    const last = runs[runs.length - 1], again = !!last && last.old === m.old && last.si === m.si;
    if (last && last.t1 == null) last.t1 = !m.end && again ? null : m.t;
    if (m.end) return;
    if (again && last.t1 == null) {
      last.n++;
      last.tl = m.t;
      return;
    }
    runs.push({ si: m.si, ...m.was != null ? { was: m.was } : {}, old: m.old, name: m.name, gone: m.gone, n: 1, t0: m.t, t1: null, mark: k });
  });
  return { key, at: rec.at, by: rec.by, marks, runs, map, stale: marks.some((m) => m.gone) };
}
function tailStart(tm, meta, sheet, end, si) {
  const first = (i) => sheet[i].lines.flat().find((g) => g.chord)?.chord || "", run = tm.runs.at(-1), rows = meta?.timing?.[tm.key]?.c || [];
  const w0 = sameChord(first(run.si), first(si)) ? end - 1 : end - 6;
  const own = rows.find((x) => x[2] === 0 && x[0] > run.t0 + 1 && x[0] >= w0 && sameChord(x[1], first(si)));
  if (own && own[0] < end) return own[0];
  const w = wordTrack(meta, tm, sheet, tm.key).filter((x) => x.run === tm.runs.length - 1 && x.t < end).at(-1);
  if (!w || !(w.end < end) || end - w.end > 3) return end;
  const beat = 60 / (Number(meta?.bpm) || 0), c = (meta?.timing?.[tm.key]?.c || []).filter((x) => x[1] && x[0] < end).at(-1)?.[0];
  const t = Number.isFinite(beat) && c != null && c < w.end ? c + Math.ceil((w.end - 0.1 - c) / beat) * beat : w.end;
  return t < end ? Math.round(t * 100) / 100 : end;
}
function endAsOrder(tm, meta, sheet) {
  const run = tm?.runs.at(-1), prev = tm?.runs.at(-2), order = parseOrder(meta?.order);
  if (!run || !prev || run.gone || prev.gone || run.si < 0 || !order.length || sheet[run.si].lines.some(hasWords)) return tm;
  const seq = orderSecs(sheet, order).map((x) => sheet.indexOf(x.sec)), at = seq.lastIndexOf(prev.si), rest = seq.slice(at + 1);
  if (at < 0 || !rest.length || rest.includes(run.si) || rest.some((i) => i < 0 || sheet[i].lines.some(hasWords))) return tm;
  const chords = (i) => sheet[i].lines.flat().map((g) => g.chord).filter(Boolean), si = rest.find((i) => chords(i).length);
  if (si == null) return tm;
  const a = chords(run.si), b = chords(si), n = Math.min(a.length, b.length);
  if (!n || !a.slice(0, n).every((c, i) => sameChord(c, b[i]))) return tm;
  const name = sheet[si].name;
  return { ...tm, marks: tm.marks.map((m, i) => i === run.mark ? { ...m, si, name } : m), runs: [...tm.runs.slice(0, -1), { ...run, si, name }] };
}
function withTail(tm0, meta, sheet) {
  const tm = endAsOrder(tm0, meta, sheet), end = tm?.marks.at(-1), run = tm?.runs.at(-1);
  if (!end?.end || !run || run.gone || run.t1 == null) return tm;
  const order = parseOrder(meta?.order), seq = order.length ? orderSecs(sheet, order).map((x) => sheet.indexOf(x.sec)) : sheet.map((_, i) => i);
  const rest = seq.slice(seq.lastIndexOf(run.si) + 1);
  if (!seq.includes(run.si) || !rest.length || rest.some((i) => i < 0 || sheet[i].lines.some(hasWords))) return tm;
  const si = rest.find((i) => sheet[i].lines.some((l) => l.some((g) => g.chord)));
  if (si == null) return tm;
  const t0 = tailStart(tm, meta, sheet, end.t, si);
  const m = { t: t0, old: -2, si, end: false, gone: false, name: sheet[si].name };
  return { ...tm, marks: [...tm.marks.slice(0, -1), m], runs: [...tm.runs.slice(0, -1), { ...run, t1: t0 }, { si, old: -2, name: m.name, gone: false, n: 1, t0, t1: null, mark: tm.marks.length - 1, tail: true }] };
}
var SEMI = { C: 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3, E: 4, F: 5, "F#": 6, Gb: 6, G: 7, "G#": 8, Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11, H: 11, Cb: 11 };
var enh = (ch) => String(ch || "").trim().replace(/(^|\/)([A-H][#b]?)/g, (m, s, r) => s + (SEMI[r] ?? r));
var sameChord = (a, b) => enh(a) === enh(b);
var rootName = (ch) => /^[A-H][#b]?/.exec(String(ch || ""))?.[0] || "";
var rootPc = (ch) => SEMI[rootName(ch)] ?? "";
function chordTrack(meta, tm, sheet, key, fill = false) {
  const raw = unsqueeze(meta?.timing?.[key]);
  if (!Array.isArray(raw) || !raw.length || !tm) return [];
  const hand = Array.isArray(meta.timing[key].hc) ? meta.timing[key].hc.map(Number) : [];
  const evs = raw.map((x) => ({ t: Number(x?.[0]) || 0, ch: String(x?.[1] || ""), run: -1, tok: -1, name: "", at: Number.isInteger(x?.[2]) ? x[2] : -1 })).sort((a, b) => a.t - b.t);
  const isHand2 = (t) => hand.some((h) => Math.abs(h - t) < 0.03);
  const bare = [], placed = [], drop = /* @__PURE__ */ new Set(), rows3 = evs.map((e) => [e.t, e.ch, e.at]);
  let words = null;
  const toksOf = (si) => (sheet[si]?.lines || []).flatMap((l) => l.filter((g) => g.chord).map((g) => g.chord));
  if (hand.length) {
    const rows = evs.map((e) => [e.t, e.ch, e.at >= 0 ? e.at : null]), ps = tm.runs.flatMap((run, k) => {
      const st = tm.marks.filter((m) => !m.end && m.old === run.old && m.t >= run.t0 && (run.t1 == null || m.t < run.t1)).map((m) => m.t);
      if (!st.length) st.push(run.t0);
      return st.map((t0, p) => ({ k, p, t0, t1: st[p + 1] ?? run.t1 ?? t0 + 20, toks: run.gone ? [] : toksOf(run.si) }));
    });
    evs.forEach((e, i) => {
      if (e.at === 0) ps.forEach((p, n) => {
        if (pickup(rows, i, p, hand, ps[n - 1]?.toks, sameChord)) {
          e.up = p.t0;
          e.to = p;
        }
      });
    });
  }
  tm.runs.forEach((run, k) => {
    const toks = run.gone ? [] : toksOf(run.si);
    if (!toks.length) return;
    const was = run.was != null ? toksOf(run.was) : [];
    if (was.length === toks.length) {
      for (const e of evs) if (e.at >= 0 && e.t >= run.t0 - 0.7 && (run.t1 == null || e.t < run.t1 - 0.05) && sameChord(was[e.at], e.ch) && (e.t >= run.t0 - 0.05 || e.at === 0)) e.ch = toks[e.at];
    }
    if (toks.length > 1 && !run.gone && !sheet[run.si].lines.some(hasWords)) {
      const seq = evs.filter((e) => e.ch && e.t >= run.t0 - 0.7 && (run.t1 == null || e.t < run.t1 - 0.05));
      while (seq.length && seq[0].t < run.t0 - 0.05 && !sameChord(seq[0].ch, toks[0])) seq.shift();
      if (seq.length >= toks.length && seq.every((e, i) => e.at < 0 && sameChord(e.ch, toks[i % toks.length]))) seq.forEach((e, i) => {
        e.at = i % toks.length;
      });
    }
    let starts = tm.marks.filter((m) => !m.end && m.old === run.old && m.t >= run.t0 && (run.t1 == null || m.t < run.t1)).map((m) => m.t);
    if (!starts.length) starts = [run.t0];
    const reps = Math.max(1, Number(run.n) || 1);
    if (run.t1 != null && starts.length === 1 && reps > 1) starts = Array.from({ length: reps }, (_, i) => run.t0 + (run.t1 - run.t0) * i / reps);
    const early = (e, i) => e.at === 0 && e.t >= run.t0 - 0.7 && e.t < run.t0 && (evs[i + 1]?.at === 1 || hand.some((h) => Math.abs(h - e.t) < 0.03)) && sameChord(toks[0], e.ch) && !(evs[i + 1]?.at === 0 && sameChord(evs[i + 1].ch, e.ch) && evs[i + 1].t < run.t0 + 0.7) || e.at === 0 && e.t < run.t0 - 0.7 && ahead(rows3, rows3[i], { t0: run.t0, toks }, sameChord);
    const inRun = evs.filter((e, i) => e.ch && (e.to ? e.to.k === k : (e.t >= run.t0 - 0.25 || early(e, i)) && (run.t1 == null || e.t < run.t1 - 0.05)));
    const endOf = (p) => p + 1 < starts.length ? starts[p + 1] : run.t1 ?? (inRun.length ? inRun[inRun.length - 1].t + 2 : starts[p] + 8);
    const sung = toks.length > 1 && sheet[run.si].lines.some(hasWords), byPass = starts.map(() => []);
    const nextRun = tm.runs[k + 1], nextToks = nextRun && !nextRun.gone ? toksOf(nextRun.si) : [];
    const theirs = (e) => run.t1 != null && (e.t >= run.t1 - 0.25 && nextToks.some((x) => rootPc(x) === rootPc(e.ch)) || e.at === 0 && e.t >= run.t1 - 0.7 && sameChord(nextToks[0], e.ch));
    let pass = -1, last2 = -1;
    for (const e of inRun) {
      let p = pass;
      while (p + 1 < starts.length && e.t >= starts[p + 1] - 0.05) p++;
      if (p < 0) p = 0;
      if (e.to) p = Math.max(p, e.to.p);
      if (p !== pass) {
        pass = p;
        last2 = -1;
      }
      if (e.sure && e.at > 0 && e.t < run.t0 && tm.runs[k - 1]?.was != null) continue;
      const t0 = starts[pass], len = Math.max(1, endOf(pass) - t0);
      const exp = Math.max(0, Math.min(1, (e.t - t0) / len)) * toks.length;
      let best = -1, bd = Infinity;
      if (e.at >= 0 && e.at < toks.length && sameChord(toks[e.at], e.ch)) {
        e.run = k;
        e.tok = e.at;
        e.name = toks[e.at];
        e.sure = true;
        last2 = e.at;
        drop.delete(e);
        if (sung) byPass[pass].push(e);
        continue;
      }
      if (sung) {
        if (theirs(e)) drop.add(e);
        else byPass[pass].push(e);
        continue;
      }
      const bass = !toks.some((x) => rootPc(x) === rootPc(e.ch));
      for (let i = Math.max(0, last2 - 1); i < toks.length; i++) {
        if (last2 < 0 && i > 1) break;
        if (rootPc(toks[i]) !== rootPc(e.ch) && !(bass && rootPc(toks[i].split("/")[1]) === rootPc(e.ch))) continue;
        const d = Math.abs(i + 0.5 - exp);
        if (d <= bd) {
          bd = d;
          best = i;
        }
      }
      if (best < 0 || bd > Math.max(1.5, toks.length * 0.45)) continue;
      e.run = k;
      e.tok = best;
      e.name = toks[best];
      last2 = best;
      drop.delete(e);
    }
    if (sung && byPass.some((q) => q.some((e) => !e.sure))) {
      words ||= wordTrack(meta, tm, sheet, key);
      const cw = chordWords(sheet[run.si]), bass = (ch) => !toks.some((x) => rootPc(x) === rootPc(ch));
      const like = (x, ch) => sameChord(x, ch) ? 3 : rootPc(x) === rootPc(ch) || bass(ch) && rootPc(x.split("/")[1]) === rootPc(ch) ? 2 : 0;
      byPass.forEach((q, p) => {
        if (!q.some((e) => !e.sure)) return;
        const t0 = starts[p], t1 = endOf(p), ws = words.filter((w) => w.run === k && w.t >= t0 - 0.6 && w.t < t1 + 0.6);
        const hint = cw.map((c) => {
          const w = c && ws.find((x) => x.w === c.w);
          return w ? w.t + (w.end - w.t) * c.f : null;
        });
        for (const e of q) if (!isHand2(e.t)) drop.add(e);
        for (const x of placePass(q.map((e) => ({ t: e.t, ch: e.ch, at: e.sure ? e.at : -1, hand: isHand2(e.t) })), toks, hint, t0, t1, like)) {
          if (x.i < 0) placed.push({ t: x.t, ch: toks[x.tok], run: k, tok: x.tok, name: toks[x.tok], sure: true });
          else {
            Object.assign(q[x.i], { run: k, tok: x.tok, name: toks[x.tok], sure: true });
            drop.delete(q[x.i]);
          }
        }
      });
    }
    if (fill && run.t1 != null && toks.length > 1 && !sheet[run.si].lines.some((l) => l.some((g) => /\p{L}/u.test(g.text || "")))) bare.push({ k, toks, starts, endOf });
  });
  for (const e of drop) e.t = -1;
  const added = placed, bpm = Number(meta?.bpm) || 0, bar = bpm ? 60 / bpm * beatsOf(meta?.time) : 0;
  for (const { k, toks, starts, endOf } of bare) {
    const real = toks.map((_, i) => i).filter((i) => !/^x\d+$/i.test(toks[i])), n = real.length;
    if (n < 2) continue;
    const mine = evs.filter((e) => e.run === k && real.includes(e.tok));
    const inOrder = mine.length >= n && mine.every((e, i) => e.sure && e.tok === real[i % n]);
    if (inOrder && (mine.length % n === 0 || circleTail(mine.map((e) => e.t), tm.runs[k].t1))) continue;
    if (mine.every((e) => e.sure) && noHoles(mine.map((e) => e.t), n, starts[0], tm.runs[k].t1)) continue;
    const passes = starts.flatMap((a, p) => {
      const b = endOf(p), q = hand.some((h) => h >= a - 0.75 && h < b - 0.05) || mine.some((e) => e.up === a) ? 0 : loopsIn(b - a, n, bar);
      return Array.from({ length: q }, (_, i) => [a + (b - a) * i / q, a + (b - a) * (i + 1) / q]);
    });
    for (const [a, b] of passes) {
      const early = (e) => e.tok === 0 ? 0.75 : 0.05, inP = (e) => e.up == null && (e.run === k || e.run < 0) && e.t >= a - early(e) && e.t < b - early(e);
      const own = evs.filter((e) => e.run === k && inP(e) && real.includes(e.tok)), full = fillPass(own.map((e) => ({ t: e.t, tok: real.indexOf(e.tok) })), n, a, b)?.map((x) => ({ t: x.t, tok: real[x.tok] }));
      if (!full) continue;
      const heard = full.map((x) => own.find((e) => e.tok === x.tok && Math.abs(e.t - x.t) < 0.01));
      for (const e of evs) if (inP(e) && !heard.includes(e) && !(e.run === k && !real.includes(e.tok))) e.t = -1;
      full.forEach((x, i) => {
        if (!heard[i]) added.push({ t: x.t, ch: toks[x.tok], run: k, tok: x.tok, name: toks[x.tok], sure: true });
      });
    }
  }
  const last = tm.runs.length - 1, tt = fill && tm.runs[last]?.tail ? toksOf(tm.runs[last].si) : [];
  if (tt.length && !evs.some((e) => e.run === last)) {
    const t0 = tm.runs[last].t0, all = [...evs.filter((e) => e.t >= 0), ...added].sort((a, b) => a.t - b.t);
    const like = tm.runs.map((x, k) => k < last && x.si === tm.runs[last].si ? all.filter((e) => e.run === k).slice(0, tt.length) : []).filter((q) => q.length === tt.length && q.every((e, i) => e.tok === i)).at(-1);
    (like || [{ t: 0 }]).forEach((e, i, q) => added.push({ t: Math.round((t0 + e.t - q[0].t) * 100) / 100, ch: tt[i], run: last, tok: i, name: tt[i], sure: true }));
  }
  if (added.length || evs.some((e) => e.t < 0)) return [...evs.filter((e) => e.t >= 0).map(({ at, ...e }) => e), ...added].sort((a, b) => a.t - b.t);
  return evs.map(({ at, ...e }) => e);
}
function chordSpan(track, k) {
  const nm = (e) => e?.ch ? e.tok >= 0 && e.name ? e.name : e.ch : "";
  const cur = nm(track[k]);
  let a = k, b = k + 1;
  while (a > 0 && cur && nm(track[a - 1]) === cur) a--;
  while (b < track.length && cur && nm(track[b]) === cur) b++;
  return { from: track[Math.max(0, a)], next: track[b] };
}
var BAR_GRID_MIN = 0.75;
function barSeconds(b, meta) {
  const measured = Number(b) || 0, bpm = Number(meta?.bpm) || 0;
  const byBpm = bpm ? beatsOf(meta.time) * 60 / bpm : 0;
  if (!measured) return byBpm;
  if (byBpm) {
    for (const k of [2, 0.5]) if (Math.abs(measured * k / byBpm - 1) < 0.1) return measured * k;
  }
  return measured < 1.4 ? measured * 2 : measured;
}
function songBars(meta, sheet, prefer = "") {
  const out = /* @__PURE__ */ new Map(), all = meta?.timing;
  if (!all || typeof all !== "object") return out;
  const has = (k) => Array.isArray(all[k]?.m) && Array.isArray(all[k]?.c) && all[k].c.length > 0 && barSeconds(all[k].b, meta) > 0;
  const key = prefer ? has(prefer) ? prefer : "" : Object.keys(all).filter(has).sort((a, b) => (Number(all[b]?.b) ? 1 : 0) - (Number(all[a]?.b) ? 1 : 0) || String(all[b]?.at || "").localeCompare(String(all[a]?.at || "")))[0];
  const tm = key ? timingOf(meta, sheet, key) : null;
  if (!tm) return out;
  const bar = barSeconds(all[key].b, meta);
  if (!bar) return out;
  const evs = all[key].c.map((x) => ({ t: Number(x?.[0]) || 0, ch: String(x?.[1] || "") })).sort((a, b) => a.t - b.t);
  const near = (x, step) => Math.abs(x - Math.round(x / step) * step);
  const tol = bar * 0.1;
  for (const run of tm.runs) {
    if (run.gone || run.t1 == null || out.has(run.si)) continue;
    const pass = (run.t1 - run.t0) / (run.n * secRepeats(sheet[run.si]?.name));
    if (pass < bar / 2) continue;
    const inside = evs.filter((e) => e.ch && e.t >= run.t0 - tol && e.t < run.t0 + pass - tol).map((e) => e.t - run.t0);
    if (!inside.length) continue;
    let phase = 0, top = -1;
    for (let i = 0; i < 16; i++) {
      const ph = bar * i / 16, n = inside.filter((x) => near(x - ph, bar) <= tol).length;
      if (n > top) {
        top = n;
        phase = ph;
      }
    }
    if (inside.filter((x) => near(x, bar) <= tol).length >= top * 0.7) phase = 0;
    if (inside.filter((x) => near(x - phase, bar / 2) <= bar * 0.08).length / inside.length < BAR_GRID_MIN) continue;
    if (phase > bar / 2) phase -= bar;
    const lead = phase > tol;
    const count = Math.max(1, Math.ceil((pass - phase) / bar - 0.15)) + (lead ? 1 : 0);
    const startOf = (k) => lead ? k ? phase + (k - 1) * bar : 0 : phase + k * bar;
    const cells = Array.from({ length: count }, () => []);
    let carry = "";
    for (const e of evs) {
      if (e.t < run.t0 - tol) {
        carry = e.ch;
        continue;
      }
      if (e.t >= run.t0 + pass - tol) break;
      const off = e.t - run.t0;
      cells[Math.min(count - 1, Math.max(0, Math.floor((off - phase + tol) / bar) + (lead ? 1 : 0)))].push({ ch: e.ch, off });
    }
    if (lead && !cells[0].length) cells.shift();
    const shift = count - cells.length;
    const bars = cells.map((cell, k) => {
      const row2 = [];
      const put = (ch, at) => {
        if (!row2.length || row2[row2.length - 1].ch !== ch) row2.push({ ch, at: Math.max(0, Math.round(at * 100) / 100) });
      };
      const from = startOf(k + shift);
      if (!cell.length || cell[0].off - from > bar * 0.2) put(carry, from);
      for (const c of cell) {
        put(c.ch, c.off);
        carry = c.ch;
      }
      return row2;
    });
    out.set(run.si, { pass: Math.round(pass * 100) / 100, bars });
  }
  return out;
}
function textBars(segs, carry = "") {
  if (!segs.some((g) => g.text.includes("|"))) return null;
  const bars = [];
  let cur = null;
  const close = () => {
    if (cur && (cur.slash || cur.row.length)) {
      if (!cur.row.length) cur.row.push({ ch: carry });
      bars.push(cur.row);
    }
    cur = { row: [], slash: 0 };
  };
  for (const g of segs) {
    if (g.chord) {
      if (!cur) cur = { row: [], slash: 0 };
      if (cur.slash && !cur.row.length && carry) cur.row.push({ ch: carry });
      if (!cur.row.length || cur.row[cur.row.length - 1].ch !== g.chord) cur.row.push({ ch: g.chord });
      if (!repChord(g.chord)) carry = g.chord;
    }
    for (const c of g.text) {
      if (c === "|") close();
      else if (c === "/" || c === "%" || c === ".") {
        if (!cur) cur = { row: [], slash: 0 };
        cur.slash++;
      }
    }
  }
  close();
  return bars.length ? bars : null;
}
function barRows(bars, shape = (c) => c) {
  const rows = [];
  for (let i = 0; i < bars.length; i += 4) {
    const row2 = [];
    for (const bar of bars.slice(i, i + 4)) {
      row2.push({ chord: "|", text: "", odd: false });
      for (const c of bar) row2.push({ chord: c.ch ? shape(c.ch) || c.ch : "—", text: "", odd: false, at: c.at });
    }
    row2.push({ chord: "|", text: "", odd: false });
    rows.push(row2);
  }
  return rows;
}
var VOWELS = /[аеиіїоуюяєaeiouy]/gi;
var wordEls = (sec) => [...sec.querySelectorAll(".sword")].filter((w) => [...w.querySelectorAll(".sseg > span:not(.chord)")].some((x) => /[\p{L}\p{N}]/u.test(x.textContent)));
function sectionWords(sec) {
  const out = [];
  (sec?.lines || []).forEach((segs, line) => {
    let cur = null;
    for (const g of segs) for (const t of g.text.match(/\S+\s*|\s+/g) || []) {
      if (cur && !/\s$/.test(cur.text) && /^\S/.test(t)) cur.text += t;
      else {
        cur = { text: t, line };
        out.push(cur);
      }
    }
  });
  return out.filter((w) => w.text.trim() && /[\p{L}\p{N}]/u.test(w.text)).map((w) => ({ text: w.text.trim(), line: w.line, syl: Math.max(1, (w.text.match(VOWELS) || []).length) }));
}
function wordTrack(meta, tm, sheet, key) {
  const own = tm && meta?.timing?.[key], heal = own && rowsFix(sectionWords, own, (i) => ({ neu: sheet[tm.map ? tm.map[i] ?? -1 : i] }))?.fix;
  const rec = heal ? { ...own, ...heal } : own;
  if (heal) meta = { ...meta, timing: { ...meta.timing, [key]: rec } };
  const fromLines = lineTrack(meta, tm, sheet, key);
  const human = wordMarkTrack(rec?.wd, tm, sheet), auto = wordMarkTrack(rec?.wa, tm, sheet);
  if (!human.length && !auto.length) return fromLines;
  const starts = tm.runs.map((r) => tm.marks.filter((m) => !m.end && m.old === r.old && m.t >= r.t0 && (r.t1 == null || m.t < r.t1)).map((m) => m.t));
  const rows = (Array.isArray(rec.ln) ? rec.ln : []).map((x) => ({ t: Number(x?.[0]) || 0, si: tm.map ? tm.map[Number(x?.[1])] ?? -1 : Number(x?.[1]), li: Number(x?.[2]) || 0 })).sort((x, y) => x.t - y.t);
  tm.runs.forEach((r, k) => {
    let prev = null;
    for (const x of rows) {
      if (x.si !== r.si && x.si !== r.was || x.t < r.t0 - 0.3 || r.t1 != null && x.t >= r.t1) continue;
      if (prev && x.li <= prev.li && x.t - prev.t >= 2.5 && !starts[k].some((t) => Math.abs(t - x.t) < 2.5)) starts[k].push(x.t);
      prev = x;
    }
    starts[k].sort((x, y) => x - y);
  });
  const passOf = (e) => Math.max(0, (starts[e.run] || []).filter((t) => e.t >= t - 0.3).length - 1);
  const pkey = (e) => `${e.run}|${passOf(e)}`, wkey = (e) => `${pkey(e)}|${e.w}`, lkey = (e) => `${pkey(e)}|${e.line}`;
  const mine = new Set(human.map(wkey));
  const exact = [...human, ...auto.filter((e) => !mine.has(wkey(e)))];
  const byLine = /* @__PURE__ */ new Map();
  for (const e of exact) {
    if (!byLine.has(lkey(e))) byLine.set(lkey(e), []);
    byLine.get(lkey(e)).push(e);
  }
  const guess = new Map(fromLines.map((e) => [wkey(e), e]));
  const out = fromLines.filter((e) => !byLine.has(lkey(e)));
  for (const list of byLine.values()) {
    const { run, line } = list[0], pk = pkey(list[0]), words = sectionWords(sheet[tm.runs[run].si]);
    const idx = words.map((w, i) => w.line === line ? i : -1).filter((i) => i >= 0);
    const at = /* @__PURE__ */ new Map();
    let last = -Infinity;
    for (const e of [...list].sort((x, y) => x.w - y.w)) if (e.t > last) {
      at.set(e.w, e);
      last = e.t;
    }
    const known = idx.filter((i) => at.has(i));
    idx.forEach((i) => {
      if (at.has(i)) return out.push(at.get(i));
      const prev = known.filter((k) => k < i).pop(), next = known.find((k) => k > i);
      let t;
      if (prev != null && next != null) {
        const syl = (x, y) => words.slice(x, y).reduce((a, w) => a + w.syl, 0);
        t = at.get(prev).t + (at.get(next).t - at.get(prev).t) * syl(prev, i) / Math.max(1, syl(prev, next));
      } else if (next != null) {
        const g = guess.get(`${pk}|${i}`);
        t = g && g.t < at.get(next).t - 0.1 ? g.t : at.get(next).t - 0.3 * (next - i);
      } else {
        const g = guess.get(`${pk}|${i}`);
        t = g && g.t > at.get(prev).t + 0.1 ? g.t : at.get(prev).t + 0.35 * (i - prev);
      }
      out.push({ t: Math.max(0, t), end: 0, run, w: i, line, guess: true });
    });
  }
  borrowLines(out, tm, sheet, starts, passOf, rows);
  out.sort((x, y) => x.t - y.t);
  out.forEach((e, i) => {
    if (!e.exact && !e.guess) return;
    const nx = out.slice(i + 1).find((x) => x.run === e.run);
    const r1 = tm.runs[e.run].t1;
    let end = nx && nx.t - e.t < 1.6 ? nx.t : e.t + Math.min(1.2, e.dur || 1.2);
    if (nx && nx.t > e.t) end = Math.min(end, nx.t);
    if (r1 != null) end = Math.min(end, r1);
    e.end = Math.max(e.t + 0.1, end);
  });
  return out;
}
function borrowLines(out, tm, sheet, starts, passOf, rows = []) {
  const norm2 = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const textOf = /* @__PURE__ */ new Map();
  const keyOf = (si) => {
    if (!textOf.has(si)) textOf.set(si, sectionWords(sheet[si]).map((w) => norm2(w.text)).join(" "));
    return textOf.get(si);
  };
  const passes = /* @__PURE__ */ new Map();
  tm.runs.forEach((r, k) => {
    if (r.gone || r.si < 0 || !sheet[r.si]) return;
    const st = starts[k]?.length ? starts[k] : [r.t0];
    st.forEach((t0, p) => passes.set(`${k}|${p}`, { run: k, si: r.si, t0, t1: st[p + 1] ?? r.t1 ?? Infinity, by: /* @__PURE__ */ new Map() }));
  });
  for (const e of out) {
    const P = passes.get(`${e.run}|${passOf(e)}`);
    if (!P) continue;
    if (!P.by.has(e.line)) P.by.set(e.line, []);
    P.by.get(e.line).push(e);
  }
  const all = [...passes.values()].filter((P) => keyOf(P.si));
  for (const P of all) {
    const words = sectionWords(sheet[P.si]), lines = [...new Set(words.map((w) => w.line))];
    const miss = lines.filter((l) => !P.by.has(l));
    const rowAt = (line) => rows.find((x) => x.si === P.si && x.li === lines.indexOf(line) && x.t >= P.t0 - 0.3 && x.t < P.t1)?.t;
    if (!miss.length || miss.length === lines.length && rowAt(lines[0]) == null) continue;
    const donors = all.filter((Q) => Q !== P && keyOf(Q.si) === keyOf(P.si));
    for (const line of miss) {
      let best = null;
      for (const Q of donors) {
        if (!Q.by.has(line)) continue;
        const tq = new Map([...Q.by.values()].flat().map((e) => [e.w, e.t]));
        const d = [...P.by.values()].flat().filter((e) => tq.has(e.w)).map((e) => e.t - tq.get(e.w)).sort((a, b) => a - b);
        const shift = d.length ? d[d.length >> 1] : P.t0 - Q.t0;
        if (!best || d.length > best.n) best = { Q, shift, n: d.length };
      }
      if (best && rowAt(line) != null) {
        const len = (Q2) => Math.max(...Q2.by.get(line).map((e) => e.t)) - Math.min(...Q2.by.get(line).map((e) => e.t));
        const by = donors.filter((Q2) => Q2.by.has(line)).sort((x, y) => len(x) - len(y)), Q = by[by.length >> 1];
        best = { Q, shift: rowAt(line) - Math.min(...Q.by.get(line).map((e) => e.t)) };
      }
      if (!best) continue;
      const got = best.Q.by.get(line).map((e) => ({ t: e.t + best.shift, w: e.w })).sort((a, b) => a.t - b.t);
      const before = lines.filter((l) => l < line && P.by.has(l)).pop(), after = lines.find((l) => l > line && P.by.has(l));
      const lo = Math.max(P.t0 - 0.3, before != null ? Math.max(...P.by.get(before).map((e) => e.t)) : -Infinity);
      const hi = Math.min(P.t1, after != null ? Math.min(...P.by.get(after).map((e) => e.t)) : Infinity);
      if (got[0].t <= lo || got[got.length - 1].t >= hi) continue;
      const add = got.map((g) => ({ t: g.t, end: 0, run: P.run, w: g.w, line, guess: true }));
      P.by.set(line, add);
      out.push(...add);
    }
  }
}
function wordMarkTrack(wd, tm, sheet) {
  if (!Array.isArray(wd) || !wd.length || !tm) return [];
  const at = (n) => tm.map ? tm.map[n] ?? -1 : n;
  const out = [];
  for (const x of wd) {
    const m = { t: Number(x?.[0]) || 0, si: at(Number(x?.[1])), w: Number(x?.[2]) || 0, dur: Number(x?.[3]) || 0 };
    if (m.si < 0) continue;
    let run = -1;
    tm.runs.forEach((r, k) => {
      if ((r.si === m.si || r.was === m.si) && m.t >= r.t0 - 0.3 && (r.t1 == null || m.t < r.t1)) run = k;
    });
    const words = sectionWords(sheet[m.si]);
    if (run < 0 || !words[m.w]) continue;
    out.push({ t: m.t, end: m.t + 0.4, run, w: m.w, line: words[m.w].line, exact: true, ...m.dur ? { dur: m.dur } : {} });
  }
  return out.sort((a, b) => a.t - b.t);
}
function fixRepeatMarks(marks, wordsOf) {
  const norm2 = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  return marks.map((m, i) => {
    const prev = marks[i - 1], next = marks[i + 1], words = wordsOf(m.si);
    if (!prev || prev.si !== m.si || m.t - prev.t >= 15 || !words?.length) return m;
    const pe = prev.to > prev.w ? prev.to : prev.w + 1;
    const end = m.to > m.w ? m.to : m.w + 1;
    if (m.w >= pe || end - m.w < 3) return m;
    const seq = words.slice(m.w, end).map((w) => norm2(w.text));
    const lim = next && next.si === m.si && next.t - m.t < 15 && next.w > pe ? next.w : words.length;
    const hits = [];
    for (let a = pe; a + seq.length <= lim; a++) if (seq.every((x, j) => norm2(words[a + j].text) === x)) hits.push(a);
    return hits.length === 1 ? { ...m, w: hits[0], to: m.to > m.w ? hits[0] + seq.length : 0 } : m;
  });
}
function lineTrack(meta, tm, sheet, key) {
  const raw = meta?.timing?.[key]?.l;
  if (!Array.isArray(raw) || !tm) return [];
  const at = (n) => tm.map ? tm.map[n] ?? -1 : n;
  const marks = fixRepeatMarks(
    raw.map((x) => ({ t: Number(x?.[0]) || 0, si: at(Number(x?.[1])), w: Number(x?.[2]) || 0, dur: Number(x?.[3]) || 0, to: Number(x?.[4]) || 0 })).sort((a, b) => a.t - b.t),
    (si) => sheet[si] ? sectionWords(sheet[si]) : []
  );
  const out = [];
  marks.forEach((m, i) => {
    let run = -1;
    tm.runs.forEach((r, k) => {
      if ((r.si === m.si || r.was === m.si) && m.t >= r.t0 - 0.3 && (r.t1 == null || m.t < r.t1)) run = k;
    });
    const words = sectionWords(sheet[m.si]);
    if (run < 0 || !words[m.w] || m.dur <= 0) return;
    const nx = marks[i + 1];
    let to = m.to > m.w ? m.to : nx && nx.si === m.si && nx.w > m.w ? nx.w : words.length;
    const stale = m.to > words.length;
    if (stale || !m.to && nx && nx.si === m.si && nx.w <= m.w) {
      to = m.w;
      while (to < words.length && words[to].line === words[m.w].line) to++;
    }
    const part = words.slice(m.w, to), sum = part.reduce((a, x) => a + x.syl, 0);
    const r1 = tm.runs[run].t1, lim = Math.min(r1 != null ? r1 - m.t : Infinity, nx && nx.t > m.t ? nx.t - m.t : Infinity);
    const dur = Math.min(m.dur, lim > 0.2 ? lim : m.dur);
    let t = m.t;
    part.forEach((x, n) => {
      const len = dur * x.syl / sum;
      out.push({ t, end: t + len, run, w: m.w + n, line: x.line });
      t += len;
    });
  });
  return out;
}
function songPlan(sheet, meta = {}, follow2 = true, prefer = "") {
  const order = follow2 ? parseOrder(meta.order) : [];
  const tm = timingOf(meta, sheet, prefer);
  const bpm = Number(meta.bpm) || 0, beats = beatsOf(meta.time), spb = 60 / (bpm || DEFAULT_BPM);
  const est = (sec) => sec.lines.length ? sec.lines.reduce((a, l) => a + lineSecs(l, spb, beats), 0) * secRepeats(sec.name) : 4 * beats * spb;
  const fromMarks = !!tm && follow2 && (prefer ? tm.key === prefer : (tm.key === "live" || tm.key === "mt") && !order.length && !tm.stale);
  let seq;
  if (fromMarks) {
    const seen = /* @__PURE__ */ new Set();
    seq = tm.runs.map((run) => {
      const sec = run.gone ? { name: run.name, lines: [] } : sheet[run.si];
      const repeat = !run.gone && seen.has(run.si);
      if (!run.gone) seen.add(run.si);
      return { sec, si: run.si, times: run.n, repeat, missing: run.gone, known: run.t1 != null ? run.t1 - run.t0 : null };
    });
  } else if (order.length) {
    const secs = orderSecs(sheet, order);
    seq = order.map((o, j) => {
      const { sec, repeat } = secs[j];
      return { sec: sec || { name: o.name, lines: [] }, si: sheet.indexOf(sec), times: o.times, repeat, missing: !sec };
    });
  } else seq = sheet.map((sec, si) => ({ sec, si, times: 1, repeat: false, missing: false }));
  if (tm) {
    const whole = {}, pass = {};
    let real = 0, guess = 0;
    for (const run of tm.runs) if (run.t1 != null && run.si >= 0) {
      const d = run.t1 - run.t0;
      (whole[run.si] ||= []).push(d);
      (pass[run.si] ||= []).push(d / run.n);
      real += d;
      guess += est(sheet[run.si]) * run.n;
    }
    const avg = (x) => x.reduce((a, v) => a + v, 0) / x.length;
    const k = real && guess ? Math.max(0.4, Math.min(3, real / guess)) : 1;
    for (const p of seq) p.t = p.known ?? (whole[p.si] ? p.times > 1 || !fromMarks ? avg(pass[p.si]) * p.times : avg(whole[p.si]) : est(p.sec) * p.times * k);
    const total = seq.reduce((a, p) => a + p.t, 0);
    return { seq, total, guessed: false, marked: true, stale: tm.stale, fromMarks, timing: tm };
  }
  for (const p of seq) p.t = est(p.sec) * p.times;
  const sum = seq.reduce((a, p) => a + p.t, 0), dur = parseDur(meta.duration);
  if (dur && sum) for (const p of seq) p.t *= dur / sum;
  return { seq, total: dur || sum, guessed: !bpm && !dur, marked: false, stale: false, fromMarks: false, timing: null };
}
var CHORD_OK = /^[A-H][#b]?(?:maj|min|m|dim|aug|sus|add|M|°|ø|\+|-)?\d{0,2}(?:(?:sus|add|maj|no|[#b+-])\d{1,2})*(?:\/[A-H][#b]?)?$|^(?:N\.?C\.?|x\d|\||%)$/;
var isChord = (c) => CHORD_OK.test(normChord(String(c || "").trim()));
var chordSound = (c) => {
  const m = /^([A-H][#b]?)([^/]*)(?:\/([A-H][#b]?))?$/.exec(c);
  return m ? `${noteIdx(m[1])}${m[2]}/${m[3] ? noteIdx(m[3]) : ""}` : c;
};
var BNAT = /(?:^|\/)B(?![#b])/;
var chordIn = (c, de) => {
  const u = upChord(c.trim());
  return isChord(u) && /^[A-H]/.test(u) ? de ? deToEn(u) : u : null;
};
var noteStyle = (text, fromDe, toDe) => fromDe === toDe ? text : String(text).replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
  const t = chordIn(c, fromDe);
  return t ? `[${toDe ? enToDe(t) : t}]` : m;
});
function transposeSong(body, from, to, prefer = "", { de = germanNotes(body), outDe = null } = {}) {
  const n = keyShift(from, to);
  if (!n || !body) return body;
  const names = spellingFor(keyName(String(to).trim()));
  const pDe = !!prefer && germanNotes(prefer);
  const keep = /* @__PURE__ */ new Map();
  for (const [, c] of String(prefer || "").matchAll(/\[([^\]\n]{1,24})\]/g)) {
    const t = chordIn(c, pDe);
    if (t && !keep.has(chordSound(t))) keep.set(chordSound(t), t);
  }
  const outs = [];
  for (const [, c] of String(body).matchAll(/\[([^\]\n]{1,24})\]/g)) {
    const t = chordIn(c, de);
    if (t) {
      const o = tr(t, n, names);
      outs.push(keep.get(chordSound(o)) || o);
    }
  }
  const toDe = outDe ?? ((de || pDe) && outs.some((o) => BNAT.test(o)));
  let k = 0;
  return String(body).replace(/\[([^\]\n]{1,24})\]/g, (m, c) => {
    if (!chordIn(c, de)) return m;
    const o = outs[k++];
    return `[${toDe ? enToDe(o) : o}]`;
  });
}
function backToSong(body, from, to, orig) {
  const oDe = !!orig && germanNotes(orig), bDe = germanNotes(body);
  const en = transposeSong(body, from, to, "", { de: bDe, outDe: false });
  if (en === body) return body;
  const outDe = (bDe || oDe) && [...en.matchAll(/\[([^\]\n]{1,24})\]/g)].some(([, c]) => chordIn(c, false) && BNAT.test(c.trim()));
  const out = noteStyle(en, false, outDe);
  if (!orig) return out;
  const was = new Map(String(orig).split("\n").map((l) => [transposeSong(l, to, from, "", { de: oDe, outDe: bDe }), noteStyle(l, oDe, outDe)]));
  const src = String(body).split("\n");
  return out.split("\n").map((l, i) => was.get(src[i]) ?? l).join("\n");
}
var writeKeyLost = (writeKey, key) => !!writeKey && !/^[A-H]/.test(String(key || "").trim());
function oddChords(sheet) {
  const out = /* @__PURE__ */ new Set();
  for (const s of sheet) for (const l of s.lines) for (const g of l) if (g.chord && !isChord(g.chord)) out.add(g.chord);
  return [...out].slice(0, 8);
}
var rootOf = (ch) => {
  const m = /^([A-G][#b]?)(m(?!aj))?/.exec(normChord(ch || ""));
  return m ? { i: noteIdx(m[1]), minor: !!m[2] } : null;
};
function guessKey(sheet) {
  const cs = sheet.flatMap((s) => s.lines.flatMap((l2) => l2.map((g) => g.chord).filter(Boolean))).map(rootOf).filter((x) => x && x.i >= 0);
  if (cs.length < 3) return "";
  const DIA = { 0: false, 2: true, 4: true, 5: false, 7: false, 9: true };
  let best = -1, bestScore = -1;
  for (let k = 0; k < 12; k++) {
    let sc = 0;
    cs.forEach((c, n) => {
      const d = (c.i - k + 12) % 12;
      if (d in DIA) sc += DIA[d] === c.minor ? 2 : 1;
      if ((n === 0 || n === cs.length - 1) && d === 0 && !c.minor) sc += 3;
    });
    if (sc > bestScore) {
      bestScore = sc;
      best = k;
    }
  }
  const f = cs[0], l = cs[cs.length - 1], vi = (best + 9) % 12;
  return f.minor && f.i === vi && l.i === vi ? `${NOTES[vi]}m` : NOTES[best];
}
var DEG = ["1", "b2", "2", "b3", "3", "4", "#4", "5", "b6", "6", "b7", "7"];
function nashville(ch, key) {
  const k = rootOf(key);
  if (!k || k.i < 0 || !ch) return ch;
  const root = k.minor ? (k.i + 3) % 12 : k.i;
  const deg = (r) => {
    const i = noteIdx(r);
    return i < 0 ? r : DEG[(i - root + 12) % 12];
  };
  const m = /^([A-G][#b]?)([^/]*)(\/([A-G][#b]?))?$/.exec(normChord(ch));
  return m ? deg(m[1]) + m[2] + (m[4] ? "/" + deg(m[4]) : "") : ch;
}
function mergeMusic(srv, cur, touched, roster = () => null) {
  const songs = { ...srv?.songs };
  for (const [id, t] of Object.entries(touched || {})) songs[id] = { ...songs[id], ...t };
  return { ...srv, instrument: srv?.instrument || cur?.instrument || roster(), songs };
}
export {
  CHORD_RE,
  DEFAULT_BPM,
  INSTRUMENTS,
  REP_TOKEN,
  SECTION_RE,
  backToSong,
  barRows,
  chordSpan,
  chordTrack,
  chordsOverLyricsToInline,
  findSec,
  fixRenamed,
  fixRepeatMarks,
  fmtDur,
  guessKey,
  isChord,
  isChordLine,
  keyName,
  leftsOf,
  looksChordsOverLyrics,
  mapSections,
  mergeMusic,
  nashville,
  normChord,
  oddChords,
  orderSecs,
  parseDur,
  parseOrder,
  parseSong,
  remapTiming,
  repLabel,
  secHeadOf,
  secRepeats,
  secType,
  sectionWords,
  sheetPrints,
  shiftKey,
  songBars,
  songPlan,
  spellingFor,
  textBars,
  timingOf,
  tr,
  transposeSong,
  underChord,
  withTail,
  wordEls,
  wordMarkTrack,
  wordTrack,
  writeKeyLost
};
