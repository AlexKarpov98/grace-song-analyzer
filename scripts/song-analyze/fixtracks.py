#!/usr/bin/env python3
""""""
import json, os, re, shutil, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402
import trackcheck as tc  # noqa: E402

APPLY = '--apply' in sys.argv
ORIG = os.path.expanduser('~/.grace-analyzer/originals')
log = at.log


def probe(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=bit_rate,duration:stream=sample_rate,channels', '-of', 'json', p], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout); st = (j.get('streams') or [{}])[0]
    return int(j['format'].get('bit_rate') or 320000), int(st.get('sample_rate') or 44100), int(st.get('channels') or 2), float(j['format']['duration'])


def verify(d, files, f, shift):
    """Ще раз: зсув shift (с; + — доріжка має звучати пізніше) явно кращий за 0?"""
    es = {x: tc.env(tc.load(os.path.join(d, x))) for x in files}
    n = max(len(e) for e in es.values()); ref = np.zeros(n)
    for x, e in es.items():
        if x != f: ref[:len(e)] += e
    e = es[f]
    a = (e - e.mean()) / (e.std() + 1e-9); b = (ref - ref.mean()) / (ref.std() + 1e-9)
    c = tc.correlate(b, a, 'full', method='fft') / len(a); lags = np.arange(-(len(a) - 1), len(b))
    at_l = lambda L: float(c[np.abs(lags - int(round(L * tc.FPS))) <= int(0.03 * tc.FPS)].max())
    # Точний зсув — найкращий збіг біля оцінки зі звіту (±0,15 с; у звіті — до 0,1 с), крок — кадр (5,8 мс)
    m = np.abs(lags - int(round(shift * tc.FPS))) <= int(0.15 * tc.FPS)
    k = int(np.argmax(np.where(m, c, -9)))
    return float(c[k]), at_l(0), lags[k] / tc.FPS


def locked_folders():
    """"""
    if not os.environ.get('GRACE_AUTO'): return set()
    out = set()
    for s in at.d1(f"SELECT id, title, json_extract(meta, '$.original') AS original, json_extract(meta, '$.aka') AS aka, (SELECT json_group_array(json_object('name', file_name)) FROM tg_audio a WHERE a.song_id = resources.id AND a.channel = '{os.environ.get("GRACE_TG_STEMS", "-drive")}') AS tr FROM resources WHERE kind = 'song' AND ({at.CONFIRMED})"):
        out.add(at.folder_of({**s, 'tracks': json.loads(s['tr'] or '[]')}))
    return out - {None, ''}


def main():
    locked = locked_folders()
    rep = json.load(open(tc.OUT))
    todo = []
    only = sys.argv[sys.argv.index('--folder') + 1] if '--folder' in sys.argv else ''
    for fo, rows in rep.items():
        if only and fo != only or fo in locked: continue
        for r in rows:
            m = re.match(r'(початок обрізано|на початку зайві) на ([\d.]+) с|на початку зайві ([\d.]+) с', r['state'])
            fm = re.match(r'зсув ([+-][\d.]+) с', r['state'])   # довільний зсув (trackcheck.free_shift): + — звучить раніше, потрібна тиша
            if not (m or fm): continue
            if re.search(r'master|full ?mix|minus|мінус|playback|instrumental|semitone|reference|референс|оригінал|\bai\b', r['file'], re.I): continue
            if re.search(r'single|►|music\b|«', r['file'], re.I): continue
            if fm:
                todo.append((fo, r['file'], float(fm.group(1)), rows)); continue
            x = float(m.group(2) or m.group(3))
            todo.append((fo, r['file'], x if r['state'].startswith('початок') else -x, rows))
    log(f'зсунутих доріжок у звіті: {len(todo)}')
    fixed = 0
    for fo, f, shift, rows in todo:
        d = os.path.join(at.WORK, 'fix'); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        ok = [r['file'] for r in rows if r['state'] == 'разом' or 'але разом' in r['state'] or r['file'] == f]
        subprocess.run(['rclone', 'copy', f'{at.DRIVE}/{fo}', d, *sum((['--include', re.sub(r'([\[\]{}*?\\])', r'\\\1', x)] for x in ok), [])], check=True, capture_output=True)
        s_shift, s0, shift = verify(d, ok, f, shift)
        sure = s_shift > max(s0 * 1.25, s0 + 0.05) and s_shift >= 0.06
        log(f'{"✓" if sure else "—"} {fo} / {f}: {"тиша на початку" if shift > 0 else "обрізати початок"} {abs(shift):.2f} с · схожість зі зсувом {s_shift:.3f}, без {s0:.3f}{"" if sure else " — не впевнено, не чіпаємо"}')
        if not sure or not APPLY: continue
        src = os.path.join(d, f); br, sr, ch, _ = probe(src)
        os.makedirs(os.path.join(ORIG, fo), exist_ok=True)
        shutil.copy2(src, os.path.join(ORIG, fo, f))
        out = os.path.join(d, 'fixed-' + f)
        if shift > 0:
            filt = ['-af', f'adelay={int(round(shift * 1000))}:all=1']
        else:
            filt = ['-ss', f'{-shift:.3f}']
        codec = ['-c:a', 'libmp3lame', '-b:a', str(br)] if f.lower().endswith('.mp3') else []
        cmd = ['ffmpeg', '-v', 'error', '-y', *(filt if shift < 0 else []), '-i', src, *(filt if shift > 0 else []), '-ar', str(sr), '-ac', str(ch), *codec, out]
        subprocess.run(cmd, check=True)
        subprocess.run(['rclone', 'copyto', out, f'{at.DRIVE}/{fo}/{f}'], check=True, capture_output=True)
        fixed += 1
        log(f'   замінено на Диску (оригінал: {os.path.join(ORIG, fo, f)})')
        for r in rows:   # у звіті — виправлено: наступного разу не перевіряти знову
            if r['file'] == f: r['state'] = f'разом (виправлено {shift:+.2f} с)'
        json.dump(rep, open(tc.OUT, 'w'), ensure_ascii=False, indent=1)
    shutil.rmtree(os.path.join(at.WORK, 'fix'), ignore_errors=True)
    log(f'виправлено: {fixed}{"" if APPLY else " · нічого не змінено (--apply)"}')


if __name__ == '__main__':
    main()
