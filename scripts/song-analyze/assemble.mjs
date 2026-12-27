import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { loadMusic } from "../music-check.mjs";
const here = path.dirname(fileURLToPath(import.meta.url));
const norm = (s) => String(s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[’'ʼ`]/g, "").replace(/[ії]/g, "и").replace(/й/g, "и").replace(/є/g, "е").replace(/ґ/g, "г").replace(/[^\p{L}\p{N}]+/gu, "");
function sim(a, b) {
  if (!a || !b) return 0;
  if (a === b) return 1;
  const n = a.length, m = b.length;
  let prev = Array.from({ length: m + 1 }, (_, j) => j);
  for (let i = 1; i <= n; i++) {
    const cur = [i];
    for (let j = 1; j <= m; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = cur;
  }
  return 1 - prev[m] / Math.max(n, m);
}
function phrasesOf(asr, gap = 0.55) {
  const out = [];
  for (const seg of asr) {
    let cur = null;
    for (const [t, e, w] of seg.w || []) {
      const k = norm(w);
      if (!k) continue;
      const lastW = cur && cur.words[cur.words.length - 1];
      if (lastW && t - cur.e <= gap && (/^\s*[-–‑]/.test(w) || lastW.hy)) {
        lastW.k += k;
        lastW.e = e;
        lastW.hy = /[-–‑]\s*$/.test(w);
        cur.e = e;
        continue;
      }
      if (!cur || t - cur.e > gap) {
        cur = { t, e, words: [] };
        out.push(cur);
      }
      cur.words.push({ t, e, k, hy: /[-–‑]\s*$/.test(w) });
      cur.e = e;
    }
  }
  return out;
}
function alignWords(asr, flat) {
  const S = flat.length, G = S;
  if (!S || !asr.length) return [];
  const L = Math.log;
  const starts = flat.map((w, i) => i).filter((i) => flat[i].wi === flat[i].w0);
  const secStarts = starts.filter((i) => flat[i].li === 0);
  const pSec = L(0.3 / secStarts.length), pAnyLine = L(4e-3 / starts.length);
  const sec2 = starts.filter((i) => flat[i].li === 1), pSec2 = L(0.04 / secStarts.length);
  const emit = asr.map((a) => {
    const e = new Float64Array(S + 1);
    for (let s2 = 0; s2 < S; s2++) e[s2] = L(Math.max(0.04, sim(a.k, flat[s2].k)));
    e[G] = L(0.15);
    return e;
  });
  let dp = new Float64Array(S + 1).fill(-Infinity);
  for (const s2 of secStarts) dp[s2] = emit[0][s2];
  for (const s2 of starts) dp[s2] = Math.max(dp[s2], emit[0][s2] + L(0.2));
  dp[G] = emit[0][G] + L(0.2);
  const back = [];
  for (let t = 1; t < asr.length; t++) {
    const nd = new Float64Array(S + 1).fill(-Infinity), bk = new Int32Array(S + 1).fill(-1);
    const put = (to, v, from) => {
      if (v > nd[to]) {
        nd[to] = v;
        bk[to] = from;
      }
    };
    let best = -Infinity, bi = 0, bestEnd = -Infinity, be = 0;
    for (let s2 = 0; s2 <= S; s2++) {
      const v = dp[s2];
      if (v === -Infinity) continue;
      if (v > best) {
        best = v;
        bi = s2;
      }
      if (s2 === G) {
        put(G, v + L(0.5), G);
        continue;
      }
      const w = flat[s2], end = !flat[s2 + 1] || flat[s2 + 1].line !== w.line;
      if (!end) put(s2 + 1, v + L(0.8), s2);
      if (!end && flat[s2 + 2] && flat[s2 + 2].line === w.line) put(s2 + 2, v + L(0.04), s2);
      put(s2, v + L(0.04), s2);
      if (end) {
        const nx = flat[s2 + 1];
        if (nx && nx.si === w.si) put(s2 + 1, v + L(0.6), s2);
        if (v > bestEnd) {
          bestEnd = v;
          be = s2;
        }
      }
      put(G, v + L(0.03), s2);
    }
    const fromG = dp[G];
    for (const s0 of secStarts) {
      put(s0, bestEnd + pSec, be);
      put(s0, fromG + pSec, G);
    }
    for (const s0 of sec2) {
      put(s0, bestEnd + pSec2, be);
      put(s0, fromG + pSec2, G);
    }
    for (const s0 of starts) put(s0, best + pAnyLine, bi);
    for (let s2 = 0; s2 <= S; s2++) if (nd[s2] > -Infinity) nd[s2] += emit[t][s2];
    back.push(bk);
    dp = nd;
  }
  let s = 0;
  for (let i = 1; i <= S; i++) if (dp[i] > dp[s]) s = i;
  const path2 = [s];
  for (let t = back.length - 1; t >= 0; t--) {
    s = back[t][s];
    path2.push(s);
  }
  path2.reverse();
  return asr.map((a, t) => ({ ...a, s: path2[t] === G ? -1 : path2[t], q: path2[t] === G ? 0 : sim(a.k, flat[path2[t]].k) }));
}
function passesOf(words, flat) {
  const passes = [];
  let prev = -1;
  for (const w of words) {
    if (w.s < 0) continue;
    const f = flat[w.s], last = passes[passes.length - 1];
    if ((!last || last.si !== f.si) && w.q < 0.6) continue;
    const fresh = !last || last.si !== f.si || f.li === 0 && f.wi === f.w0 && prev >= 0 && flat[prev].line !== f.line && flat[prev].li >= f.li;
    if (fresh) passes.push({ si: f.si, t: w.t, e: w.e, rows: [] });
    const cur = passes[passes.length - 1];
    cur.e = w.e;
    const row = cur.rows[cur.rows.length - 1];
    if (row && row.line === f.line && w.s >= row.last) {
      row.e = w.e;
      row.last = w.s;
      row.n++;
    } else cur.rows.push({ line: f.line, li: f.li, t: w.t, e: w.e, first: w.s, last: w.s, n: 1 });
    prev = w.s;
  }
  return passes.filter((p) => p.rows.reduce((a, r) => a + r.n, 0) >= 3);
}
function secName(n) {
  const s = String(n || "").toLowerCase().replace(/\(×\d+\)|\(x\d+\)/g, "").trim();
  const en = /^([a-z][a-z -]*?\d*)\s*(\(|$)/.exec(s);
  if (en) return en[1].replace(/\s+/g, " ").trim();
  let u = s.replace(/\s+/g, " ").trim();
  for (const [re, to] of UK_SEC) if (re.test(u)) {
    u = u.replace(re, to);
    break;
  }
  return u;
}
const UK_SEC = [
  [/^куплет/, "verse"],
  [/^перед ?приспів/, "pre-chorus"],
  [/^після приспіву/, "post-chorus"],
  [/^приспів/, "chorus"],
  [/^рефрен/, "refrain"],
  [/^(бридж|брідж|міст)/, "bridge"],
  [/^вступ/, "intro"],
  [/^(програш|інструментал)/, "instrumental"],
  [/^(тег|повтор)/, "tag"],
  [/^(кінцівка|закінчення)/, "ending"],
  [/^аутро/, "outro"],
  [/^вамп/, "vamp"],
  [/^інтерлюдія/, "interlude"]
];
const SEMI = { C: 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3, E: 4, F: 5, "F#": 6, Gb: 6, G: 7, "G#": 8, Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11, H: 11, Cb: 11 };
const pc = (ch) => {
  const m = /^([A-H][#b]?)/.exec(String(ch || ""));
  return m && SEMI[m[1]] != null ? SEMI[m[1]] : -1;
};
function chordAnchors(sec) {
  const out = [];
  let base = 0;
  for (const segs of sec?.lines || []) {
    let text = "";
    const at = [];
    for (const g of segs) {
      if (g.chord) at.push([text.length, g.chord]);
      text += g.text || "";
    }
    const words = [];
    for (const mt of text.matchAll(/\S+/g)) if (/[\p{L}\p{N}]/u.test(mt[0])) words.push([mt.index, mt.index + mt[0].length]);
    for (const [o, ch] of at) {
      if (!/^[A-H]/.test(ch)) continue;
      if (!words.length) {
        out.push({ ch, wi: null, tail: false });
        continue;
      }
      let k = words.findIndex(([a, b]) => o < b);
      if (k < 0) out.push({ ch, wi: base + words.length - 1, tail: true });
      else {
        const [a, b] = words[k];
        out.push({ ch, wi: base + k, tail: false, frac: o > a ? (o - a) / Math.max(1, b - a) : 0 });
      }
    }
    base += words.length;
  }
  return out;
}
function textChords({ sheet, passes, aligned, flat, audio, bar }) {
  const changes = [];
  let prev = "";
  for (const [x, ch] of audio) {
    if (ch && ch !== prev) changes.push([x, pc(ch)]);
    prev = ch;
  }
  const snapTo = (t, ch, lo, hi) => {
    const p = pc(ch);
    let best = null;
    for (const [x, q] of changes) if (q === p && Math.abs(x - t) <= 0.5 && x > lo && x < hi && (best == null || Math.abs(x - t) < Math.abs(best - t))) best = x;
    return best ?? t;
  };
  const fromText = [], windows = [];
  for (const p of passes) {
    const anchors = chordAnchors(sheet[p.si]);
    if (!anchors.some((a) => a.wi != null)) continue;
    const T = /* @__PURE__ */ new Map(), E = /* @__PURE__ */ new Map();
    for (const w of aligned) {
      if (w.s < 0 || w.t < p.t - 0.3 || w.t > p.e + 0.3) continue;
      const f = flat[w.s];
      if (f.si !== p.si || T.has(f.wi)) continue;
      T.set(f.wi, w.t);
      E.set(f.wi, w.e);
    }
    if (T.size < 2) continue;
    const known = [...T.keys()].sort((a, b) => a - b);
    const tOf = (wi) => {
      if (T.has(wi)) return T.get(wi);
      const a = known.filter((k) => k < wi).pop(), b = known.find((k) => k > wi);
      if (a == null || b == null) return null;
      return T.get(a) + (T.get(b) - T.get(a)) * (wi - a) / (b - a);
    };
    const lo = p.t - Math.max(1, bar), hi = p.e + Math.max(1.5, bar);
    windows.push([lo, hi]);
    let last = lo;
    for (const a of anchors) {
      if (a.wi == null) continue;
      let t = a.tail ? E.get(a.wi) ?? (tOf(a.wi) != null ? tOf(a.wi) + 0.4 : null) : tOf(a.wi);
      if (t != null && !a.tail && a.frac && E.has(a.wi)) t += a.frac * Math.max(0, E.get(a.wi) - T.get(a.wi));
      if (t == null) continue;
      t = snapTo(t, a.ch, last, hi);
      if (t <= last) t = last + 0.05;
      fromText.push([Math.round(t * 100) / 100, a.ch]);
      last = t;
    }
  }
  if (!fromText.length) return null;
  const inside = (x) => windows.some(([a, b]) => x >= a && x < b);
  const out = [...audio.filter(([x]) => !inside(x)), ...fromText].sort((a, b) => a[0] - b[0]);
  return out.filter((c, i) => i === 0 || c[1] !== out[i - 1][1]);
}
async function assemble(dir, body, opts = {}) {
  const m = await loadMusic(path.join(here, "../../web/src/music.jsx"));
  const uk = m.parseSong(body);
  const secs = m.sheetPrints(uk);
  const sheet = opts.sung ? m.parseSong(opts.sung) : uk;
  const toUk = sheet === uk ? sheet.map((_, i) => i) : (() => {
    const used2 = /* @__PURE__ */ new Set();
    return sheet.map((sec) => {
      const n = secName(sec.name);
      const i = uk.findIndex((u, k) => !used2.has(k) && secName(u.name) === n);
      const j = i >= 0 ? i : uk.findIndex((u) => secName(u.name) === n);
      if (j >= 0) used2.add(j);
      return j;
    });
  })();
  const lines = [], flat = [];
  sheet.forEach((sec, si) => {
    const words = m.sectionWords(sec);
    const byLine = /* @__PURE__ */ new Map();
    words.forEach((w, wi) => {
      if (!byLine.has(w.line)) byLine.set(w.line, []);
      byLine.get(w.line).push({ ...w, wi });
    });
    [...byLine.values()].forEach((ws, li) => {
      lines.push({ si, li, w0: ws[0].wi, n: ws.length, k: ws.map((w) => norm(w.text)).join("") });
      ws.forEach((w) => flat.push({ si, li, line: lines.length - 1, wi: w.wi, w0: ws[0].wi, k: norm(w.text) }));
    });
  });
  const read = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
  const { beats = [], downbeats = [] } = read("beats.json");
  const chords = fs.existsSync(path.join(dir, "chords.json")) ? read("chords.json") : { c: [] };
  const asr = fs.existsSync(path.join(dir, "words.json")) ? read("words.json") : [];
  const dur = opts.duration || (beats.length ? beats[beats.length - 1] + 1 : 0);
  const bars = downbeats.length > 2 ? downbeats.slice(1).map((d, i) => d - downbeats[i]).sort((a, b) => a - b) : [];
  const bar = bars.length ? bars[bars.length >> 1] : 0;
  const snap = (t) => {
    const d = downbeats.filter((x) => x <= t + 0.15).pop();
    return d != null && t - d < bar * 0.6 ? d : t;
  };
  const asrWords = phrasesOf(asr).flatMap((p) => p.words);
  const aligned = alignWords(asrWords, flat);
  const passes = passesOf(aligned, flat);
  const empty = uk.map((s, i) => ({ i, name: s.name || "", words: m.sectionWords(s).length })).filter((x) => !x.words);
  const kind = (n) => /intro|вступ/i.test(n) ? "intro" : /outro|кінц|аутро|ending|закінч/i.test(n) ? "outro" : /інстр|програш|instr|interlude|turn/i.test(n) ? "inst" : "";
  const intro = empty.find((x) => kind(x.name) === "intro") || empty.find((x) => x.i === 0), inst = empty.find((x) => kind(x.name) === "inst"), outro = empty.find((x) => kind(x.name) === "outro");
  const marks = [];
  const start = downbeats[0] ?? beats[0] ?? 0;
  if (intro && passes[0] && passes[0].t - start > 2) marks.push([Math.round(start * 10) / 10, intro.i]);
  passes.forEach((p, k) => {
    const prev = passes[k - 1];
    if (inst && prev && p.t - prev.e > Math.max(6, bar * 3)) marks.push([Math.round(snap(prev.e + 0.5) * 10) / 10, inst.i]);
    if (toUk[p.si] >= 0) marks.push([Math.round(snap(p.t) * 10) / 10, toUk[p.si]]);
  });
  const lastVoc = passes.length ? passes[passes.length - 1].e : 0;
  if (outro && dur - lastVoc > 6) marks.push([Math.round(snap(lastVoc + 0.5) * 10) / 10, outro.i]);
  marks.push([Math.round(dur * 10) / 10, -1]);
  marks.sort((a, b) => a[0] - b[0]);
  for (let i = marks.length - 1; i > 0; i--) if (marks[i][0] - marks[i - 1][0] < 0.5 && marks[i][1] !== -1) marks.splice(i - 1, 1);
  const l = [];
  if (sheet === uk) for (const p of passes) for (const r of p.rows) {
    const A = flat[r.first], B = flat[r.last];
    l.push([Math.round(r.t * 100) / 100, A.si, A.wi, Math.round((r.e - r.t) * 100) / 100, B.wi + 1]);
  }
  const ln = [];
  if (sheet === uk) for (const p of passes) {
    const seen = /* @__PURE__ */ new Set();
    for (const r of p.rows) {
      const A = flat[r.first];
      if (seen.has(A.li)) continue;
      seen.add(A.li);
      ln.push([Math.round(r.t * 100) / 100, A.si, A.li]);
    }
  }
  const wa = [];
  if (sheet === uk) for (const p of passes) {
    const seen = /* @__PURE__ */ new Set();
    for (const w of aligned) {
      if (w.s < 0 || w.q < 0.5 || w.t < p.t - 0.05 || w.t > p.e + 0.05 || seen.has(w.s)) continue;
      const f = flat[w.s];
      if (f.si !== p.si) continue;
      seen.add(w.s);
      wa.push([Math.round(w.t * 100) / 100, f.si, f.wi, Math.round(Math.max(0.1, (w.e || w.t + 0.4) - w.t) * 100) / 100]);
    }
  }
  let chorded = "";
  if (opts.chords && chords.c?.length) {
    const at = (t) => {
      let v = "";
      for (const [x, ch] of chords.c) {
        if (x > t + 0.05) break;
        v = ch;
      }
      return v;
    };
    const wordT = /* @__PURE__ */ new Map();
    for (const w of aligned) if (w.s >= 0 && w.q >= 0.5 && !wordT.has(w.s)) wordT.set(w.s, w.t);
    const markAt = (si) => marks.find((x) => x[1] === si);
    const out = [];
    uk.forEach((sec, si) => {
      const ws = m.sectionWords(sec), rows = [];
      if (!ws.length) {
        const mk = markAt(si), nx = mk && marks[marks.indexOf(mk) + 1];
        const cells = [];
        if (mk && bar) for (let t = mk[0]; t < (nx ? nx[0] : mk[0] + bar * 4) - bar * 0.3 && cells.length < 12; t += bar) cells.push(at(t + 0.1));
        const shown = cells.filter((x, i) => x && x !== cells[i - 1]);
        out.push(`[${sec.name}]
${shown.length ? `| ${shown.map((x) => `[${x}]`).join(" | ")} |` : ""}`.trim());
        return;
      }
      const T = ws.map((w, wi) => wordT.get(flat.findIndex((f) => f.si === si && f.wi === wi)) ?? null);
      const known = T.map((t, i) => t == null ? -1 : i).filter((i) => i >= 0);
      for (let k = 0; k + 1 < known.length; k++) {
        const a = known[k], b = known[k + 1];
        for (let i = a + 1; i < b; i++) T[i] = T[a] + (T[b] - T[a]) * (i - a) / (b - a);
      }
      const put = ws.map(() => []), tail = [];
      if (known.length) {
        const f0 = known[0], t0 = T[f0], t1 = T[known[known.length - 1]];
        put[f0].push(at(t0 + 0.05));
        for (const [x, ch] of chords.c) {
          if (x <= t0 + 0.05 || x >= t1 + Math.max(1.5, bar)) continue;
          let j = -1;
          T.forEach((t, i) => {
            if (t != null && (j < 0 || Math.abs(t - x) < Math.abs(T[j] - x))) j = i;
          });
          if (Math.abs(T[j] - x) > 0.45) j = T.findIndex((t) => t != null && t > x);
          (j >= 0 ? put[j] : tail).push(ch);
        }
      }
      let last = null, line = -1, row = "";
      const chordsOf = (list) => list.filter((ch) => ch && ch !== last && (last = ch)).map((ch) => `[${ch}]`).join(" ");
      ws.forEach((w, wi) => {
        if (w.line !== line) {
          if (line >= 0) rows.push(row.trim());
          row = "";
          line = w.line;
        }
        row += chordsOf(put[wi]) + w.text + " ";
      });
      const tc = chordsOf(tail);
      rows.push((row.trim() + (tc ? " " + tc : "")).trim());
      out.push(`[${sec.name}]
${rows.join("\n")}`);
    });
    chorded = out.join("\n\n");
  }
  const cText = !opts.chords && sheet === uk ? textChords({ sheet, passes, aligned, flat, audio: chords.c || [], bar }) : null;
  const timing = {
    m: marks,
    s: secs,
    at: (/* @__PURE__ */ new Date()).toISOString(),
    src: "analyzer",
    ...cText ? { c: cText, ct: 1 } : chords.c?.length ? { c: chords.c } : {},
    ...l.length ? { l } : {},
    ...ln.length ? { ln } : {},
    ...wa.length ? { wa } : {},
    ...bar ? { b: Math.round(bar * 100) / 100 } : {}
  };
  const used = aligned.filter((w) => w.s >= 0).length;
  const report = {
    bpm: beats.length > 2 ? Math.round(600 / ((beats[beats.length - 1] - beats[0]) / (beats.length - 1))) / 10 : 0,
    key: chords.key || "",
    chordsFrom: cText ? "text" : "audio",
    bar: Math.round(bar * 100) / 100,
    words: asrWords.length,
    matched: used,
    passes: passes.map((p) => `${Math.round(p.t)}с ${sheet[p.si].name || "#" + p.si}`),
    sectionsSeen: [...new Set(passes.map((p) => p.si))].length,
    sections: sheet.filter((s) => m.sectionWords(s).length).length,
    sung: opts.sung ? "en" : "uk"
  };
  return { timing, report, chorded };
}
if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const [dir, txt] = process.argv.slice(2);
  const sung = process.argv.includes("--sung") ? fs.readFileSync(process.argv[process.argv.indexOf("--sung") + 1], "utf8") : "";
  const out = process.argv.includes("--out") ? process.argv[process.argv.indexOf("--out") + 1] : path.join(dir, "timing.json");
  const { timing, report, chorded } = await assemble(dir, fs.readFileSync(txt, "utf8"), { sung, chords: process.argv.includes("--chords") });
  fs.writeFileSync(out, JSON.stringify(timing));
  if (chorded) fs.writeFileSync(path.join(dir, "song-chords.txt"), chorded);
  console.log(JSON.stringify(report, null, 1));
  console.log("m:", JSON.stringify(timing.m));
}
export {
  alignWords,
  assemble,
  chordAnchors,
  norm,
  passesOf,
  pc,
  phrasesOf,
  secName,
  sim,
  textChords
};
