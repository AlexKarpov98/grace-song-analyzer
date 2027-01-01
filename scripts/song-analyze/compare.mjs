// Точність аналізатора проти відомої розмітки: акорди — частка часу, де збігся корінь і лад (як порівнює застосунок: Gm7 = Gm, E/G# = E),
// частини — скільки міток знайдено в межах ±tol с. node compare.mjs <наша timing.json> <еталон timing.json> [--from с --to с]
import fs from 'fs';
const NOTE = { C: 0, 'C#': 1, Db: 1, D: 2, 'D#': 3, Eb: 3, E: 4, F: 5, 'F#': 6, Gb: 6, G: 7, 'G#': 8, Ab: 8, A: 9, 'A#': 10, Bb: 10, B: 11, H: 11 };
export function base(ch) {
  const m = /^([A-H][#b]?)(m(?!aj))?/.exec(String(ch || '').trim());
  if (!m) return '';
  return `${NOTE[m[1]]}${m[2] ? 'm' : ''}`;
}
export function chordScore(got, ref, a = 0, b = Infinity, root = false) {
  const at = (list, t) => { let v = ''; for (const [s, c] of list) { if (s > t) break; v = c; } return v; };
  let n = 0, ok = 0;
  const end = Math.min(b, ref.length ? ref[ref.length - 1][0] : 0);
  for (let t = a; t < end; t += 0.1) {
    const r = base(at(ref, t)); if (!r) continue;
    n++;
    const g = base(at(got, t));
    if (root ? g.replace('m', '') === r.replace('m', '') : g === r) ok++;
  }
  return n ? ok / n : 0;
}
export function markScore(got, ref, tol = 2) {
  const g = got.filter(m => m[1] >= 0).map(m => m[0]), r = ref.filter(m => m[1] >= 0).map(m => m[0]);
  const hit = r.filter(t => g.some(x => Math.abs(x - t) <= tol)).length;
  return { found: hit, of: r.length, extra: g.filter(x => !r.some(t => Math.abs(x - t) <= tol)).length };
}
if (process.argv[1]?.endsWith('compare.mjs')) {
  const [a, b] = process.argv.slice(2).map(f => JSON.parse(fs.readFileSync(f, 'utf8')));
  const g = a.c || a, r = b.c || b;
  const pct = x => `${Math.round(x * 1000) / 10}%`;
  console.log('акорди (корінь і лад):', pct(chordScore(g, r)), '· лише корінь:', pct(chordScore(g, r, 0, Infinity, true)));
  if (a.m && b.m) console.log('частини ±2 с:', JSON.stringify(markScore(a.m, b.m)));
}
