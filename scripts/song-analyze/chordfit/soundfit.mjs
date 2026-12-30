const N = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11, H: 11 };
const pc = (s) => {
  const m = /^([A-H])([#b]?)/.exec(s || "");
  return m ? (N[m[1]] + (m[2] === "#" ? 1 : m[2] === "b" ? 11 : 0)) % 12 : null;
};
const bassOf = (ch) => {
  const b = String(ch || "").split("/")[1];
  return pc(b) ?? pc(ch);
};
const isSlash = (ch) => {
  const b = pc(String(ch || "").split("/")[1]);
  return b != null && b !== pc(ch);
};
function bassNotes(frames, hop) {
  const raw = [];
  for (let i = 0; i < frames.length; ) {
    let j = i;
    while (j < frames.length && frames[j] === frames[i]) j++;
    if (frames[i] >= 0) raw.push([i * hop, j * hop, frames[i]]);
    i = j;
  }
  const out = [];
  for (const n of raw) {
    if (n[1] - n[0] < 0.14) continue;
    const p = out.at(-1);
    if (p && p[2] === n[2] && n[0] - p[1] < 0.35) p[1] = n[1];
    else out.push([...n]);
  }
  return out;
}
function snapToBass(c, frames, hop, guessed = []) {
  const notes = bassNotes(frames, hop), out = c.map((x) => [...x]), moves = [];
  if (notes.length < 8) return { c: out, moves, ok: 0, seen: 0 };
  const start = c.map((x) => x[0]);
  const at = (t) => notes.find((n) => n[0] <= t && n[1] > t)?.[2];
  let k = 0, best = -1;
  for (let s = 0; s < 12; s++) {
    const n = c.filter((x) => x[1] && at(x[0] + 0.3) === (bassOf(x[1]) + s) % 12).length;
    if (n > best) {
      best = n;
      k = s;
    }
  }
  if (best < c.filter((x) => x[1]).length * 0.4) return { c: out, moves, ok: 0, seen: 0 };
  const share = (a, b, p) => {
    let s = 0;
    for (const n of notes) if (n[2] === p) s += Math.max(0, Math.min(b, n[1]) - Math.max(a, n[0]));
    return s / Math.max(0.01, b - a);
  };
  let ok = 0, seen = 0;
  const good = [];
  c.forEach((x, i) => {
    if (!x[1]) return;
    const t = x[0], p = (bassOf(x[1]) + k) % 12, lo = Math.max(t - 1.6, (out[i - 1]?.[0] ?? -9) + 0.2), hi = Math.min(t + 1.6, (start[i + 1] ?? 1e9) - 0.2);
    const near = notes.map((n, j) => ({ n, was: notes[j - 1] })).filter(({ n, was }) => n[2] === p && n[1] - n[0] >= 0.25 && !(was && was[2] === p) && n[0] >= lo && n[0] <= hi).sort((a, b) => Math.abs(a.n[0] - t) - Math.abs(b.n[0] - t))[0];
    if (at(t + 0.1) === p) good.push(t);
    if (!near) return;
    seen++;
    const at0 = near.n[0], d = at0 - t;
    if (Math.abs(d) <= 0.15) {
      ok++;
      good.push(t);
      return;
    }
    const late = d < 0 && d >= -1 && share(at0, t, p) >= 0.9 && at0 - (out[i - 1]?.[0] ?? -9) >= 0.6;
    if (Math.abs(d) > 0.45 && !late && !isSlash(x[1]) && !guessed.some((g) => Math.abs(g - t) < 0.06)) return;
    if (d > 0 ? share(t, at0, p) > 0.25 : share(at0, t, p) < 0.6) return;
    if (share(at0, Math.min(at0 + 0.8, start[i + 1] ?? 1e9), p) < 0.6) return;
    out[i][0] = Math.round(at0 * 100) / 100;
    moves.push([x[1], t, out[i][0]]);
    good.push(out[i][0]);
  });
  return { c: out, moves, ok, seen, good };
}
function unpinPedal(c, segs) {
  const out = c.map((x) => [...x]), moves = [], quiet = [], gaps = /* @__PURE__ */ new Map();
  const S = (segs || []).filter((s) => pc(s[1]) != null);
  if (S.length < 8) return { c: out, moves };
  const at = (t) => S.findLast((s) => s[0] <= t);
  let k = 0, best = -1;
  for (let d = 0; d < 12; d++) {
    const n = c.filter((x) => x[1] && at(x[0] + 0.3) && pc(at(x[0] + 0.3)[1]) === (pc(x[1]) + d) % 12).length;
    if (n > best) {
      best = n;
      k = d;
    }
  }
  if (best < c.filter((x) => x[1]).length * 0.4) return { c: out, moves };
  c.forEach((x, i) => {
    const was = c[i - 1], next = c[i + 1];
    if (!was || !next || !isSlash(x[1]) || bassOf(was[1]) !== bassOf(x[1]) || pc(was[1]) === pc(x[1])) return;
    if (next[0] - x[0] > 0.6 || x[0] - was[0] < 1.2) return;
    const s = S.find((s2) => s2[0] > was[0] + 0.6 && s2[0] < x[0] - 0.3 && pc(s2[1]) === (pc(x[1]) + k) % 12);
    const id = `${x[1]}|${next[1]}`, put = (t) => {
      out[i][0] = Math.round(t * 100) / 100;
      moves.push([x[1], x[0], out[i][0]]);
    };
    if (s) {
      put(s[0]);
      if (!gaps.has(id)) gaps.set(id, next[0] - s[0]);
    } else quiet.push({ id, put, was: was[0], next: next[0] });
  });
  for (const q of quiet) if (gaps.has(q.id) && q.next - gaps.get(q.id) > q.was + 0.6) q.put(q.next - gaps.get(q.id));
  return { c: out, moves };
}
function keepSure(was, now, marks, sure, want) {
  let c = now.map((x) => [...x]), n = sure(c);
  const back = [];
  for (let i = 0; i < c.length && n < want; i++) {
    const x = c[i], o = was.filter((y) => y[1] === x[1] && y[2] === x[2]).sort((a, b) => Math.abs(a[0] - x[0]) - Math.abs(b[0] - x[0]))[0];
    if (!o || Math.abs(o[0] - x[0]) < 0.03) continue;
    const m = marks.find((t) => t > Math.min(o[0], x[0]) && t <= Math.max(o[0], x[0]));
    for (const t of m == null ? [o[0]] : [m, o[0]]) {
      if (t <= (c[i - 1]?.[0] ?? -1) || t >= (c[i + 1]?.[0] ?? 1e9)) continue;
      const d = c.map((y, j) => j === i ? [t, ...y.slice(1)] : y), k = sure(d);
      if (k > n) {
        c = d;
        n = k;
        back.push([x[1], x[0], t]);
        break;
      }
    }
  }
  return { c, n, back };
}
function keepHandTimes(was, now, hc) {
  const own = (was || []).filter((x) => (hc || []).some((t) => Math.abs(t - x[0]) < 0.03));
  if (!own.length) return { c: now, n: 0 };
  const c = now.map((x) => [...x]), taken = /* @__PURE__ */ new Set();
  let n = 0;
  for (const h of own) {
    const near = c.map((x2, i) => [Math.abs(x2[0] - h[0]), i]).filter(([d, i]) => c[i][1] === h[1] && d < 4 && !taken.has(c[i])).sort((a, b) => a[0] - b[0])[0];
    const x = near ? c[near[1]] : [...h];
    if (!near) c.push(x);
    if (!near || near[0] > 0.02) n++;
    x[0] = h[0];
    taken.add(x);
  }
  const old = (x) => (was || []).filter((y) => y[1] === x[1] && (y[2] == null || x[2] == null || y[2] === x[2])).sort((a, b) => Math.abs(a[0] - x[0]) - Math.abs(b[0] - x[0]))[0];
  for (const x of c) {
    if (taken.has(x)) continue;
    const o = old(x);
    if (!o || Math.abs(o[0] - x[0]) > 4) continue;
    if (own.some((h) => o[0] < h[0] !== x[0] < h[0] || Math.abs(x[0] - h[0]) < 0.1)) x[0] = o[0];
  }
  return { c: c.sort((a, b) => a[0] - b[0]), n };
}
function firstToMark(c, marks, hc = []) {
  const out = c.map((x) => [...x]), t = [], ask = [];
  marks.forEach(([b, si], k) => {
    const a = marks[k - 1]?.[0] ?? 0, next = out.findIndex((x) => x[0] >= b - 0.3), i = next - 1;
    if (k < 1 || si < 0 || i < 1 || out[i][2] !== 0 || out[next][2] !== 1 || out[i - 1][2] == null || out[i - 1][2] === 0) return;
    if (out[i][0] < Math.max(a, b - 4) || (hc || []).some((h) => Math.abs(h - out[i][0]) < 0.03)) return;
    const same = out[i][1] === out[i - 1][1];
    out[i][0] = b;
    t.push(b);
    if (!same) ask.push(b);
  });
  return { c: out, t, ask };
}
function firstInPart(c, marks) {
  const out = c.map((x) => [...x]), moves = [];
  for (const [b, si] of marks) {
    const i = out.findIndex((x2) => x2[0] >= b - 0.3) - 1, x = out[i];
    if (si < 0 || !x || x[2] !== 0 || out[i + 1][2] !== 1 || x[0] >= b - 0.68 || x[0] < b - 1.2) continue;
    moves.push([x[1], x[0], +(b - 0.65).toFixed(2)]);
    x[0] = moves.at(-1)[2];
  }
  return { c: out, moves };
}
function notJustTime(was, now, wordless = /* @__PURE__ */ new Set()) {
  const J = JSON.stringify, id = (x) => `${x[1]}|${x[2] ?? ""}`, left = /* @__PURE__ */ new Map(), at = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  for (const x of was.c || []) left.set(x[1], (left.get(x[1]) || 0) + 1);
  const marks = new Set((was.c || []).filter((x) => Number.isInteger(x[2])).map(id));
  if ((was.m || []).length !== (now.m || []).length) return `міток частин було ${(was.m || []).length}, стало б ${(now.m || []).length}`;
  const k = was.m.findIndex((x, i) => !(x[1] === now.m[i][1] && (x[0] === now.m[i][0] || wordless.has(x[1]) && now.m[i][0] < x[0] && now.m[i][0] > (now.m[i - 1]?.[0] ?? -1))));
  if (k >= 0) return `мітка частини ${at(was.m[k][0])} стала б ${at(now.m[k][0])}`;
  if (J(was.ln || []) !== J(now.ln || [])) return "змінились би мітки рядків";
  const span = (t) => {
    let k2 = -1;
    (now.m || []).forEach((x, i) => {
      if (x[0] <= t + 1e-6) k2 = i;
    });
    return k2;
  };
  const had = new Set((was.c || []).filter((x) => Number.isInteger(x[2])).map((x) => span(x[0])));
  const per = /* @__PURE__ */ new Map();
  for (const x of was.c || []) if (Number.isInteger(x[2])) {
    const k2 = `${span(x[0])}|${id(x)}`;
    per.set(k2, (per.get(k2) || 0) + 1);
  }
  const bad = (now.c || []).find((x) => {
    if (Number.isInteger(x[2]) && !had.has(span(x[0]))) return false;
    if (Number.isInteger(x[2]) && marks.has(id(x))) {
      const k2 = `${span(x[0])}|${id(x)}`, n2 = per.get(k2) ?? 1;
      if (n2 > 0) {
        per.set(k2, n2 - 1);
        left.set(x[1], (left.get(x[1]) || 0) - 1);
        return false;
      }
    }
    const n = left.get(x[1]) || 0;
    left.set(x[1], n - 1);
    return !(n > 0 && (!Number.isInteger(x[2]) || marks.has(id(x)) || (was.c || []).some((y) => y[1] === x[1] && !Number.isInteger(y[2]))));
  });
  return bad ? `акорд ${bad[1]} о ${at(bad[0])} — новий або на іншому знаку` : "";
}
const sameButTime = (was, now, wordless = /* @__PURE__ */ new Set()) => !notJustTime(was, now, wordless);
const toneTag = (name) => {
  const m = /(?:[^\d\s]\d*|\s)([+-]\d{1,2})(?:\.\w+)?$/.exec(String(name || "").trim());
  return m && Math.abs(m[1]) < 12 ? Number(m[1]) : 0;
};
const ownTone = (tracks) => {
  const own = tracks.filter((x) => !toneTag(x[2]));
  return own.length >= 4 ? own : tracks;
};
function oneClock(all) {
  const tracks = ownTone(all);
  const dur = (x) => Number(x[3]) || 0, near = (a, b) => Math.abs(dur(a) - dur(b)) <= 1;
  const known = tracks.filter(dur), size = (x) => known.filter((y) => near(x, y) && y[1] === x[1]).length;
  const like = (x) => known.filter((y) => Math.abs(dur(x) - dur(y)) < 3).length;
  const ref = known.filter((x) => /click|guide/i.test(x[2])).sort((a, b) => like(b) - like(a))[0], main = ref ? like(ref) : 0;
  if (main >= 3) {
    const far = known.filter((x) => Math.abs(dur(x) - dur(ref)) > 25), alien = far.filter((x) => {
      const n = far.filter((y) => near(x, y)).length;
      return n >= 3 && n < main;
    });
    if (alien.length) return oneClock(tracks.filter((x) => !alien.includes(x)));
  }
  const top = [...known].sort((a, b) => size(b) - size(a))[0];
  if (!top || !Number(top[1]) || size(top) < 4) return tracks;
  return tracks.filter((x) => !dur(x) || Number(x[1]) || dur(top) - dur(x) <= 2 && dur(x) - dur(top) <= 2);
}
function fitLow(p, low, k = 0, loops = 0) {
  const n = p.toks.length, idx = low.t.map((t, i) => i).filter((i) => low.t[i] >= p.t0 - 0.69 && low.t[i] < p.t1 - 0.6);
  if (!n || idx.length < n || p.toks.some((x) => bassOf(x) == null)) return null;
  let best = null;
  const from = loops || 1, to = loops || (p.words ? 1 : Math.min(8, Math.floor(idx.length / (4 * n)) || 1));
  for (let R = from; R <= to; R++) {
    const N2 = n * R, E = Array.from({ length: N2 }, () => new Float64Array(idx.length)), B = E.map(() => new Int32Array(idx.length).fill(-1));
    const place = (i) => low.down[i] ? 0.1 : low.beat[i] ? 0 : -0.3;
    for (let j = 0; j < N2; j++) {
      const pc2 = (bassOf(p.toks[j % n]) + k) % 12, same = j ? p.toks[j % n] === p.toks[(j - 1) % n] : false;
      let run = -Infinity, arg = -1;
      idx.forEach((i, x2) => {
        if (j && x2 >= 2 && E[j - 1][x2 - 2] > run) {
          run = E[j - 1][x2 - 2];
          arg = x2 - 2;
        }
        const s = Math.max(low.f[i][pc2], 0.3 * Math.max(...low.f[i]), same ? 0.3 : 0) + place(i) - 0.45;
        E[j][x2] = s + (j ? run : -0.25 * Math.max(0, low.t[i] - p.t0));
        B[j][x2] = j ? arg : -1;
      });
    }
    let x = 0;
    idx.forEach((_, i) => {
      if (E[N2 - 1][i] > E[N2 - 1][x]) x = i;
    });
    const sum = E[N2 - 1][x];
    if (!Number.isFinite(sum) || best && sum <= best.sum) continue;
    const at = [];
    for (let j = N2 - 1; j >= 0; j--) {
      at.unshift([low.t[idx[x]], j % n, low.f[idx[x]][(bassOf(p.toks[j % n]) + k) % 12]]);
      x = B[j][x];
    }
    best = { at: at.map((a) => a.slice(0, 2)), heard: at.filter((a) => a[2] >= 0.5).length / N2, sum };
  }
  return best;
}
function lowHeard(o, low, k = 0) {
  return o.length ? o.filter((x) => low.t.some((t, i) => Math.abs(t - x[0]) <= 0.16 && low.f[i][(bassOf(x[1]) + k) % 12] >= 0.5)).length / o.length : 0;
}
const circles = (o, p) => p.words ? 1 : Math.min(...p.toks.map((_, j) => o.filter((x) => x[2] === j).length));
function lowShift(c, low) {
  const at = (s) => lowHeard(c.filter((x) => x[1]), low, s);
  let k = 0, top = Math.max(at(0) + 0.1, 0.4);
  for (let s = 1; s < 12; s++) {
    const v = at(s);
    if (v > top) {
      top = v;
      k = s;
    }
  }
  return k;
}
function together(low, list) {
  const f = low.f.map((x) => [...x]), by = /* @__PURE__ */ new Map();
  for (const { p, loops } of list) {
    const a = low.t.findIndex((t, i) => t >= p.t0 - 0.69 && low.down[i]), b = low.t.findIndex((t) => t >= p.t1 - 0.69);
    if (a < 0 || b <= a) continue;
    const R = Math.max(1, loops), n = Math.round((b - a) / R);
    for (let r = 0; r < R; r++) {
      const g = by.get(p.si) || by.set(p.si, []).get(p.si);
      g.push({ a: a + r * n, n });
    }
  }
  for (const g of by.values()) for (const x of g) {
    const mates = g.filter((y) => y !== x && Math.abs(y.n - x.n) <= 2);
    if (mates.length) for (let i = -1; i < x.n - 1; i++) {
      const o = mates.map((y) => low.f[y.a + i]).filter(Boolean);
      if (o.length && f[x.a + i]) f[x.a + i] = low.f[x.a + i].map((v, q) => 0.5 * v + 0.5 * o.reduce((s, y) => s + y[q], 0) / o.length);
    }
  }
  return { ...low, f };
}
function lowTimes(rec, passes, low, sungTo = () => null, sure = []) {
  const held = (x) => sure.some((t) => Math.abs(t - x[0]) < 0.02);
  let c = rec.c.map((x) => [...x]);
  const m = rec.m.map((x) => [...x]), k = lowShift(rec.c, low), moves = [];
  const turns = (s) => low.t.some((t, q) => low.beat[q] && Math.abs(t - s) <= 0.1 && Math.max(...low.f[q]) >= 0.5);
  const list = passes.map((p0, i) => {
    let p = p0;
    if (!p.toks.length || p.si < 0) return null;
    const end = i && !p.words && p.p === 0 ? sungTo(p0) : null, room = end == null ? 0 : Math.min(3, p.t0 - end - 0.2);
    if (room > 0.7) {
      const pc2 = (bassOf(p.toks[0]) + k) % 12, s = low.t.findIndex((t, q) => t >= p.t0 - room && t < p.t0 - 0.69 && low.down[q] && low.f[q][pc2] >= 0.5);
      if (s >= 0) p = { ...p, t0: low.t[s] };
    }
    const before = passes[i - 1], mine = (x) => x[0] >= Math.min(p.t0, p0.t0) - 0.69 && x[0] < p.t1 - 0.6 && !(x[0] < p0.t0 - 0.3 && x[2] > 0 && before?.toks[x[2]] === x[1]);
    return { i, p, p0, mine, loops: circles(c.filter((x) => x[1] && mine(x)), p) };
  }).filter(Boolean);
  const sum = together(low, list);
  for (const { i, p, p0, mine, loops } of list) {
    const o = c.filter((x) => x[1] && mine(x)), g = fitLow(p, sum, k, loops), was = lowHeard(o, low, k), full = p.toks.every((_, j) => o.some((x) => x[2] === j));
    const now = g ? lowHeard(g.at.map(([t, j]) => [t, p.toks[j]]), low, k) : 0;
    if (now < 0.75 || o.filter(held).length > o.length / 2 || now < was + 0.15 && full && o.length === g.at.length) {
      const own = fitLow(p, low, k, loops);
      if (own && full && o.length === own.at.length && o.every((x, q) => x[2] === own.at[q][1])) o.forEach((x, q) => {
        const to = own.at[q][0], d = Math.abs(to - x[0]);
        if (held(x) || turns(x[0]) || d < 0.1 || d > 1.3 || lowHeard([x], low, k) || !lowHeard([[to, x[1]]], low, k) || to <= (o[q - 1]?.[0] ?? -1) + 0.3 || to >= (o[q + 1]?.[0] ?? 1e9) - 0.3) return;
        moves.push([i, x[1], x[0], to]);
        x[0] = to;
      });
      continue;
    }
    if (p !== p0) {
      const mk = m.find((x) => Math.abs(x[0] - p0.t0) < 0.01);
      if (mk) mk[0] = p.t0;
    }
    c = [...c.filter((x) => !(x[1] && mine(x))), ...g.at.map(([t, j]) => [t, p.toks[j], j])].sort((a, b) => a[0] - b[0]);
    moves.push([i, Math.round(was * 100), Math.round(now * 100), g.at.map((x) => x[0])]);
  }
  return { c, m, moves };
}
function harmonyLate(c, segs, marks = [], sure = [], hand = []) {
  const out = c.map((x) => [...x]), moves = [], S = (segs || []).filter((s) => pc(s[1]) != null);
  if (S.length < 8) return { c: out, moves };
  const at = (t) => S.findLast((s) => s[0] <= t);
  let k = 0, best = -1;
  for (let d = 0; d < 12; d++) {
    const n = c.filter((x) => x[1] && at(x[0] + 0.3) && pc(at(x[0] + 0.3)[1]) === (pc(x[1]) + d) % 12).length;
    if (n > best) {
      best = n;
      k = d;
    }
  }
  if (best < c.filter((x) => x[1]).length * 0.5) return { c: out, moves };
  const is = (s, x) => pc(s[1]) === (pc(x[1]) + k) % 12, near = (l, t) => (l || []).some((v) => Math.abs(v - t) < 0.03);
  for (let i = 1; i < out.length; i++) {
    const x = out[i], p = out[i - 1];
    if (!x[1] || !p[1] || pc(p[1]) === pc(x[1]) || near(sure, x[0]) || near(hand, x[0])) continue;
    const j = S.findIndex((s) => s[0] > p[0] + 0.5 && s[0] <= x[0] - 0.6);
    if (j < 1 || !is(S[j], x) || !is(S[j - 1], p)) continue;
    if (S.some((s, q) => q > j && s[0] < x[0] + 0.1 && !is(s, x))) continue;
    const m = marks.findLast((t) => t <= x[0] + 0.05);
    if (m != null && S[j][0] < m - 0.25) continue;
    moves.push([x[1], x[0], +S[j][0].toFixed(2)]);
    x[0] = +S[j][0].toFixed(2);
  }
  return { c: out, moves };
}
const sungEnd = (rec) => (p) => {
  const l = (rec.l || []).filter((x) => x[0] < p.t0).sort((a, b) => a[0] - b[0]).at(-1);
  return l && Number.isFinite(l[3]) ? l[0] + l[3] : null;
};
function partsList(rec, map, prints) {
  const used = [...rec.m || [], ...rec.ln || [], ...rec.l || []].map((x) => Number(x[1])).filter((i) => i >= 0);
  return used.every((i) => (map[i] ?? -1) === i) ? prints : rec.s;
}
export {
  bassNotes,
  bassOf,
  firstInPart,
  firstToMark,
  fitLow,
  harmonyLate,
  isSlash,
  keepHandTimes,
  keepSure,
  lowHeard,
  lowShift,
  lowTimes,
  notJustTime,
  oneClock,
  partsList,
  sameButTime,
  snapToBass,
  sungEnd,
  toneTag,
  unpinPedal
};
