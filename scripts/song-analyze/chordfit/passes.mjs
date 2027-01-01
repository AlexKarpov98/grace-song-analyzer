// all/<id> → passes.json: проходи частин з акордами тексту, межами й наявними часами акордів (для chordalign.py)
import fs from 'node:fs';
import { buildModule } from '../../unit.mjs';
const D = process.argv[2], M = await buildModule('web/src/music.jsx');
const B = M.parseSong(fs.readFileSync(D + '/b.txt', 'utf8')), meta = JSON.parse(fs.readFileSync(D + '/m.json', 'utf8'));
const tm = M.timingOf(meta, B, 'mt'), T = M.chordTrack(meta, tm, B, 'mt');
const toksOf = s => (s?.lines || []).flatMap(l => l.filter(g => g.chord).map(g => g.chord));
const out = [];
tm.runs.forEach((r, k) => {
  if (r.gone || !B[r.si]) return;
  const toks = toksOf(B[r.si]);
  let st = tm.marks.filter(m => !m.end && m.old === r.old && m.t >= r.t0 && (r.t1 == null || m.t < r.t1)).map(m => m.t);
  if (!st.length) st = [r.t0];
  const reps = Math.max(1, Number(r.n) || 1);
  if (r.t1 != null && st.length === 1 && reps > 1) st = Array.from({ length: reps }, (_, i) => r.t0 + (r.t1 - r.t0) * i / reps);
  st.forEach((t0, p) => {
    const t1 = p + 1 < st.length ? st[p + 1] : r.t1 ?? t0 + 20;
    const have = T.filter(e => e.run === k && e.tok >= 0 && e.t >= t0 - 0.3 && e.t < t1 - 0.25).map(e => [e.t, e.tok, e.sure ? 1 : 0]);
    out.push({ run: k, si: r.si, p, t0, t1, toks, have, words: M.sectionWords(B[r.si]).length });
  });
});
fs.writeFileSync(D + '/passes.json', JSON.stringify({ bpm: Number(meta.bpm) || 0, key: meta.key || '', ts: meta.ts || meta.time || '', passes: out }));
console.log(out.length, 'проходів');
