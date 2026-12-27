import fs from "fs";
const { cuesOf, mergeCues, partOf } = await import("./guide.mjs");
const inp = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const cues = mergeCues(cuesOf(inp.words || []), cuesOf(inp.words2 || []));
const names = JSON.parse(process.argv[3] || "[]");
console.log(JSON.stringify({ cues, kinds: names.map((n) => partOf(n).k) }));
