// node improve.mjs <тека пісні> → <тека>/imp.json { meta, body, log[], skip[] }; у базу не пише.
import fs from 'node:fs';
import { buildModule } from '../../unit.mjs';
import { isSlash } from './soundfit.mjs';
const D = process.argv[2], TIME = process.argv.includes('--time');   // --time: лише час акордів — до слів не підтягуємо, час дає звук (soundfit.mjs)
const M = await buildModule('web/src/music.jsx');
const body0 = fs.readFileSync(D + '/b.txt', 'utf8'), meta = JSON.parse(fs.readFileSync(D + '/m.json', 'utf8'));
let segs = fs.existsSync(D + '/segs.json') ? JSON.parse(fs.readFileSync(D + '/segs.json', 'utf8')) : null;
const log = [], skip = [];
const N = { C: 0, 'C#': 1, Db: 1, D: 2, 'D#': 3, Eb: 3, E: 4, F: 5, 'F#': 6, Gb: 6, G: 7, 'G#': 8, Ab: 8, A: 9, 'A#': 10, Bb: 10, B: 11, H: 11 };
const root = c => { const m = /^([A-H][#b]?)(m(?!aj))?/.exec(c || ''); return m && N[m[1]] != null ? N[m[1]] + (m[2] ? 'm' : '') : null; };
const rootOnly = c => { const m = /^([A-H][#b]?)/.exec(c || ''); return m ? N[m[1]] : null; };
const sameRoot = (a, b) => rootOnly(a) != null && rootOnly(a) === rootOnly(b);
const mt = meta.timing.mt;
let B = M.parseSong(body0);
const toksOf = s => (s?.lines || []).flatMap(l => l.filter(g => g.chord).map(g => g.chord));
const wordless = s => !M.sectionWords(s).length;
// звук у тональності тексту: зсув, за яким назви звуку найкраще збігаються з наявною розміткою
if (segs?.length) {
  let best = 0, bs = -1;
  for (let k = 0; k < 12; k++) {
    let sc = 0;
    for (const x of mt.c || []) { const s = segs.filter(s => Math.abs(s[0] - x[0]) < 0.6); if (s.some(s => (rootOnly(s[1]) + k) % 12 === rootOnly(x[1]))) sc++; }
    if (sc > bs) { bs = sc; best = k; }
  }
  const F = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'];
  if (best) { segs = segs.map(([t, c]) => { const m = /^([A-H][#b]?)(.*)$/.exec(c); return [t, F[(N[m[1]] + best) % 12] + m[2]]; }); log.push(`звук транспоновано на ${best}`); }
  meta.__match = bs / Math.max(1, (mt.c || []).length);
  if (bs < (mt.c || []).length * 0.35) { skip.push(`звук погано збігається з розміткою (${bs} з ${(mt.c || []).length}) — пропускаю виправлення за звуком`); segs = null; }
}
// акорд тексту → номер слова частини й частка слова (як sectionWords)
const chordWord = sec => {
  const res = [], words = [];
  (sec?.lines || []).forEach((segs2, line) => {
    let cur = null;
    for (const g of segs2) {
      const parts = g.text.match(/\S+\s*|\s+/g) || [];
      let first = true;
      if (g.chord && !parts.some(p => /[\p{L}\p{N}]/u.test(p))) res.push(null);
      for (const t of parts) {
        let frac = 0;
        if (cur && !/\s$/.test(cur.text) && /^\S/.test(t)) { frac = cur.text.length; cur.text += t; }
        else { cur = { text: t, line, i: words.length }; words.push(cur); }
        if (first && g.chord && /[\p{L}\p{N}]/u.test(t)) res.push({ wi: cur.i, at: frac });
        first = false;
      }
    }
  });
  const map = []; let n = 0;
  words.forEach((w, i) => { map[i] = w.text.trim() && /[\p{L}\p{N}]/u.test(w.text) ? n++ : -1; });
  return res.map(r => (r ? { w: map[r.wi], frac: r.at / Math.max(1, words[r.wi].text.trim().length) } : null));
};
const name = si => (B[si]?.name || '').split(' (')[0];
const ctx = () => { const tm = M.timingOf(meta, B, 'mt'); return { tm, T: M.chordTrack(meta, tm, B, 'mt'), W: M.wordTrack(meta, tm, B, 'mt') }; };
const passes = (tm, r) => {
  let st = tm.marks.filter(m => !m.end && m.old === r.old && m.t >= r.t0 && (r.t1 == null || m.t < r.t1)).map(m => m.t);
  if (!st.length) st = [r.t0];
  const reps = Math.max(1, Number(r.n) || 1);
  if (r.t1 != null && st.length === 1 && reps > 1) st = Array.from({ length: reps }, (_, i) => r.t0 + (r.t1 - r.t0) * i / reps);
  return st;
};
const prevTail = (tm, k, x) => { const p = tm.runs[k - 1], r = tm.runs[k]; return !!p && !p.gone && x[0] < r.t0 && x[2] > 0 && toksOf(B[p.si])[x[2]] === x[1] && toksOf(B[r.si])[x[2]] !== x[1]; };
const audioBetween = (a, b) => (segs || []).filter(s => s[0] > a && s[0] < b);
// ── 1. Прив'язка до знаків тексту: кожен прохід — вирівняти акорди розмітки з акордами тексту за назвами (DP).
//    Без номера — отримують номер; номер вказує на інший акорд (текст правили) — виправити. Погано сходиться — не чіпаємо.
{
  const { tm } = ctx();
  let pinned = 0, refixed = 0, lost = 0;
  for (const [k, r] of tm.runs.entries()) {
    const toks0 = toksOf(B[r.si]); if (!toks0.length || r.gone) continue;
    const cyc = wordless(B[r.si]);
    const nx = tm.runs[k + 1] && toksOf(B[tm.runs[k + 1].si]);
    const ev = mt.c.filter(x => x[0] >= r.t0 - 0.25 && (r.t1 == null || x[0] < r.t1 - 0.25) && !prevTail(tm, k, x));
    const okIdx = x => Number.isInteger(x[2]) && x[2] < toks0.length && sameRoot(toks0[x[2]], x[1]) && (toks0[x[2]] === x[1] || root(toks0[x[2]]) === root(x[1]));
    const st = passes(tm, r);
    for (let p = 0; p < st.length; p++) {
      const e0 = ev.filter(x => x[0] >= st[p] - 0.25 && (p + 1 >= st.length || x[0] < st[p + 1] - 0.25))
        .filter(x => !(nx && r.t1 != null && x[0] > r.t1 - 1.2 && Number.isInteger(x[2]) && sameRoot(nx[x[2]] || '', x[1]) && !okIdx(x)));
      // Текст не правили — як у нічній роботі 25.12 (перевірено на 134 піснях)
      const edited = e0.some(x => Number.isInteger(x[2]) && !okIdx(x));
      const e = edited ? e0.filter(x => Number.isInteger(x[2]) || toks0.some(t => sameRoot(t, x[1]))) : e0;
      if (!e.length || e.every(okIdx)) continue;
      // частина без слів — акорди по колу
      const reps = cyc ? Math.ceil(e.length / toks0.length) + 1 : 1;
      const toks = Array.from({ length: reps }, () => toks0).flat();
      const n = e.length, m = toks.length, C = Array.from({ length: n + 1 }, () => Array(m + 1).fill(1e9)), P = Array.from({ length: n + 1 }, () => Array(m + 1).fill(0));
      C[0][0] = 0;
      for (let i = 0; i <= n; i++) for (let j = 0; j <= m; j++) {
        const c = C[i][j]; if (c >= 1e9) continue;
        if (i < n && j < m) { const v = c + (toks[j] === e[i][1] || root(toks[j]) === root(e[i][1]) ? 0 : sameRoot(toks[j], e[i][1]) ? 0.4 : 9); if (v < C[i + 1][j + 1]) { C[i + 1][j + 1] = v; P[i + 1][j + 1] = 1; } }
        if (i < n && c + 0.8 < C[i + 1][j]) { C[i + 1][j] = c + 0.8; P[i + 1][j] = 2; }
        // пропуск акорду тексту: усередині — 1, на початку (вокал вступив, а акорд не позначено) — 1, у кінці — безкоштовно
        if (j < m && c + (i === n ? 0 : 1) < C[i][j + 1]) { C[i][j + 1] = c + (i === n ? 0 : 1); P[i][j + 1] = 3; }
      }
      const cost = C[n][m];
      if (cost > 1.5 + 0.2 * n) { if (e.some(x => Number.isInteger(x[2]) && !okIdx(x))) skip.push(`${name(r.si)} ${st[p]}: акорди не сходяться з текстом — не чіпаю`); continue; }
      let i = n, j = m;
      while (i || j) {
        const d = P[i][j];
        if (d === 1) { i--; j--; const x = e[i]; if (sameRoot(toks[j], x[1])) { const jj = j % toks0.length; if (x[2] !== jj) { Number.isInteger(x[2]) ? refixed++ : pinned++; } x[1] = toks[j]; x[2] = jj; } }
        else if (d === 2) { i--; if (Number.isInteger(e[i][2]) && !okIdx(e[i])) { e[i].drop = 1; lost++; } }
        else j--;
      }
    }
  }
  mt.c = mt.c.filter(x => !x.drop).map(x => x.slice(0, 3));
  if (pinned || refixed || lost) log.push(`прив'язано до знаків тексту: ${pinned}${refixed ? `, виправлено номерів після правки тексту: ${refixed}` : ''}${lost ? `, прибрано зайвих: ${lost}` : ''}`);
}
{
  const { tm, T } = ctx();
  const drop = new Set();
  for (const [k, r] of tm.runs.entries()) {
    const toks = toksOf(B[r.si]); if (!toks.length) continue;
    const st = passes(tm, r);
    for (let p = 0; p < st.length; p++) {
      const tail = new Set(mt.c.filter(x => prevTail(tm, k, x)).map(x => x[0]));
      const e = T.filter(e => e.run === k && e.tok >= 0 && !tail.has(e.t) && e.t >= st[p] - 0.25 && (p + 1 >= st.length || e.t < st[p + 1] - 0.25));
      let mx = -1, prev = null;
      let seen = [];
      for (const x of e) {
        const cyc = wordless(B[r.si]);
        if (x.tok < mx - 2) { mx = -1; seen = []; prev = null; }   // знову з початку — новий прохід без своєї мітки
        if (!cyc && x.sure && x.tok < mx && mx - x.tok <= 2 && prev && x.t - prev.t < 2.5 && seen.includes(x.tok)) { drop.add(x.t); log.push(`${name(r.si)} ${x.t}: ${x.name} повертався після наступного акорду — прибрано`); continue; }
        if (prev && prev.tok === x.tok && prev.ch === x.ch && x.t - prev.t < 1.5) { drop.add(x.t); continue; }
        if (!cyc || x.tok > mx) mx = Math.max(mx, x.tok);
        prev = x; seen.push(x.tok);
      }
    }
  }
  if (drop.size) mt.c = mt.c.filter(x => !drop.has(x[0]));
}
// ── 3. Акорд над словом пізніше, ніж співають склад → на склад (лише раніше, і якщо між ними у звуці не звучить інший акорд)
if (!TIME) {
  const { tm, T, W } = ctx();
  let n = 0; const ex = [];
  for (const [k, r] of tm.runs.entries()) {
    const sec = B[r.si], cw = chordWord(sec), ws = W.filter(w => w.run === k && w.exact !== false);
    const evs = T.filter(e => e.run === k && e.ch).sort((a, b) => a.t - b.t);
    evs.forEach((e, i) => {
      const q = e.tok >= 0 ? cw[e.tok] : null; if (!q || q.w < 0) return;
      const w = ws.filter(w => w.w === q.w).sort((a, b) => Math.abs(a.t - e.t) - Math.abs(b.t - e.t))[0]; if (!w) return;
      const t = +(w.t + (w.dur || 0) * q.frac).toFixed(2);
      if (t > e.t - 0.5 || e.t - t > (segs ? 2.5 : 1.5)) return;   // < 0,5 с — затакт, лишаємо
      if (segs && segs.some(s => sameRoot(s[1], e.name || e.ch) && Math.abs(s[0] - e.t) < 0.35)) return;   // час уже за звуком
      if (i && evs[i - 1].t > t - 0.3) return;
      if (segs && audioBetween(t + 0.15, e.t - 0.15).some(s => !sameRoot(s[1], e.name || e.ch) && !sameRoot(s[1], evs[i - 1]?.name || ''))) return;
      if (isSlash(e.name || e.ch)) return;
      const x = mt.c.find(x => Math.abs(x[0] - e.t) < 0.005 && x[1] === e.ch); if (!x) return;
      ex.push(`${name(r.si)} ${e.name} ${e.t}→${t}`); x[0] = t; n++;
    });
  }
  if (n) log.push(`раніше, на склад: ${n} акордів (${ex.slice(0, 6).join('; ')}${ex.length > 6 ? '…' : ''})`);
}
// ── 4. Акорд є в тексті над словом, а в розмітці його немає → час складу (між сусідами за порядком)
if (!TIME) {
  const { tm, T, W } = ctx();
  const add = [];
  for (const [k, r] of tm.runs.entries()) {
    const sec = B[r.si], cw = chordWord(sec), toks = toksOf(sec);
    const have = T.filter(e => e.run === k && e.tok >= 0);
    for (let j = 0; j < toks.length; j++) {
      const q = cw[j]; if (!q || q.w < 0) continue;
      for (const w of W.filter(w => w.run === k && w.exact !== false && w.w === q.w)) {
        const t = +(w.t + (w.dur || 0) * q.frac).toFixed(2);
        if (have.some(e => e.tok === j && Math.abs(e.t - t) < 2.5) || mt.c.some(x => x[2] === j && x[1] === toks[j] && Math.abs(x[0] - t) < 0.8)) continue;
        const prev = have.filter(e => e.t < t).at(-1), next = have.find(e => e.t > t);
        if (prev && prev.tok < j && (!next || next.tok > j || next.tok === 0) && (!next || next.t - t > 0.8) && t - prev.t > 0.8 && !add.some(a => Math.abs(a[0] - t) < 0.8)) add.push([t, toks[j], j, name(r.si)]);
      }
    }
  }
  if (add.length) { mt.c.push(...add.map(x => x.slice(0, 3))); log.push(`додано пропущені акорди тексту: ${add.map(x => `${x[3]} ${x[1]} ${x[0]}`).join('; ')}`); }
}
mt.c.sort((a, b) => a[0] - b[0]);
// ── 5. Частина без слів (програш, інструментал): початок — з першого акорду частини; хвіст попередньої частини лишається їй
if (!TIME) {
  const { tm } = ctx();
  for (const [k, r] of tm.runs.entries()) {
    const sec = B[r.si], toks = toksOf(sec); if (!k || !toks.length || !wordless(sec)) continue;
    const prevToks = toksOf(B[tm.runs[k - 1].si]);
    const inRun = mt.c.filter(x => x[0] >= r.t0 - 0.25 && (r.t1 == null || x[0] < r.t1 - 0.25));
    if (!inRun.length || sameRoot(inRun[0][1], toks[0])) continue;
    const firstOk = inRun.find(x => sameRoot(x[1], toks[0]));
    if (!firstOk || firstOk[0] - r.t0 > 5) continue;
    const tail = inRun.filter(x => x[0] < firstOk[0]);
    if (tail.length !== 1 || !sameRoot(prevToks.at(-1), tail[0][1])) continue;
    const mk = mt.m.find(m => Math.abs(m[0] - r.t0) < 0.01 && m[1] >= 0); if (!mk) continue;
    if ((mt.ln || []).some(l => l[0] > r.t0 && l[0] < firstOk[0] && tm.map?.[l[1]] !== r.si)) continue;
    log.push(`${name(r.si)}: початок ${r.t0}→${firstOk[0]} (до того ще звучить ${tail.map(x => x[1]).join(' ')} попередньої частини)`);
    mk[0] = firstOk[0]; firstOk[2] = 0;
  }
}
// ── 6. Частина зі словами після частини без слів: її перший акорд звучить на сильну долю раніше за вступ співаків → початок частини там
if (!TIME) {
  const { tm } = ctx();
  for (const [k, r] of tm.runs.entries()) {
    if (!k) continue;
    const sec = B[r.si], toks = toksOf(sec), pr = tm.runs[k - 1];
    if (!toks.length || wordless(sec) || !wordless(B[pr.si])) continue;
    const ptoks = toksOf(B[pr.si]);
    const cand = mt.c.filter(x => x[0] > r.t0 - 1.6 && x[0] < r.t0 - 0.3 && x[1] === toks[0]).at(-1);
    if (!cand) continue;
    // програш рівно закінчився: від його початку ціла кількість тактів (за його акордами)
    const pe = mt.c.filter(x => x[0] >= pr.t0 - 0.05 && x[0] < cand[0] - 0.05);
    if (pe.length < 2) continue;
    const bar = (pe.at(-1)[0] - pe[0][0]) / (pe.length - 1), nb = (cand[0] - pe[0][0]) / bar;
    if (Math.abs(nb - Math.round(nb)) > 0.15 || Math.round(nb) % 2 || !ptoks.length) continue;
    const mk = mt.m.find(m => Math.abs(m[0] - r.t0) < 0.01 && m[1] >= 0); if (!mk) continue;
    log.push(`${name(r.si)}: початок ${r.t0}→${cand[0]} (перший ${cand[1]} після ${Math.round(nb)} тактів ${name(pr.si)})`);
    mk[0] = cand[0]; cand[2] = 0;
  }
}
mt.m.sort((a, b) => a[0] - b[0]); mt.c.sort((a, b) => a[0] - b[0]);
// ── 7. Перенесення акорду в тексті: звук точно міняється раніше (0,4–3 с), між ними нічого іншого, у всіх проходах на тому самому слові
let body = body0;
if (!TIME && segs && meta.__match >= 0.5) {
  const { tm, T, W } = ctx();
  const votes = {};
  for (const [k, r] of tm.runs.entries()) {
    const sec = B[r.si], cw = chordWord(sec), words = M.sectionWords(sec), toks = toksOf(sec);
    const ws = W.filter(w => w.run === k && w.exact !== false).sort((a, b) => a.t - b.t);
    for (const e of T.filter(e => e.run === k && e.tok >= 0)) {
      const q = cw[e.tok]; if (!q || q.w < 0) continue;
      if (e.tok > 0 && sameRoot(toks[e.tok - 1], e.name)) continue;
      const w0 = ws.filter(w => w.w === q.w).sort((a, b) => Math.abs(a.t - e.t) - Math.abs(b.t - e.t))[0]; if (!w0) continue;
      const tw = w0.t + (w0.dur || 0) * q.frac;
      const i = segs.findLastIndex(s => sameRoot(s[1], e.name) && root(s[1]) === root(e.name) && s[0] < tw - 0.4 && s[0] > tw - 3); if (i < 0) continue;
      if (i > 0 && sameRoot(segs[i - 1][1], e.name)) continue;
      const s = segs[i];
      if (segs.some(x => x[0] > s[0] && x[0] < tw - 0.2 && !sameRoot(x[1], e.name))) continue;
      const taken = new Set(cw.filter((c, j) => c && j !== e.tok).map(c => c.w));
      const at = ws.filter(w => w.t <= s[0] + 0.1 && words[w.w]?.line === words[q.w].line).at(-1);
      const id = `${r.si}|${e.tok}`;
      (votes[id] ||= []).push(at && at.w < q.w && !taken.has(at.w) && e.t >= s[0] - 0.3 ? { w: at.w, t: s[0] } : { w: -1 });
    }
  }
  const lines = body.split('\n');
  const moves = [];
  for (const [id, v] of Object.entries(votes)) {
    const [si, tok] = id.split('|').map(Number), np = tm.runs.filter(r => r.si === si).length;
    if (v.length !== np || v.some(x => x.w < 0 || x.w !== v[0].w)) continue;
    moves.push({ si, tok, w: v[0].w, t: v.map(x => x.t) });
  }
  const heads = []; lines.forEach((l, i) => { if (/^\s*\[[^\]]*[a-zа-яіїєґ][^\]]*\]\s*$/i.test(l) && !/^\s*\[[A-H]/.test(l.replace(/\s/g, ''))) heads.push(i); });
  for (const mv of moves) {
    const sec = B[mv.si], words = M.sectionWords(sec), toks = toksOf(sec), cw = chordWord(sec);
    const wl = words[mv.w].line, cl = words[cw[mv.tok].w].line;
    if (wl !== cl) continue;
    // рядок тексту частини: шукаємо рядок з тим самим текстом без акордів
    const plain = (sec.lines[wl] || []).map(g => g.text).join('');
    const cands = lines.map((l, i) => [l, i]).filter(([l]) => l.replace(/\[[^\]]*\]/g, '') === plain);
    if (!cands.length) continue;
    // номер знака всередині рядка
    let inLine = 0; for (let L = 0; L < wl; L++) inLine += (sec.lines[L] || []).filter(g => g.chord).length;
    const idxInLine = mv.tok - inLine;
    // слово w у рядку: номер слова від початку рядка
    const wInLine = mv.w - words.findIndex(w => w.line === wl);
    for (const [l, i] of cands) {
      // розібрати рядок на шматки
      const ch = [...l.matchAll(/\[([^\]]+)\]/g)];
      const m = ch[idxInLine]; if (!m) continue;
      const without = l.slice(0, m.index) + l.slice(m.index + m[0].length);
      // позиція слова wInLine у without
      const plainW = without.replace(/\[[^\]]*\]/g, x => '\0'.repeat(x.length));
      let cnt = -1, pos = -1;
      for (const mm of plainW.matchAll(/(^|\s)(?=[^\s\0]|\0+[^\s\0])/g)) { const p = mm.index + mm[1].length; const rest = plainW.slice(p); if (!/^[\0]*[\p{L}\p{N}]/u.test(rest)) continue; cnt++; if (cnt === wInLine) { pos = p; break; } }
      if (pos < 0 || pos > m.index) continue;
      lines[i] = without.slice(0, pos) + m[0] + without.slice(pos);
    }
    // кожне перенесення окремо: слова й порядок акордів мають лишитися ті самі, інакше — повернути рядки
    const Bt = M.parseSong(lines.join('\n')), Wq = s => M.sectionWords(s).map(w => w.text).join(' ');
    if (Bt.length === B.length && Bt.every((s, i) => Wq(s) === Wq(B[i]) && toksOf(s).join() === toksOf(B[i]).join())) mv.ok = 1;
    else { cands.forEach(([l, i]) => { lines[i] = l; }); skip.push(`${name(mv.si)}: ${toks[mv.tok]} перенести не вдалося — лишив`); }
  }
  const nb = lines.join('\n'), B2 = M.parseSong(nb);
  const Wd = s => M.sectionWords(s).map(w => w.text).join(' ');
  if (B2.length === B.length && B2.every((s, i) => Wd(s) === Wd(B[i]) && toksOf(s).join() === toksOf(B[i]).join())) {
    for (const mv of moves.filter(m => m.ok)) {
      const sec = B[mv.si], toks = toksOf(sec), words = M.sectionWords(sec);
      log.push(`текст: ${name(mv.si)} — ${toks[mv.tok]} на «${words[mv.w].text}» (звук ${mv.t.join(', ')})`);
      // час знаків у всіх проходах → зміна у звуці
      const { T: T2 } = ctx();
      for (const t of mv.t) { const e = T2.filter(e => tm.runs[e.run]?.si === mv.si && e.tok === mv.tok).sort((a, b) => Math.abs(a.t - t) - Math.abs(b.t - t))[0]; const x = e && mt.c.find(x => Math.abs(x[0] - e.t) < 0.005 && x[1] === e.ch); if (x && Math.abs(x[0] - t) < 3) x[0] = t; }
    }
    if (nb !== body0) { body = nb; B = B2; }
  } else if (moves.some(m => m.ok)) { if (process.env.DBG) { const Wd2 = s => M.sectionWords(s).map(w => w.text).join(' '); B2.forEach((s, i) => { if (Wd2(s) !== Wd2(B[i]) || toksOf(s).join() !== toksOf(B[i]).join()) console.log('DIFF', s.name, '|', toksOf(s).join(' '), '|', toksOf(B[i]).join(' ')); }); console.log(B2.length, B.length); } skip.push('перенесення в тексті не вдалося перевірити — текст не змінено');
  }
}
mt.c.sort((a, b) => a[0] - b[0]);
mt.s = M.sheetPrints(B);
const { T } = ctx();
const m0 = JSON.parse(fs.readFileSync(D + '/m.json', 'utf8'));
const T0 = M.chordTrack(m0, M.timingOf(m0, M.parseSong(body0), 'mt'), M.parseSong(body0), 'mt');
log.push(`на знаку ${T0.filter(e => e.sure).length}/${T0.filter(e => e.ch).length} → ${T.filter(e => e.sure).length}/${T.filter(e => e.ch).length}`);
const changed = JSON.stringify(m0.timing.mt.c) !== JSON.stringify(mt.c) || JSON.stringify(m0.timing.mt.m) !== JSON.stringify(mt.m) || body !== body0;
fs.writeFileSync(D + '/imp.json', JSON.stringify({ changed, meta, body, log, skip }));
console.log(D.split('/').pop(), changed ? 'ЗМІНИ' : '—', '\n  ' + [...log, ...skip.map(s => '! ' + s)].join('\n  '));
