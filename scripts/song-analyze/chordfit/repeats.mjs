//   missingPasses — прохід частини, який на записі співають, а в розмітці його немає: мітка й рядки;
//   headLoops     — акорди записано лише над першим рядком, а грають їх колом усю частину: рівне коло за звуком.
import { toksOf } from './rebuildlib.mjs';

const nk = s => String(s).toLowerCase().replace(/[^\p{L}]/gu, '');
const same = (a, b) => a === b || (a.length > 3 && b.length > 3 && a.slice(0, 4) === b.slice(0, 4));
const med = a => [...a].sort((x, y) => x - y)[a.length >> 1];
const r2 = x => +x.toFixed(2);

/** Де в heard ([{t, k}]) звучить рядок з ключами K: ≥ 60% слів по порядку → [секунда першого слова] */
export function lineAt(heard, K) {
  const at = [];
  heard.forEach((h, i) => {
    if (!same(h.k, K[0]) || (at.length && h.t - at.at(-1) < 2)) return;
    let j = i, n = 1;
    for (const k of K.slice(1)) { let z = j + 1; while (z < heard.length && z < j + 4 && !same(heard[z].k, k)) z++; if (z < heard.length && z < j + 4) { n++; j = z; } }
    if (n / K.length >= 0.6 && n >= Math.min(2, K.length) && heard[j].t - h.t < 12) at.push(h.t);
  });
  return at;
}

/**
 * Пропущені проходи. words — слова запису [[сек, кінець, слово]…] у часі треків. Прохід додаємо, лише коли: чути перший рядок і щонайменше
 * половину решти рядків на своїх місцях; на екрані в цей час цієї частини немає; місця до сусідніх проходів — як триває прохід (≥ 0,75).
 * → { add: [{ si, t, rows: [[сек, рядок]] }] }
 */
export function missingPasses(M, meta, B, words) {
  const tm = M.timingOf(meta, B, 'mt'), mt = meta.timing.mt; if (!tm || !words.length) return { add: [] };
  const W = M.wordTrack(meta, tm, B, 'mt'), key = e => nk(M.sectionWords(B[tm.runs[e.run].si])[e.w]?.text || '');
  const raw = words.map(w => ({ t: w[0], k: nk(w[2]) })).filter(w => w.k.length > 2);
  const shown = W.map(e => ({ ...e, k: key(e) })).filter(e => e.k.length > 2);
  const df = []; for (const h of raw) { const c = shown.filter(e => same(e.k, h.k) && Math.abs(e.t - h.t) < 4).map(e => e.t - h.t).sort((a, b) => Math.abs(a) - Math.abs(b)); if (c.length) df.push(c[0]); }
  if (df.length < 10) return { add: [] };
  const off = med(df), heard = raw.map(h => ({ t: h.t + off, k: h.k })), add = [];
  const secs = [...new Set(tm.runs.filter(r => !r.gone && r.si >= 0).map(r => r.si))];
  for (const si of secs) {
    const ws = M.sectionWords(B[si]), lines = [...new Set(ws.map(w => w.line))].map((line, li) => ({ line, li, w0: ws.findIndex(w => w.line === line), K: ws.filter(w => w.line === line).map(w => nk(w.text)).filter(k => k.length > 2) })).filter(l => l.K.length);
    if (!lines.length || lines.reduce((a, l) => a + l.K.length, 0) < 3) continue;
    // Показані проходи: перше слово кожного рядка
    const runs = tm.runs.map((r, k) => ({ ...r, k })).filter(r => !r.gone && r.si === si && r.t1 != null), ps = [];
    for (const r of runs) {
      let p = null;
      for (const e of W.filter(e => e.run === r.k).sort((a, b) => a.t - b.t)) {
        const l = lines.find(l => l.w0 === e.w); if (!l) continue;
        if (!p || p.at.has(l.line) || [...p.at.keys()].some(x => x > l.line)) ps.push(p = { r, at: new Map() });
        p.at.set(l.line, e.t);
      }
    }
    const full = ps.filter(p => p.at.size === lines.length); if (!full.length) continue;
    const gap = lines.map(l => med(full.map(p => p.at.get(l.line) - p.at.get(lines[0].line))));
    // Скільки триває прохід: найкоротша відстань між сусідніми початками чи частина з одним проходом
    const st = full.map(p => p.at.get(lines[0].line)), ds = [];
    for (const r of runs) { const x = st.filter(t => t >= r.t0 - 0.5 && t < r.t1); x.forEach((t, i) => ds.push((x[i + 1] ?? r.t1) - t)); }
    const D = Math.min(...ds.filter(d => d > gap.at(-1) + 0.8)); if (!Number.isFinite(D)) continue;
    const occ = lines.map(l => lineAt(heard, l.K));
    for (const r of runs) for (const o of occ[0]) {
      if (o < r.t0 - 0.5 || o > r.t1 - 0.5 * D) continue;
      const hit = lines.filter((l, i) => !i || occ[i].some(t => Math.abs(t - o - gap[i]) < 2)).length;
      if (hit < Math.max(1, Math.ceil(lines.length / 2 + 0.01)) || (lines.length === 1 && lines[0].K.length < 3)) continue;
      const starts = [...st, ...runs.flatMap(x => tm.marks.filter(m => !m.end && m.old === x.old).map(m => m.t)), ...add.filter(a => a.si === si).map(a => a.t)];
      const prev = Math.max(...starts.filter(t => t >= r.t0 - 0.5 && t <= o + 0.2 * D)), next = Math.min(r.t1, ...starts.filter(t => t > o + 0.2 * D));
      const n = Math.max(1, Math.round((o - prev) / D)), grid = prev + n * D, t = Math.abs(grid - o) < Math.min(1.8, 0.25 * D) ? grid : o;
      const near = W.filter(e => e.run === r.k && e.t > t - 0.2 && e.t < t + 0.65 * D);   // цей прохід уже показано, хай і не весь
      if (near.length) continue;
      // Мітка проходу вже є, лише рядків у ньому немає — тоді самі рядки
      const mk = tm.marks.find(m => !m.end && m.old === r.old && Math.abs(m.t - o) < Math.min(2.5, 0.3 * D));
      const t1 = mk ? mk.t : t, nx = mk ? Math.min(r.t1, ...starts.filter(x => x > mk.t + 0.2 * D)) : next;
      if (mk ? mt.ln?.some(x => x[1] === si && Math.abs(x[0] - mk.t) < 0.5) || add.some(a => a.si === si && Math.abs(a.t - mk.t) < 1) : t - prev < 0.75 * D || next - t < 0.75 * D) continue;
      add.push({ si, t: r2(t1), marked: !!mk, rows: lines.map((l, i) => [r2(t1 + gap[i]), l.li]).filter(x => x[0] < nx - 0.4) });
    }
  }
  return { add: add.sort((a, b) => a.t - b.t), off: r2(off) };
}

/** Додати проходи в розмітку: мітка частини й початки рядків (номери — як у розмітці, до перерахунку під новий текст: лише коли текст той самий). */
export function withPasses(mt, add) {
  const sort = a => a.sort((x, y) => x[0] - y[0]);
  return { ...mt, m: sort([...mt.m, ...add.filter(a => !a.marked).map(a => [a.t, a.si])]), ln: sort([...(mt.ln || []), ...add.flatMap(a => a.rows.map(([t, li]) => [t, a.si, li]))]) };
}

const PC = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11, H: 11 };
const pc = x => { const m = /^([A-H])([#b]?)/.exec(x || ''); return m ? (PC[m[1]] + (m[2] === '#' ? 1 : m[2] === 'b' ? 11 : 0)) % 12 : -1; };
const bassOf = ch => pc(/\/([A-H][#b]?)/.exec(ch)?.[1] || ch);

/** Частина, де акорди — лише над початком (менше половини рядків зі словами), тобто це коло на всю частину. */
export function isHead(sec) {
  const L = (sec?.lines || []).filter(l => l.some(g => /\p{L}/u.test(g.text || '')));
  const last = L.findLastIndex(l => l.some(g => g.chord));
  return L.length >= 2 && last >= 0 && last + 1 <= L.length / 2 && toksOf(sec).length >= 2 && !(sec.lines || []).some(l => l.some(g => g.chord) && !L.includes(l));
}

/** Рівне коло: акорд — кожні step с від t0 + d. Частка часу, коли збігається зі звуком. units — [[сек, корінь, бас]] */
const fitLoop = (U, toks, t0, d, step) => { let ok = 0; for (const [t, r, b] of U) { const i = Math.floor((t - t0 - d + 0.03) / step), x = toks[((i % toks.length) + toks.length) % toks.length]; if ((r >= 0 && x[0] === r) || (b >= 0 && x[1] === b)) ok++; } return U.length ? ok / U.length : 0; };
const perms = a => (a.length < 2 ? [a] : a.flatMap((x, i) => perms([...a.slice(0, i), ...a.slice(i + 1)]).map(p => [x, ...p])));

/**
 * Кола для частин isHead: passes — chordHints, units і beat — з rebuild.json. Крок — ½, 1 чи 2 такти, один на всі проходи частини.
 * Беремо, лише коли чути ≥ 65% часу, на 5–10% краще за будь-який інший порядок тих самих акордів і краще за old(si) — частку, що збігається
 * зараз; lit(si) — скільки акордів частини світиться зараз.
 * → Map(si → { step, now, chance, passes: Map(номер проходу → [[сек, акорд №]]) })
 */
export function headLoops(B, passes, units, beat, old = () => 0, lit = () => 0, beats = 4) {
  const res = new Map();
  for (const si of new Set(passes.map(p => p.si))) {
    if (si < 0 || !isHead(B[si])) continue;
    const names = toksOf(B[si]), toks = names.map(x => [pc(x), bassOf(x)]), P = passes.map((p, k) => ({ ...p, k })).filter(p => p.si === si);
    if (names.length > 8 || new Set(toks.map(String)).size < 2) continue;
    const Us = P.map(p => units.filter(([t, r, b]) => t >= p.t0 && t < p.t1 && (r >= 0 || b >= 0))), N = Us.reduce((a, u) => a + u.length, 0); if (!N) continue;
    const run = (tk, step) => { let s = 0; const ds = P.map((p, i) => { let best = [-1, 0]; for (let d = -0.4; d <= 0.61; d += 0.05) { const v = fitLoop(Us[i], tk, p.t0, d, step) - 0.03 * Math.abs(d); if (v > best[0]) best = [v, d]; } s += fitLoop(Us[i], tk, p.t0, best[1], step) * Us[i].length; return best[1]; }); return { v: s / N, ds, step }; };
    const best = [0.5, 1, 2].map(k => run(toks, beat * beats * k)).sort((a, b) => b.v - a.v)[0];
    const id = String(toks), seen = new Set([id]); let chance = 0;
    for (const p of toks.length <= 5 ? perms(toks) : [[...toks].reverse(), ...toks.map((_, i) => [...toks.slice(i), ...toks.slice(0, i)])]) { if (seen.has(String(p))) continue; seen.add(String(p)); chance = Math.max(chance, run(p, best.step).v); }
    // Зараз світиться менше ніж 85% змін кола — частка часу обманює (один акорд стоїть, поки грають чотири): тоді досить не гірше
    const need = P.reduce((a, p) => a + (p.t1 - p.t0) / best.step, 0), few = lit(si) < 0.85 * need;
    if (best.v < 0.65 || best.v < chance + (best.v < 0.75 ? 0.1 : 0.05) || best.v < old(si) + (few ? -0.02 : 0.05)) continue;
    const out = new Map();
    P.forEach((p, i) => { const L = []; for (let j = 0, t = p.t0 + best.ds[i]; t < p.t1 - 0.25 * best.step; j++, t += best.step) L.push([r2(j ? t : Math.max(t, p.p ? p.t0 - 0.04 : p.t0 - 0.2)), j % names.length]); out.set(p.k, L); });
    res.set(si, { step: best.step, now: best.v, chance, passes: out });
  }
  return res;
}

/** Кола — в mt.c: акорди цих проходів замінюємо, решту лишаємо. */
export function withLoops(mt, B, passes, loops) {
  let c = mt.c || [];
  for (const [si, L] of loops) for (const [k, list] of L.passes) {
    const p = passes[k]; c = c.filter(x => x[0] < p.t0 - 0.25 || x[0] >= p.t1 - (p.last ? 0.25 : 0.05));
    c = [...c, ...list.map(([t, j]) => [t, toksOf(B[si])[j], j])];
  }
  return { ...mt, c: c.sort((a, b) => a[0] - b[0]) };
}
