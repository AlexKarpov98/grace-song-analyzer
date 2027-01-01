#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, time, unicodedata
import numpy as np, librosa
from scipy.signal import correlate

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('GRACE_REPO') or os.path.abspath(os.path.join(HERE, '..', '..'))
if not os.environ.get('GRACE_REPO') and not os.path.exists(os.path.join(REPO, 'wrangler.toml')) and os.path.exists(os.path.join(REPO, '..', 'wrangler.toml')):
    REPO = os.path.abspath(os.path.join(REPO, '..'))   # аналізатор — підмодуль застосунку: wrangler працює з теки застосунку
sys.path.insert(0, HERE)
WORK = os.path.join(os.environ.get('GRACE_WORK', os.path.join(HERE, 'work')), 'align')
try: import site_env   # свої адреса й тека; у публічному коді файлу немає — лише змінні середовища
except ImportError: pass
DRIVE = os.environ.get('GRACE_DRIVE_TRACKS', '')
SR, HOP = 22050, 256
MIN_PART = 0.4   # схожість частини (0,5·удари + 0,5·гармонія): той самий запис ≈ 0,45–0,6, випадкове місце < 0,15
FPS = SR / HOP
APPLY = '--apply' in sys.argv
ONLY = int(sys.argv[sys.argv.index('--song') + 1]) if '--song' in sys.argv else 0
ALL = '--all' in sys.argv   # і пісні, де розмітка аналізатора під треками вже є (studio.py: Guide точніший)


def rcl(args, **kw):
    """"""
    for k in range(4):
        try:
            return subprocess.run(['rclone', *args], check=True, capture_output=True, text=kw.get('text', False))
        except subprocess.CalledProcessError:
            if k == 3: raise
            time.sleep(20 * (k + 1))


def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)


def stamped(sql, via=''):
    """"""
    m = re.match(r'\s*UPDATE resources SET .* WHERE id = (\d+)', sql, re.S)
    if not m: return sql
    via = re.sub(r'[^\w-]', '', via or os.path.splitext(os.path.basename(sys.argv[0] or 'script'))[0]) or 'script'
    return sql.rstrip().rstrip(';') + f"; UPDATE song_versions SET via = '{via}' WHERE id = (SELECT MAX(id) FROM song_versions WHERE song_id = {m[1]}) AND actor IS NULL AND via = '' AND at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-60 seconds')"


CONFIRMED = ' OR '.join(f"(json_extract(meta, '$.{k}') IS NOT NULL AND json_extract(meta, '$.{k}.stale') IS NULL)" for k in ('ok', 'ready'))


def unlocked(sql):
    """"""
    if not os.environ.get('GRACE_AUTO') or not re.match(r'\s*UPDATE resources SET ', sql) or not re.search(r'\$\.timing|SET body', sql): return sql
    return sql.rstrip().rstrip(';') + f' AND NOT ({CONFIRMED})'


def d1_local(sql):
    """"""
    import sqlite3
    c = sqlite3.connect(os.environ['GRACE_DB']); c.row_factory = sqlite3.Row
    try:
        r = [dict(x) for x in c.execute(sql).fetchall()]; c.commit(); return r
    finally: c.close()


def d1(sql):
    if os.environ.get('GRACE_DB'): return d1_local(sql)
    sql = stamped(unlocked(sql))
    r = subprocess.run(['npx', 'wrangler', 'd1', 'execute', 'grace-db', '--remote', '--json', '--command', sql], cwd=REPO, capture_output=True, text=True, check=True)
    return json.loads(r.stdout)[0]['results']


def norm(s):
    return re.sub(r'[^a-zа-яіїєґ0-9]+', '', unicodedata.normalize('NFKD', str(s or '')).lower())


def candidates(need_video=True, ids=()):
    rows = d1(f"""WITH ch AS (SELECT value v FROM json_each((SELECT value FROM meta WHERE key = 'stemchans')) UNION SELECT '-drive')
      SELECT r.id, r.title, json_extract(r.meta, '$.original') AS original, json_extract(r.meta, '$.aka') AS aka, json_extract(r.meta, '$.timing') AS timing,
        (SELECT json_group_array(json_object('id', a.id, 'name', a.file_name, 'dur', a.duration, 'ch', a.channel, 'team', a.team_id, 'ai', a.caption = 'analyzer'))
           FROM tg_audio a WHERE a.song_id = r.id AND a.channel IN (SELECT v FROM ch)) AS tr
      FROM resources r WHERE r.kind = 'song' {f'AND r.id = {ONLY}' if ONLY else ''}{f' AND r.id IN ({",".join(map(str, ids))})' if ids else ''} ORDER BY r.id""")
    out = []
    for r in rows:
        tm = json.loads(r['timing'] or '{}') or {}
        tracks = [t for t in json.loads(r['tr'] or '[]') if not t['ai'] and not re.search(r'^\d{4}-\d\d-\d\d ', t['name'])]   # без записів служінь
        # Набори: канал партій і його копія на Диску — окремо (у застосунку це різні id)
        sets = {}
        for t in tracks: sets.setdefault(t['ch'] == '-drive', []).append(t)
        keys = [f'tg{min(t["id"] for t in xs)}' for xs in sets.values() if len(xs) > 1 or ('--seed' in sys.argv and any(re.match(r'auto\b', t['name'], re.I) for t in xs))]
        if not keys: continue
        tids = {t['id'] for t in tracks}
        own = [k for k in tm if re.fullmatch(r'tg\d+', k) and int(k[2:]) in tids]
        # люди розмітили під треки — не чіпаємо (service.py --offsets розмітки не пише — лише зсув запису)
        if any(tm[k].get('src') != 'analyzer' for k in own) and '--offsets' not in sys.argv: continue
        sparse = lambda t: t.get('parts') == 'guide' and len(t.get('s') or []) >= 6 and sum(1 for x in t.get('m') or [] if x[1] >= 0) < len(t['s']) * 0.4
        if own and not ONLY and not ids and not ALL and not any(sparse(tm[k]) for k in own): continue
        vids = [(k, v) for k, v in tm.items() if re.fullmatch(r'[\w-]{11}', k) and isinstance(v.get('m'), list) and len(v['m']) > 1]
        if not vids and need_video: continue
        vk, vt = max(vids, key=lambda kv: (len(kv[1].get('c') or []) > 0, len(kv[1].get('l') or []), len(kv[1]['m']))) if vids else ('', {})
        out.append({'id': r['id'], 'title': r['title'], 'original': r['original'] or '', 'aka': r['aka'] or '', 'tracks': tracks, 'keys': keys, 'vid': vk, 'vt': vt, 'own': bool(own)})
    return out


_folders = None
def folder_of(song):
    global _folders
    if _folders is None:
        _folders = json.loads(rcl(['lsjson', DRIVE, '--dirs-only'], text=True).stdout)
    names = {norm(f['Name']): f['Name'] for f in _folders}
    for cand in [*[t['name'].rsplit(' - ', 1)[0] for t in song['tracks'] if ' - ' in t['name']], song['original'], song['title'], *([song['aka']] if song.get('aka') else [])]:   # aka — пісню перейменували, а тека лишилась під старою назвою
        if norm(cand) in names: return names[norm(cand)]
    return None


REF = re.compile(r'master|full ?mix|minus|мінус|playback|instrumental|semitone|reference|референс|оригінал|stereo mix|\bai\b', re.I)
is_ref = lambda name: bool(REF.search(str(name).rsplit('.', 1)[0]))


def pick(files):
    # партій (+ відлік, clock: 'stems' — у align). Партії як еталон — лише коли такого запису немає.
    full = [f for f in files if re.search(r'master|full ?mix|minus|мінус|playback|instrumental|semitone|reference|референс|оригінал|stereo mix', f, re.I) and not re.search(r'click|guide', f, re.I)]
    if full: return full[:1]
    rhythm = [f for f in files if re.search(r'(^|- )(drums|bass|perc|loop)', f, re.I) and not re.search(r'synth', f, re.I)][:4]
    # Немає ні міксу, ні барабанів — кілька будь-яких доріжок з гурту (без кліку, гіда й підказок)
    return rhythm or [f for f in files if not re.search(r'click|guide|cue|count', f, re.I)][:5]


def load(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def feats(y):
    """Удари (onset) і хрома кадрами по 11,6 мс — нормовані."""
    e = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP); e = (e - e.mean()) / (e.std() + 1e-9)
    c = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP * 4)   # хрома — грубше (46 мс), розтягуємо на кадри ударів
    c = np.repeat(c, 4, axis=1)[:, :len(e)]
    if c.shape[1] < len(e): c = np.pad(c, ((0, 0), (0, len(e) - c.shape[1])))
    c = (c - c.mean(1, keepdims=True)) / (c.std(1, keepdims=True) + 1e-9)
    return e, c


def xcorr(a, b):
    """c[lag] = Σ a[n + lag]·b[n] для всіх зсувів; lags від −(len b − 1)."""
    return correlate(a, b, 'full', method='fft'), np.arange(-(len(b) - 1), len(a))


def find(A, B, lo=None, hi=None):
    """Де шматок B (удари + хрома) у A: зсув у кадрах і впевненість (найкраща вершина проти другої)."""
    (ea, ca), (eb, cb) = A, B
    c, lags = xcorr(ea, eb)
    for k in range(12): c = c + 0.5 * xcorr(ca[k], cb[k])[0] / 12
    if lo is not None:
        m = (lags >= lo) & (lags <= hi); c, lags = c[m], lags[m]
    if not len(c): return 0, 0.0
    k = int(np.argmax(c)); c2 = c.copy(); c2[max(0, k - int(FPS)):k + int(FPS)] = -np.inf
    sec = np.max(c2)
    return int(lags[k]), float(c[k] / sec) if np.isfinite(sec) and sec > 0 else 9.0


def in_key(T, V):
    """"""
    q = [find(T, (V[0], np.roll(V[1], k, axis=0)))[1] for k in range(12)]
    k = int(np.argmax(q))
    return (V[0], np.roll(V[1], k, axis=0)) if k and q[k] - 1 > 2 * (q[0] - 1) and q[k] > 1.1 else V


def ncc(a, b):
    """Нормована кореляція шматка b з кожним місцем a (−1…1), FFT: для зсуву p — corr(a[p:p+n], b)."""
    n = len(b); b = (b - b.mean()) / (b.std() * n + 1e-9)
    num = correlate(a, b, 'valid', method='fft')
    cs, cs2 = np.cumsum(np.r_[0, a]), np.cumsum(np.r_[0, a * a])
    mu = (cs[n:] - cs[:-n]) / n; sd = np.sqrt(np.maximum((cs2[n:] - cs2[:-n]) / n - mu * mu, 0))
    sd = np.maximum(sd, 0.3 * (a.std() + 1e-9))
    return np.clip(num / sd, -1, 1)   # Σ (a−μ)·b̂ = Σ a·b̂ (b̂ без середнього)


def score(A, B):
    """Схожість шматка B з кожним місцем A: удари й гармонія порівну (інше виконання — удари інші, гармонія та сама)."""
    (ea, ca), (eb, cb) = A, B
    s = 0.5 * ncc(ea, eb)
    s = s + 0.5 * np.mean([ncc(ca[k], cb[k]) for k in range(12)], axis=0)
    return s


def cut(F, a, b):
    return F[0][a:b], F[1][:, a:b]


def shift_all(t, f):
    """Розмітка відео → треки: f(час відео) → час треків або None (цього місця в треках немає)."""
    def mv(x):
        v = f(float(x[0]))
        return None if v is None or v < 0 else [round(v, 2), *x[1:]]
    out = {'s': t['s'], 'm': [y for y in map(mv, t['m']) if y]}
    if t.get('c'): out['c'] = [y for y in map(mv, t['c']) if y]
    if t.get('l'): out['l'] = [y for y in map(mv, t['l']) if y]
    for k in ('ln', 'wa'):
        if t.get(k): out[k] = [y for y in map(mv, t[k]) if y]
    if t.get('b'): out['b'] = t['b']
    return out


def align(song):
    d = os.path.join(WORK, str(song['id'])); os.makedirs(d, exist_ok=True)
    fo = folder_of(song)
    if not fo: return None, 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(rcl(['lsjson', f'{DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    stems = pick(files)
    song['clock'] = ''
    if not stems: return None, 'немає міксу / барабанів'
    for f in stems:
        if not os.path.exists(os.path.join(d, f)): rcl(['copy', f'{DRIVE}/{fo}/{f}', d])
    got = [f for f in os.listdir(d) if f.startswith('video.')]
    if not got:
        subprocess.run([os.path.join(os.path.dirname(sys.executable), 'yt-dlp'), '-q', '--js-runtimes', 'node', '-f', 'bestaudio', '-o', os.path.join(d, 'video.%(ext)s'), f'https://youtu.be/{song["vid"]}'], check=True, capture_output=True)
        got = [f for f in os.listdir(d) if f.startswith('video.')]
    parts = [load(os.path.join(d, f)) for f in stems]
    tr = np.zeros(max(len(x) for x in parts), np.float32)   # доріжки бувають різної довжини (кінець, відлік)
    for x in parts: tr[:len(x)] += x
    vi = load(os.path.join(d, got[0]))
    T, V = feats(tr), feats(vi)
    nT, nV = len(T[0]), len(V[0])
    info = f'треки {nT / FPS:.0f} с, відео {nV / FPS:.0f} с · {", ".join(stems)}'
    # 1) Спільний зсув
    lag, conf = find(T, V)
    w = int(30 * FPS); checks = []
    for frac in (0.2, 0.5, 0.8):
        v0 = int(nV * frac) - w // 2
        if v0 < 0 or v0 + w > nV: continue
        p, c2 = find(T, cut(V, v0, v0 + w), v0 + lag - int(8 * FPS), v0 + lag + int(8 * FPS))
        checks.append((p - v0 - lag, c2))
    drift = max([abs(x) for x, _ in checks] or [99]) / FPS
    if conf > 1.15 and len(checks) == 3 and drift <= 0.12 and '--parts' not in sys.argv:
        off = lag / FPS
        # партій (медіана довжин партій − довжина цього запису, як leadOf у mixEngine.js); довжин немає — лишаємо годинник запису без позначки
        lead, clock = 0.0, 'stems'
        if is_ref(stems[0]):
            parts = sorted(float(t['dur']) for t in song['tracks'] if t.get('dur') and not is_ref(t['name']))
            refd = [float(t['dur']) for t in song['tracks'] if t.get('dur') and t['name'].endswith(stems[0])]
            d_ = parts[len(parts) // 2] - refd[0] if parts and refd else None
            if d_ is None: clock = ''
            elif 0.3 < d_ < 15: lead = round(d_, 2)
        song['clock'] = clock
        return (lambda x: x + off + lead), f'один зсув {off:+.2f} с (вступ треків){f" + відлік партій {lead:.2f} с" if lead else ""} · годинник {clock or "запису (без позначки)"} · впевненість {conf:.2f} · у трьох місцях ±{drift:.2f} с · {info}'
    # 2) Кожна частина окремо, по порядку: перші до 20 с частини відео шукаємо в треках після попередньої знайденої
    #    (нормована схожість ударів і гармонії; частина повторюється — серед майже однакових місць найближче до очікуваного)
    marks = sorted([[float(m[0]), m[1]] for m in song['vt']['m']])
    spans, pos, rows = [], 0, []
    for i, (t0, si) in enumerate(marks):
        t1 = marks[i + 1][0] if i + 1 < len(marks) else nV / FPS
        if si < 0 or t1 - t0 < 4: continue
        a, b = int(t0 * FPS), int(min(t1, t0 + 20) * FPS)
        name = song['vt']['s'][si][0] if si < len(song['vt']['s']) else str(si)
        sc = score(T, cut(V, a, b))
        if pos >= len(sc): rows.append(f'{name} {t0:.0f}→—'); continue
        best = float(sc[pos:].max())
        # Кілька майже однакових місць (повтор частини) — найближче до очікуваного: зсув попередньої знайденої частини (на початку — спільний)
        exp = a + (int(round(spans[-1][2] * FPS)) if spans else lag)
        near = pos + np.flatnonzero(sc[pos:] >= best - 0.05)
        p = int(near[np.argmin(np.abs(near - exp))])
        if best >= MIN_PART:
            spans.append((t0, t1, (p - a) / FPS)); pos = p + int((b - a) * 0.5)
            rows.append(f'{name} {t0:.0f}→{p / FPS:.0f} ({best:.2f})')
        else:
            rows.append(f'{name} {t0:.0f}→— ({best:.2f})')
    total = len([m for m in marks if m[1] >= 0])
    # тож не пишемо — лише показуємо. Пишемо тільки той самий запис (один зсув, підтверджений у трьох місцях).
    if '--parts-write' not in sys.argv:
        return None, f'інша версія — частинами ненадійно, не пишемо (знайдено {len(spans)} з {total}) · {info}'
    if len(spans) < max(2, total // 2):
        return None, f'не збіглося (спільний зсув: впевненість {conf:.2f}, розбіжність {drift:.1f} с; частин знайдено {len(spans)} з {total}: {", ".join(rows)}) · {info}'

    def f(x):
        for t0, t1, o in spans:
            if t0 - 0.05 <= x < t1: return x + o
        return None
    return f, f'по частинах: {len(spans)} з {total} · ' + ', '.join(rows) + f' · {info}'


def main():
    songs = candidates()
    log(f'пісень з треками й розміткою відео: {len(songs)}')
    ok = 0
    for s in songs:
        try:
            f, why = align(s)
        except Exception as e:
            f, why = None, f'помилка: {str(e)[:200]}'
        log(f'{"✓" if f else "—"} {s["id"]:4} {s["title"][:30]:30} {why}')
        if not f: continue
        ok += 1
        t = shift_all(s['vt'], f)
        log(f'   частин {len(t["m"])}, акордів {len(t.get("c", []))}, рядків {len(t.get("l", []))} → {", ".join(s["keys"])}')
        if APPLY:
            import run
            t['parts'] = 'video'   # частини перенесено з розмітки відео
            log('   застосунок:', run.api('/ext/song-analysis', {'song_id': s['id'], 'sources': s['keys'], 'timing': t}))
            if s.get('clock') == 'stems':   # сервер (cleanTiming) поле clock не зберігає — ставимо точково, лише в розмітку аналізатора
                for k in s['keys']:
                    d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.clock', 'stems') WHERE id = {int(s['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer'")
                log('   clock: stems —', ', '.join(s['keys']))
    log(f'впевнено: {ok} з {len(songs)}{"" if APPLY else " · нічого не записано (--apply)"}')


if __name__ == '__main__':
    main()
