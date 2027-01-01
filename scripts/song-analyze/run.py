#!/usr/bin/env python3
""""""
import json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
try: import site_env   # свої адреса й тека; у публічному коді файлу немає — лише змінні середовища
except ImportError: pass
URL = os.environ.get('GRACE_URL', '').rstrip('/')
KEY = os.environ.get('GRACE_EXT_KEY', '')
JOB = os.environ.get('GRACE_JOB', '')
DRIVE = os.environ.get('GRACE_DRIVE', '')
STEMS = os.environ.get('GRACE_STEMS', '1') != '0'
# Назви доріжок — як розуміє міксер (partKinds / trackUk): своя партія вимикається сама
STEM_NAMES = {'vocals': 'Vocals', 'drums': 'Drums', 'bass': 'Bass', 'guitar': 'Guitar', 'piano': 'Keys', 'other': 'Other'}


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def auth():
    return {'x-grace-job': JOB} if JOB else {'x-grace-key': KEY}


def api(path, body=None, raw=None, ctype='application/json'):
    # Локальна копія пісні (GRACE_DB): застосунок зараз сам змінить розмітку — спершу віддати своє, потім узяти свіже
    sid = (body or {}).get('song_id') if os.environ.get('GRACE_DB') and path == '/ext/song-analysis' else None
    if sid: import cloud; cloud.push(sid)
    r = send(path, body, raw, ctype)
    if sid: cloud.pull(sid)
    return r


def send(path, body=None, raw=None, ctype='application/json'):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(URL + path, data=data, headers={**auth(), 'content-type': ctype, 'user-agent': 'grace-song-analyzer'},
                                 method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def yt_id(u):
    m = re.search(r'(?:v=|youtu\.be/|shorts/|embed/|live/)([\w-]{11})', u or '')
    return m.group(1) if m else ''


def step(script, *args, env=None):
    t = time.time()
    subprocess.run([PY, os.path.join(HERE, script), *args], check=True, cwd=HERE, env=env)
    log(f'  {script} — {round(time.time() - t)} с')


def fetch(src, out):
    """Звук пісні → out/source.wav (44,1 кГц стерео)."""
    wav = os.path.join(out, 'source.wav')
    if os.path.exists(wav):
        return wav
    if os.environ.get('GRACE_TEST_AUDIO'):   # лише для перевірки: звук з файлу замість завантаження
        src = os.environ['GRACE_TEST_AUDIO']
    elif src.startswith('/ext/'):            # файл, завантажений у застосунок (лише з ключем чи квитком)
        raw = os.path.join(out, 'download')
        req = urllib.request.Request(URL + src, headers={**auth(), 'user-agent': 'grace-song-analyzer'})
        with urllib.request.urlopen(req, timeout=600) as r, open(raw, 'wb') as f:
            shutil.copyfileobj(r, f)
        src = raw
    elif re.match(r'^https?://', src):
        raw = os.path.join(out, 'download')
        if yt_id(src):
            subprocess.run([os.path.join(os.path.dirname(PY), 'yt-dlp'), '-q', '--js-runtimes', 'node', '-f', 'bestaudio', '-o', raw + '.%(ext)s', src], check=True)
            raw = next(os.path.join(out, f) for f in os.listdir(out) if f.startswith('download.'))
        else:
            urllib.request.urlretrieve(src, raw)
        src = raw
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout or 0)
    if dur > 15 * 60: raise RuntimeError(f'запис на {dur / 60:.0f} хв — схоже, не одна пісня (концерт, збірка); перевірте посилання')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-ac', '2', '-ar', '44100', wav], check=True)
    return wav


def click(out):
    """Клік за знайденими долями (сильна доля — вище), той самий годинник, що й доріжки."""
    import numpy as np, soundfile as sf
    b = json.load(open(os.path.join(out, 'beats.json')))
    n = sf.info(os.path.join(out, 'source.wav')).frames
    sr, y = 44100, np.zeros(n, dtype=np.float32)
    down = set(round(x, 2) for x in b['downbeats'])
    for t in b['beats']:
        a = int(t * sr); L = int(0.03 * sr)
        if a + L >= n: break
        f = 1600 if round(t, 2) in down else 1000
        tt = np.arange(L) / sr
        y[a:a + L] += (0.6 if f == 1600 else 0.4) * np.sin(2 * np.pi * f * tt) * np.exp(-tt * 120)
    sf.write(os.path.join(out, 'click.wav'), np.stack([y, y], 1), sr)


def analyze(src, out, lang='', model='', prompt=''):
    os.makedirs(out, exist_ok=True)
    wav = fetch(src, out)
    if not os.path.exists(os.path.join(out, 'vocals.wav')):
        step('sep.py', wav, out)
    step('beats.py', wav, os.path.join(out, 'beats.json'))
    step('chords.py', out)
    # Текст пісні відомий — підказка розпізнаванню (слова пісні замість схожих)
    # Свої змінні на кожну пісню (кілька пісень обробляються разом — спільний os.environ переплутав би підказки)
    env = {k: v for k, v in os.environ.items() if k != 'GRACE_PROMPT'}
    if prompt:
        open(os.path.join(out, 'prompt.txt'), 'w').write(prompt)
        env['GRACE_PROMPT'] = os.path.join(out, 'prompt.txt')
    step('words.py', os.path.join(out, 'vocals.wav'), model or os.environ.get('GRACE_WHISPER', 'small'), *([lang] if lang else []), env=env)
    click(out)
    return wav


def assemble(out, body, en=''):
    """Розмітка застосунку (assemble.mjs): слова вокалу ↔ текст пісні; англійський вокал — з англійськими словами пісні."""
    words = json.load(open(os.path.join(out, 'words.json')))
    sung_en = sum(bool(re.search(r'[a-z]', w['text'], re.I)) for w in words) > len(words) / 2
    tdir = tempfile.mkdtemp()
    open(os.path.join(tdir, 'uk.txt'), 'w').write(body)
    args = ['node', os.path.join(HERE, 'assemble.mjs'), out, os.path.join(tdir, 'uk.txt'), '--out', os.path.join(out, 'timing.json')]
    if sung_en and en:
        open(os.path.join(tdir, 'en.txt'), 'w').write(en)
        args += ['--sung', os.path.join(tdir, 'en.txt')]
    r = subprocess.run(args, check=True, capture_output=True, text=True)
    shutil.rmtree(tdir, ignore_errors=True)
    rep = json.loads(r.stdout[:r.stdout.rindex('}') + 1])
    return json.load(open(os.path.join(out, 'timing.json'))), rep


def upload_stems(out, title, song_id):
    """Доріжки MP3 320 кбіт/с стерео → Google Диск (rclone) → /ext/drive. Повертає id записів (tg<id> — ключ розмітки міксера)."""
    if not DRIVE or not STEMS:
        return []
    folder = f'{DRIVE}/{re.sub(r"[\\/:*?\"<>|]", " ", title).strip()} (аналізатор)'
    names = {**STEM_NAMES, 'click': 'Click'}
    mp3 = os.path.join(out, 'mp3'); os.makedirs(mp3, exist_ok=True)
    for k, n in names.items():
        w = os.path.join(out, f'{k}.wav')
        if os.path.exists(w):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', w, '-b:a', '320k', os.path.join(mp3, f'{n}.mp3')], check=True)
    subprocess.run(['rclone', 'copy', mp3, folder], check=True)
    ls = json.loads(subprocess.run(['rclone', 'lsjson', folder], check=True, capture_output=True, text=True).stdout)
    files = [{'drive_id': f['ID'], 'name': f['Name'], 'size': f['Size'], 'kind': 'track', 'song_id': song_id, 'src': 'analyzer'} for f in ls if f['Name'].endswith('.mp3')]
    r = api('/ext/drive', {'files': files})
    return [i['id'] for i in r.get('items', []) if i.get('id')]


def stems_to_app(out, song_id):
    """Без rclone (GitHub): доріжки MP3 через застосунок на Google Диск адміна (/ext/analyze-stem). Диск не під'єднано — без доріжок."""
    ids = []
    names = {**STEM_NAMES, 'click': 'Click'}
    for k, n in names.items():
        w = os.path.join(out, f'{k}.wav')
        if not os.path.exists(w):
            continue
        mp3 = os.path.join(out, f'{n}.mp3')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', w, '-b:a', '320k', mp3], check=True)
        try:
            r = api(f'/ext/analyze-stem?song={song_id}&name={n}.mp3', raw=open(mp3, 'rb').read(), ctype='audio/mpeg')
        except urllib.error.HTTPError as e:
            log('  доріжки не завантажено:', e.code, e.read()[:200].decode('utf8', 'replace'))
            return ids
        if r.get('id'):
            ids.append(r['id'])
        log(f'  доріжка {n} — на Диску')
    return ids


def ai_lyrics(out, title=''):
    """Текст і частини від ШІ (Gemini через застосунок, /ext/song-lyrics): виправлені слова, рядки, частини в порядку виконання."""
    words = [w for s in json.load(open(os.path.join(out, 'words.json'))) for w in s['w']]
    r = api('/ext/song-lyrics', {'words': words, 'title': title})
    secs = [s for s in r.get('sections', []) if s.get('name') and s.get('lines')]
    if len(secs) < 2:
        raise RuntimeError('ШІ не поділив пісню на частини')
    # Частини без слів: вступ (голос починається пізніше ~5 с), програші (пауза вокалу > 10 с) — акорди тактами допише assemble.mjs
    b = json.load(open(os.path.join(out, 'beats.json')))
    start = (b.get('downbeats') or [0])[0]
    full, n_inst = [], 0
    if secs[0]['start'] - start > 5:
        full.append({'name': 'Intro', 'lines': []})
    for i, s in enumerate(secs):
        full.append(s)
        if i + 1 < len(secs) and secs[i + 1]['start'] - s['end'] > 10:
            n_inst += 1
            full.append({'name': 'Instrumental' + (f' {n_inst}' if n_inst > 1 else ''), 'lines': []})
    secs = full
    first = {}
    for s in secs: first.setdefault(s['name'], s)      # у тексті — перший прохід кожної частини
    body = '\n\n'.join((f"[{n}]\n" + '\n'.join(x.strip() for x in s['lines'] if x.strip())).strip() for n, s in first.items())
    order = []
    for s in secs:
        if order and order[-1][0] == s['name']: order[-1][1] += 1
        else: order.append([s['name'], 1])
    return body, ', '.join(f'{n} ×{k}' if k > 1 else n for n, k in order)


def make_lyrics(out, title=''):
    """Нова пісня без тексту: текст з акордами й порядок виконання. Спершу ШІ (виправлені слова й частини), не вийшло — lyrics.mjs
    (частини за повторами); далі assemble.mjs ставить акорди над словами за часом."""
    try:
        if not KEY and not JOB: raise RuntimeError('без ключа застосунку')
        body, order = ai_lyrics(out, title)
        log('  текст від ШІ')
    except Exception as e:
        log('  ШІ не допоміг:', str(e)[:200], '— частини за повторами')
        subprocess.run(['node', os.path.join(HERE, 'lyrics.mjs'), out], check=True, capture_output=True)
        return open(os.path.join(out, 'song.txt')).read(), open(os.path.join(out, 'order.txt')).read()
    tmp = os.path.join(out, 'ai.txt'); open(tmp, 'w').write(body)
    subprocess.run(['node', os.path.join(HERE, 'assemble.mjs'), out, tmp, '--chords', '--out', os.path.join(out, 'timing.json')], check=True, capture_output=True)
    ch = os.path.join(out, 'song-chords.txt')
    return (open(ch).read() if os.path.exists(ch) else body), order


def rechord(out, body):
    """Наявний текст (акорди в ньому для слів не важать) → той самий текст з акордами над словами, де вони міняються в цьому записі."""
    ch = os.path.join(out, 'song-chords.txt')
    if os.path.exists(ch): os.remove(ch)
    tmp = os.path.join(out, 'body.txt'); open(tmp, 'w').write(body)
    subprocess.run(['node', os.path.join(HERE, 'assemble.mjs'), out, tmp, '--chords', '--out', os.path.join(out, 'timing-ch.json')], check=True, capture_output=True)
    return open(ch).read() if os.path.exists(ch) else ''


def bpm_of(out):
    b = json.load(open(os.path.join(out, 'beats.json')))['beats']
    return round(60 * (len(b) - 1) / (b[-1] - b[0])) if len(b) > 2 else 0


def process(item, base):
    sid, title, url = item['song_id'], item['title'], item['url']
    log(f'«{title}» — {url}')
    out = os.path.join(base, str(sid))
    body, order = (item.get('body') or '').strip(), ''
    # Нова пісня без тексту — слова записуємо точнішою моделлю, текст і порядок складає lyrics.mjs
    analyze(url, out, model=os.environ.get('GRACE_WHISPER', 'medium'), prompt=body)
    if not body:
        body, order = make_lyrics(out, title)
        log(f'  текст: частин {body.count("[")}, порядок: {order}')
    timing, rep = assemble(out, body, item.get('en') or '')
    log(f'  частин: {len(rep["passes"])} · слів зіставлено {rep["matched"]} з {rep["words"]} · темп {rep["bpm"]} · тон {rep["key"]}')
    sources = [yt_id(url)] if yt_id(url) else []
    ids = stems_to_app(out, sid) if (JOB or not DRIVE) and STEMS else upload_stems(out, title, sid)
    if ids:
        sources.append(f'tg{ids[0]}')
    if not sources:
        sources.append('live')
    chords = json.load(open(os.path.join(out, 'chords.json')))
    # Текст уже був — акорди над словами наново за часом цього запису (сервер замінить лише текст, який склав аналізатор
    # і ніхто не правив). Співають англійською, а текст український, — акорди з цього запису до слів не прив'язати, не чіпаємо.
    sent = {'body': body, 'order': order} if order or not (item.get('body') or '').strip() else {}
    if not sent and rep.get('sung') != 'en':
        chorded = rechord(out, body)
        if chorded: sent = {'body': chorded}
    timing.setdefault('parts', 'sound')   # частини — зі звуку й тексту пісні
    r = api('/ext/song-analysis', {'song_id': sid, 'sources': sources, 'timing': timing, 'link': url if yt_id(url) else '',
                                   'key': chords.get('key', ''), 'bpm': bpm_of(out), **sent})
    log('  застосунок:', r)


def main():
    a = sys.argv[1:]
    if '--job' in a:
        if not JOB:
            sys.exit('Потрібна змінна GRACE_JOB')
        it = api('/ext/analyze-job')['item']
        try:
            process(it, os.environ.get('GRACE_WORK', os.path.join(HERE, 'work')))
        except Exception as e:
            log('  помилка:', e)
            api('/ext/song-analysis', {'song_id': it['song_id'], 'error': str(e)[:300]})
            sys.exit(1)
        return
    if '--queue' in a:
        if not KEY:
            sys.exit('Потрібна змінна GRACE_EXT_KEY')
        base = os.environ.get('GRACE_WORK', os.path.join(HERE, 'work'))
        items = api('/ext/analyze-queue').get('items', [])
        # Кожна пісня — свої підпроцеси (Demucs, Whisper), тож потоки справді йдуть паралельно; пам'яті треба ~3–4 ГБ на пісню —
        # на Mac з 8 ГБ ставте GRACE_THREADS=1
        threads = max(1, int(os.environ.get('GRACE_THREADS', '3') or 3))
        log(f'у черзі: {len(items)} · потоків: {threads}')
        def one(it):
            try:
                process(it, base)
            except Exception as e:  # пісня не вдалась — застосунок повідомить того, хто просив, і прибере з черги
                log(f'  «{it.get("title", "")}» помилка:', e)
                try: api('/ext/song-analysis', {'song_id': it['song_id'], 'error': str(e)[:300]})
                except Exception as e2: log('  не вдалось повідомити:', e2)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=threads) as pool:
            list(pool.map(one, items))
        return
    if not a or a[0].startswith('-'):
        sys.exit(__doc__)
    out = a[a.index('--out') + 1] if '--out' in a else os.path.join(HERE, 'work', 'local')
    body = open(a[a.index('--text') + 1]).read() if '--text' in a else ''
    analyze(a[0], out, a[a.index('--lang') + 1] if '--lang' in a else '', prompt=body)
    if not body:
        body, order = make_lyrics(out)
        print(body, '\n\nПорядок:', order)
    en = open(a[a.index('--en') + 1]).read() if '--en' in a else ''
    timing, rep = assemble(out, body, en)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    print('Розмітка:', os.path.join(out, 'timing.json'))


if __name__ == '__main__':
    main()
