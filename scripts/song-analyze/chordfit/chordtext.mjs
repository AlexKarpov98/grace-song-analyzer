// Пропозиції: перенести акорд у тексті (усі проходи частини згодні, зміна впевнена) і додати акорд, якого немає в тексті (≥ 1 такту,
// ясно чути, усі проходи згодні). → prop.json { moves, adds, body, c, log }. Нічого не пише в базу.
import fs from 'node:fs';
import { buildModule } from '../../unit.mjs';
import { LET, syllables, sylOf, snapStart } from './syll.mjs';
const D = process.argv[2];
const M = await buildModule('web/src/music.jsx');
const body0 = fs.readFileSync(D + '/b.txt', 'utf8'), meta = JSON.parse(fs.readFileSync(D + '/m.json', 'utf8'));
const P = JSON.parse(fs.readFileSync(D + '/passes.json', 'utf8')).passes, A = JSON.parse(fs.readFileSync(D + '/align.json', 'utf8'));
const B = M.parseSong(body0), tm = M.timingOf(meta, B, 'mt'), W = M.wordTrack(meta, tm, B, 'mt');
const BEAT = 60 / (A.bpm || 90);
const CONF = Number(process.env.CONF || 1.0), OWN = Number(process.env.OWN || 0.6);
const log = [];
const NT = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'], PCS = { C: 0, 'C#': 1, Db: 1, D: 2, 'D#': 3, Eb: 3, E: 4, F: 5, 'F#': 6, Gb: 6, G: 7, 'G#': 8, Ab: 8, A: 9, 'A#': 10, Bb: 10, B: 11 };
const rootPc = c => { const m = /^([A-H][#b]?)/.exec(c || ''); return m ? PCS[m[1]] : null; };
const bassPc = c => { const m = /\/([A-H][#b]?)/.exec(c || ''); return m ? PCS[m[1]] : rootPc(c); };
// назва з тональності треків → тональність тексту; знаки — як у тексті пісні (бемолі чи дієзи)
const flats = /b/.test(body0.replace(/\[[^\]]*\]/g, m => m).match(/\[[A-H][#b]?/g)?.join('') || '');
const back = ch => { const m = /^([A-H][#b]?)(.*)$/.exec(ch); const pc = (PCS[m[1]] - (A.shift || 0) + 120) % 12; const sh = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']; return (flats ? NT[pc] : sh[pc]) + m[2]; };
const toksOf = s => (s?.lines || []).flatMap(l => l.filter(g => g.chord).map(g => g.chord));

// ── слова частини з місцями акордів: для кожного слова — початки складів (номер літери), для кожного акорду — слово й літера
function layout(sec) {
  const words = [], chords = [];
  (sec.lines || []).forEach((segs, line) => {
    let cur = null;
    for (const g of segs) {
      const parts = g.text.match(/\S+\s*|\s+/g) || [];
      let first = true, placed = false;
      for (const t of parts) {
        let at = 0;
        if (cur && !/\s$/.test(cur.raw) && /^\S/.test(t)) { at = cur.raw.length; cur.raw += t; }
        else { cur = { raw: t, line }; words.push(cur); }
        if (first && g.chord && LET.test(t)) { chords.push({ ch: g.chord, w: words.length - 1, at, line }); placed = true; }
        first = false;
      }
      if (g.chord && !placed) chords.push({ ch: g.chord, w: -1, line, after: words.length - 1 });
    }
  });
  const map = []; let n = 0;
  words.forEach((w, i) => { map[i] = w.raw.trim() && /[\p{L}\p{N}]/u.test(w.raw) ? n++ : -1; });
  const list = words.map((w, i) => ({ ...w, k: map[i], text: w.raw.trim() })).filter(w => w.k >= 0);
  for (const w of list) w.syl = syllables(w.text);
  return { words: list, chords: chords.map(c => ({ ...c, w: c.w >= 0 ? map[c.w] : -1 })) };
}
// час складу в проході: від початку слова за часткою літер
const sylTime = (wt, w, s) => wt.t + (wt.dur || 0) * (w.syl[s] / Math.max(1, w.text.length));

// ── 1. для кожної впевненої зміни — склад, що співається в мить зміни
const votes = {};   // `${si}|${tok}` → [{w, s, tc, cur}]
for (const a of A.passes) {
  if (!a.chords) continue;
  const ps = P[a.k], r = tm.runs[ps.run], sec = B[ps.si]; if (!r || !sec) continue;
  const L = layout(sec);
  const ws = W.filter(w => w.run === ps.run && w.exact !== false && w.t >= ps.t0 - 0.5 && w.t < ps.t1 + 0.5).sort((x, y) => x.t - y.t);
  if (!ws.length) continue;
  // усі склади проходу в часі
  const S = [];
  for (const wt of ws) { const w = L.words[wt.w]; if (!w) continue; w.syl.forEach((_, s) => S.push({ w: wt.w, s, t: sylTime(wt, w, s), end: wt.t + (wt.dur || 0) })); }
  S.sort((x, y) => x.t - y.t);
  const cs = a.chords.filter(c => c.t != null).sort((x, y) => x.t - y.t);
  for (const c of a.chords) {
    if (c.t == null) continue;
    const id = `${ps.si}|${c.tok}`;
    const nextT = cs.find(x => x.t > c.t + 0.01)?.t ?? Infinity, prevT = [...cs].reverse().find(x => x.t < c.t - 0.01)?.t ?? -Infinity;
    const cur = L.chords[c.tok]; if (!cur) continue;
    const sure = c.conf >= CONF && c.own >= OWN;
    let tgt = null;
    if (sure) {
      const tc = c.t;
      const i = S.findLastIndex(x => x.t <= tc + 0.12);
      const nx = S[i + 1];
      if (i >= 0 && (tc <= S[i].end + 0.25 || (nx && nx.t - tc > 0.6))) {
        // співають S[i] (або тягнуть його); якщо наступний склад от-от (≤ 0,25 с) — він
        tgt = nx && nx.t - tc <= 0.25 && nx.t > S[i].t + 0.15 ? nx : S[i];
        if (tc > S[i].end + 0.25 && !(nx && nx.t - tc <= 0.25)) tgt = null;   // пауза між словами
      } else if (nx && nx.t - tc <= 0.5) tgt = nx;   // акорд перед вступом голосу — на перший склад
    }
    // де акорд стоїть зараз — час того складу в цьому проході
    const cw = cur.w >= 0 ? ws.filter(x => x.w === cur.w).sort((x, y) => Math.abs(x.t - c.t) - Math.abs(y.t - c.t))[0] : null;
    const curT = cw ? sylTime(cw, L.words[cur.w], sylOf(L.words[cur.w], cur.at)) : null;
    (votes[id] ||= []).push({ sure: sure && nextT - c.t >= 0.6 && c.t - prevT >= 0.6, conf: c.conf, own: c.own, w: tgt?.w ?? null, s: tgt?.s ?? null, tc: c.t, curT, line: tgt ? L.words[tgt.w].line : null });
  }
}

// ── 2. переносимо лише одностайне: усі проходи впевнені й показують той самий склад, що відрізняється від нинішнього
let lines = body0.split('\n');
const moves = [];
const W2 = s => M.sectionWords(s).map(w => w.text).join(' ');
const sylKeys = sec => { const L = layout(sec); return L.chords.filter(c => c.w >= 0).map(c => `${c.w}:${sylOf(L.words[c.w], c.at)}`); };
const dups = sec => { const k = sylKeys(sec); return k.length - new Set(k).size; };
const dup0 = B.map(dups);
const same = (Bt) => Bt.length === B.length && Bt.every((s, i) => W2(s) === W2(B[i]) && toksOf(s).join() === toksOf(B[i]).join() && dups(s) <= dup0[i]);
// рядки тексту частини → номери рядків файлу (перша частина з такою назвою)
function sectionLines(si) {
  const heads = []; lines.forEach((l, i) => { const m = /^\s*\[([^\]]+)\]\s*$/.exec(l); if (m && !/^[A-H][#b]?(m|maj|min|sus|dim|aug|add|\d|[#b+])*(\/[A-H][#b]?)?$/.test(m[1].trim())) heads.push({ i, name: m[1].trim() }); });
  const nm = B[si].name; const occ = B.slice(0, si).filter(s => s.name === nm).length;
  const h = heads.filter(x => x.name === nm)[occ]; if (!h) return null;
  const nextH = heads.find(x => x.i > h.i);
  const out = []; for (let i = h.i + 1; i < (nextH ? nextH.i : lines.length); i++) if (lines[i].trim()) out.push(i);
  return out;
}
if (process.env.DIAG) for (const [id, v] of Object.entries(votes)) { const [si, tok] = id.split('|').map(Number); const L = layout(B[si]); const c = L.chords[tok]; if (!new RegExp(process.env.DIAG).test(B[si].name)) continue; console.log(B[si].name.split(' (')[0], '#' + tok, c.ch, 'на «' + (L.words[c.w]?.text ?? 'кінець') + '»', v.map(x => `${x.tc.toFixed(2)} conf ${x.conf} own ${x.own} → «${x.w != null ? L.words[x.w].text + '/' + (x.s + 1) : '-'}» зараз ${x.curT?.toFixed(2)}`).join(' | ')); }
for (const [id, v] of Object.entries(votes)) {
  const [si, tok] = id.split('|').map(Number);
  const np = P.filter(p => p.si === si).length;
  if (v.length < np || !v.every(x => x.sure && x.w != null) || !v.every(x => x.w === v[0].w && x.s === v[0].s)) continue;
  const sec = B[si], L = layout(sec), cur = L.chords[tok];
  const tw = L.words[v[0].w];
  if (cur.w < 0) continue;                       // акорд після слів (програш у кінці рядка) — так задумано
  if (cur.w === v[0].w) continue;                // усередині слова час складу лише приблизний — не чіпаємо
  if (!v.every(x => x.curT != null && Math.abs(x.tc - x.curT) >= 0.45)) continue;   // зараз уже близько — лишаємо
  if (np < 2 && !(v[0].conf >= 2 && v[0].own >= 0.75)) continue;   // один прохід — лише дуже певне
  if (tw.line !== cur.line) continue;   // лише в межах рядка
  // сусідні акорди лишаються по обидва боки
  const prev = L.chords[tok - 1], next = L.chords[tok + 1];
  const pos = (c) => (c.w < 0 ? c.after + 0.99 : c.w + (c.at / 100));
  const np_ = v[0].w + tw.syl[v[0].s] / 100;
  if (prev && prev.line === cur.line && pos(prev) >= np_) continue;
  if (next && next.line === cur.line && pos(next) <= np_) continue;
  const dbg = m => { if (process.env.WHY) console.log('відсів', B[si].name, tok, cur.ch, m); };
  const fl = sectionLines(si); if (!fl) { dbg('немає рядків частини'); continue; }
  // рядок файлу з тим самим текстом без акордів
  const plain = (sec.lines[cur.line] || []).map(g => g.text).join('');
  const li = fl.find(i => lines[i].replace(/\[[^\]]*\]/g, '') === plain); if (li == null) { dbg('рядок не знайдено: ' + plain); continue; }
  let inLine = 0; for (let x = 0; x < tok; x++) if (L.chords[x].line === cur.line) inLine++;
  const src = lines[li], ms = [...src.matchAll(/\[([^\]]+)\]/g)], m = ms[inLine]; if (!m) continue;
  const without = src.slice(0, m.index) + src.slice(m.index + m[0].length);
  // позиція складу: k-те слово рядка + літера складу
  const wInLine = v[0].w - L.words.findIndex(w => w.line === cur.line);
  const plainW = without.replace(/\[[^\]]*\]/g, x => '\0'.repeat(x.length));
  let p0 = -1;
  const re = /[^\s\0]+/g; let mm;
  // слова рядка — як у sectionWords: шматки без пробілів з літерами
  const chunks = []; while ((mm = re.exec(plainW.replace(/\0/g, ' ')))) chunks.push(mm);
  // склеювання: \0 усередині слова (акорд посеред слова) — у plainW слово розбите; збираємо за відсутністю пробілу
  const realWords = []; { let i = 0; while (i < plainW.length) { while (i < plainW.length && (plainW[i] === ' ' || plainW[i] === '\t')) i++; if (i >= plainW.length) break; const st = i; let letters = []; while (i < plainW.length && plainW[i] !== ' ' && plainW[i] !== '\t') { if (plainW[i] !== '\0') letters.push(i); i++; } const txt = letters.map(j => plainW[j]).join(''); if (/[\p{L}\p{N}]/u.test(txt)) realWords.push({ st, letters, txt }); } }
  const rw = realWords[wInLine]; if (!rw || rw.txt !== tw.text) { dbg('слово не те: ' + rw?.txt + ' / ' + tw.text); continue; }
  p0 = rw.letters[tw.syl[v[0].s]]; if (p0 == null) continue;
  const nl = without.slice(0, p0) + m[0] + without.slice(p0);
  const keep = lines[li]; lines[li] = nl;
  if (!same(M.parseSong(lines.join('\n')))) { lines[li] = keep; dbg('перевірка не пройшла: ' + nl); continue; }
  moves.push({ si, tok, ch: cur.ch, from: L.words[cur.w]?.text ?? '(кінець рядка)', to: tw.text, syl: v[0].s, tc: v.map(x => +x.tc.toFixed(2)), line: li });
}
const snaps = [];
for (let si = 0; si < B.length; si++) {
  const sec = M.parseSong(lines.join('\n'))[si]; if (!sec) continue;
  const L = layout(sec), fl = sectionLines(si); if (!fl) continue;
  L.chords.forEach((c, tok) => {
    if (c.w < 0 || !c.at) return;
    const w = L.words[c.w], st = snapStart(w.text, c.at);
    if (st == null) return;
    const pr = L.chords[tok - 1];
    if (pr && pr.w === c.w && pr.at >= st) return;   // попередній акорд у тому самому складі — не злипаємо
    // позиція в рядку файлу: той самий підхід, що й для перенесення
    const plain = (sec.lines[c.line] || []).map(g => g.text).join('');
    // той самий рядок може повторюватись у частині — беремо k-й однаковий
    const k = (sec.lines || []).slice(0, c.line).filter(l => l.map(g => g.text).join('') === plain).length;
    const li = fl.filter(i => lines[i].replace(/\[[^\]]*\]/g, '') === plain)[k]; if (li == null) return;
    let inLine = 0; for (let x = 0; x < tok; x++) if (L.chords[x].line === c.line) inLine++;
    const src = lines[li], ms = [...src.matchAll(/\[([^\]]+)\]/g)], m = ms[inLine]; if (!m) return;
    // літери перед акордом у цьому слові: зсуваємо маркер ліворуч на (c.at − st) літер
    let need = c.at - st, p = m.index;
    while (need > 0 && p > 0) { p--; if (src[p] === ']') { while (p > 0 && src[p] !== '[') p--; continue; } if (/[\p{L}\p{N}'’ʼ\-]/u.test(src[p])) need--; else break; }
    if (need) return;
    const without = src.slice(0, m.index) + src.slice(m.index + m[0].length);
    const nl = without.slice(0, p) + m[0] + without.slice(p);
    const keep = lines[li]; lines[li] = nl;
    if (!same(M.parseSong(lines.join('\n')))) { lines[li] = keep; return; }
    snaps.push({ si, ch: c.ch, from: keep.trim(), to: nl.trim() });
  });
}
// ── 3. додати акорд: у всіх проходах частини на тому самому місці ясно звучить акорд, якого в тексті немає
const adds = [];
{
  const bySi = {};
  for (const a of A.passes) for (const x of a.adds || []) { const ps = P[a.k]; (bySi[ps.si] ||= []).push({ ...x, p: a.k, rel: x.t - ps.t0 }); }
  for (const [si, list] of Object.entries(bySi)) {
    const np = P.filter(p => p.si === +si).length;
    // групи: той самий акорд, після того самого знака, у межах ½ долі за часом від початку проходу
    if (M.sectionWords(B[+si]).length) continue;   // лише програші, вступи, кінцівки (без слів)
    const tk = toksOf(B[+si]);
    for (const x of list) {
      if (x.margin < 3) continue;
      x.ch = back(x.ch);
      const cur = tk[x.after], nxt = tk[(x.after + 1) % tk.length];
      if (rootPc(x.ch) === rootPc(cur) || rootPc(x.ch) === bassPc(cur) || rootPc(x.ch) === rootPc(nxt)) continue;
      const g = list.filter(y => y.ch === x.ch && y.after === x.after && Math.abs(y.rel - x.rel) < BEAT * 0.75 && y.margin >= 1.5);
      if (new Set(g.map(y => y.p)).size < np || np < 1) continue;
      if (adds.some(a => a.si === +si && a.after === x.after && a.ch === x.ch)) continue;
      adds.push({ si: +si, after: x.after, ch: x.ch, t: g.map(y => +y.t.toFixed(2)), len: Math.min(...g.map(y => y.len)), margin: Math.min(...g.map(y => y.margin)) });
    }
  }
}
const ctimes = [];
for (const a of A.passes) for (const c of a.chords || []) {
  if (c.t == null || !(c.conf >= 1.5 && c.own >= 0.75)) continue;
  const ps = P[a.k], h = ps.have.filter(x => x[1] === c.tok).sort((x, y) => Math.abs(x[0] - c.t) - Math.abs(y[0] - c.t))[0];
  if (!h || h[0] - c.t < 0.5 || h[0] - c.t > 3) continue;
  ctimes.push({ si: ps.si, tok: c.tok, from: h[0], to: +c.t.toFixed(2) });
}
for (const m of moves) log.push(`перенести: ${B[m.si].name.split(' (')[0]} — ${m.ch} з «${m.from}» на «${m.to}» (склад ${m.syl + 1}; зміна ${m.tc.join(', ')})`);
for (const a of adds) log.push(`кандидат додати: ${B[a.si].name.split(' (')[0]} — ${a.ch} після знака ${a.after} (${toksOf(B[a.si])[a.after]}), ${a.len / 2} долей, ${a.t.join(', ')}, перевага ${a.margin}`);
if (snaps.length) log.push(`на початок складу: ${snaps.length} акордів (${snaps.slice(0, 3).map(x => `«${x.from}» → «${x.to}»`).join('; ')}${snaps.length > 3 ? '…' : ''})`);
if (ctimes.length) log.push(`раніше за звуком: ${ctimes.length} (${ctimes.slice(0, 4).map(x => `${toksOf(B[x.si])[x.tok]} ${x.from}→${x.to}`).join('; ')}${ctimes.length > 4 ? '…' : ''})`);
fs.writeFileSync(D + '/prop.json', JSON.stringify({ moves, snaps, adds, ctimes, body: lines.join('\n'), log }));
console.log(D.split('/').pop(), `перенести ${moves.length}, на склад ${snaps.length}, час ${ctimes.length}, додати ${adds.length}`, '\n  ' + log.join('\n  '));
