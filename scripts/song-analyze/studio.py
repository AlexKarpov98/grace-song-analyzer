#!/usr/bin/env python3
""""""
import json, os, re, shutil, subprocess, sys, time
import numpy as np, soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402
import run  # noqa: E402

APPLY = '--apply' in sys.argv
SKIP = re.compile(r'click|клік|guide|гід|cue|count|reference|semitone', re.I)
FULL = re.compile(r'playback|full ?mix|master|stereo mix', re.I)
GROUPS = [('vocals', r'vocal|vox|bgv|back|harmon|alto|tenor|soprano|choir|lead voc|вокал|бек'), ('drums', r'drum|perc|kit|loop|clap|ударн|барабан'),
          ('bass', r'bass|бас'), ('guitar', r'\beg\b|\bag\b|\beg ?\d|\bag ?\d|guitar|гітар|electric|acoustic'),
          ('piano', r'piano|keys|key \d|organ|rhodes|wurli|pad|synth|клавіш|фортеп')]
log = at.log


MIX = re.compile(r'(mix|playback|click|track|bed)\s*\+|\+\s*(guide|cues?|click)\b', re.I)
is_guide = lambda f: bool(re.search(r'guide|\bcues?\b', f, re.I)) and not MIX.search(f)


def group_of(name):
    part = name.rsplit(' - ', 1)[-1].rsplit('.', 1)[0]
    if SKIP.search(part) or FULL.search(part): return None
    for g, rx in GROUPS:
        if re.search(rx, part, re.I): return g
    return 'other'


def read2(p):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '2', '-ar', '44100', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)


def other_set(fo, files, out, aud):
    """"""
    ref = next((f for f in files if re.search(r'click|guide', f, re.I)), None)
    if not ref: return []
    p = os.path.join(out, ref)
    if not os.path.exists(p): at.rcl(['copy', f'{at.DRIVE}/{fo}/{ref}', out])
    if not os.path.exists(p): return []
    n = len(read2(p)) / 44100
    sec = {f: len(a) / 44100 for f, a in aud.items()}
    if sum(abs(x - n) < 3 for x in sec.values()) < 3: return []
    far = {f: x for f, x in sec.items() if abs(x - n) > 30}
    return [f for f, x in far.items() if sum(abs(x - y) < 0.5 for y in far.values()) >= 3]


def prepare(fo, files, out):
    """Доріжки з Диска → out/<група>.wav і out/source.wav (готовий мікс, якщо є, інакше сума доріжок)."""
    raw = os.path.join(out, 'raw'); os.makedirs(raw, exist_ok=True)
    use = {f: group_of(f) for f in files}
    need = [f for f, g in use.items() if g]
    for f in need:
        if not os.path.exists(os.path.join(raw, f)): at.rcl(['copy', f'{at.DRIVE}/{fo}/{f}', raw])
    aud = {f: read2(os.path.join(raw, f)) for f in need if os.path.exists(os.path.join(raw, f))}
    alien = other_set(fo, files, out, aud)
    if alien:
        log(f'   у теці два набори треків: {len(alien)} доріжок іншої довжини, ніж Guide / Click, — без них ({", ".join(sorted(alien)[:3])}…)')
        for f in alien: aud.pop(f, None)
    if not aud: raise RuntimeError('у теці немає партій (лише Guide, Click чи готовий мікс)')
    n = max(len(a) for a in aud.values())
    sums = {g: np.zeros((n, 2), np.float32) for g in ['vocals', 'drums', 'bass', 'guitar', 'piano', 'other']}
    for f, a in aud.items():
        if use.get(f): sums[use[f]][:len(a)] += a
    total = sum(sums.values())
    src = total   # сума самих партій: розмітка одразу на годиннику партій (clock: 'stems'); готовий мікс має інший початок (відлік)
    peak = float(max(np.abs(total).max(), np.abs(src).max())) or 1.0; g = 0.95 / peak if peak > 0.95 else 1.0
    for k, y in sums.items(): sf.write(os.path.join(out, f'{k}.wav'), y * g, 44100, subtype='FLOAT')
    sf.write(os.path.join(out, 'source.wav'), src * g, 44100)
    return n / 44100


def yt(*args):
    return subprocess.run([os.path.join(os.path.dirname(sys.executable), 'yt-dlp'), *args], capture_output=True, text=True)


def search(song, dur, artist):
    """Кандидати на студійну версію: кілька запитів (виконавець — з пісні чи з каналу старого відео), довжина як у треків."""
    if not artist and song.get('vid'):
        r = yt('--skip-download', '--print', '%(artist,uploader,channel)s', f'https://youtu.be/{song["vid"]}')
        artist = re.sub(r'\s*-\s*Topic$|VEVO$|\bOfficial\b', '', (r.stdout or '').strip().split('\n')[0], flags=re.I).strip()[:60]
    name = song['original'] or song['title']
    seen, ents = set(), []
    for q in [f'{name} {artist} official audio', f'{name} {artist} lyrics', f'{name} {artist}', f'{name} official audio']:
        r = yt('--flat-playlist', '-J', f'ytsearch8:{q}')
        for e in (json.loads(r.stdout or '{}').get('entries') or []):
            if e.get('id') and e['id'] not in seen: seen.add(e['id']); ents.append(e)
    good = [e for e in ents if e.get('duration') and e['id'] != song['vid'] and dur - 40 <= e['duration'] <= dur + 8]
    bad = r'remix|live|cover|acoustic|piano|karaoke|instrumental|tutorial|chords|lesson|reaction|sped|slowed'
    rank = lambda e: (bool(re.search(bad, e.get('title', ''), re.I)), -bool(re.search(r'official audio|\baudio\b|topic', f"{e.get('title', '')} {e.get('channel', '')}", re.I)),
                      -bool(artist and artist.lower() in f"{e.get('title', '')} {e.get('channel', '')}".lower()), abs(e['duration'] - dur))
    return sorted(good, key=rank)[:5], f'{name} · {artist}'


def same(T, path):
    """Чи це той самий запис, що треки: один зсув у трьох місцях. Повертає зсув (треки − відео, с) або None."""
    V = at.feats(at.load(path)); nV = len(V[0])
    lag, conf = at.find(T, V)
    w = int(30 * at.FPS); checks = []
    for frac in (0.2, 0.5, 0.8):
        v0 = int(nV * frac) - w // 2
        if v0 < 0 or v0 + w > nV: continue
        p, _ = at.find(T, at.cut(V, v0, v0 + w), v0 + lag - int(8 * at.FPS), v0 + lag + int(8 * at.FPS))
        checks.append(p - v0 - lag)
    drift = max([abs(x) for x in checks] or [99]) / at.FPS
    return (lag / at.FPS if conf > 1.1 and len(checks) == 3 and drift <= 0.12 else None), conf, drift


def credits(ids):
    rows = at.d1(f"SELECT id, json_extract(meta, '$.credits') AS c FROM resources WHERE id IN ({','.join(map(str, ids))})")
    out = {}
    for r in rows:
        c = str(r['c'] or '').split('·')[0].split(',')[0].split('(')[0].strip()
        out[r['id']] = '' if re.search(r'слова|музика|переклад|grace', c, re.I) else c[:60]
    return out


GEM_DAY = int(os.environ.get('GRACE_GEMINI_DAY', '200'))
GEM_MODEL = os.environ.get('GRACE_GEMINI_MODEL', 'gemini-3.5-flash-lite')
GEM_URL = os.environ.get('GEMINI_API_BASE', 'https://generativelanguage.googleapis.com/v1beta')
LYRICS_SCHEMA = {'type': 'object', 'properties': {'title': {'type': 'string'}, 'artist': {'type': 'string'}, 'lang': {'type': 'string'},
    'sections': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'start': {'type': 'number'}, 'end': {'type': 'number'},
        'lines': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['name', 'start', 'end', 'lines']}}}, 'required': ['sections']}


def gem_key():
    k = os.environ.get('GRACE_GEMINI_KEY', '')
    if not k and os.path.exists(os.path.expanduser('~/.grace-gemini-key')): k = open(os.path.expanduser('~/.grace-gemini-key')).read().strip()
    return k


def local_song_lyrics(body):
    """"""
    import urllib.request
    words = [[round(float(w[0]), 1), str(w[2])[:40]] for w in body.get('words', [])[:3000] if len(w) > 2 and str(w[2]).strip()]
    txt, last = '', -9
    for t, w in words:
        if t - last >= 2: txt += f'\n[{t}] '; last = t
        txt += w + ' '
    title = str(body.get('title') or '')[:120]
    prompt = ('Це розпізнані слова вокалу пісні прославлення (християнська музика) з часом у секундах. Розпізнавання помиляється: схожі за звучанням слова, злиті чи розірвані слова, вигуки.\n'
              + (f'Назва відео: {title}\n' if title else '') + 'Завдання:\n'
              '1. Віднови справжній текст пісні мовою оригіналу (не перекладай). Якщо впізнаєш пісню — пиши її справжні слова; якщо ні — виправ очевидні помилки, але нічого не вигадуй.\n'
              '2. Поділи на частини в порядку виконання (повтори теж — кожен прохід окремо, з повним текстом). Назви частин англійською: Intro, Verse 1, Verse 2, Pre-Chorus, Chorus, Post-Chorus, Refrain, Bridge, Tag, Interlude, Instrumental, Outro, Ending. Та сама частина при повторі — та сама назва. Однакові рядки в різних місцях — завжди та сама частина (приспів щоразу з тих самих рядків; передприспів, якщо він є, — окремою частиною Pre-Chorus, не в куплеті й не в приспіві).\n'
              '3. Для кожного проходу — start і end у секундах (час першого й останнього слова з поданих міток), рядки тексту (як рядки пісні, 3–9 слів).\n'
              '4. Вигуки («о-о-о», «yeah») — лише якщо це частина пісні. Розмови, оголошення — пропусти.\n'
              'title — назва пісні (якщо впізнав), artist — виконавець, lang — мова (uk, en…).\n\nСлова:' + txt)
    req = urllib.request.Request(f'{GEM_URL}/models/{GEM_MODEL}:generateContent', method='POST', headers={'x-goog-api-key': gem_key(), 'content-type': 'application/json'},
        data=json.dumps({'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                         'generationConfig': {'maxOutputTokens': 12000, 'responseMimeType': 'application/json', 'responseSchema': LYRICS_SCHEMA}}).encode())
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read())
    return json.loads(d['candidates'][0]['content']['parts'][0]['text'])


_api = run.api
def api_local(path, body=None, **kw):   # run.ai_lyrics кличе /ext/song-lyrics — тут він іде напряму до Flash-Lite
    # Без свого ключа (хмара, song-service.yml) — через застосунок: той самий Gemini, квиток пісні
    return local_song_lyrics(body) if path == '/ext/song-lyrics' and gem_key() else _api(path, body, **kw)
run.api = api_local
GEM_FILE = os.path.expanduser('~/.grace-analyzer/studio-gemini.json')
os.makedirs(os.path.dirname(GEM_FILE), exist_ok=True)


class Stop(Exception):
    pass


GEM_OFF = ''   # причина, чому Gemini сьогодні вже не чіпаємо (ліміт, понеділок…) — пісні з Guide йдуть далі, без Guide — чекають


def kyiv_now():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo('Europe/Kyiv'))


def gemini_ok():
    n = kyiv_now()
    if n.weekday() == 0: return 'понеділок — Gemini не беремо'
    used = (json.load(open(GEM_FILE)) if os.path.exists(GEM_FILE) else {}).get(n.strftime('%F'), 0)
    if used >= GEM_DAY: return f'сьогодні вже {used} пісень через Gemini (межа {GEM_DAY})'
    if not gem_key() and not (run.JOB or run.KEY): return 'немає ключа Gemini (GRACE_GEMINI_KEY чи ~/.grace-gemini-key)'
    return ''


def gemini_lyrics(d, title):
    global GEM_OFF
    why = GEM_OFF or gemini_ok()
    if why: GEM_OFF = why; raise Stop(why)
    day = kyiv_now().strftime('%F')
    st = json.load(open(GEM_FILE)) if os.path.exists(GEM_FILE) else {}
    st[day] = st.get(day, 0) + 1; json.dump(st, open(GEM_FILE, 'w'))   # рахуємо спробу (і невдала могла з'їсти ліміт)
    for k in range(2):
        try:
            return run.ai_lyrics(d, title)[0]
        except Exception as ex:
            body = ''
            try: body = ex.read().decode('utf8', 'replace')   # urllib HTTPError — текст відповіді сервера
            except Exception: pass
            if getattr(ex, 'code', 0) == 429 or re.search(r'ліміт|limit|quota|429', body + str(ex), re.I):
                GEM_OFF = f'Gemini: ліміт ({body[:120] or ex})'; raise Stop(GEM_OFF)
            if k == 1: raise
            log(f'   ШІ не відповів ({str(ex)[:80]}) — ще раз за 60 с'); time.sleep(60)


GUIDE_PROMPT = 'Intro. Verse one. Verse two. Pre-chorus. Chorus. Bridge. Vamp. Tag. Turnaround. Interlude. Instrumental. Outro. Ending. One, two, three, four. Verso uno. Coro. Puente. Interludio. Final. Uno, dos, tres, cuatro.'
GUIDE_PROMPT_ANY = 'Вступ. Куплет один. Приспів. Брідж. Програш. Кінцівка. Один, два, три, чотири. Strofa unu. Refren. Pod. Interludiu. Final. Verso uno. Coro. Puente.'
_gw = {}


def guide_words(audio, model, lang, prompt):
    if model not in _gw:
        from faster_whisper import WhisperModel
        _gw[model] = WhisperModel(model, device='cpu', compute_type='int8')
    segs, _ = _gw[model].transcribe(audio, language=lang, word_timestamps=True, initial_prompt=prompt, vad_filter=True, temperature=0.0,
                                   vad_parameters={'min_silence_duration_ms': 300}, condition_on_previous_text=False)
    return [[round(w.start, 2), round(w.end, 2), w.word.strip()] for s_ in segs for w in (s_.words or [])]


def utterances(audio, sr=16000, hop=800, gap=0.9):
    """Відрізки голосу Guide [(від, до) у секундах]: гучніше 6% найгучнішого, пауза коротша за gap — той самий."""
    n = len(audio) // hop
    if not n: return []
    e = np.sqrt((audio[:n * hop].reshape(-1, hop) ** 2).mean(1)); q = hop / sr; out = []
    if e.max() < 1e-3: return []
    for i in np.flatnonzero(e > e.max() * 0.06):
        if out and i * q - out[-1][1] < gap: out[-1][1] = (i + 1) * q
        else: out.append([i * q, (i + 1) * q])
    return [(float(a), float(b)) for a, b in out if b - a >= 0.15]


def guide_said(audio, model='small.en', prompt=None):
    """"""
    if model not in _gw:
        from faster_whisper import WhisperModel
        _gw[model] = WhisperModel(model, device='cpu', compute_type='int8')
    out = []
    for a, b in utterances(audio):
        x = np.concatenate([np.zeros(6400, 'f4'), audio[max(0, int((a - 0.15) * 16000)):int((b + 0.25) * 16000)], np.zeros(8000, 'f4')])
        off = max(0.0, a - 0.15) - 0.4
        segs, _ = _gw[model].transcribe(x, language='en', word_timestamps=True, initial_prompt=prompt, condition_on_previous_text=False, temperature=0.0)
        ws = [[max(a, w.start + off), min(b, w.end + off), w.word.strip()] for s_ in segs for w in (s_.words or []) if w.start + off < b + 0.05]
        out += [[round(t, 2), round(max(e, t + 0.05), 2), w] for t, e, w in ws]
    return out


def guide_timing(song, fo, files, d):
    """Guide + Click з набору → guide.mjs (частини на годиннику партій, такт). Немає Guide чи мало підказок — None."""
    gs = sorted([f for f in files if is_guide(f)], key=len)[:1]
    if not gs: return None
    ck = [f for f in files if re.search(r'click', f, re.I)][:1]
    for f in gs + ck:
        if not os.path.exists(os.path.join(d, f)): at.rcl(['copy', f'{at.DRIVE}/{fo}/{f}', d])
    mono = lambda f: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(d, f), '-f', 'f32le', '-ac', '1', '-ar', '16000', '-'], capture_output=True, check=True).stdout, dtype=np.float32).copy()
    audio = mono(gs[0])
    beats = []
    if ck:
        import librosa
        y = mono(ck[0])
        if len(y) and float(np.max(np.abs(y))) >= 1e-3:
            beats = [round(float(t), 3) for t in librosa.onset.onset_detect(y=y, sr=16000, units='time', backtrack=False, pre_max=3, post_max=3, delta=0.2, wait=4)]
    meta = at.d1(f"SELECT json_extract(meta, '$.order') o, json_extract(meta, '$.bpm') b, json_extract(meta, '$.time') t FROM resources WHERE id = {int(song['id'])}")[0]
    inp = {'beats': beats, 'dur': 0, 'body': song['body'], 'order': meta['o'] or '', 'bpm': meta['b'] or 0, 'time': meta['t'] or ''}

    def marks(**words):
        f = os.path.join(d, 'guide-in.json'); json.dump({**inp, **words}, open(f, 'w'))
        r = subprocess.run(['node', os.path.join(HERE, 'guide.mjs'), f], capture_output=True, text=True)
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {'error': (r.stderr or 'guide.mjs')[-200:]}
    # Спершу — кожна підказка окремо; не вийшло (Guide говорить без пауз) — цілим файлом
    out = marks(words=guide_said(audio, os.environ.get('GUIDE_MODEL', 'small.en'), GUIDE_PROMPT))
    if out.get('error') or out.get('matched', 0) < out.get('cues', 0) * 0.7:
        ws = [guide_words(audio, m, lang, prompt) for m, lang, prompt in [(os.environ.get('GUIDE_MODEL', 'small.en'), 'en', GUIDE_PROMPT), (os.environ.get('GUIDE_MODEL_ANY', 'small'), None, GUIDE_PROMPT_ANY)]]
        two = marks(words=ws[0], words2=ws[1])
        if out.get('error') or not two.get('error') and two.get('matched', 0) > out.get('matched', 0): out = two
    if out.get('error'): log(f'   Guide: {out["error"]}'); return None
    log(f'   Guide: збіглось {out.get("matched")} з {out.get("cues")}')
    return out['timing']


SEMI = {'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3, 'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8, 'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11, 'H': 11}


def chord_key(ch):
    """"""
    m = re.match(r'([A-H][#b]?)(m(?!aj))?', str(ch or ''))
    return (SEMI.get(m.group(1)), bool(m.group(2))) if m and SEMI.get(m.group(1)) is not None else None


def sections_chords(body, names):
    """Акорди кожної частини тексту за порядком частин розмітки (s): {номер: множина (основа, мінор)}."""
    secs, cur = [], None
    for line in (body or '').split('\n'):
        h = re.fullmatch(r'\s*\[([^\]]+)\]\s*', line)
        if h and not re.fullmatch(r'[A-H][#b]?(?:m|maj|min|sus|dim|aug|add|\d|[#b+/()-]|[A-H])*', h.group(1).strip()):
            cur = {'name': h.group(1), 'ch': set()}; secs.append(cur); continue
        if cur is None: cur = {'name': '', 'ch': set()}; secs.append(cur)
        for c in re.findall(r'\[([^\]]+)\]', line):
            k = chord_key(c)
            if k: cur['ch'].add(k)
    out, j = {}, 0
    for i, (n, _) in enumerate(names):   # той самий порядок, що в розмітці; назви звіряємо, щоб не зсунутись
        while j < len(secs) and secs[j]['name'].strip() != str(n).strip() and n: j += 1
        if j < len(secs): out[i] = secs[j]['ch']; j += 1
    return out


def by_chords(timing, body):
    """"""
    m, c, names = timing.get('m') or [], timing.get('c') or [], timing.get('s') or []
    if len(c) < 8: return 0
    sc = sections_chords(body, names)
    kind = lambda i: re.sub(r'\s*\d+|\(.*?\)', '', str(names[i][0])).strip().lower()
    changed = 0
    for i, (t, si) in enumerate(m):
        if si < 0 or not sc.get(si): continue
        # Лише копії в іншій тональності (спільних акордів менше третини): з тими самими акордами за звуком не розрізнити
        diff = lambda a, b: len(a & b) / max(1, len(a | b)) < 0.34
        same = [j for j in range(len(names)) if j != si and kind(j) == kind(si) and sc.get(j) and diff(sc[j], sc[si])]
        if not same: continue
        end = next((x[0] for x in m[i + 1:] if x[0] > t), t + 30)
        win = [(c[k][0], c[k + 1][0] if k + 1 < len(c) else end, chord_key(c[k][1])) for k in range(len(c)) if t <= c[k][0] < end]
        def score(j):
            tot = sum(b - a for a, b, _ in win) or 1
            return sum(b - a for a, b, k in win if k and k in sc[j]) / tot
        cur, best = score(si), max(same, key=score)
        if score(best) > cur + 0.25:
            m[i] = [t, best]; changed += 1
    return changed


VOCAL_CHORDS = {}   # пісня → акорди тексту в часі (з останнього vocal_lines)
VOCAL_WORDS = {}   # пісня → слова в такт (wa) з останнього vocal_lines


def vocal_lines(song, d):
    """"""
    try:
        os.environ.pop('GRACE_PROMPT', None)
        run.step('words.py', os.path.join(d, 'vocals.wav'), os.environ.get('GRACE_WHISPER', 'small'))
        words = json.load(open(os.path.join(d, 'words.json')))
        if sum(bool(re.search(r'[a-z]', w['text'], re.I)) for w in words) > len(words) / 2: return None
        t, rep = run.assemble(d, song['body'], '')
        share = rep['matched'] / max(1, rep['words'])
        ln = t.get('ln') or []
        log(f'   рядки за вокалом: {len(ln)} · слів зіставлено {share:.0%}')
        if share < 0.35 or len(ln) < 4: return None
        if t.get('ct') and t.get('c'): VOCAL_CHORDS[song['id']] = t['c']
        if t.get('wa'): VOCAL_WORDS[song['id']] = t['wa']   # слова в такт — окреме поле wa
        return ln
    except Exception as ex:
        log(f'   рядки за вокалом: {str(ex)[:160]}')
        return None


def lines_only(song):
    """--lines: розмітка аналізатора під треки вже є — дописуємо лише початки рядків (ln), частини й акорди не чіпаємо."""
    d = os.path.join(at.WORK, f'studio-{song["id"]}'); os.makedirs(d, exist_ok=True)
    fo = at.folder_of(song)
    if not fo: return 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    prepare(fo, files, d)
    ln = vocal_lines(song, d)
    if not ln: return 'рядки не зіставились'
    if APPLY:
        for k in song['keys']:   # лише в розмітку аналізатора (людську не чіпаємо)
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.ln', json('{json.dumps(ln)}')) WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer' AND COALESCE(json_extract(meta, '$.timing.{k}.lines'), '') != 'service'")
            ct = VOCAL_CHORDS.get(song['id'])
            if ct: at.d1(f"UPDATE resources SET meta = json_set(json_set(meta, '$.timing.{k}.c', json('{json.dumps(ct)}')), '$.timing.{k}.ct', 1) WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer' AND COALESCE(json_extract(meta, '$.timing.{k}.lines'), '') != 'service'")
            else: at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.ct', 0) WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer' AND COALESCE(json_extract(meta, '$.timing.{k}.lines'), '') != 'service'")
    VOCAL_CHORDS.pop(song['id'], None)
    for f in os.listdir(d):
        if f.endswith('.wav') or f == 'raw': shutil.rmtree(os.path.join(d, f), ignore_errors=True) if f == 'raw' else os.remove(os.path.join(d, f))
    return None


def process(song, artist):
    if at.d1(f"SELECT 1 x FROM resources WHERE id = {int(song['id'])} AND json_extract(meta, '$.ok') IS NOT NULL"): return 'розмітку підтверджено людиною — не чіпаємо'
    d = os.path.join(at.WORK, f'studio-{song["id"]}'); os.makedirs(d, exist_ok=True)
    fo = at.folder_of(song)
    if not fo: return 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    has_guide = any(is_guide(f) for f in files)
    if song.get('own') and not has_guide: return 'без Guide, а розмітка під треками вже є — лишаємо її'
    if has_guide and not any(group_of(f) for f in files):
        timing = guide_timing(song, fo, files, d)
        if not timing: return 'Guide не розпізнано, а партій немає'
        timing['parts'] = 'guide'
        log(f'   частини з Guide (без партій): {len(timing["m"])} міток')
        if APPLY:
            log('   треки:', run.api('/ext/song-analysis', {'song_id': song['id'], 'sources': song['keys'], 'timing': timing}))
            for k in song['keys']:
                at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.clock', 'stems') WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer'")
        return None
    dur = prepare(fo, files, d)
    T = at.feats(at.load(os.path.join(d, 'source.wav')))
    found, q = ([], '') if song.get('own') else search(song, dur, artist)   # розмітка під треками вже є (той самий запис, що відео) — нове відео не шукаємо
    pick = None
    for e in found:
        vp = os.path.join(d, f'yt-{e["id"]}')
        got = [f for f in os.listdir(d) if f.startswith(f'yt-{e["id"]}.')]
        if not got:
            r = yt('-q', '--js-runtimes', 'node', '-f', 'bestaudio', '-o', vp + '.%(ext)s', f'https://youtu.be/{e["id"]}')
            if r.returncode: continue
            got = [f for f in os.listdir(d) if f.startswith(f'yt-{e["id"]}.')]
        off, conf, drift = same(T, os.path.join(d, got[0]))
        log(f'   {e["id"]} «{e.get("title", "")[:60]}» {e["duration"]} с · впевненість {conf:.2f} · розбіжність {drift:.2f} с{" ✓" if off is not None else ""}')
        if off is not None: pick = (e, off); break
    if not pick and not song.get('own'): log(f'   студійного відео з тією самою версією немає (пошук: {q}) — розмітка лише під треки')
    # Без Guide потрібен Gemini — якщо сьогодні його не можна, не робимо важкого аналізу даремно
    if not has_guide and (GEM_OFF or gemini_ok()): raise Stop(GEM_OFF or gemini_ok())
    e, off = pick or (None, 0.0)
    # Аналіз самих треків
    run.step('beats.py', os.path.join(d, 'source.wav'), os.path.join(d, 'beats.json'))
    if os.path.exists(os.path.join(d, 'feats.npz')): os.remove(os.path.join(d, 'feats.npz'))
    run.step('chords.py', d)
    timing = guide_timing(song, fo, files, d)
    if timing:
        timing['c'] = json.load(open(os.path.join(d, 'chords.json')))['c']
        n = by_chords(timing, song['body'])
        if n: log(f'   за акордами треку уточнено частин: {n}')
        timing['parts'] = 'guide'   # звідки частини — видно на сторінці пісні
        log(f'   частини з Guide: {len(timing["m"])} міток')
        ln = vocal_lines(song, d)
        if ln: timing['ln'] = ln
        if VOCAL_WORDS.get(song['id']): timing['wa'] = VOCAL_WORDS.pop(song['id'])
        if VOCAL_CHORDS.get(song['id']): timing['c'] = VOCAL_CHORDS.pop(song['id']); timing['ct'] = 1; log('   акорди — з тексту пісні над словами')
    else:
        os.environ.pop('GRACE_PROMPT', None)
        run.step('words.py', os.path.join(d, 'vocals.wav'), os.environ.get('GRACE_WHISPER', 'small'))
        en = ''
        words = json.load(open(os.path.join(d, 'words.json')))
        if sum(bool(re.search(r'[a-z]', w['text'], re.I)) for w in words) > len(words) / 2:
            en = gemini_lyrics(d, song['original'] or song['title'])   # англійські слова — лише для зіставлення частин з нашим текстом
        timing, rep = run.assemble(d, song['body'], en)
        timing['parts'] = 'ai' if en else 'sound'
        share = rep['matched'] / max(1, rep['words'])
        log(f'   частин {len(rep["passes"])} · слів зіставлено {rep["matched"]} з {rep["words"]} ({share:.0%}) · тон {rep["key"]} · темп {rep["bpm"]}')
        if len(timing.get('m', [])) < 3 or share < 0.35: return f'частини з текстом не зіставились ({share:.0%}) — не записуємо'
    vt = at.shift_all(timing, lambda x: x - off)   # те саме — на годинник студійного відео
    if APPLY:
        log('   треки:', run.api('/ext/song-analysis', {'song_id': song['id'], 'sources': song['keys'], 'timing': timing}))
        for k in song['keys']:   # сервер поле clock не зберігає — точково, лише в розмітку аналізатора
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.clock', 'stems') WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer'")
        if e: log('   відео:', run.api('/ext/song-analysis', {'song_id': song['id'], 'sources': [e['id']], 'timing': vt, 'link': f'https://www.youtube.com/watch?v={e["id"]}'}))
    for f in os.listdir(d):
        if f.endswith('.wav') or f == 'raw': shutil.rmtree(os.path.join(d, f), ignore_errors=True) if f == 'raw' else os.remove(os.path.join(d, f))
    return None


def main():
    ids = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else []
    songs = at.candidates(need_video=False, ids=ids)
    skip = {int(x) for x in sys.argv[sys.argv.index('--skip') + 1].split(',') if x} if '--skip' in sys.argv else set()   # уже зроблені в перерваному проході
    songs = [x for x in songs if x['id'] not in skip]
    if '--shard' in sys.argv:   # паралельні потоки: --shard 1/3 — кожна третя пісня, починаючи з першої
        i, n = map(int, sys.argv[sys.argv.index('--shard') + 1].split('/'))
        songs = songs[i - 1::n]
    if '--lines' in sys.argv:   # початки рядків і акорди з тексту для пісень, де розмітка аналізатора під треками вже є, а рядків чи акордів з тексту немає
        rows = {r['id']: r for r in at.d1(f"SELECT id, body, json_extract(meta, '$.timing') t FROM resources WHERE id IN ({','.join(str(s['id']) for s in songs) or '0'})")}
        todo = []
        for s in songs:
            tm = json.loads(rows.get(s['id'], {}).get('t') or '{}') or {}
            own = [k for k in s['keys'] if (tm.get(k) or {}).get('src') == 'analyzer']
            if own and ('--redo' in sys.argv or not all((tm.get(k) or {}).get('ln') and 'ct' in (tm.get(k) or {}) for k in own)):
                s['keys'], s['body'] = own, rows[s['id']]['body'] or ''
                todo.append(s)
        mx = int(sys.argv[sys.argv.index('--max') + 1]) if '--max' in sys.argv else 0
        log(f'пісень з треками без початків рядків: {len(todo)}{f" (за раз — до {mx})" if mx else ""}')
        if mx: todo = todo[:mx]
        ok = 0
        for s in todo:
            log(f'{s["id"]} «{s["title"]}»')
            if not s['body'].strip(): log('   — немає тексту пісні'); continue
            t = time.time()
            try: why = lines_only(s)
            except Exception as ex: why = f'помилка: {str(ex)[:200]}'
            log(f'   {"✓ записано" if not why and APPLY else "✓ знайдено" if not why else "— " + why} · {round(time.time() - t)} с')
            ok += not why
        log(f'готово: {ok} з {len(todo)}{"" if APPLY else " · нічого не записано (--apply)"}')
        return
    log(f'пісень з треками без розмітки під треки: {len(songs)}')
    art = credits([s['id'] for s in songs]) if songs else {}
    # Тексту пісні немає — частини не зіставити
    body = {r['id']: r['body'] for r in at.d1(f"SELECT id, body FROM resources WHERE id IN ({','.join(str(s['id']) for s in songs) or '0'})")}
    ok = 0
    for s in songs:
        s['body'] = body.get(s['id']) or ''
        log(f'{s["id"]} «{s["title"]}» ({s["original"]}{" · " + art.get(s["id"]) if art.get(s["id"]) else ""})')
        if not s['body'].strip(): log('   — немає тексту пісні'); continue
        t = time.time()
        try:
            why = process(s, art.get(s['id'], ''))
        except Stop as ex:
            log(f'   чекає Gemini: {ex}'); continue
        except Exception as ex:
            why = f'помилка: {str(ex)[:200]}'
        log(f'   {"✓ записано" if not why and APPLY else "✓ знайдено" if not why else "— " + why} · {round(time.time() - t)} с')
        ok += not why
    log(f'готово: {ok} з {len(songs)}{"" if APPLY else " · нічого не записано (--apply)"}')


if __name__ == '__main__':
    main()
