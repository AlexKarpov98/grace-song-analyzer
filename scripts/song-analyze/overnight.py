#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
HOME = os.path.expanduser('~/.grace-analyzer')
STATE, REPORT = os.path.join(HOME, 'overnight.json'), os.path.join(HOME, 'overnight-report.txt')

SQL = """WITH s AS MATERIALIZED (SELECT r.id, r.title, COALESCE(json_array_length(r.meta, '$.timing.mt.m'), 0) AS m, COALESCE(json_array_length(r.meta, '$.timing.mt.c'), 0) AS c,
  COALESCE(json_array_length(r.meta, '$.timing.mt.ln'), 0) AS ln FROM resources r
  WHERE r.kind = 'song' AND trim(COALESCE(r.body, '')) <> '' AND json_extract(r.meta, '$.ok') IS NULL AND json_extract(r.meta, '$.ready') IS NULL
    AND COALESCE(json_array_length(r.meta, '$.timing.mt.wa'), 0) = 0 AND COALESCE(json_array_length(r.meta, '$.timing.mt.l'), 0) = 0)
  SELECT s.*, COALESCE((SELECT max(t.id) FROM tg_audio t WHERE t.channel = 'drive' AND t.song_id = s.id AND t.kind IN ('service', 'rehearsal')), 0) AS rec FROM s
  WHERE (SELECT count(*) FROM (SELECT 1 FROM tg_audio t WHERE t.channel = '-drive' AND t.song_id = s.id LIMIT 2)) = 2
  ORDER BY rec DESC, s.id"""


FIT = 'акорди за звуком'


def fresh(db):
    """Акорди в часі нові, лише за текстом (prep.py: prep = 2) — їх треба звірити зі звуком."""
    import sqlite3
    c = sqlite3.connect(db)
    try: return c.execute("SELECT json_extract(meta, '$.timing.mt.prep') FROM resources").fetchone()[0] == 2
    finally: c.close()


def plan(r):
    """Кроки для пісні: [(назва, команда, GRACE_WORDS)]. Після кожного — запис через застосунок."""
    sid = str(r['id'])
    prep = ('частини й рядки за доріжками', [['prep.py', sid]], '')
    fit = (FIT, [['node', 'chordfit/run.mjs', '--ids', sid, '--py', sys.executable, '--time-only', '--apply']], '')
    words = ('слова за записом групи', [['slides.py', sid], ['service.py', '--ids', sid, '--gate', '--cubase', '--truth', '--apply']], '1')
    out = []
    if not r['rec'] and not r['ln'] or not r['m']: out.append(prep)
    if out or not r['c']: out.append(fit)
    if r['rec']: out.append(words)
    return out


def why(text):
    """"""
    res = [re.sub(r'^(\d+: )?', '', l[9:].strip()) for l in text.splitlines() if re.match(r'^\d\d:\d\d:\d\d ', l)]
    res = [l for l in res if re.match(r'^(✓|—) ', l)]
    return res[-1] if res else (text.strip().splitlines() or ['без відповіді'])[-1][:200]


def song(r, base):
    out = []
    with tempfile.TemporaryDirectory() as d:
        for name, cmds, words in plan(r):
            env = {**base, 'GRACE_DB': os.path.join(d, 'song.db'), **({'GRACE_WORDS': '1'} if words else {})}
            run = lambda a: subprocess.run(a if a[0] == 'node' else [sys.executable, *a], cwd=HERE, env=env, capture_output=True, text=True, timeout=3 * 3600)
            got = run(['cloud.py', 'db', str(r['id'])])
            if got.returncode: out.append(f'{name}: пісню не взято ({got.stderr.strip().splitlines()[-1][:120] if got.stderr.strip() else "?"})'); break
            if name == FIT and out and not fresh(env['GRACE_DB']): continue   # акорди вже звірено раніше — prep.py їх лишив
            for c in cmds:
                x = run(c); text = why(x.stdout + x.stderr)
                if not x.returncode and not text.startswith('—'): break
            if '--try' in sys.argv: out.append(f'{name}: {text} (не записано — лише проба)'); continue
            log = os.path.join(d, 'push.log'); p = run(['cloud.py', 'push', str(r['id']), log])
            if p.returncode: text = '— не записано: застосунок не відповів'
            elif os.path.exists(log) and re.search(r' — ', open(log, encoding='utf8').read()): text = why(open(log, encoding='utf8').read()); os.remove(log)
            out.append(f'{name}: {text}')
    return out


def main():
    arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else ''
    import aligntracks as at
    ids = {int(x) for x in arg('--ids').split(',') if x}
    os.makedirs(HOME, exist_ok=True)
    done = json.load(open(STATE)) if os.path.exists(STATE) and '--again' not in sys.argv else {}
    todo = [r for r in at.d1(SQL) if not ids or r['id'] in ids]
    todo = [r for r in todo if ids or done.get(str(r['id'])) != r['rec']][:int(arg('--max') or 0) or None]   # новий запис — пісню беремо знову
    print(f'Пісень: {len(todo)} (з записом групи {sum(bool(r["rec"]) for r in todo)}, без запису {sum(not r["rec"] for r in todo)})', flush=True)
    if '--dry' in sys.argv:
        for r in todo: print(f'  {r["id"]} «{r["title"]}»: {", ".join(x[0] for x in plan(r)) or "робити нічого"}')
        return
    rep = []
    for i, r in enumerate(todo, 1):
        t = time.time()
        try:
            res = song(r, dict(os.environ))
            if '--try' not in sys.argv:
                done[str(r['id'])] = r['rec']
                with open(STATE, 'w') as f: json.dump(done, f)
        except Exception as ex: res = [f'— помилка: {str(ex)[:200]}']
        line = f'{i}/{len(todo)} {r["id"]} «{r["title"]}» · {round((time.time() - t) / 60, 1)} хв\n   ' + '\n   '.join(res or ['робити нічого'])
        rep.append(line); print(line, flush=True); open(REPORT, 'w', encoding='utf8').write('\n'.join(rep) + '\n')
    print(f'Готово. Зведенка: {REPORT}')


if __name__ == '__main__': main()
