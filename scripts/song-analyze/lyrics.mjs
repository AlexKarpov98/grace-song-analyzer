import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { norm, sim } from "./assemble.mjs";
const r2 = (x) => Math.round(x * 100) / 100;
function linesOf(asr, downbeats = []) {
  const words = asr.flatMap((s) => (s.w || []).map(([t, e, w]) => ({ t, e, w: String(w).trim() }))).filter((x) => x.w && norm(x.w));
  if (!words.length) return [];
  const bars = downbeats.slice(1).map((d, i) => d - downbeats[i]).sort((a, b) => a - b);
  const bar = bars.length ? bars[bars.length >> 1] : 0;
  if (!bar) {
    const out2 = [];
    let cur = null;
    for (const x of words) {
      if (!cur || x.t - cur.e > 0.5 || cur.words.length >= 9) {
        cur = { t: x.t, e: x.e, words: [] };
        out2.push(cur);
      }
      cur.words.push(x);
      cur.e = x.e;
    }
    for (const l of out2) l.k = l.words.map((w) => norm(w.w)).join("");
    return out2;
  }
  const per = Math.max(1, Math.min(4, Math.round(5.5 / bar)));
  const starts = words.filter((w, i) => !i || w.t - words[i - 1].e > 0.3).map((w) => w.t);
  let phase = 0, best = -1;
  for (let p = 0; p < per; p++) {
    const e = downbeats.filter((_, i) => i % per === p);
    const hit = starts.filter((t) => e.some((d) => t >= d - bar * 0.35 && t < d + bar * 0.2)).length;
    if (hit > best) {
      best = hit;
      phase = p;
    }
  }
  const edges = [downbeats[0] - bar * per, ...downbeats.filter((_, i) => i % per === phase)].filter((d, i) => i || phase);
  const out = [];
  for (let i = 0; i < edges.length; i++) {
    const t0 = edges[i] - bar * 0.25, t1 = (edges[i + 1] ?? Infinity) - bar * 0.25;
    const ws = words.filter((w) => w.t >= t0 && w.t < t1);
    if (ws.length) out.push({ t: ws[0].t, e: ws[ws.length - 1].e, words: ws, unit: i });
  }
  for (const l of out) l.k = l.words.map((w) => norm(w.w)).join("");
  return out.filter((l) => l.k.length >= 2);
}
function sectionsOf(lines, bar = 2.5, dur = 0) {
  const n = lines.length;
  const cl = new Array(n).fill(-1);
  let k = 0;
  for (let i = 0; i < n; i++) {
    if (cl[i] >= 0) continue;
    cl[i] = k;
    for (let j = i + 1; j < n; j++) if (cl[j] < 0 && sim(lines[i].k, lines[j].k) >= 0.55) cl[j] = k;
    k++;
  }
  const used = new Array(n).fill(null);
  const occ = [];
  const names = ["Chorus", "Refrain", "Bridge", "Tag"];
  for (const name of names) {
    let best = null;
    for (let len = Math.min(10, n >> 1); len >= 2 && !best; len--) {
      const seen = /* @__PURE__ */ new Map();
      for (let i = 0; i + len <= n; i++) {
        if (used.slice(i, i + len).some(Boolean)) continue;
        const key = cl.slice(i, i + len).join(",");
        if (!seen.has(key)) seen.set(key, []);
        const arr = seen.get(key);
        if (!arr.length || i >= arr[arr.length - 1] + len) arr.push(i);
      }
      for (const [, arr] of seen) if (arr.length >= 2 && (!best || arr.length > best.arr.length)) best = { len, arr };
    }
    if (!best) break;
    for (const i of best.arr) {
      for (let j = i; j < i + best.len; j++) used[j] = name;
      occ.push({ name, from: i, to: i + best.len });
    }
  }
  let verse = 0, run = null, vlen = 0;
  const vbreak = (i) => i > 0 && lines[i].t - lines[i - 1].e > Math.max(3, bar * 2);
  for (let i = 0; i < n; i++) {
    if (used[i]) {
      run = null;
      continue;
    }
    if (!run || vbreak(i) || vlen && i - run.from >= vlen) {
      if (run && !vlen) vlen = run.to - run.from >= 2 ? run.to - run.from : 0;
      run = { name: `Verse ${++verse}`, from: i, to: i + 1 };
      occ.push(run);
    } else run.to = i + 1;
    used[i] = run.name;
  }
  occ.sort((a, b) => a.from - b.from);
  const out = [];
  for (const o of occ) {
    if (/^Verse/.test(o.name) && o.to - o.from === 1 && out.length) {
      out[out.length - 1].to = o.to;
      continue;
    }
    out.push({ ...o });
  }
  const firstChorus = out.find((o) => o.name === "Chorus");
  if (firstChorus && !out.some((o) => o.name === "Bridge")) {
    const late = out.filter((o) => /^Verse/.test(o.name) && lines[o.from].t > Math.max(dur * 0.55, lines[firstChorus.from].t));
    if (late.length === 1) late[0].name = "Bridge";
  }
  let vn = 0;
  const ren = {};
  for (const o of out) if (/^Verse/.test(o.name)) {
    ren[o.name] ??= `Verse ${++vn}`;
    o.name = ren[o.name];
  }
  return out.map((o) => ({ name: o.name, lines: lines.slice(o.from, o.to), t: lines[o.from].t, e: lines[o.to - 1].e }));
}
const chordAt = (c, t) => {
  let v = "";
  for (const [s, ch] of c) {
    if (s > t + 0.05) break;
    v = ch;
  }
  return v;
};
function chordLine(line, c) {
  let out = "", last = null;
  line.words.forEach((w, i) => {
    const end = line.words[i + 1]?.t ?? w.e;
    const at = chordAt(c, i ? w.t : Math.max(0, w.t - 0.15));
    if (at && at !== last) {
      out += `[${at}]`;
      last = at;
    }
    out += w.w.replace(/^[,.;:!?]+|[,;:]+$/g, "") + " ";
  });
  return out.trim();
}
function barsLine(c, t0, t1, bar) {
  if (!bar || t1 - t0 < bar) return "";
  const cells = [];
  for (let t = t0; t < t1 - bar * 0.3 && cells.length < 16; t += bar) cells.push(chordAt(c, t + 0.1) || "");
  const out = [];
  for (const x of cells) if (!out.length || out[out.length - 1] !== x || out.length % 4 === 0) out.push(x);
  return out.length ? `| ${out.map((x) => x ? `[${x}]` : "-").join(" | ")} |` : "";
}
function buildSong(dir) {
  const read = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
  const asr = read("words.json"), { beats = [], downbeats = [] } = read("beats.json");
  const c = fs.existsSync(path.join(dir, "chords.json")) ? read("chords.json").c || [] : [];
  const bars = downbeats.slice(1).map((d, i) => d - downbeats[i]).sort((a, b) => a - b);
  const bar = bars.length ? bars[bars.length >> 1] : 2.5;
  const dur = beats.length ? beats[beats.length - 1] + 1 : 0;
  const lines = linesOf(asr, downbeats);
  const secs = sectionsOf(lines, bar, dur);
  if (!secs.length) return { body: "", order: "", sections: 0 };
  const start = downbeats[0] ?? 0;
  const parts = [];
  if (secs[0].t - start > bar * 2) parts.push(["Intro", null, start, secs[0].t]);
  secs.forEach((x, i) => {
    parts.push([x.name, x, x.t, x.e]);
    const nx = secs[i + 1];
    if (nx && nx.t - x.e > bar * 4) parts.push(["Instrumental", null, x.e, nx.t]);
  });
  const lastE = secs[secs.length - 1].e;
  if (dur - lastE > bar * 2) parts.push(["Outro", null, lastE, dur]);
  const seen = /* @__PURE__ */ new Set(), text = [], order = [];
  let inst = 0;
  for (const [name0, b, t0, t1] of parts) {
    let name = name0;
    if (name === "Instrumental") name = `Instrumental${++inst > 1 ? " " + inst : ""}`;
    const prev = order[order.length - 1];
    if (prev && prev.name === name) prev.n++;
    else order.push({ name, n: 1 });
    if (seen.has(name)) continue;
    seen.add(name);
    const src = b ? secs.filter((x) => x.name === name).reduce((a, x) => x.lines.length > a.lines.length ? x : a, b) : null;
    const body = src ? src.lines.map((l) => chordLine(l, c)) : [barsLine(c, t0, t1, bar)].filter(Boolean);
    text.push(`[${name}]
${body.join("\n")}`);
  }
  return {
    body: text.join("\n\n"),
    order: order.map((o) => o.n > 1 ? `${o.name} ×${o.n}` : o.name).join(", "),
    sections: seen.size,
    lines: lines.length
  };
}
if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const dir = process.argv[2];
  const s = buildSong(dir);
  fs.writeFileSync(path.join(dir, "song.txt"), s.body);
  fs.writeFileSync(path.join(dir, "order.txt"), s.order);
  console.log(s.body, "\n\nПорядок:", s.order);
}
export {
  barsLine,
  buildSong,
  chordLine,
  linesOf,
  sectionsOf
};
