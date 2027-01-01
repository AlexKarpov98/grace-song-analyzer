// Аркуш, де акорди записано тактами над рядками («Bb | | F/A | | Gm | | Eb», «A | A-D/A | A | A», «C Dm² |», «… x3»), а не над словами:
// розкладаємо їх по складах, і далі пісня йде звичайними кроками (час — за звуком і кліком, склад — за записом).
import { CH, bare } from './rebuildlib.mjs';
import { syllables } from './syll.mjs';

const ONE = /^[A-H][#b]?(?:m(?!aj)|maj|min|dim|aug|sus|add|no|[0-9+()#b]|°)*(?:\/[A-H][#b]?)?$/;
const REST = /^(?:[-–—.%]|N\.?C\.?)$/i;

/** Такт → [[доля, акорд]…]; null — це не акорди. «A-D/A» — порівну, «A - - D» — рисками долі, «C Dm²» — скільки долей кожному. */
function bar(text, per) {
  const t = text.trim().replace(/[[\]]/g, ' '); if (!t.trim()) return [];
  const parts = t.trim().split(/\s+/).flatMap(x => (ONE.test(x) || REST.test(x) ? [x] : x.split(/[-–—]/).filter(Boolean))), got = [];
  for (const x of parts) {
    const m = /^(.*?)([¹²³⁴])?$/u.exec(x), n = m[2] ? '¹²³⁴'.indexOf(m[2]) + 1 : 0;
    if (REST.test(x)) got.push(['', 0]); else if (ONE.test(m[1])) got.push([m[1], n]); else return null;
  }
  if (got.length === per) return got.map(([x], i) => [i, x]).filter(x => x[1]);
  const real = got.filter(x => x[0]); if (!real.length) return [];
  if (real.some(x => x[1])) { const rest = per - real.reduce((a, x) => a + x[1], 0), free = real.filter(x => !x[1]).length; let at = 0; return real.map(([x, n]) => { const r = [at, x]; at += n || Math.max(1, rest / free); return r; }); }
  return real.map(([x], i) => [(i * per) / real.length, x]);
}

/** Рядок аркуша → такти; null — рядок не з акордів тактами. Останній акорд тримають стільки ж, як попередній: «Bb | | F/A | | Gm | | Eb» — 8 тактів. */
export function readBars(line, per = 4) {
  let s = String(line).trim(), n = 1; const m = /[\s:–-]*[xх×]\s*(\d)\s*$/i.exec(s);
  if (m && s.slice(0, m.index).trim()) { n = +m[1]; s = s.slice(0, m.index); }
  if (!s.includes('|')) return null;
  const open = !/\|\s*$/.test(s); s = s.trim().replace(/^\|/, '').replace(/\|$/, '');
  const bars = s.split('|').map(x => bar(x, per)); if (bars.some(b => !b) || !bars.some(b => b.length)) return null;
  const at = bars.flatMap((b, i) => (b.length ? [i] : [])), hold = at.slice(1).map((x, i) => x - at[i]);
  if (open && hold.length && new Set(hold).size === 1) while (bars.length - at.at(-1) < hold[0]) bars.push([]);
  return Array.from({ length: n }, () => bars).flat();
}

/** Акорди тактами — над складами рядків, під які їх записано. turns — скільки разів коло звучить за частину (з розмітки), 0 — невідомо.
 *  → { lines, at: [[частка частини 0…1, акорд]…] } | null, коли розкладати нічого чи слів замало (тоді сітка читається краще). */
export function spreadBars(lines, per = 4, turns = 0) {
  const blocks = [];
  for (const l of lines) {
    const b = readBars(l, per), last = blocks.at(-1);
    if (b) { if (last && !last.text.length) last.bars.push(...b); else blocks.push({ bars: [...b], text: [] }); } else if (!l.trim()) continue;
    else if (!last || l.match(CH)) return null; else last.text.push(l);
  }
  if (!blocks.length || blocks.some(b => !b.text.length)) return null;
  const out = [], at = []; let base = 0;
  for (const b of blocks) {
    const L = b.text.length, n = blocks.length === 1 && turns ? turns : b.bars.length >= L ? 1 : Math.ceil(L / b.bars.length), all = Array.from({ length: n }, () => b.bars).flat();
    const list = []; all.forEach((x, k) => x.forEach(([t, ch]) => { if (list.at(-1)?.[1] !== ch) list.push([(k + t / per) / all.length, ch]); }));
    const spots = b.text.map(l => [...l.matchAll(/\S+/g)].flatMap(w => (/\p{L}/u.test(w[0]) ? [0, ...syllables(w[0]).slice(1)].map(x => w.index + x) : [])));
    if (spots.some(s => !s.length) || spots.flat().length < 1.5 * list.length) return null;
    const put = b.text.map(() => []);
    for (const [f, ch] of list) { const li = Math.min(L - 1, Math.floor(f * L + 1e-6)), s = spots[li]; put[li].push([s[Math.min(s.length - 1, Math.floor((f * L - li) * s.length + 1e-6))], ch]); }
    b.text.forEach((l, i) => out.push(put[i].reduceRight((a, [x, ch]) => `${a.slice(0, x)}[${ch}]${a.slice(x)}`, l)));
    at.push(...list.map(([f, ch]) => [base + f * all.length, ch])); base += all.length;
  }
  return { lines: out, at: at.map(([x, ch]) => [x / base, ch]), bars: base };
}

/** Увесь текст: частини з акордами тактами → над словами, їхня розмітка — рівно за тактами в кожному проході. barSec — такт, с (0 — невідомо).
 *  → { body, meta, names } — names порожній, коли таких частин немає. */
export function unfoldBars(M, meta, body, barSec = 0) {
  const B = M.parseSong(body), raw = body.split('\n'), per = /^3\//.test(meta.time || '') ? 3 : /^6\//.test(meta.time || '') ? 6 : 4, names = [], got = new Map();
  const tm = meta.timing?.mt && M.timingOf(meta, B, 'mt'), runs = (tm?.runs || []).filter(r => !r.gone && r.t1 != null);
  const heads = raw.flatMap((l, i) => (B.some(s => l.trim() === `[${s.name}]`) ? [i] : [])); if (heads.length !== B.length) return { body, meta, names };
  for (let si = B.length - 1; si >= 0; si--) {
    const a = heads[si] + 1, z = heads[si + 1] ?? raw.length, part = raw.slice(a, z), one = spreadBars(part, per); if (!one) continue;
    const long = runs.filter(r => r.si === si).map(r => (r.t1 - r.t0) / (r.n || 1)).sort((x, y) => x - y), turns = barSec && long.length ? Math.max(1, Math.round(long[long.length >> 1] / barSec / one.bars)) : 0;
    const res = (turns > 1 && spreadBars(part, per, turns)) || one;
    raw.splice(a, z - a, ...res.lines, ...(si < B.length - 1 ? [''] : [])); got.set(si, res.at); names.unshift(B[si].name);
  }
  if (!names.length) return { body, meta, names };
  const m = structuredClone(meta), text = raw.join('\n');
  if (tm) {
    let c = m.timing.mt.c || [];
    for (const r of runs) {
      const at = got.get(r.si); if (!at) continue;
      const n = r.n || 1, len = (r.t1 - r.t0) / n; c = c.filter(x => x[0] < r.t0 - 0.05 || x[0] >= r.t1 - 0.05);
      for (let k = 0; k < n; k++) at.forEach(([f, ch], j) => c.push([+(r.t0 + (k + f) * len).toFixed(2), ch, j]));
    }
    m.timing.mt.c = c.sort((x, y) => x[0] - y[0]);
  }
  return { body: text, meta: m, names };
}
