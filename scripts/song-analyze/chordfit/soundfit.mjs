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
  c.forEach((x, i) => {
    if (!x[1]) return;
    const t = x[0], p = (bassOf(x[1]) + k) % 12, lo = Math.max(t - 1.6, (out[i - 1]?.[0] ?? -9) + 0.2), hi = Math.min(t + 1.6, (start[i + 1] ?? 1e9) - 0.2);
    const near = notes.map((n, j) => ({ n, was: notes[j - 1] })).filter(({ n, was }) => n[2] === p && n[1] - n[0] >= 0.25 && !(was && was[2] === p) && n[0] >= lo && n[0] <= hi).sort((a, b) => Math.abs(a.n[0] - t) - Math.abs(b.n[0] - t))[0];
    if (!near) return;
    seen++;
    const at0 = near.n[0], d = at0 - t;
    if (Math.abs(d) <= 0.15) {
      ok++;
      return;
    }
    if (Math.abs(d) > 0.45 && !isSlash(x[1]) && !guessed.some((g) => Math.abs(g - t) < 0.06)) return;
    if (d > 0 ? share(t, at0, p) > 0.25 : share(at0, t, p) < 0.6) return;
    if (share(at0, Math.min(at0 + 0.8, start[i + 1] ?? 1e9), p) < 0.6) return;
    out[i][0] = Math.round(at0 * 100) / 100;
    moves.push([x[1], t, out[i][0]]);
  });
  return { c: out, moves, ok, seen };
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
function sameButTime(was, now) {
  const J = JSON.stringify, id = (x) => `${x[1]}|${x[2] ?? ""}`, left = /* @__PURE__ */ new Map();
  for (const x of was.c || []) left.set(x[1], (left.get(x[1]) || 0) + 1);
  const marks = new Set((was.c || []).filter((x) => Number.isInteger(x[2])).map(id));
  return J(was.m) === J(now.m) && J(was.ln || []) === J(now.ln || []) && (now.c || []).every((x) => {
    const n = left.get(x[1]) || 0;
    left.set(x[1], n - 1);
    return n > 0 && (!Number.isInteger(x[2]) || marks.has(id(x)) || (was.c || []).some((y) => y[1] === x[1] && !Number.isInteger(y[2])));
  });
}
function oneClock(tracks) {
  const dur = (x) => Number(x[3]) || 0, near = (a, b) => Math.abs(dur(a) - dur(b)) <= 1;
  const known = tracks.filter(dur), size = (x) => known.filter((y) => near(x, y) && y[1] === x[1]).length;
  const top = [...known].sort((a, b) => size(b) - size(a))[0];
  if (!top || !Number(top[1]) || size(top) < 4) return tracks;
  return tracks.filter((x) => !dur(x) || Number(x[1]) || dur(top) - dur(x) <= 2 && dur(x) - dur(top) <= 2);
}
export {
  bassNotes,
  bassOf,
  isSlash,
  keepSure,
  oneClock,
  sameButTime,
  snapToBass,
  unpinPedal
};
