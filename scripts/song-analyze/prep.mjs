// Текст пісні для підготовки без запису (prep.py): частини з рядками — українські слова й ті, що співають в оригіналі (meta.en_sub каже, який
// англійський рядок якому відповідає), — і акорди: над котрим рядком (li) і де в ньому (f — частка рядка; li −1 — частина без слів).
// node prep.mjs <файл {body, sub}> → JSON [{ name, lines, sung, toks: [{ ch, li, f }] }]; порядок акордів — як номер у розмітці (rec.c[2])
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';
import { loadMusic } from '../music-check.mjs';
import { enOf, subKey, subMap } from '../../shared/enSub.js';

export function prepText(M, body, sub) {
  const map = subMap(sub);
  let prev = '';
  return M.parseSong(body).map(sec => {
    const lines = [], sung = [], toks = [];
    for (const segs of sec.lines || []) {
      const text = segs.map(g => g.text || '').join(''), has = /\p{L}{2}|\p{L}/u.test(text), len = Math.max(1, text.trimEnd().length);
      let at = 0;
      for (const g of segs) { if (g.chord) toks.push({ ch: g.chord, li: has ? lines.length : lines.length - 1, f: has ? Math.min(1, at / len) : 1 }); at += (g.text || '').length; }
      if (!has) continue;
      const k = subKey(text), e = enOf(map, k, prev); prev = k;
      lines.push(text.replace(/\s+/g, ' ').trim()); sung.push(e ? String(e[0]).replace(/\//g, ' ').replace(/\s+/g, ' ').trim() : '');
    }
    if (!lines.length) toks.forEach(t => { t.li = -1; });
    return { name: sec.name || '', lines, sung, toks };
  });
}

if (import.meta.url === pathToFileURL(process.argv[1] || '').href) {
  const { body, sub } = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  console.log(JSON.stringify(prepText(await loadMusic(), body, sub)));
}
