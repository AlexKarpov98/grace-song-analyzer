import { chordHints } from '../../../shared/chordRetime.js';
import { bassNotes, bassOf as noteOf } from './soundfit.mjs';
export { toksOf, chordWords, chordHints } from '../../../shared/chordRetime.js';

const PC = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11, H: 11 };
const pc = x => { const m = /^([A-H])([#b]?)/.exec(x || ''); return m ? (PC[m[1]] + (m[2] === '#' ? 1 : m[2] === 'b' ? 11 : 0)) % 12 : -1; };
const rootOf = ch => pc(ch), bassOf = ch => { const m = /\/([A-H][#b]?)/.exec(ch || ''); return m ? pc(m[1]) : pc(ch); };

export function chordsByOrder(M, meta, B, key = 'mt') {
  const toks = si => (B[si]?.lines || []).flatMap(l => l.filter(g => g.chord).map(g => g.chord)), c = meta.timing[key].c.map(x => [...x]);
  let n = 0;
  for (const r of M.timingOf(meta, B, key)?.runs || []) {
    if (r.was == null || r.gone) continue;
    const was = toks(r.was), now = toks(r.si); if (was.length !== now.length) continue;
    for (const x of c) if (x[0] >= r.t0 - 0.05 && (r.t1 == null || x[0] < r.t1 - 0.05) && Number.isInteger(x[2]) && was[x[2]] === x[1] && now[x[2]] !== x[1]) { x[1] = now[x[2]]; n++; }
  }
  return { c, n };
}

/**
 * Суддя: яку частку часу світиться той акорд, що звучить (корінь акорду чи нота басу збігаються). Рахує однаково стару й нову розмітку.
 * evs — chordTrack (лише знаки тексту), passes — chordHints, units — [[t, корінь, бас]] з rebuild.py. → [{ n, ok }] за проходами
 */
export function judge(evs, passes, units) {
  const lit = evs.filter(e => e.tok >= 0).sort((a, b) => a.t - b.t), res = passes.map(() => ({ n: 0, ok: 0 }));
  passes.forEach((p, k) => {
    if (!p.toks.length) return;
    const mine = lit.filter(e => e.run === p.run);
    for (const [t, r, b] of units) {
      if (t < p.t0 || t >= p.t1 || (r < 0 && b < 0)) continue;
      const e = mine.findLast(x => x.t <= t + 0.03 && x.t >= p.t0 - 0.6);
      res[k].n++;
      if (e && ((r >= 0 && rootOf(e.name) === r) || (b >= 0 && bassOf(e.name) === b))) res[k].ok++;
    }
  });
  return res;
}
export const share = rs => { const n = rs.reduce((a, r) => a + r.n, 0); return n ? rs.reduce((a, r) => a + r.ok, 0) / n : 0; };

/**
 * Нова mt.c (і межі частин) з часу, який дав rebuild.py. keep(k) — прохід лишити зі старими акордами (там стара розмітка краща).
 * Акорд, що звучить за межею частини: межу посуваємо до нього, якщо наступні слова ще не почались; інакше — на саму межу чи пропускаємо.
 */
export function assemble(mt, H, R, evs, keep = () => false) {
  const m = mt.m.map(x => [...x]), ln = (mt.ln || []).map(x => [...x]), c = [];
  const P = H.passes, lost = [];
  P.forEach((p, k) => {
    const old = () => evs.filter(e => e.run === p.run && e.t >= p.t0 - 0.25 && (p.last ? e.t < p.t1 - 0.05 : e.t < p.t1)).map(e => (e.tok >= 0 ? [e.t, e.name, e.tok] : [e.t, e.ch]));
    if (!p.toks.length) { if (p.si >= 0) c.push(...(mt.c || []).filter(x => x[0] >= p.t0 && x[0] < p.t1 - 0.05).map(x => x.slice(0, 2))); return; }
    if (keep(k)) { c.push(...old()); return; }
    for (const [t, j] of R.passes[k]) {
      let x = t;
      if (p.p === 0 && x < p.t0 - 0.2) { if (p.t0 - x > 0.6) { lost.push([t, j]); continue; } x = p.t0 - 0.2; }
      if (p.last && x >= p.t1 - 0.05) {
        const nx = P[k + 1], lim = nx?.first ?? p.t1 + 0.6, to = +(x + 0.1).toFixed(2);
        const next0 = nx && !keep(k + 1) ? R.passes[k + 1]?.[0]?.[0] ?? Infinity : -Infinity;   // перший акорд наступної частини має лишитись у ній
        if (nx && to <= lim - 0.2 && to - 0.2 <= next0 && to - p.t1 < 1.5) {
          const mk = m.find(q => Math.abs(q[0] - p.t1) < 0.01); if (mk) mk[0] = to;
          for (const l of ln) if (Math.abs(l[0] - p.t1) < 0.06) l[0] = to;
        } else if (x - p.t1 <= 0.35) x = p.t1 - 0.06; else { lost.push([t, j]); continue; }
      }
      c.push([+x.toFixed(2), p.toks[j], j]);
    }
  });
  c.sort((a, b) => a[0] - b[0]);
  return { ...mt, m, c: c.filter((x, i) => i === c.length - 1 || c[i + 1][0] - x[0] >= 0.1), ...(mt.ln ? { ln } : {}), lost };
}

/**
 * Час акордів за тактами (ongrid.py): береться, коли світиться помітно більше того, що звучить. Рядки й слова лишаються на своєму часі;
 * кінець пісні — той самий. null — лишити, як було.
 */
export function onGrid(mt, G) {
  // hit — share of changes with a new bass note right on them, [before, after, how many]: decides when both timings light the sounding chord equally often
  const bass = G?.hit?.[2] >= 8 && G.hit[1] >= G.hit[0] + 0.15 && G.now >= G.was - 0.02, worse = G?.hit?.[2] >= 8 && G.hit[1] < G.hit[0] - 0.15;
  if (!G?.c?.length || !(bass || G.now >= G.was + 0.04 && !worse) || G.now < 0.6) return null;
  const end = mt.m.at(-1)?.[1] === -1 ? mt.m.at(-1) : null, last = G.m.at(-1)[0];
  if (G.m.some((x, i) => i && x[0] <= G.m[i - 1][0]) || end && end[0] <= last) return null;
  return { c: G.c, m: [...G.m, ...(end ? [end] : [])] };
}

const HEAD = /^\s*\[([^\]]+)\]\s*$/;
export const CH = /\[[A-H][#b]?[^\]\s]*\]/g;
const SUNG = l => /\p{L}/u.test(l.replace(CH, '')) && !/\|/.test(l);
/** Акорди рядком тактів над словами («| [D] [G] | [D] |») → ті самі акорди в самих рядках, рівно по словах: точне місце знайде ongrid.py.
 *  Рядок тактів без акордів («| | |») над словами — зайвий. Самі такти без слів (програш) — null. */
export function inline(lines) {
  if (lines.every(SUNG)) return lines;
  if (!lines.some(SUNG) || lines.some(l => l.trim() && !SUNG(l) && /\p{L}/u.test(l.replace(CH, '')))) return null;
  const out = []; let wait = [], group = [];
  const flush = () => {
    const at = group.flatMap(k => [...out[k].matchAll(/\S+/g)].map(m => [k, m.index])), put = wait.map((c, i) => [c, at[Math.floor(i * at.length / wait.length)]]);
    for (const [c, [k, x]] of put.reverse()) out[k] = out[k].slice(0, x) + c + out[k].slice(x);
    wait = []; group = [];
  };
  for (const l of lines) {
    if (SUNG(l)) { group.push(out.length); out.push(l.trim()); continue; }
    if (wait.length && group.length) flush(); else group = [];
    wait.push(...(l.match(CH) || []));
  }
  if (wait.length && !group.length) return null;   // акорди після останнього рядка — не над словами
  if (wait.length) flush();
  return out;
}
/** Рядок заголовка кожної частини тексту; текст до першого заголовка («Автор: …») — теж частина, її заголовок — рядок −1. Не зійшлось — []. */
export function headLines(body, names) {
  const raw = body.split('\n'), head = l => HEAD.exec(l)?.[1].trim(), at = []; let i = 0;
  const top = raw.findIndex(l => l.trim()); if (names.length > 1 && top >= 0 && !HEAD.test(raw[top]) && raw.some(l => head(l) === names[1])) { at.push(-1); i = 1; }
  raw.forEach((l, k) => { if (i < names.length && head(l) === names[i]) { at.push(k); i++; } });
  return i === names.length ? at : [];
}
/** Рядки частин тексту для ongrid.py: [{ from, n, lines }] — частини без слів не чіпаємо; n — скільки рядків було в тексті. */
export function sungLines(body, names) {
  const raw = body.split('\n'), at = headLines(body, names);
  return at.map((a, k) => {
    const ls = raw.slice(a + 1, at[k + 1] ?? raw.length); if (a < 0) return null;
    while (ls.length && !ls.at(-1).trim()) ls.pop();
    const n = ls.length, lines = n ? inline(ls) : null;
    return lines?.length ? { from: a + 1, n, lines } : null;
  });
}
export const bare = l => l.replace(CH, '').replace(/ +/g, ' ').trim();
/** Коли в проході звучить перший акорд частини: мітка часто стоїть на першому слові, а воно буває й до акорду, і після. */
export const firstChord = (c, t0) => c.filter(x => x[2] === 0 && x[1] && Math.abs(x[0] - t0) < 2.6).sort((a, b) => Math.abs(a[0] - t0) - Math.abs(b[0] - t0))[0]?.[0];
/** Слова, яких немає в часі: прохід без них на екрані не світиться (пропущений повтор, текст дописали після розмітки). passes — { si, t0, t1, words, at }:
 *  at — перший акорд проходу. Час беремо з повних проходів тієї самої частини: відступ від спільних слів, а немає жодного — від першого акорду.
 *  → { wa, add: [[№ проходу, скільки додано]], miss: [[№ проходу, скільки бракує й досі]] } */
export function fillWords(wa, passes) {
  const mid = a => [...a].sort((x, y) => x - y)[a.length >> 1], add = [], miss = [], more = [];
  const near = (w, p) => Math.max(p.t0 - w[0], w[0] - p.t1, 0);
  const own = passes.map(() => new Map());
  for (const w of wa) { let b = -1; passes.forEach((p, k) => { if (p.si === w[1] && near(w, p) < 2.5 && (b < 0 || near(w, p) < near(w, passes[b]))) b = k; }); if (b >= 0 && !own[b].has(w[2])) own[b].set(w[2], w); }
  passes.forEach((p, k) => {
    const lack = Array.from({ length: p.words || 0 }, (_, i) => i).filter(i => !own[k].has(i)); if (!lack.length) return;
    const full = passes.map((_, q) => q).filter(q => q !== k && passes[q].si === p.si && own[q].size === p.words), got = [];
    for (const i of lack) {
      const ts = full.map(q => { const d = [...own[k]].map(([j, w]) => w[0] - own[q].get(j)[0]); return own[q].get(i)[0] + (d.length ? mid(d) : p.at - passes[q].at); }).filter(Number.isFinite);
      if (ts.length) got.push([+mid(ts).toFixed(2), p.si, i, full.length ? own[full[0]].get(i)[3] : 0.3]);
    }
    // порядок слів мусить лишитись, інакше проходи співають по-різному — не вгадуємо
    const all = [...own[k].values(), ...got].sort((a, b) => a[2] - b[2]), fine = all.every((w, i) => !i || w[0] > all[i - 1][0]);
    if (got.length && fine) { more.push(...got); add.push([k, got.length]); } else miss.push([k, lack.length]);
  });
  return { wa: more.length ? [...wa, ...more].sort((a, b) => a[0] - b[0]) : wa, add, miss };
}
/** Ті самі рядки з акордами на нових місцях. */
export function putLines(body, secs, text) {
  const raw = body.split('\n');
  for (const [si, ls] of Object.entries(text || {}).sort((a, b) => b[0] - a[0])) if (secs[si]?.lines.length === ls.length) raw.splice(secs[si].from, secs[si].n ?? ls.length, ...ls);
  return raw.join('\n');
}
/** Програш чи вступ без акордів у тексті → рядки тактів, які чути в доріжках. names — частини по порядку, text — { № частини: рядки }. */
export function putBare(body, names, text) {
  const raw = body.split('\n'), at = headLines(body, names); if (!at.length) return body;
  for (const [si, ls] of Object.entries(text || {}).sort((a, b) => b[0] - a[0])) {
    const a = at[si] + 1, b = at[+si + 1] ?? raw.length, own = raw.slice(a, b);
    if (own.some(l => /[\p{L}\p{N}]/u.test(l))) continue;
    raw.splice(a, b - a, ...ls, ...(b < raw.length ? [''] : []));
  }
  return raw.join('\n');
}

/** Частини з новими рядками цілком (акорди зі звуку): { № частини: рядки }; порожні рядки між частинами лишаються. */
export function putEar(body, names, text) {
  const raw = body.split('\n'), at = headLines(body, names); if (!at.length) return body;
  for (const [si, ls] of Object.entries(text || {}).sort((a, b) => b[0] - a[0])) {
    const a = at[si] + 1; let b = at[+si + 1] ?? raw.length;
    while (b > a && !raw[b - 1].trim()) b--;
    raw.splice(a, b - a, ...ls, ...(b === a && at[+si + 1] === a ? [''] : []));
  }
  return raw.join('\n');
}

/** Перебудова пісні й порівняння з наявною розміткою; у кожному проході лишається те, що краще. R — rebuild.json. */
export function rebuildSong(M, meta, B, R, H = chordHints(M, meta, B)) {
  const mt = meta.timing.mt, track = x => { const m = { ...meta, timing: { ...meta.timing, mt: x } }; return M.chordTrack(m, M.timingOf(m, B, 'mt'), B, 'mt'); };
  const T = track(mt), a = judge(T, H.passes, R.units), sh = x => (x.n ? x.ok / x.n : 0);
  const make = keep => { const { lost, ...x } = assemble(mt, H, R, T, keep), t = track(x); return { mt: x, lost, t, b: judge(t, H.passes, R.units) }; };
  let g = make(() => false);
  const kept = new Set(H.passes.map((p, k) => (sh(g.b[k]) < sh(a[k]) - 0.03 ? k : -1)).filter(k => k >= 0));
  if (kept.size) g = make(k => kept.has(k));
  const sure = t => t.filter(e => e.sure).length;
  const res = { mt: g.mt, old: share(a), now: share(g.b), sure0: sure(T), sure1: sure(g.t), kept: kept.size, lost: g.lost.length, moved: g.mt.m.filter((x, i) => x[0] !== mt.m[i][0]).length,
    words: overWords(T, H.passes).n, over0: overWords(T, H.passes).share, over1: overWords(g.t, H.passes).share, fit: R.fit ?? 1, chance: R.chance ?? 0 };
  return { ...res, better: isBetter(res) };
}
const gapsOf = c => c.slice(1).map((x, i) => x[0] - c[i][0]);
const uneven = c => { const g = gapsOf(c), m = g.reduce((a, x) => a + x, 0) / g.length; return g.length ? Math.sqrt(g.reduce((a, x) => a + (x - m) ** 2, 0) / g.length) / m : 0; };
export function rebuildPlain(M, meta, B, R, H = chordHints(M, meta, B)) {
  const mt = meta.timing.mt, track = c => { const m = { ...meta, timing: { ...meta.timing, mt: { ...mt, c } } }; return M.chordTrack(m, M.timingOf(m, B, 'mt'), B, 'mt'); };
  const T = track(mt.c), a = judge(T, H.passes, R.units), sh = x => (x.n ? x.ok / x.n : 0), moves = [];
  const lit = (t, p) => new Set(t.filter(e => e.sure && e.run === p.run && e.t >= p.t0 - 0.3 && e.t < p.t1).map(e => e.tok)).size;
  let c = mt.c;
  H.passes.forEach((p, k) => {
    if (p.words || !p.toks.length || !R.passes[k]?.length) return;
    const got = assemble({ ...mt, c }, H, R, T, i => i !== k).c.filter(x => x[0] >= p.t0 - 0.25 && x[0] < p.t1 - 0.05 && x[2] != null);
    const next = [...c.filter(x => x[0] < p.t0 - 0.25 || x[0] >= p.t1 - 0.05), ...got].sort((x, y) => x[0] - y[0]);
    const t = track(next), was = sh(a[k]), now = sh(judge(t, H.passes, R.units)[k]), n0 = lit(T, p), n1 = lit(t, p);
    const old = c.filter(x => x[0] >= p.t0 - 0.25 && x[0] < p.t1 - 0.05), all = old.length >= p.toks.length;   // бракувало акордів — порівнювати ритм нема з чим
    if (gapsOf(got).some(g => g < 1.5 * (R.beat || 0.5)) || (all && uneven(got) > uneven(old) + 0.03) || uneven(got) > 0.45) return;
    if (now < 0.8 || n1 < n0 || !(now >= was + 0.04 || (now >= was - 0.005 && n1 > n0))) return;
    c = next; moves.push([k, was, now, n0, n1]);
  });
  return { c, moves };
}
export function rebuildSung(M, meta, B, R, frames, hop, H = chordHints(M, meta, B)) {
  const notes = bassNotes(frames, hop).filter(n => n[1] - n[0] >= 0.25), moves = [], c = meta.timing.mt.c.map(x => [...x]);
  if (notes.length < 8) return { c, moves };
  const on = (t, p, d = 0.25) => notes.filter(n => n[2] === p && Math.abs(n[0] - t) <= d).sort((a, b) => Math.abs(a[0] - t) - Math.abs(b[0] - t))[0];
  const all = H.passes.flatMap((p, k) => (R.passes[k] || []).map(([t, j]) => [t, noteOf(p.toks[j])]));
  let sh = 0, top = -1;   // тон треків може бути іншим, ніж тон тексту
  for (let s = 0; s < 12; s++) { const n = all.filter(([t, p]) => p != null && on(t, (p + s) % 12)).length; if (n > top) { top = n; sh = s; } }
  H.passes.forEach((p, k) => {
    const n = p.toks.length, r = R.passes[k] || [];
    if (!p.words || n < 3 || r.length !== n || r.some((x, i) => x[1] !== i)) return;
    const mine = c.map((x, i) => i).filter(i => c[i][0] >= p.t0 - 0.7 && c[i][0] < p.t1 - 0.05);
    while (mine.length && c[mine[0]][0] < p.t0 && c[mine[0]][2] !== 0) mine.shift();   // хвіст попередньої частини
    if (mine.length === n + 1 && c[mine[n]][2] === 0) mine.pop();   // перший акорд наступної, що вступив до її мітки
    if (mine.length !== n || mine.some((i, j) => c[i][2] !== j || c[i][1] !== p.toks[j])) return;
    const note = p.toks.map(x => (noteOf(x) + sh) % 12), held = note.map((x, j) => j > 0 && note[j - 1] === x), old = mine.map(i => c[i][0]);
    const now = r.map(([t], j) => {
      if (Math.abs(t - old[j]) <= 0.25 || (!held[j] && on(old[j], note[j]))) return old[j];
      const a = held[j] ? null : on(t, note[j], 0.6);
      return +Math.max(a && Math.abs(a[0] - t) > 0.15 ? a[0] : t, p.t0 - (p.p ? 0.2 : 0.65)).toFixed(2);
    });
    const hits = ts => ts.filter((t, j) => !held[j] && on(t, note[j])).length, own = held.filter(x => !x).length, h0 = hits(old), h1 = hits(now);
    if (h1 <= h0 || ((h1 < own || meta.ok) && (h1 < h0 + 2 || h1 < 0.8 * own))) return;
    if (now.some((t, j) => t !== old[j] && !(held[j] ? notes.some(q => q[2] === note[j] && q[0] <= t + 0.1 && q[1] > t + 0.1) : on(t, note[j])))) return;
    const lo = c[mine[0] - 1]?.[0] ?? -1, hi = c[mine.at(-1) + 1]?.[0] ?? Infinity;
    if (now.some((t, j) => t - (j ? now[j - 1] : lo) < 0.3) || hi - now.at(-1) < 0.3 || now.at(-1) >= p.t1 - 0.05) return;
    mine.forEach((i, j) => { if (now[j] !== old[j]) { moves.push([k, p.toks[j], old[j], now[j]]); c[i][0] = now[j]; } });
  });
  return { c, moves };
}
export function fillLoops(B, mt, passes, units) {
  let c = mt.c; const moves = [], med = a => [...a].sort((x, y) => x - y)[a.length >> 1];
  passes.forEach((p, k) => {
    const T = p.toks, N = T.length; if (p.words || N < 2) return;
    let n = 1; while (n < N && !((N % n === 0 || (N % n === 1 && N > 2 * n)) && T.every((x, i) => N - i <= N % n || x === T[i % n]))) n++;
    if (n > 8 || new Set(T.map(noteOf)).size < 2) return;
    const cyc = T.slice(0, n), reps = Math.floor(N / n), tail = N % n, inP = x => x[0] >= p.t0 - 0.25 && x[0] < p.t1 - 0.05, W = [];
    const all = c.filter(x => x[1]);
    for (let i = 0; i + n < all.length; i++) if (all.slice(i, i + n).every((x, j) => x[1] === cyc[j]) && all[i + n][1] === cyc[0]) W.push(all.slice(i, i + n + 1).map(x => x[0] - all[i][0]));
    if (W.length < 3) return;
    const L = med(W.map(w => w[n])), even = W.filter(w => Math.abs(w[n] - L) <= 0.03 * L); if (even.length < 3 || even.length < W.length / 2) return;
    const off = cyc.map((_, j) => med(even.map(w => w[j]))), step = Math.max(...off.map((x, j) => (off[j + 1] ?? L) - x));
    const old = c.filter(inP), at = [p.t0, ...old.map(x => x[0]), p.t1], gaps = at.slice(1).map((x, i) => x - at[i]), hole = Math.max(...gaps), h0 = at[gaps.indexOf(hole)];
    if (hole < Math.max(1.8 * step, 6) || p.t1 - p.t0 < 1.5 * L) return;
    const U = units.filter(([t, r, b]) => t >= p.t0 && t < p.t1 && (r >= 0 || b >= 0)); if (U.length < 16) return;
    const hit = (ch, r, b) => !!ch && (r === rootOf(ch) || b === noteOf(ch));
    const fit = (d, rot = 0, V = U) => { let ok = 0; for (const [t, r, b] of V) { const x = (((t + 0.03 - d) % L) + L) % L; let j = n - 1; while (j && off[j] > x) j--; if (hit(cyc[(j + rot) % n], r, b)) ok++; } return V.length ? ok / V.length : 0; };
    let best = [-1, 0]; for (let d = p.t0 - L / 2; d < p.t0 + L / 2; d += 0.05) { const v = fit(d) - 0.004 * Math.abs(d - p.t0); if (v > best[0]) best = [v, d]; }
    const lit = V => (V.length ? V.filter(([t, r, b]) => hit(old.findLast(x => x[0] <= t + 0.03)?.[1], r, b)).length / V.length : 0);
    const now = fit(best[1]), was = lit(U), stuck = U.filter(x => x[0] >= h0 && x[0] < h0 + hole), V = stuck.filter(x => !lit([x]));
    const other = Math.max(...cyc.map((_, r) => (r ? fit(best[1], r) : 0)));
    // Частка часу тут обманює: тоніка тягнеться під усіма акордами (77 → 79%). Тож дивимось у саму діру: чи чути там інші акорди й чи саме ті, що за колом
    if (now < 0.7 || now < was || now < other + 0.1 || V.length < 0.2 * stuck.length || fit(best[1], 0, V) < 0.75) return;
    // Частина починається з початку кола (мітка буває на такт пізніше) — інакше це не те коло
    if (Math.abs(best[1] - p.t0) > Math.max(1.3, 0.12 * L)) return;
    // Звук дає початок кола з похибкою до 0,2 с — точніше його кажуть акорди, які вже стоять на своїх місцях
    const near = old.flatMap(x => off.map((o, j) => (cyc[j] === x[1] ? x[0] - best[1] - o - Math.round((x[0] - best[1] - o) / L) * L : 9)).filter(v => Math.abs(v) <= 0.4));
    if (near.length >= 3) best[1] += med(near);
    const K = Math.max(1, Math.round((p.t1 - best[1]) / L)), rows = [], put = (t, i) => { const x = +Math.max(t, p.t0).toFixed(2); if (x < p.t1 - 0.05) rows.push([x, T[i], i]); };
    for (let q = 0; q < K; q++) { const r = tail && q === K - 1 ? reps - 1 : q % reps; off.forEach((o, j) => put(best[1] + q * L + o, r * n + j)); }
    if (tail) put(Math.min(best[1] + K * L, p.t1 - 0.1), N - 1);
    c = [...c.filter(x => !inP(x)), ...rows].sort((a, b) => a[0] - b[0]); moves.push([k, was, now, K]);
  });
  return { c, moves };
}
/** Частка акордів у межах 0,6 с від співаного слова, над яким вони стоять (незалежний свідок: слова виміряно з вокалу). */
export function overWords(evs, passes) {
  let n = 0, ok = 0;
  for (const p of passes) p.toks.forEach((_, j) => { const h = p.hint[j]; if (h == null) return; n++; if (evs.some(e => e.run === p.run && e.tok === j && Math.abs(e.t - h) <= 0.6)) ok++; });
  return { n, share: n ? ok / n : 0 };
}
/**
 * Записувати? Лише коли згодні два свідки. Звук: ≥ 75% (затверджені на слух пісні — 80–94%) і помітний виграш. Другий: де слова виміряно —
 * акорди не з'їхали зі своїх слів (і порядок не гірший за переставлений); де ні — справжній порядок акордів помітно кращий за переставлений (чужі акорди теж набирають 70–80%);
 * де досі майже нічого не світилось — досить меншої переваги.
 */
export const isBetter = x => x.now >= 0.75 && x.sure1 >= x.sure0 && (x.now >= x.old + 0.04 || (x.now >= x.old - 0.005 && x.sure1 >= x.sure0 * 1.25))
  && (x.words >= 15 ? x.over1 >= x.over0 - 0.07 && x.fit >= x.chance : x.fit >= x.chance + (x.old < 0.2 ? 0.05 : 0.1));

/** «Gm Cm Eb B F»: у пісні з бемолями B — німецьке сі-бемоль, а не сі (H ніхто не пише, бо його там немає). names — акорди пісні → чи читати B як Bb */
export function flatB(names) {
  const r = new Set(names.map(x => (/^([A-H][#b]?)(m(?!aj))?/.exec(x) || []).slice(1, 3).map(y => y || '').join('')).filter(Boolean));
  if (!r.has('B') || names.some(x => /H|#|Bb|Bm(?!aj)/.test(x)) || ['E', 'A', 'Em'].some(x => r.has(x))) return false;
  return r.has('F') && ['Eb', 'Gm', 'Cm'].some(x => r.has(x));
}
export const toFlatB = ch => ch.replace(/(^|\/)B(?![b#])/g, '$1Bb');

/** Номер акорду, якого в частині під його міткою немає (лишився від сусідньої), — геть: акорд світиться за назвою. n — скільки акордів у кожній частині */
export const ownNo = (c, m, n) => c.map(x => {
  if (x[2] == null) return x;
  const k = m.findLastIndex(y => y[0] <= x[0] + 0.05), si = m[Math.max(0, k)]?.[1];
  return si >= 0 && x[2] >= n[si] ? x.slice(0, 2) : x;
});
