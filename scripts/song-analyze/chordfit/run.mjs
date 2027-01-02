//
//
//   node scripts/song-analyze/chordfit/run.mjs --ids 109[,110…] [--apply] [--dir тека] [--tracks тека-треків] [--py python] [--seed тека]
//
// Кроки (усе — у теці пісні, у базу пише лише останній, з --apply):
//   1. пісня з бази: текст, meta, треки з Диска (tg_audio '-drive', зсув delay_ms) → b0.txt, m0.json, list.txt
//   1б. barsheet.mjs — акорди, записані тактами над рядками, — по складах
//   2. segs.py       — зміни акордів у звуці треків (хрома) → segs.json
//   3. improve.mjs   — розмітка mt.c: кожен акорд — на свій знак тексту, запізнілий — на склад, де його співають, відсутній — додати
//   4. passes.mjs → chordalign.py (BTC + beat_this: акорди тексту ↔ звук у кожному проході) → chordtext.mjs: акорд у тексті — над
//   4б. rebuild.py  — стара розмітка гірша за звук: зібрати час акордів наново (сітка 16-х, ноти басу); береться лише коли суддя
//      (rebuildlib.mjs: яку частку часу світиться той акорд, що звучить) бачить помітний виграш. Розмітку людини (mt.by) не перебудовуємо
//   4г. ongrid.py (bargrid.py) — такти з кліка: акорди на долях, повтори частини слухаємо разом, межі частин — на такт; акорд — над складом, на якому його беруть
//   4д. ear.py      — акорди лише зі звуку (earmodel.json): частина, де текст бреше чи мовчить, отримує те, що справді грають
//   1а, 4в. repeats.mjs — прохід, який на записі співають, а в розмітці його немає; акорди лише над першим рядком — колом на всю частину
// Не чіпає: підтверджену розмітку (meta.ok; --ok — переслухати її, позначка ok.re), пісні без розмітки 'mt' чи без треків.
// Нові акорди в програшах лише пропонує (журнал), не вписує. Час підсвітки за звуком не зсуває (на затверджених піснях 4 з 4 — проти слуху).
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { buildModule } from '../../unit.mjs';
import { ownNo, splitSung, flatB, toFlatB, chordHints, chordsByOrder, fillLoops, judge, rebuildPlain, rebuildSong, rebuildSung, onGrid, putBare, sungLines, fillWords, firstChord, putEar, putLines, share } from './rebuildlib.mjs';
import { unfoldBars } from './barsheet.mjs';
import { headLoops, missingPasses, withLoops, withPasses } from './repeats.mjs';
import { harmonyLate, keepSure, lowTimes, oneClock, partsList, notJustTime, snapToBass, sungEnd, unpinPedal, keepHandTimes, firstInPart, firstToMark } from './soundfit.mjs';
import { retimeChords, timesFromSound } from '../../../shared/chordRetime.js';

const HERE = import.meta.dirname, OWN = path.resolve(HERE, '../../..');
// аналізатор — підмодуль застосунку: wrangler працює з теки застосунку
const ROOT = process.env.GRACE_REPO || (!fs.existsSync(path.join(OWN, 'wrangler.toml')) && fs.existsSync(path.join(OWN, '../wrangler.toml')) ? path.resolve(OWN, '..') : OWN);
const arg = k => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : null; };
const ids = String(arg('--ids') || '').split(',').map(Number).filter(Boolean);
const APPLY = process.argv.includes('--apply'), TIME = process.argv.includes('--time-only'), OK = TIME || process.argv.includes('--ok');
const WORK = arg('--dir') || path.join(process.env.GRACE_WORK || path.join(process.env.HOME || '/tmp', 'grace-work'), 'chordfit');
const PY = arg('--py') || process.env.CHORDFIT_PY || 'python3';
const TRACKS = arg('--tracks');
const SEED = arg('--seed');
if (!ids.length) { console.error('потрібно --ids'); process.exit(2); }

const M = await buildModule('web/src/music.jsx');
const log = (...a) => console.log(new Date().toTimeString().slice(0, 8), ...a);
const q = s => String(s).replace(/'/g, "''");
// Хмара (GRACE_DB): пісня — у локальній SQLite від застосунку (cloud.py db), зміни відносить cloud.py push; ключів бази там немає
const LDB = process.env.GRACE_DB ? new (await import('node:sqlite')).DatabaseSync(process.env.GRACE_DB) : null;
const d1 = (args) => {
  if (LDB && args[0] === '--file') { LDB.exec(fs.readFileSync(args[1], 'utf8')); return [{ results: [] }]; }
  if (LDB) return [{ results: LDB.prepare(args[1]).all() }];
  const out = execFileSync('npx', ['wrangler', 'd1', 'execute', 'grace-db', '--remote', '--json', ...args], { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 28 });
  return JSON.parse(out.slice(out.indexOf('[')));
};
// Що вміє застосунок, який прийме зміни: без хмари пишемо в базу самі
const can = x => { if (!LDB || process.env.GRACE_CAN) return true; try { return LDB.prepare('SELECT 1 FROM can WHERE key = ?').all(x).length > 0; } catch { return false; } };
const sh = (cmd, a, env = {}) => execFileSync(cmd, a, { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 26, env: { ...process.env, ...env }, stdio: ['ignore', 'pipe', 'pipe'] });

// Слова записів служіння, які вже розпізнав service.py: [[[сек, кінець, слово]…]…]
const heardWords = id => {
  const d = path.join(process.env.GRACE_WORK || path.join(process.env.HOME || '', '.grace-analyzer/work'), 'align', `svc-${id}`);
  if (!fs.existsSync(d)) return [];
  return fs.readdirSync(d).filter(x => /^r\d+$/.test(x) && fs.existsSync(`${d}/${x}/words.json`)).map(x => JSON.parse(fs.readFileSync(`${d}/${x}/words.json`, 'utf8')).flatMap(s => s.w || []));
};
// Літери, які чути в записах служіння (ukear.py), і зсув кожного запису відносно доріжок: [[файл, с]…]
// Зсув запису — у часі розмітки, як і відступ самих доріжок (delay_ms): одне від одного не віднімаємо
const heardLetters = id => {
  const d = path.join(process.env.GRACE_WORK || path.join(process.env.HOME || '', '.grace-analyzer/work'), 'align', `svc-${id}`);
  if (!fs.existsSync(d)) return [];
  const ms = new Map(d1(['--command', `SELECT id, delay_ms ms FROM tg_audio WHERE song_id = ${id} AND channel = 'drive' AND delay_ms <> 0`])[0].results.map(x => [x.id, x.ms]));
  return fs.readdirSync(d).filter(x => /^r\d+$/.test(x) && ms.has(+x.slice(1)) && fs.existsSync(`${d}/${x}/uk.npz`)).map(x => [`${d}/${x}/uk.npz`, ms.get(+x.slice(1)) / 1000]);
};
const W = s => M.sectionWords(s).map(w => w.text).join(' ');
const inPart = (mt, t) => mt.m.findLast(x => x[0] <= t + 0.05)?.[1];
const K = s => (s.lines || []).flatMap(l => l.filter(g => g.chord).map(g => g.chord)).join(' ');
const sure = (m, B) => M.chordTrack(m, M.timingOf(m, B, 'mt'), B, 'mt').filter(e => e.sure).length;
// Скільки різних акордів тексту світиться (той самий двічі в проході зі словами — не два: зайвий повтор не робить розмітку кращою)
const litOf = (m, B) => {
  const tm = M.timingOf(m, B, 'mt'), H = chordHints(M, m, B).passes, set = new Set();
  for (const e of M.chordTrack(m, tm, B, 'mt')) if (e.sure) { const p = H.findLastIndex(x => x.run === e.run && x.t0 <= e.t + 0.05); set.add(`${e.run}|${p}|${e.tok}${H[p]?.words ? '' : `|${e.t}`}`); }
  return set.size;
};

let bad = 0;
for (const id of ids) {
  const D = path.join(WORK, String(id)); fs.mkdirSync(D, { recursive: true });
  const say = (...a) => log(`${id}:`, ...a);
  try {
    // ── 1. пісня з бази
    const [r] = d1(['--command', `SELECT id, title, body, meta, (SELECT json_group_array(json_array(a.file_id, a.delay_ms, a.file_name, a.duration)) FROM tg_audio a WHERE a.song_id = r.id AND a.channel = '-drive') st FROM resources r WHERE r.id = ${id} AND r.kind = 'song'`])[0].results;
    if (!r) { say('— пісні немає'); continue; }
    const all = JSON.parse(r.st || '[]'), st = oneClock(all);
    if (st.length < all.length) say(`   інше аранжування чи інший тон — не слухаю: ${all.filter(x => !st.includes(x)).map(x => x[2]).join(', ')}`);
    let b0 = r.body || '', m0 = JSON.parse(r.meta || '{}');
    if (SEED) { b0 = fs.readFileSync(path.join(SEED, `${id}/b0.txt`), 'utf8'); m0 = JSON.parse(fs.readFileSync(path.join(SEED, `${id}/m0.json`), 'utf8')); }
    if (!m0.timing?.mt?.c?.length) { say('— немає розмітки акордів під треки (mt)'); continue; }
    if (!st.length) { say('— немає треків з Диска'); continue; }
    const named = [...b0.matchAll(/\[([A-H][^\]\s]{0,11})\]/g)].map(x => x[1]);
    if (!TIME && !m0.hand && flatB(named)) {
      b0 = b0.replace(/\[([A-H][^\]\s]{0,11})\]/g, (_, c) => `[${toFlatB(c)}]`); m0.timing.mt.c = m0.timing.mt.c.map(([t, c, ...x]) => [t, toFlatB(c), ...x]); say('   B поруч із F та Eb — це Bb (німецький запис)');
    }
    if (m0.ok && !OK) { say('— розмітку підтверджено людиною, не чіпаю'); continue; }
    if (m0.ready && !TIME) { say('— текст і акорди підтверджено людиною, не чіпаю'); continue; }
    if (m0.timing.mt.src !== 'analyzer' && m0.timing.mt.src && !TIME && !OK) { say('— розмічено не аналізатором, не чіпаю'); continue; }
    fs.writeFileSync(`${D}/b0.txt`, b0); fs.writeFileSync(`${D}/m0.json`, JSON.stringify(m0));
    // звук рахуємо раз: ті самі треки (та сама тека) — беремо пораховане; інші треки чи зсуви — заново
    const list = st.map(x => `${x[0]} ${x[1]} ${x[2]}`).join('\n');
    if (!fs.existsSync(`${D}/list.txt`) || fs.readFileSync(`${D}/list.txt`, 'utf8') !== list) {
      for (const f of ['grid.npz', 'grid2.npz', 'segs.json', 'feat.npz', 'btc.npz', 'bassp.npz', 'beats.json']) fs.rmSync(`${D}/${f}`, { force: true });
      fs.writeFileSync(`${D}/list.txt`, list);
    }
    // ── 1а. проходи, які співають на записі служіння, а в розмітці їх немає (words.json — з service.py)
    const m1 = structuredClone(m0); let np = 0;
    if (!TIME && !m0.timing.mt.by) for (const w of heardWords(id)) {
      for (let i = 0; i < 4; i++) {
        const B = M.parseSong(b0), tm = M.timingOf(m1, B, 'mt');
        if (tm?.map && tm.map.some((x, j) => x !== j)) break;   // текст змінили після розмітки — номери частин уже інші
        const { add } = missingPasses(M, m1, B, w); if (!add.length) break;
        m1.timing.mt = withPasses(m1.timing.mt, add); np += add.length;
        for (const a of add) say(`   співають, а в розмітці немає: ${B[a.si].name} о ${a.t} с`);
      }
    }
    if (TIME) { const o = chordsByOrder(M, m1, M.parseSong(b0)); if (o.n) { m1.timing.mt.c = o.c; say(`   частина за порядком пісні: акорди з її тексту — ${o.n}`); } }
    // Акорди тексту, яких розмітка ще не знає, — спершу на приблизний час (той самий розрахунок, що в застосунку)
    const first = TIME ? firstToMark(m1.timing.mt.c, m1.timing.mt.m, m0.timing.mt.hc) : { t: [], ask: [] };
    if (first.t.length) { m1.timing.mt.c = first.c; say(`   перший акорд частини — за її міткою: ${first.t.join(', ')}`); }
    const rough = TIME ? retimeChords(M, m1, M.parseSong(b0), 'mt') : null;
    if (rough) m1.timing.mt.c = rough.c;
    const guessed = [...(m0.timing.mt.rt?.t || []), ...(rough?.t || []), ...first.ask];
    // ── 1б. акорди записано тактами над рядками («Bb | | F/A | | Gm | | Eb») — розкладаємо по складах; далі — як усі
    let b1 = b0;
    if (!TIME && !m0.hand && !m0.timing.mt.by) {
      const four = Number(/^\d+/.exec(m0.time || '')?.[0]) || 4, un = unfoldBars(M, m1, b0, m0.timing.mt.b || (m0.bpm ? (four * 60) / m0.bpm : 0));
      if (un.names.length) { b1 = un.body; m1.timing.mt = un.meta.timing.mt; say(`   акорди тактами → над словами: ${un.names.join(', ')}`); }
    }
    fs.writeFileSync(`${D}/b.txt`, b1); fs.writeFileSync(`${D}/m.json`, JSON.stringify(m1));
    const env = TRACKS ? { CHORDFIT_TRACKS: TRACKS } : {};
    // ── 2–3. звук → розмітка mt.c
    say(`звук треків (${st.length})…`);
    if (!fs.existsSync(`${D}/segs.json`)) sh(PY, ['-I', `${HERE}/segs.py`, D, `${D}/list.txt`], env);
    fs.rmSync(`${D}/st`, { recursive: true, force: true });
    sh('node', [`${HERE}/improve.mjs`, D, ...(TIME ? ['--time'] : [])]);
    const imp = JSON.parse(fs.readFileSync(`${D}/imp.json`, 'utf8'));
    for (const l of [...imp.log, ...imp.skip]) say('  ', l);
    if (imp.changed) { delete imp.meta.__match; if (!TIME) fs.writeFileSync(`${D}/b.txt`, imp.body); fs.writeFileSync(`${D}/m.json`, JSON.stringify(imp.meta)); }
    // ── 4. акорди тексту ↔ звук → місце акорда в тексті
    sh('node', [`${HERE}/passes.mjs`, D]);
    say('акорди тексту ↔ звук (BTC, долі)…');
    sh(PY, ['-I', `${HERE}/chordalign.py`, D], env);
    fs.rmSync(`${D}/st`, { recursive: true, force: true });
    const ct = sh('node', [`${HERE}/chordtext.mjs`, D]);
    for (const l of ct.trim().split('\n')) say('  ', l.trim());
    // ── 5. разом: текст з chordtext, розмітка з improve + час перенесених на інше слово акордів — зміна у звуці кожного проходу
    const pr = JSON.parse(fs.readFileSync(`${D}/prop.json`, 'utf8'));
    const meta = JSON.parse(fs.readFileSync(`${D}/m.json`, 'utf8')), mt = meta.timing.mt;
    const Al = JSON.parse(fs.readFileSync(`${D}/align.json`, 'utf8')), P = JSON.parse(fs.readFileSync(`${D}/passes.json`, 'utf8')).passes;
    const c = mt.c.map(x => [...x]); let nt = 0, held = [], heard = 0;
    if (!TIME) for (const mv of pr.moves || []) for (const a of Al.passes) {
      const ps = P[a.k]; if (ps?.si !== mv.si) continue;
      const ch = (a.chords || []).find(x => x.tok === mv.tok && x.t != null); if (!ch) continue;
      const h = ps.have.filter(x => x[1] === mv.tok).sort((x, y) => Math.abs(x[0] - ch.t) - Math.abs(y[0] - ch.t))[0]; if (!h) continue;
      const x = c.filter(x => x[2] === mv.tok && x[0] >= ps.t0 - 0.3 && x[0] < ps.t1).sort((u, v) => Math.abs(u[0] - h[0]) - Math.abs(v[0] - h[0]))[0];
      if (x && Math.abs(x[0] - h[0]) < 0.05 && Math.abs(x[0] - ch.t) > 0.05) { x[0] = +ch.t.toFixed(2); nt++; }
    }
    c.sort((u, v) => u[0] - v[0]); mt.c = c;
    if (TIME) { const g = timesFromSound(mt.c, P, Al.passes, guessed); mt.c = g.c; nt = g.n; say(`   час зі звуку: ${g.n} з ${guessed.length} приблизних`);
      // …і головне: кожен акорд — туди, де його нота вступає в басі
      if (fs.existsSync(`${D}/bassn.json`)) {
        const bn = JSON.parse(fs.readFileSync(`${D}/bassn.json`, 'utf8')), b = snapToBass(mt.c, bn.pc, bn.hop, guessed);
        mt.c = b.c; nt += b.moves.length; held = b.good || []; heard = b.seen;
        say(`   за басом: на місці ${b.ok} з ${b.seen}, поправлено ${b.moves.length}${b.moves.length ? ` (${b.moves.slice(0, 12).map(x => `${x[0]} ${x[1]}→${x[2]}`).join('; ')})` : ''}`);
      } else say('   басової доріжки немає — час лише за акордами');
    }
    const pedal = () => { if (!TIME) return; const p = unpinPedal(mt.c, JSON.parse(fs.readFileSync(`${D}/segs.json`, 'utf8'))); mt.c = p.c; nt += p.moves.length; if (p.moves.length) say(`   за гармонією: ${p.moves.map(x => `${x[0]} ${x[1]}→${x[2]}`).join('; ')}`); };
    pedal();
    let body = TIME ? b0 : pr.body, B1 = M.parseSong(body); const B0 = M.parseSong(b1);
    mt.s = partsList(mt, M.timingOf(meta, B1, 'mt')?.map || [], M.sheetPrints(B1));
    let re = null, loops = new Map(), grid = false;
    const added = new Set();
    if (!m0.timing.mt.by && fs.existsSync(`${D}/btc.npz`)) {
      const H = chordHints(M, meta, B1);
      if (H.passes.some(p => p.toks.length)) {
        fs.writeFileSync(`${D}/rebuild-in.json`, JSON.stringify(H));
        let ok = true; try { sh(PY, ['-I', `${HERE}/rebuild.py`, D], env); } catch (ex) { ok = false; say('   перебудова часу:', String(ex.stderr || ex).trim().split('\n').pop()); }
        if (ok) re = rebuildSong(M, meta, B1, JSON.parse(fs.readFileSync(`${D}/rebuild.json`, 'utf8')), H);
        if (re) say(`   світиться те, що звучить: ${Math.round(re.old * 100)}% → ${Math.round(re.now * 100)}% (на знаку ${re.sure0} → ${re.sure1})${re.better ? '' : ' — лишаю, як було'}`);
        if (TIME && re?.better) { const was = mt.c, s = sure(meta, B1); mt.c = re.mt.c; if (sure(meta, B1) < s) mt.c = was; } else
        if (re?.better) { mt.c = re.mt.c; mt.m = re.mt.m; if (re.mt.ln) mt.ln = re.mt.ln; } else re = null;
        if (ok) {
          const R = JSON.parse(fs.readFileSync(`${D}/rebuild.json`, 'utf8')), H2 = chordHints(M, meta, B1), tm = M.timingOf(meta, B1, 'mt'), T = M.chordTrack(meta, tm, B1, 'mt');
          const J = judge(T, H2.passes, R.units), of = si => J.filter((_, k) => H2.passes[k].si === si);
          loops = headLoops(B1, H2.passes, R.units, R.beat, si => share(of(si)), si => T.filter(e => e.tok >= 0 && tm.runs[e.run].si === si).length, Number(/^\d+/.exec(meta.time || '')?.[0]) === 3 ? 3 : 4);
          if (loops.size && !TIME) { mt.c = withLoops(mt, B1, H2.passes, loops).c; for (const [si, l] of loops) say(`   коло акордів на всю частину: ${B1[si].name}, крок ${l.step.toFixed(2)} с, збіг ${Math.round(l.now * 100)}%`); }
        }
      }
    }
    if (re?.better) pedal();
    // ── 4г. За тактами кліка: час акорду — доля, де його чути в усіх повторах частини, а не склад, над яким він стоїть у тексті.
    // Мітки частин (за ними слайди) рухаємо лише в повному аналізі; «Перевірити підсвітку» й розмітку людини не чіпає
    if (!TIME && !m0.timing.mt.by && !m0.timing.mt.hc?.length) {
      const H = chordHints(M, meta, B1), files = st.map(x => { const own = TRACKS && path.join(TRACKS, path.basename(x[2])); return [own && fs.existsSync(own) ? own : `${D}/st/${x[0]}.mp3`, x[1], x[2], x[0]]; });
      if (mt.wa?.length) {
        const F = fillWords(mt.wa, H.passes.map(p => ({ ...p, at: firstChord(mt.c, p.t0) })));
        mt.wa = F.wa;
        for (const [k, n] of F.add) say(`   слова не світились: ${B1[H.passes[k].si].name}, прохід ${k + 1} — додано ${n} за іншими повторами`);
        for (const [k, n] of F.miss) say(`   слова не світяться: ${B1[H.passes[k].si].name}, прохід ${k + 1} — бракує ${n}`);
      }
      const WT = mt.wa?.length ? M.wordTrack(meta, M.timingOf(meta, B1, 'mt'), B1, 'mt').filter(w => w.exact) : [], secs = m0.hand ? [] : sungLines(body, B1.map(s => s.name)), song = {};
      for (const p of H.passes) { const ws = WT.filter(w => w.run === p.run && w.t >= p.t0 - 0.6 && w.t < p.t1 - 0.05).sort((a, b) => a.t - b.t); if (p.words && ws.length === p.words) p.ws = ws.map(w => [w.t, w.t + (w.dur || 0.3)]); }
      secs.forEach((s, si) => { if (s) song[si] = s.lines; });
      fs.writeFileSync(`${D}/ongrid-in.json`, JSON.stringify({ passes: H.passes, c: mt.c, time: meta.time, bpm: meta.bpm, files, song }));
      try {
        sh(PY, ['-I', `${HERE}/ongrid.py`, D], env);
        const G = JSON.parse(fs.readFileSync(`${D}/ongrid.json`, 'utf8')), g = onGrid(mt, G), was = { c: mt.c, m: mt.m }, n = litOf(meta, B1);
        say(`   за тактами: світиться те, що звучить — ${Math.round(G.was * 100)}% → ${Math.round(G.now * 100)}%${g ? '' : ' — лишаю, як було'}`);
        for (const [si, l] of G.ask) say(`   у тексті інші акорди, ніж грають: ${B1[si].name} — чути ${l.join(' ')}`);
        if (g) { Object.assign(mt, g); if (litOf(meta, B1) < n) Object.assign(mt, was); else {
          grid = true;
          // людина редагувала текст — акорди без місця в тексті не додаємо: світилось би те, чого на екрані нема
          const add = m0.hand ? {} : G.bare || {}, next = putBare(putLines(body, secs, G.text), B1.map(s => s.name), add), B2 = M.parseSong(next);
          const fits = B2.length === B1.length && B2.every((s, i) => W(s) === W(B1[i]) && (K(s) === K(B1[i]) || (add[i] && !K(B1[i]))));
          if (!fits || m0.hand) mt.c = mt.c.filter(x => !Object.keys(G.bare || {}).some(si => inPart(mt, x[0]) === +si));
          for (const si of Object.keys(G.bare || {})) say(`   акорди частини, де їх не було: ${B1[si].name} — ${G.bare[si].join(' ')}${fits && add[si] ? '' : ' (лише підказка)'}`);
          if (fits) for (const si of Object.keys(add)) added.add(+si);
          if (next !== body && fits) { body = next; B1 = B2; mt.s = M.sheetPrints(B1); say(`   акорди над складами, що звучать: частин ${Object.keys(G.text).length}`); }
        } }
      } catch (ex) { say('   за тактами:', String(ex.stderr || ex).trim().split('\n').pop()); }
    }
    if (fs.existsSync(`${D}/low.json`) && (TIME || !mt.by)) {
      const own = mt.by ? () => null : sungEnd(mt), lt = lowTimes(mt, chordHints(M, meta, B1).passes, JSON.parse(fs.readFileSync(`${D}/low.json`, 'utf8')), own, held);
      const was = { c: mt.c, m: mt.m }, n = litOf(meta, B1); mt.c = lt.c; mt.m = lt.m;
      if (litOf(meta, B1) < n) Object.assign(mt, was); else for (const x of lt.moves) say(`   за нижньою нотою: прохід ${x[0] + 1}, ${typeof x[1] === 'string' ? `${x[1]} ${x[2]}→${x[3]}` : `чути ${x[1]}% → ${x[2]}%`}`);
    }
    if (B0.length !== B1.length || B0.some((s, i) => W(s) !== W(B1[i]) || (K(s) !== K(B1[i]) && !(added.has(i) && !K(s))))) throw new Error('слова чи акорди тексту змінились — не пишу');
    const mute = new Set(M.timingOf(meta, B1, 'mt').marks.filter(x => x.si >= 0 && !M.sectionWords(B1[x.si]).length).map(x => x.old));
    const extra = TIME ? notJustTime(m1.timing.mt, mt, mute) : '';
    if (extra) throw new Error(`змінилось би щось, крім часу акордів (${extra}), — не пишу`);
    // Після запобіжника вище: тут пропущений акорд додається — лише з тексту самої частини й лише в її межах
    if (fs.existsSync(`${D}/btc.npz`) && !re?.better && !grid && (TIME || !mt.by)) {
      const H = chordHints(M, meta, B1);
      if (H.passes.some(p => p.toks.length && (TIME || !p.words))) try {
        fs.writeFileSync(`${D}/rebuild-in.json`, JSON.stringify(H));
        sh(PY, ['-I', `${HERE}/rebuild.py`, D], env);
        const R = JSON.parse(fs.readFileSync(`${D}/rebuild.json`, 'utf8')), pl = rebuildPlain(M, meta, B1, R, H);
        mt.c = pl.c;
        if (TIME) { const fl = fillLoops(B1, mt, H.passes, R.units); mt.c = fl.c; for (const [k, was, now, K] of fl.moves) say(`   підсвітка застрягла — розкладено колами: ${B1[H.passes[k].si].name} — кіл ${K}, збіг ${Math.round(was * 100)}% → ${Math.round(now * 100)}%`); }
        if (TIME && fs.existsSync(`${D}/bassn.json`)) {
          const bn = JSON.parse(fs.readFileSync(`${D}/bassn.json`, 'utf8')), sg = rebuildSung(M, meta, B1, R, bn.pc, bn.hop, H); mt.c = sg.c;
          for (const k of new Set(sg.moves.map(x => x[0]))) say(`   за басом, частина цілком: ${B1[H.passes[k].si].name} — ${sg.moves.filter(x => x[0] === k).map(x => `${x[1]} ${x[2]}→${x[3]}`).join('; ')}`);
        }
        for (const [k, was, now, n0, n1] of pl.moves) say(`   без слів, зі звуку наново: ${B1[H.passes[k].si].name} — збіг ${Math.round(was * 100)}% → ${Math.round(now * 100)}%, акордів ${n0} → ${n1}`);
      } catch (ex) { say('   частини без слів:', String(ex.stderr || ex).trim().split('\n').pop()); }
    }
    if (TIME && fs.existsSync(`${D}/segs.json`)) { const h = harmonyLate(mt.c, JSON.parse(fs.readFileSync(`${D}/segs.json`, 'utf8')), mt.m.map(x => x[0]), held, m0.timing.mt.hc || []); mt.c = h.c; if (h.moves.length) say(`   гармонія звучить раніше за підсвітку: ${h.moves.map(x => `${x[0]} ${x[1]}→${x[2]}`).join('; ')}`); }
    if (TIME) { const f = firstInPart(mt.c, mt.m, m0.timing.mt.hc); mt.c = f.c; for (const x of f.moves) say(`   перший акорд — у своїй частині: ${x[0]} ${x[1]}→${x[2]}`); }
    // ── 4д. Слух (ear.py): акорди, яких у тексті бракує або які там не ті, — лише зі звуку доріжок, усі повтори частини разом. Береться по частинах
    // і лише там, де світиться помітно більше того, що звучить. Текст, який правила людина, не чіпаємо
    let ear = null;
    if (!TIME && !m0.hand && !m0.timing.mt.by && !m0.timing.mt.hc?.length && fs.existsSync(`${D}/ear.npz`)) try {
      const H = chordHints(M, meta, B1), secs = sungLines(body, B1.map(s => s.name)), song = {}, WT = M.wordTrack(meta, M.timingOf(meta, B1, 'mt'), B1, 'mt');
      for (const p of H.passes) {
        const ws = WT.filter(w => w.run === p.run && w.t >= p.t0 - 0.6 && w.t < p.t1 - 0.05).sort((a, b) => a.t - b.t); if (!p.words || ws.length !== p.words) continue;
        p[ws.every(w => w.exact) ? 'ws' : 'we'] = ws.map(w => [w.t, w.t + (w.dur || 0.3)]);
      }
      secs.forEach((s, si) => { if (s) song[si] = s.lines; });
      const files = st.map(x => { const own = TRACKS && path.join(TRACKS, path.basename(x[2])); return [own && fs.existsSync(own) ? own : `${D}/st/${x[0]}.mp3`, x[1], x[2], x[0]]; });
      fs.writeFileSync(`${D}/ear-in.json`, JSON.stringify({ passes: H.passes, c: mt.c, time: meta.time, bpm: meta.bpm, files, song, ears: heardLetters(id), words: B1.map(s => M.sectionWords(s).map(w => w.text)), wa: mt.wa, l: mt.l, ln: mt.ln }));
      sh(PY, ['-I', `${HERE}/ear.py`, D], env);
      const E = JSON.parse(fs.readFileSync(`${D}/ear.json`, 'utf8')), next = putEar(body, B1.map(s => s.name), E.text), B2 = M.parseSong(next);
      say(`   на слух (${E.grid}): світиться те, що звучить — ${Math.round(E.was * 100)}%, може — ${Math.round(E.now * 100)}%`);
      const found = E.found || 0;   // проходи, яких у розмітці не було: слова, акорди й мітки — лише разом
      if (E.words && !found && (E.words.add || E.words.moved)) { mt.wa = E.words.wa; if (mt.l) mt.l = E.words.l; if (mt.ln) mt.ln = E.words.ln; say(`   слова за записом: додано ${E.words.add}, пересунуто ${E.words.moved}`); }
      if ((next !== body || found) && B2.length === B1.length && B2.every((s, i) => W(s) === W(B1[i]) && (E.take.includes(i) || K(s) === K(B1[i])))) {
        if (Object.keys(E.text).length > E.take.length) say(`   акорди над складами, які чути в записі: частин ${Object.keys(E.text).length}`);
        for (const si of E.take) say(`   акорди зі звуку: ${B1[si].name} — ${K(B1[si]) || '—'} → ${E.seq[si].join(' ')} (${Math.round(E.part[si][0] * 100)}% → ${Math.round(E.part[si][1] * 100)}%)`);
        const end = mt.m.at(-1)?.[1] === -1 ? [mt.m.at(-1)] : []; ear = E; body = next; B1 = B2;
        if (found && E.words) { mt.wa = E.words.wa; if (mt.l) mt.l = E.words.l; if (mt.ln) mt.ln = E.words.ln; }
        if (found) { say(`   додано проходів, які співають: ${found}`); }
        mt.c = E.c; mt.m = [...E.m.map((t, k) => [t, E.si[k]]), ...end.filter(x => x[0] > E.m.at(-1))]; mt.s = M.sheetPrints(B1);
      }
    } catch (ex) { say('   на слух:', String(ex.stderr || ex).trim().split('\n').pop()); }
    fs.rmSync(`${D}/st`, { recursive: true, force: true });
    mt.c = ownNo(mt.c, mt.m, B1.map(x => K(x).split(' ').filter(Boolean).length));
    // Поставлене людиною — останнє слово за нею
    const hand = keepHandTimes(m0.timing.mt.c, mt.c, m0.timing.mt.hc); mt.c = hand.c;
    if (hand.n) say(`   поставлені вручну — на місці: ${hand.n}`);
    const s0 = litOf(m0, B0); let s1 = litOf(meta, B1);
    if (TIME && s1 < s0) {
      const k = keepSure(m1.timing.mt.c, mt.c, mt.m.map(x => x[0]), c => { const w = mt.c; mt.c = c; try { return litOf(meta, B1); } finally { mt.c = w; } }, s0);
      if (k.back.length) { mt.c = k.c; s1 = k.n; say(`   лишаю в своїй частині: ${k.back.map(x => `${x[0]} ${x[1]}→${x[2]}`).join('; ')}`); }
    }
    if (s1 < s0 && !ear) { say(`— новий час гірший за той, що є (акордів на місці: ${s0} → ${s1}), тож лишили як було`); continue; }
    const m0t = m0.timing.mt;
    // ── 4е. Частину, яку в якомусь проході співають не всю, — на дві: текст, порядок, англійська, час. Текст людини й підтверджене не чіпаємо;
    // у хмарі — лише коли застосунок приймає порядок і англійську разом із текстом (таблиця can)
    let parts = null;
    if (!TIME && !m0.hand && !m0.ok && !['claude', 'hand'].includes(m0.timing.mt.src) && !m0.timing.mt.by && !m0.sbg && !m0.lvb && can('parts')) try {
      parts = splitSung({ body, order: meta.order, en: meta.en, en_sub: meta.en_sub, timing: meta.timing }, si => (B1[si] ? M.sectionWords(B1[si]).length : -1));
      const B2 = parts && M.parseSong(parts.body);
      if (parts && B2.map(W).join(' ') === B1.map(W).join(' ')) {
        for (const [was, now] of parts.made) say(`   співають не всю — поділено: ${was} → ${now.join(' + ')}`);
        body = parts.body; B1 = B2; meta.order = parts.order; meta.en = parts.en; Object.assign(mt, parts.timing.mt, { s: M.sheetPrints(B2) });
        for (const k of Object.keys(meta.timing)) if (k !== 'mt') { if (parts.timing[k] !== meta.timing[k] && parts.timing[k]?.s) parts.timing[k].s = M.sheetPrints(B2); meta.timing[k] = parts.timing[k]; }
      } else parts = null;
    } catch (ex) { parts = null; say('   поділ частин:', String(ex.message || ex)); }
    const changed = body !== (SEED ? b0 : r.body || '') || JSON.stringify(mt.c) !== JSON.stringify(m0t.c) || JSON.stringify(mt.m) !== JSON.stringify(m0t.m) || ['ln', 'wa', 'l'].some(k => JSON.stringify(mt[k] || []) !== JSON.stringify(m0t[k] || []));
    for (const a of pr.adds || []) say(`   пропоную додати ${a.ch} (частина ${a.si + 1}, ${a.t.map(t => t.toFixed(1) + ' с').join(', ')}) — не вписано`);
    if (TIME) nt = mt.c.filter(x => !m0t.c.some(y => y[1] === x[1] && Math.abs(x[0] - y[0]) <= 0.02)).length;
    if (!changed && !m0t.rt && !TIME) { say('✓ змін немає — акорди вже на місці'); continue; }
    if (TIME && !nt && !heard && imp.skip.some(x => /погано збігається/.test(x))) { say('— звук погано збігається з розміткою, час акордів не перевірено'); continue; }
    const what = [TIME && (nt ? `поправлено час акордів: ${nt}` : 'змін немає — акорди вже на місці'), !TIME && pr.moves?.length && `на інше слово ${pr.moves.length}`, !TIME && pr.snaps?.length && `на початок складу ${pr.snaps.length}`, imp.changed && 'розмітка за звуком', re && 'час акордів зібрано наново за звуком', grid && 'акорди на долях за кліком', ear && `акорди зі звуку — частин ${ear.take.length}, над складами — ${Object.keys(ear.text).length}`, np && `пропущені проходи ${np}`, loops.size && 'кола акордів на всю частину'].filter(Boolean).join(', ');
    let set = `json_set(meta, '$.timing.mt.c', json('${q(JSON.stringify(mt.c))}'), '$.timing.mt.m', json('${q(JSON.stringify(mt.m))}'), '$.timing.mt.s', json('${q(JSON.stringify(mt.s))}')${['wa', 'l'].filter(k => mt[k] && JSON.stringify(mt[k]) !== JSON.stringify(m0t[k])).map(k => `, '$.timing.mt.${k}', json('${q(JSON.stringify(mt[k]))}')`).join('')}${mt.ln && JSON.stringify(mt.ln) !== JSON.stringify(m0t.ln) ? `, '$.timing.mt.ln', json('${q(JSON.stringify(mt.ln))}')` : ''}`;
    if (m0.ok && !TIME) set += `, '$.ok.re', json('${q(JSON.stringify({ at: new Date().toISOString(), why: 'Акорди над складами за звуком треків: ' + what }))}')`;
    if (parts) for (const [k, v] of [['$.order', meta.order], ['$.en', meta.en], ...Object.entries(meta.timing).filter(([k]) => k !== 'mt').map(([k, v]) => [`$.timing."${k}"`, v])]) if (v !== undefined) set += typeof v === 'string' ? `, '${k}', '${q(v)}'` : `, '${k}', json('${q(JSON.stringify(v))}')`;
    set += ')';
    if (TIME) set = `json_set(json_remove(${set}, '$.timing.mt.rt'), '$.timing.mt.au', '${new Date().toISOString()}')`;
    const g = [`id = ${id}`, `kind = 'song'`, `length(body) = ${[...(r.body || '')].length}`,
      m0.hand?.at ? `json_extract(meta,'$.hand.at') = '${q(m0.hand.at)}'` : `json_extract(meta,'$.hand.at') IS NULL`,
      m0t.at ? `json_extract(meta,'$.timing.mt.at') = '${q(m0t.at)}'` : `json_extract(meta,'$.timing.mt.at') IS NULL`];
    const sql = `UPDATE resources SET meta = ${set}${body !== (SEED ? b0 : r.body || '') ? `, body = '${q(body)}'` : ''} WHERE ${g.join(' AND ')};\nDELETE FROM kv_cache WHERE key LIKE 'ext:songs%';\n`;
    fs.writeFileSync(`${D}/write.sql`, sql);
    fs.writeFileSync(`${D}/after.json`, JSON.stringify({ body, meta }));
    if (!APPLY) { say(`✓ готово до запису (${what}) — без --apply нічого не пишу; ${D}/write.sql`); continue; }
    if (SEED) throw new Error('--seed — лише для перевірки, не для запису');
    const hist = path.join(process.env.HOME || '', '.grace-analyzer/history', String(id));
    if (fs.existsSync(path.dirname(hist))) { fs.mkdirSync(hist, { recursive: true }); const t = new Date().toISOString().slice(0, 16).replace(/:/g, ''); fs.writeFileSync(`${hist}/${t}-chordfit-meta.json`, r.meta); fs.writeFileSync(`${hist}/${t}-chordfit-body.txt`, r.body || ''); }
    const res = d1(['--file', `${D}/write.sql`]);
    const n = res[0]?.meta?.changes ?? res[0]?.results?.length;
    const [v] = d1(['--command', `SELECT body, json_extract(meta, '$.timing.mt.c') c FROM resources WHERE id = ${id}`])[0].results;
    if (v?.body !== body || v?.c !== JSON.stringify(mt.c)) { say(`— пісню змінили під час аналізу (${n ?? 0} змін), не записано — запустіть ще раз`); continue; }
    say(`✓ записано: ${what}${nt && !TIME ? `, час ${nt}` : ''}`);
  } catch (ex) {
    bad++; say('— помилка:', String(ex.stderr || ex.message || ex).trim().split('\n').slice(-3).join(' | ').slice(0, 400));
  }
}
process.exit(bad && bad === ids.length ? 1 : 0);
