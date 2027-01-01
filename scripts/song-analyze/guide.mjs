// Тут — лише логіка (без звуку): розпізнані слова Guide (faster-whisper, guide.py) + долі Click → meta.timing того самого вигляду,
// що розмічає людина (m — [[секунда, номер частини | -1 — кінець]…], s — відбитки частин, b — такт).
// node scripts/song-analyze/guide.mjs <вхід.json> → розмітка в stdout (вхід: { words: [[с, с, слово]…], beats: [с…], dur, body, order, bpm, time })
import fs from 'fs';
import { loadMusic } from '../music-check.mjs';

// Слово → без регістру, розділових знаків і наголосів (strofă → strofa, перший → перши): так і ключі, і розпізнане
const tok = w => String(w || '').toLowerCase().normalize('NFD').replace(/\p{M}+/gu, '').replace(/[^\p{L}0-9]+/gu, '');
const norm = o => Object.fromEntries(Object.entries(o).map(([k, v]) => [tok(k), v]));

const NUM = norm({ one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, first: 1, second: 2, third: 3,
  '1st': 1, '2nd': 2, '3rd': 3, '4th': 4, to: 2, too: 2, for: 4, won: 1,
  uno: 1, una: 1, dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6,
  один: 1, одна: 1, два: 2, дві: 2, три: 3, чотири: 4, "п'ять": 5, шість: 6, перший: 1, другий: 2, третій: 3, четвертий: 4,
  unu: 1, doi: 2, două: 2, trei: 3, patru: 4, cinci: 5, șase: 6, primul: 1, doilea: 2 });
const CUE = norm({ intro: 'intro', verse: 'verse', verses: 'verse', chorus: 'chorus', choruses: 'chorus', prechorus: 'pre', channel: 'pre', refrain: 'refrain',
  bridge: 'bridge', vamp: 'vamp', tag: 'tag', turnaround: 'turn', turn: 'turn', interlude: 'inter', instrumental: 'inst', solo: 'inst', outro: 'outro',
  ending: 'ending', end: 'ending', breakdown: 'inst', hook: 'chorus', post: 'post',
  entro: 'intro', verso: 'verse', coro: 'chorus', estribillo: 'chorus', precoro: 'pre', puente: 'bridge', interludio: 'inter', interludeo: 'inter', final: 'ending',
  вступ: 'intro', інтро: 'intro', куплет: 'verse', заспів: 'verse', приспів: 'chorus', передприспів: 'pre', рефрен: 'refrain', брідж: 'bridge', бриж: 'bridge', прийспів: 'chorus', приспив: 'chorus', брейкдаун: 'inst', брейк: 'inst',
  бридж: 'bridge', міст: 'bridge', програш: 'inter', інструментал: 'inst', соло: 'inst', вамп: 'vamp', тег: 'tag', аутро: 'outro', кінцівка: 'ending',
  кінець: 'ending', фінал: 'ending',
  kuplet: 'verse', complate: 'verse', kuplett: 'verse', prespiv: 'chorus', pryspiv: 'chorus', prispiv: 'chorus', vstup: 'intro', bridzh: 'bridge',
  brydzh: 'bridge', prohrash: 'inter', prograsch: 'inter', programsh: 'inter', kinets: 'ending', kinec: 'ending', kinez: 'ending',
  strofa: 'verse', strofă: 'verse', vers: 'verse', refren: 'chorus', prerefren: 'pre', pod: 'bridge', punte: 'bridge', interludiu: 'inter', sfârșit: 'ending' });
const PRE = new Set(['pre', 'перед'].map(tok)), POST = new Set(['post', 'після'].map(tok)), CHO = new Set(['chorus', 'coro', 'refren', 'приспів', 'приспіву', 'приспіва'].map(tok));
const FAMILY = { intro: 'i', inter: 'i', inst: 'i', turn: 'i', outro: 'o', ending: 'o', tag: 'c', chorus: 'c', refrain: 'c', post: 'c', verse: 'v', pre: 'p', bridge: 'b', vamp: 'b' };

/** Розпізнані слова → підказки Guide: [{ t, e, k: вид, n: номер | 0 }]. Те саме двічі за 2 с — одна. */
export function cuesOf(words) {
  const ws = words.map(([t, e, w]) => ({ t, e, w: tok(w) })).filter(x => x.w);
  const out = [];
  for (let i = 0; i < ws.length; i++) {
    let { w } = ws[i], t = ws[i].t, e = ws[i].e, j = i;
    const two = ws[i + 1] && CHO.has(ws[i + 1].w) && ws[i + 1].t - ws[i].e < 0.8;
    if (PRE.has(w) && two) { w = 'prechorus'; e = ws[i + 1].e; j = i + 1; }
    else if (PRE.has(w) && w !== 'pre') continue;
    if (POST.has(w) && two) { w = 'post'; e = ws[i + 1].e; j = i + 1; }
    else if (POST.has(w)) continue;
    if (w === 'turn' && ws[i + 1]?.w === 'around') { w = 'turnaround'; e = ws[i + 1].e; j = i + 1; }
    else if (w === 'turn') continue;
    const k = CUE[w];
    if (!k) continue;
    if (w === 'end' && ws[j + 1] && ws[j + 1].t - e < 0.8 && NUM[ws[j + 1].w] == null) continue;
    let n = 0;
    const nx = ws[j + 1];
    const dn = x => (x ? (/^\d+$/.test(x.w) ? Number(x.w) : NUM[x.w]) : 0);
    if (nx && nx.t - e < 0.9) { const d = dn(nx); if (d && d < 11 && dn(ws[j + 2]) !== d + 1) { n = d; e = nx.e; j++; } }
    for (let k2 = j + 1; ws[k2] && dn(ws[k2]) && ws[k2].t - e < 1.3; k2++) { e = ws[k2].e; j = k2; }
    const last = out[out.length - 1];
    if (last && last.k === k && last.n === n && t - last.t < 2) { i = j; continue; }
    out.push({ t, e, k, n }); i = j;
  }
  return out;
}

/** Підказки двох розпізнавань разом: та сама частина в межах 2,5 с — одна (з номером, якщо в однієї він є). */
export function mergeCues(a, b) {
  const out = [...a];
  for (const c of b) {
    const i = out.findIndex(x => Math.abs(x.t - c.t) < 2.5 && (x.k === c.k || FAMILY[x.k] === FAMILY[c.k]));
    if (i < 0) out.push(c); else if (!out[i].n && c.n && out[i].k === c.k) out[i] = { ...out[i], n: c.n };
  }
  return out.sort((x, y) => x.t - y.t);
}

const UK = [[/передприспів|перед\s*-?\s*приспів|пре-?\s*приспів|pre-?\s*chorus/i, 'pre'], [/післяприспів|post-?\s*chorus/i, 'post'], [/рефрен|refrain/i, 'refrain'],
  [/приспів|chorus/i, 'chorus'], [/куплет|заспів|verse/i, 'verse'], [/брідж|бридж|міст|bridge/i, 'bridge'], [/вамп|vamp/i, 'vamp'], [/тег|tag\b/i, 'tag'],
  [/вступ|інтро|intro/i, 'intro'], [/аутро|outro/i, 'outro'], [/кінцівк|фінал|ending|coda|кода/i, 'ending'], [/turnaround/i, 'turn'],
  [/програш|interlude/i, 'inter'], [/інструментал|соло|instrumental|solo/i, 'inst']];
export function partOf(name) {
  const s = String(name || '').replace(/\(\s*[×xх*]\s*\d+\s*\)/gi, ' ');
  const hit = UK.find(([re]) => re.test(s));
  return { k: hit ? hit[1] : '', n: Number((s.match(/\d+/) || [0])[0]) || 0 };
}

/** Ціна збігу підказки з частиною плану (Infinity — не може бути). */
function cost(c, p) {
  if (!p.k) return Infinity;
  if (c.k === 'chorus' && c.n >= 2 && p.k === 'post' && p.solo) return 0.3;
  if (c.k === 'chorus' && c.n >= 2 && p.k === 'chorus' && !p.n && p.post) return 0.5;
  const num = c.n && p.n && c.n !== p.n ? 0.5 : 0;
  if (c.k === p.k) return num;
  if (FAMILY[c.k] && FAMILY[c.k] === FAMILY[p.k]) return 0.6 + num;
  return Infinity;
}

/**
 * Підказки ↔ план виконання (DP, по порядку): підказка без частини — пропуск (1), частина без підказки — пропуск (0.35).
 * Повертає [{ c, p }] — пари в порядку часу.
 */
export function align(cues, plan) {
  const C = cues.length, P = plan.length, INF = 1e9;
  const D = Array.from({ length: C + 1 }, () => new Float64Array(P + 1).fill(INF)), B = Array.from({ length: C + 1 }, () => new Int8Array(P + 1));
  D[0][0] = 0;
  for (let i = 0; i <= C; i++) for (let j = 0; j <= P; j++) {
    const d = D[i][j]; if (d >= INF) continue;
    if (i < C && d + 1 < D[i + 1][j]) { D[i + 1][j] = d + 1; B[i + 1][j] = 1; }
    if (j < P && d + 0.35 < D[i][j + 1]) { D[i][j + 1] = d + 0.35; B[i][j + 1] = 2; }
    if (i < C && j < P) { const x = d + cost(cues[i], plan[j]); if (x < D[i + 1][j + 1]) { D[i + 1][j + 1] = x; B[i + 1][j + 1] = 3; } }
  }
  const out = [];
  for (let i = C, j = P; i > 0 || j > 0;) {
    const b = B[i][j];
    if (b === 3) { out.push({ c: i - 1, p: j - 1 }); i--; j--; } else if (b === 1) i--; else j--;
  }
  return out.reverse();
}

function grid(beats, bpm, dur, cues, per) {
  let bs = (beats || []).filter(x => x >= 0).sort((a, b) => a - b);
  let beat = 0;
  if (bs.length > 8) {
    const d = bs.slice(1).map((x, i) => x - bs[i]).filter(x => x > 0.2 && x < 1.6).sort((a, b) => a - b);
    beat = d[Math.floor(d.length / 2)] || 0;
  }
  if (!beat && bpm >= 30 && bpm <= 260) beat = 60 / bpm;
  if (!beat) return null;
  if (bs.length <= 8) {
    // Без Click: сітка темпу, зсув — щоб підказки найрівніше лягали за такт до сильної долі
    let best = null;
    for (let off = 0; off < beat; off += 0.02) {
      const g = []; for (let t = off; t < dur + beat; t += beat) g.push(t);
      const r = fit(g, cues, per, beat);
      if (r && (!best || r.err < best.err)) best = { ...r, g };
    }
    return best ? { beat, beats: best.g, phase: best.phase } : null;
  }
  // Пропущені долі Click (тиша в кінці, рідкі такти) не заповнюємо — сильну долю беремо з тих, що є
  const r = fit(bs, cues, per, beat);
  return { beat, beats: bs, phase: r ? r.phase : 0 };
}
function countPhase(words, g, per, sub = 1) {
  const ws = words.map(([t, e, w]) => ({ t, e, w: tok(w) }));
  const num = w => /^\d+$/.test(w) ? Number(w) : NUM[w];
  const four = ws.find((x, i) => num(x.w) === 4 && ws.slice(Math.max(0, i - 3), i).some(y => [1, 2, 3].includes(num(y.w))));
  if (!four) return null;
  let i = g.beats.findIndex(b => b >= four.t + g.beat * 0.5);
  if (sub > 1) { let j = 0; g.beats.forEach((b, k) => { if (Math.abs(b - four.t) < Math.abs(g.beats[j] - four.t)) j = k; }); i = j + sub < g.beats.length ? j + sub : -1; }
  return i < 0 ? null : { phase: i % per, t: g.beats[i] };
}
function fit(bs, cues, per, beat) {
  let best = null;
  for (let ph = 0; ph < per; ph++) {
    const ds = cues.map(c => { const s = startAfter(bs, c, ph, per, beat); return s == null ? null : s - c.t; }).filter(x => x != null);
    if (ds.length < 2) continue;
    const m = ds.reduce((a, b) => a + b, 0) / ds.length;
    // Рівні відстані дають усі фази однаково — тоді та, де підказка за такт до частини (Guide каже її на першу долю такту перед нею)
    const err = ds.reduce((a, b) => a + (b - m) ** 2, 0) / ds.length + 0.02 * Math.abs(m - per * beat) + (m > per * beat * 1.6 ? 1 : 0);
    if (!best || err < best.err) best = { phase: ph, err };
  }
  return best;
}
function startAfter(bs, c, ph, per, beat) {
  // Частина — перша сильна доля після кінця підказки (не раніше ніж за пів долі після її кінця)
  for (let i = 0; i < bs.length; i++) if (i % per === ph && bs[i] >= c.e - beat * 0.25) return bs[i];
  return null;
}

export function subOf(beat, bpm, time) {
  if (!beat || !(bpm >= 30 && bpm <= 260) || /^(6|9|12)\/8/.test(String(time || ''))) return 1;
  const k = 60 / bpm / beat;
  return [2, 4].find(n => Math.abs(k / n - 1) < 0.12) || 1;
}

/** Головне: розпізнані слова Guide + долі Click + пісня → розмітка (null і причина — коли певності немає). */
export async function guideTiming(inp, music) {
  const m = music || await loadMusic();
  const sheet = m.parseSong(inp.body || '');
  if (!sheet.length) return { error: 'у пісні немає тексту з частинами' };
  const prints = m.sheetPrints(sheet);
  const plan = [];
  const ord = m.parseOrder(inp.order || '');
  if (ord.length) {
    for (const o of ord) { const f = m.findSec(sheet, o.name); if (!f) continue; const si = sheet.indexOf(f); for (let r = 0; r < o.times; r++) plan.push({ si, ...partOf(f.name || o.name) }); }
  }
  if (!plan.length) sheet.forEach((s, si) => plan.push({ si, ...partOf(s.name) }));
  if (plan.some(p => p.k === 'post') && !plan.some(p => p.k === 'chorus' && p.n)) plan.forEach(p => { if (p.k === 'post') p.solo = 1; if (p.k === 'chorus') p.post = 1; });
  const cues = mergeCues(cuesOf(inp.words || []), cuesOf(inp.words2 || []))
    .filter((c, i, a) => !(i > 0 && FAMILY[c.k] === 'i' && c.t - a[i - 1].t < 3 && FAMILY[a[i - 1].k] !== 'i'));
  for (const k of new Set(cues.map(c => c.k))) {
    const nums = [...new Set(plan.filter(p => p.k === k && p.n).map(p => p.n))].sort((a, b) => a - b);
    if (nums.length < 2) continue;
    let i = 0;
    for (const c of cues) if (c.k === k) { if (!c.n) c.n = nums[Math.min(i, nums.length - 1)]; i = nums.indexOf(c.n) + 1 || i + 1; }
  }
  if (cues.length < 2) return { error: `Guide: розпізнано підказок частин ${cues.length}` };
  let per = /^3\/4|^6\/8/.test(String(inp.time || '')) ? (String(inp.time).startsWith('6/8') ? 2 : 3) : 4;
  const dur = Number(inp.dur) || 0;
  const iv = (inp.beats || []).slice(1).map((x, i) => x - inp.beats[i]).filter(x => x > 0.2 && x < 1.6).sort((a, b) => a - b);
  const sub = (inp.beats || []).length > 8 ? subOf(iv[iv.length >> 1], Number(inp.bpm), inp.time) : 1;
  per *= sub;
  const g = grid(inp.beats, Number(inp.bpm) || 0, dur || (cues[cues.length - 1].e + 30), cues, per);
  if (!g) return { error: 'немає ні Click, ні темпу пісні' };
  const cnt = countPhase(inp.words || [], g, per, sub);
  if (cnt) g.phase = cnt.phase;
  // тоді Guide сам і є порядком — кожна підказка до частини того самого виду (і номера), частина може повторюватись
  const planned = plan.length;
  const pairs = ord.length ? align(cues, plan) : cues.map((c, i) => {
    let best = -1, bc = Infinity;
    plan.forEach((p, j) => { const x = cost(c, p) + (c.n && p.n === c.n && c.k === p.k ? -0.1 : 0) + (p.k === 'intro' && i > 0 ? 0.3 : 0) + j * 1e-4; if (x < bc) { bc = x; best = j; } });
    return bc < Infinity ? { c: i, p: best } : null;
  }).filter(Boolean);
  // Порядок пісні коротший за Guide (приспів двічі, брідж тричі, а в порядку — раз і ×2) — зайві підказки губились, і попередня частина
  // в плані, дає мітку — до частини того самого виду (найближчої за планом)
  if (ord.length) {
    const have = new Set(pairs.map(x => x.c)), extra = [];
    cues.forEach((c, i) => {
      if (have.has(i)) return;
      const near = pairs.filter(x => x.c < i).pop();
      let best = -1, bc = 0.5;
      plan.forEach((p, j) => { const x = cost(c, p) + Math.abs(j - (near ? near.p : 0)) * 1e-3; if (x < bc) { bc = x; best = j; } });
      if (best < 0) {
        const si = sheet.findIndex((x, k) => !plan.some(p => p.si === k) && partOf(x.name).k !== 'intro' && cost(c, partOf(x.name)) <= 0.6);
        if (si >= 0) { best = plan.length + extra.length; extra.push({ si, ...partOf(sheet[si].name) }); }
      }
      if (best >= 0) pairs.push({ c: i, p: best });
    });
    plan.push(...extra);
    pairs.sort((a, b) => a.c - b.c);
  }
  const fam = new Set(plan.map(p => FAMILY[p.k] || p.k));
  const counted = cues.filter(c => fam.has(FAMILY[c.k] || c.k)).length;
  if (pairs.length < 3 || pairs.length < counted * 0.5) return { error: `Guide: збіглось з частинами пісні ${pairs.length} з ${cues.length}` };
  // показував Вамп → Брідж → Програш на 8 хвилин). Краще без Guide (слова вокалу ↔ текст), ніж так
  const want = ord.length ? planned : sheet.length;
  if (want >= 6 && pairs.length < want * 0.4) return { error: `Guide: розпізнано мало частин — ${pairs.length} з ${want}` };
  const marks = [];
  for (const { c, p } of pairs) {
    const t = startAfter(g.beats, cues[c], g.phase, per, g.beat);
    if (t != null) marks.push([Math.round(t * 100) / 100, plan[p].si]);
  }
  const firstP = pairs[0].p;
  if (firstP > 0 && marks.length && FAMILY[plan[firstP].k] !== 'i') {
    const t0 = cnt && cnt.t < marks[0][0] - g.beat ? cnt.t : 0;
    const pre = plan.slice(0, firstP).find(p => p.k === 'intro') || plan[0];
    marks.unshift([Math.round(t0 * 100) / 100, pre.si]);
  } else if (marks.length && marks[0][0] > g.beat * per * 1.5
    && !cues.some((c, i) => c.t < marks[0][0] - 1 && FAMILY[c.k] === 'i' && !pairs.some(x => x.c === i))) marks.unshift([0, marks[0][1]]);
  // Кінець — останній удар Click (+ доля), інакше довжина треків
  const lastBeat = (inp.beats || []).length > 8 ? Math.max(...inp.beats) + g.beat : 0;
  const end = Math.round(Math.min(dur || Infinity, lastBeat || Infinity) * 100) / 100;
  marks.sort((a, b) => a[0] - b[0]);
  if (Number.isFinite(end) && end > marks[marks.length - 1][0] + 1) marks.push([end, -1]);
  // Дві мітки в ту саму долю (підказка двічі) — лишаємо пізнішу за планом
  const m2 = marks.filter((x, i) => !(marks[i + 1] && Math.abs(marks[i + 1][0] - x[0]) < g.beat * 0.6));
  return { timing: { m: m2, s: prints, b: Math.round(g.beat * per * 100) / 100 }, bpm: Math.round(60 / g.beat / sub), cues: cues.length, matched: pairs.length };
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split('/').pop())) {
  const inp = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  console.log(JSON.stringify(await guideTiming(inp)));
}
