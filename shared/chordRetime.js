const toksOf = (s) => (s?.lines || []).flatMap((l) => l.filter((g) => g.chord).map((g) => g.chord));
const WORD = /[\p{L}\p{N}]/u;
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
function chordHints(M, meta, B, key = "mt") {
  const tm = M.timingOf(meta, B, key), W = M.wordTrack(meta, tm, B, key), passes = [];
  const rec = meta.timing[key], wa = !!(rec.wa?.length || rec.wd?.length);
  tm.runs.forEach((r, k) => {
    let st = tm.marks.filter((m) => !m.end && m.old === r.old && m.t >= r.t0 && (r.t1 == null || m.t < r.t1)).map((m) => m.t);
    if (!st.length) st = [r.t0];
    const reps = Math.max(1, Number(r.n) || 1);
    if (r.t1 != null && st.length === 1 && reps > 1) st = Array.from({ length: reps }, (_, i) => r.t0 + (r.t1 - r.t0) * i / reps);
    st.forEach((t0, p) => {
      const t1 = p + 1 < st.length ? st[p + 1] : r.t1 ?? t0 + 20, sec = r.gone ? null : B[r.si];
      const cw = chordWords(sec), ws = wa ? W.filter((w) => w.run === k && w.exact !== false && w.t >= t0 - 0.6 && w.t < t1 + 0.6) : [];
      const hint = cw.map((c) => {
        const w = c && ws.find((x) => x.w === c.w);
        return w ? +(w.t + (w.dur || 0) * c.f).toFixed(2) : null;
      });
      passes.push({ run: k, si: r.gone ? -1 : r.si, p, t0, t1, last: p + 1 === st.length, toks: toksOf(sec), hint, words: sec ? M.sectionWords(sec).length : 0, first: ws.length ? Math.min(...ws.map((w) => w.t)) : null });
    });
  });
  return { bpm: Number(meta.bpm) || 0, passes };
}
const same = (a, b) => String(a).trim() === String(b).trim();
const root = (ch) => /^[A-H][#b]?/.exec(String(ch || ""))?.[0] || "";
const r2 = (x) => Math.round(x * 100) / 100;
const median = (a) => {
  const s = [...a].sort((x, y) => x - y);
  return s.length ? s[s.length >> 1] : 0;
};
function loopsOf(o, n) {
  if (!o.every((x) => Number.isInteger(x[2]))) return Math.max(1, Math.round(o.length / n));
  const g = [];
  o.forEach((x, i) => {
    if (!i || x[2] <= o[i - 1][2]) g.push(0);
    g[g.length - 1]++;
  });
  const top = Math.max(...g);
  return Math.max(1, g.filter((x) => x >= top / 2).length);
}
function align(O, N, H) {
  const GAP = -0.4, n = O.length, k = N.length;
  const score = (i, j) => {
    const [t, ch] = O[i], h = H[j];
    let s = same(ch, N[j]) ? 3 : root(ch) === root(N[j]) ? 2 : 0;
    if (h != null) {
      const d = Math.abs(t - h);
      s += d <= 0.8 ? 2 : d <= 1.4 ? 0.5 : -2.5;
    } else if (!s) s = 0.3;
    return s;
  };
  const F = Array.from({ length: n + 1 }, (_, i) => Array.from({ length: k + 1 }, (_2, j) => i && j ? 0 : (i + j) * GAP));
  for (let i = 1; i <= n; i++) for (let j = 1; j <= k; j++) F[i][j] = Math.max(F[i - 1][j - 1] + score(i - 1, j - 1), F[i - 1][j] + GAP, F[i][j - 1] + GAP);
  const out = N.map(() => -1);
  for (let i = n, j = k; i && j; ) {
    if (Math.abs(F[i][j] - F[i - 1][j - 1] - score(i - 1, j - 1)) < 1e-9) {
      out[--j] = --i;
    } else if (Math.abs(F[i][j] - F[i - 1][j] - GAP) < 1e-9) i--;
    else j--;
  }
  return out;
}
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
const ownFirst = (c, x, t0) => {
  const n = c[c.indexOf(x) + 1];
  return !!n && n[2] === 0 && String(n[1]).trim() === String(x[1]).trim() && n[0] < t0 + 0.7;
};
function ahead(c, x, p, eq = same) {
  const d = p ? p.t0 - x[0] : 0;
  if (!(d > 0 && d <= 2.5) || x[2] !== 0 || !eq(p.toks[0] ?? "", x[1]) || ownFirst(c, x, p.t0)) return false;
  const n = d > 0.7 ? c[c.indexOf(x) + 1] : null;
  return d <= 0.7 || !!n && n[2] === 1 && n[0] >= p.t0 - 0.3 && eq(p.toks[1] ?? "", n[1]);
}
const PICKUP = 4;
const isHand = (hc, t) => Array.isArray(hc) && hc.some((h) => Math.abs(Number(h) - t) < 0.03);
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
function retimeChords(M, meta, B, key) {
  const own = meta?.timing?.[key], rec = own && { ...own, c: unsqueeze(own) };
  if (!Array.isArray(own?.c) || !rec.c.length || !M.timingOf(meta, B, key)) return null;
  const P = chordHints(M, meta, B, key).passes;
  const early = (p, x) => !!p && x[0] < p.t0 - 0.3 && ahead(rec.c, x, p);
  const tail = (p, x) => {
    const j = x[2], b = rec.c[rec.c.indexOf(x) - 1];
    return !!p && Number.isInteger(j) && j > 0 && x[0] >= p.t1 - 0.3 && x[0] < p.t1 && same(p.toks[j] ?? "", x[1]) && b?.[2] === j - 1 && b[0] >= p.t0 - 0.3;
  };
  const picked = /* @__PURE__ */ new Map();
  P.forEach((p, i) => rec.c.forEach((x, k) => {
    if (pickup(rec.c, k, p, rec.hc, P[i - 1]?.toks)) picked.set(x, i);
  }));
  const mine = (p, i = P.indexOf(p)) => rec.c.filter((x) => picked.has(x) ? picked.get(x) === i : early(p, x) || tail(p, x) || !tail(P[i - 1], x) && x[0] >= p.t0 - 0.3 && x[0] < p.t1 - 0.3 && !(early(P[i + 1], x) && !same(p.toks[0] ?? "", x[1])));
  const fits = (p, O) => {
    const got = /* @__PURE__ */ new Set();
    for (const x of O) if (x[1]) {
      if (!Number.isInteger(x[2]) || !same(p.toks[x[2]] ?? "", x[1])) return false;
      got.add(x[2]);
    }
    return got.size === p.toks.length;
  };
  const off = [];
  for (const p of P) for (const x of mine(p)) if (Number.isInteger(x[2]) && same(p.toks[x[2]] ?? "", x[1]) && p.hint[x[2]] != null && Math.abs(x[0] - p.hint[x[2]]) < 1) off.push(x[0] - p.hint[x[2]]);
  const shift = off.length >= 4 ? median(off) : 0;
  const bpm = Number(meta.bpm) || 0, beat = bpm ? 60 / bpm * (bpm > 100 ? 2 : 1) : 0;
  const snap = (x, from) => beat ? from + Math.round((x - from) / beat) * beat : x;
  const used = /* @__PURE__ */ new Set(), c = [];
  const guess = [];
  const gaps = rec.c.slice(1).map((x, i) => x[0] - rec.c[i][0]).filter((d) => d > 0.3), step = gaps.length >= 6 ? median(gaps) : 0;
  let found = false;
  const parts = P.map(() => ({ old: [], rows: null }));
  for (const [pi, p] of P.entries()) {
    const O = mine(p);
    parts[pi].old = O;
    if (!p.toks.length || fits(p, O)) continue;
    if (!O.some((x) => x[1])) {
      const n = p.toks.length, len = p.t1 - p.t0;
      if (!step || p.words || O.length || len < step * n * 0.5) continue;
      const loops2 = Math.max(1, Math.round(len / (step * n))), k = loops2 * n, i0 = rec.c.findIndex((x) => x[1] && x[0] >= p.t1 - 0.7);
      const nx = i0 < 0 ? [] : rec.c.slice(i0, i0 + 7).map((x, i) => x[0] - step * i), end = nx.length && Math.abs(median(nx) - p.t1) < step ? median(nx) : p.t1;
      const back = !p.last || P[P.indexOf(p) + 1] ? end - step * k : p.t0, at0 = Math.max(0, Math.abs(back - p.t0) <= step ? Math.max(back, p.t0 - 0.29) : p.t0);
      const d = Math.min(step, (p.t1 - at0) / k);
      const rows2 = [];
      for (let i = 0; i < k; i++) {
        const t2 = r2(at0 + d * i);
        rows2.push([t2, p.toks[i % n], i % n]);
        guess.push(t2);
      }
      c.push(...rows2);
      parts[pi].rows = rows2;
      found = true;
      continue;
    }
    const o = O.filter((x) => x[1]);
    const times = {};
    for (const x of o) if (Number.isInteger(x[2])) times[x[2] + x[1]] = (times[x[2] + x[1]] || 0) + 1;
    const sung = p.hint.some((h) => h != null), loops = sung ? Math.max(1, Math.min(Math.round(o.length / p.toks.length), Math.max(1, ...Object.values(times)))) : loopsOf(o, p.toks.length);
    const N = [], H = [], T = [];
    for (let q = 0; q < loops; q++) p.toks.forEach((ch, j) => {
      N.push(ch);
      T.push(j);
      H.push(q || p.hint[j] == null ? null : p.hint[j] + shift);
    });
    const at = align(o, N, H), t = at.map((i) => i < 0 ? null : o[i][0]);
    const known = (j) => t[j] != null;
    N.forEach((_, j) => {
      if (known(j) || H[j] == null) return;
      let a = j - 1, b = j + 1;
      while (a >= 0 && !known(a)) a--;
      while (b < N.length && !known(b)) b++;
      const lo = a >= 0 ? t[a] : p.t0 - 0.31, hi = b < N.length ? t[b] : p.t1;
      if (H[j] <= lo + 0.15 || H[j] >= hi - 0.15) return;
      const s = a >= 0 ? snap(H[j], t[a]) : b < N.length ? snap(H[j], t[b]) : H[j];
      t[j] = s > lo + 0.15 && s < hi - 0.15 ? s : H[j];
      guess.push(t[j]);
    });
    for (let j = 0; j < N.length; j++) {
      if (known(j)) continue;
      let b = j;
      while (b < N.length && !known(b)) b++;
      const from = j ? t[j - 1] ?? p.t0 : p.t0, to = b < N.length ? t[b] : p.t1, n = b - j + (j ? 1 : 0);
      if (n > 1 && (to - from) / n < 0.3) {
        j = b;
        continue;
      }
      for (let i = j; i < b; i++) {
        t[i] = from + (to - from) * (i - j + (j ? 1 : 0)) / Math.max(1, n);
        guess.push(t[i]);
      }
    }
    O.forEach((x) => used.add(x));
    const rows = [...O.filter((x) => !x[1]), ...N.map((ch, j) => [r2(t[j]), ch, T[j]]).filter((_, j) => known(j))];
    c.push(...rows);
    parts[pi].rows = rows;
  }
  if (!used.size && !found) return { c: rec.c, t: [], changed: rec.c !== own.c, passes: P, parts };
  const all = [...rec.c.filter((x) => !used.has(x)), ...c].sort((a, b) => a[0] - b[0]);
  const next = all.filter((x, i) => i === all.length - 1 || all[i + 1][0] - x[0] >= 0.05);
  return { c: next, t: guess.map(r2).sort((a, b) => a - b), changed: JSON.stringify(next) !== JSON.stringify(own.c), passes: P, parts };
}
function timesFromSound(c, passes, found, guessed) {
  const out = c.map((x) => [...x]);
  const gaps = c.slice(1).map((x, i) => x[0] - c[i][0]).filter((d) => d > 0.3), quarter = gaps.length >= 6 ? median(gaps) / 4 : 2;
  let n = 0;
  for (const g of guessed) {
    const i = out.findIndex((x2) => Math.abs(x2[0] - g) < 0.06);
    if (i < 0) continue;
    const x = out[i], k = passes.findIndex((p) => x[0] >= p.t0 - 0.3 && x[0] < p.t1 - 0.25);
    const best = (found.find((a) => a.k === k)?.chords || []).filter((y) => y.tok === x[2] && y.t != null).sort((a, b) => Math.abs(a.t - x[0]) - Math.abs(b.t - x[0]))[0];
    if (!best || Math.abs(best.t - x[0]) > (passes[k]?.words === 0 ? Math.min(2, quarter) : 2) || best.t <= (out[i - 1]?.[0] ?? -1) + 0.1 || best.t >= (out[i + 1]?.[0] ?? Infinity) - 0.1) continue;
    x[0] = r2(best.t);
    n++;
  }
  return { c: out, n };
}
const confirmed = (meta) => [meta?.ok, meta?.ready].some((x) => !!x && !x.stale);
export {
  PICKUP,
  ahead,
  chordHints,
  chordWords,
  confirmed,
  ownFirst,
  pickup,
  retimeChords,
  timesFromSound,
  toksOf,
  unsqueeze
};
