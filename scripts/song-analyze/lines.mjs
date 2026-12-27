import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { loadMusic } from "../music-check.mjs";
const here = path.dirname(fileURLToPath(import.meta.url));
const m = await loadMusic(path.join(here, "../../web/src/music.jsx"));
const sheet = m.parseSong(fs.readFileSync(process.argv[2], "utf8"));
console.log(JSON.stringify(sheet.map((sec) => {
  const byLine = /* @__PURE__ */ new Map();
  m.sectionWords(sec).forEach((w) => {
    if (!byLine.has(w.line)) byLine.set(w.line, []);
    byLine.get(w.line).push(w.text);
  });
  return [...byLine.values()];
})));
