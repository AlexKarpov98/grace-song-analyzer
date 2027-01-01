""""""
import base64, json, os, re, subprocess, sys, time, urllib.request

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402
import run  # noqa: E402

log = at.log
VOICE = os.path.expanduser('~/.grace-analyzer/guide-voice')
NUM = ['', 'один', 'два', 'три', 'чотири', 'п’ять', 'шість']
KIND = [(r'^intro', 'Вступ'), (r'^verse', 'Куплет'), (r'^pre-?chorus', 'Передприспів'), (r'^chorus', 'Приспів'), (r'^refrain', 'Рефрен'),
        (r'^bridge', 'Брідж'), (r'^(instrumental|interlude|solo|turnaround)', 'Програш'), (r'^tag', 'Тег'), (r'^vamp', 'Вамп'),
        (r'^(outro|ending)', 'Кінцівка'), (r'^(breakdown|break)', 'Брейк')]


PACK = os.path.expanduser('~/.grace-analyzer/guide-pack')
PACK_NAMES = {'pre-chorus': 'Pre Chorus', 'prechorus': 'Pre Chorus', 'post-chorus': 'Post Chorus'}


def pack_phrase(name):
    """"""
    n = re.sub(r'\s*\(.*$', '', name or '').strip()
    m = re.match(r'(.*?)\s*(\d+)?$', n)
    b = PACK_NAMES.get(m.group(1).strip().lower(), m.group(1).strip().title())
    for c in ([f'{b} {m.group(2)}'] if m.group(2) else []) + [b]:
        if os.path.exists(os.path.join(PACK, f'English Female - {c}.wav')): return c
    return ''


def phrase(name):
    if VOICE_KIND == 'pack': return pack_phrase(name)
    n = re.sub(r'\s*\(.*$', '', name or '').strip()
    for rx, uk in KIND:
        if re.search(rx, n, re.I):
            d = re.search(r'(\d)\s*$', n)
            return uk + (' ' + NUM[int(d.group(1))] if d and uk in ('Куплет', 'Брідж', 'Передприспів') and 0 < int(d.group(1)) < len(NUM) else '')
    return ''


#   edge — нейронний український голос Microsoft (uk-UA-OstapNeural, без ключа й лімітів) — за замовчуванням;
#   gemini — диктор Algieba, як у відео про застосунок (безкоштовний ключ — 10 фраз на добу; наголос — знаком ́ у STRESS);
NAME = sys.argv[sys.argv.index('--name') + 1] if '--name' in sys.argv else 'Guide.mp3'
VOICE_KIND = sys.argv[sys.argv.index('--voice') + 1] if '--voice' in sys.argv else 'pack'
STRESS = {'Куплет': 'Купле́т', 'один': 'оди́н', 'чотири': 'чоти́ри', 'Приспів': 'При́спів', 'Передприспів': 'Передпри́спів', 'Програш': 'Про́граш', 'Кінцівка': 'Кінці́вка', 'Рефрен': 'Рефре́н'}


def speak(text):
    """Фраза голосом → wav 44,1 кГц моно без тиші з країв, гучно й рівно (раз на фразу й голос — далі з теки)."""
    d = os.path.join(VOICE, VOICE_KIND); os.makedirs(d, exist_ok=True)
    out = os.path.join(d, re.sub(r'[^\wа-яіїєґА-ЯІЇЄҐ]+', '_', text) + '.wav')
    if os.path.exists(out): return out
    raw = out + '.raw.wav'
    if VOICE_KIND == 'pack':
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(PACK, f'English Female - {text}.wav'), raw], check=True)
    elif VOICE_KIND == 'gemini':
        marked = ' '.join(STRESS.get(w, w) for w in text.split())
        body = {'contents': [{'parts': [{'text': 'Say loudly, clearly and briskly in Ukrainian, as a guide voice cue for musicians. The acute accent marks the stressed syllable: ' + marked}]}],
                'generationConfig': {'responseModalities': ['AUDIO'], 'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': 'Algieba'}}}}}
        req = urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent', data=json.dumps(body).encode(),
                                     headers={'content-type': 'application/json', 'x-goog-api-key': open(os.path.expanduser('~/.grace-gemini-key')).read().strip()})
        r = json.load(urllib.request.urlopen(req, timeout=120))   # 429 — ліміт на добу: доріжку не робимо (не змішуємо голоси)
        pcm = base64.b64decode(r['candidates'][0]['content']['parts'][0]['inlineData']['data'])
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 's16le', '-ar', '24000', '-ac', '1', '-i', '-', raw], input=pcm, check=True)
    elif VOICE_KIND == 'edge':
        subprocess.run([os.path.join(os.path.dirname(sys.executable), 'edge-tts'), '--voice', 'uk-UA-OstapNeural', '--rate', '+10%', '--text', text, '--write-media', raw + '.mp3'], check=True, capture_output=True)
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw + '.mp3', raw], check=True); os.remove(raw + '.mp3')
    else:
        subprocess.run(['say', '-v', 'Lesya', '-o', raw + '.aiff', text], check=True)
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw + '.aiff', raw], check=True); os.remove(raw + '.aiff')
    # Тиша з країв — геть (фраза починається рівно на долю); гучність — як у щільного міксу: стиснути й підняти до −1 дБ піку
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-af',
                    'silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.01,areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.04,areverse,'
                    'highpass=f=90,acompressor=threshold=-26dB:ratio=8:attack=2:release=60:makeup=6,alimiter=level_in=5:limit=0.85:attack=2:release=40:level=disabled',
                    '-ar', '44100', '-ac', '1', out], check=True)
    os.remove(raw)
    return out


def click_beats(path):
    """Долі й сильні долі з доріжки Click (run.click: сильна — 1600 Гц, слабка — 1000 Гц)."""
    y, sr = sf.read(path, dtype='float32', always_2d=True); y = y.mean(axis=1)
    L = int(0.03 * sr); env = np.abs(y)
    thr = 0.25 * float(np.percentile(env, 99.9))
    beats, down, i = [], [], 0
    idx = np.flatnonzero(env > thr)
    last = -sr
    for a in idx:
        if a - last < int(0.12 * sr): continue
        last = a
        seg = y[a:a + L]
        if len(seg) < L: break
        f = np.fft.rfftfreq(L, 1 / sr); S = np.abs(np.fft.rfft(seg * np.hanning(L)))
        hi, lo = S[(f > 1400) & (f < 1800)].sum(), S[(f > 800) & (f < 1200)].sum()
        beats.append(a / sr)
        if hi > lo: down.append(a / sr)
    return beats, down


def regular(beats, down, dur, drums=None):
    """"""
    b = np.array(beats); best = None
    T0 = float(np.median(np.diff(b)))
    for T in np.arange(T0 * 0.95, T0 * 1.05, 0.00002):
        ph = float(np.angle(np.mean(np.exp(2j * np.pi * b / T))) / (2 * np.pi) * T)
        r = ((b - ph + T / 2) % T) - T / 2; sc = float(np.median(np.abs(r)))
        if best is None or sc < best[0]: best = (sc, T, ph)
    sc, T, ph = best
    if sc > 0.02: return None
    bpm = 60 / T
    if abs(bpm - round(bpm * 2) / 2) < 0.06: T = 60 / (round(bpm * 2) / 2)   # студійний клік — ціле чи половинне число уд/хв
    ph = ph % T
    if drums:
        import librosa
        yd, sr = librosa.load(drums, sr=22050, mono=True)
        od = librosa.onset.onset_detect(y=yd, sr=sr, units='time', hop_length=128, backtrack=False)
        def hit(p0):
            x = np.arange(p0, dur, T); j = np.clip(np.searchsorted(od, x), 1, len(od) - 1)
            return float(np.mean(np.minimum(np.abs(od[j] - x), np.abs(od[j - 1] - x)) < 0.025))
        cand = [(hit(p0), p0) for p0 in np.arange(0, T, 0.002)]
        top = max(cand)
        if top[0] >= 0.3: ph = top[1]
    grid = np.arange(ph, dur - 0.05, T)
    gaps = np.diff([int(round((x - ph) / T)) for x in down])
    bpb = int(np.bincount(gaps[(gaps > 1) & (gaps < 13)]).argmax())
    # найчастіший проміжок між сильними долями буває пів такту (3 з 6) — такт удвічі довший, якщо таких проміжків парами більшість
    kd = np.array([int(round((x - ph) / T)) for x in down])
    for n in (bpb * 2, bpb):
        cnt = np.bincount(kd % n, minlength=n)
        if cnt.max() >= 0.6 * len(kd): bpb = n; break
    first = int(np.bincount(kd % bpb, minlength=bpb).argmax())
    return {'beats': [round(float(x), 4) for x in grid], 'down': [round(float(x), 4) for k, x in enumerate(grid) if k % bpb == first], 'bpm': round(60 / T, 2), 'bpb': bpb, 'regular': 1}


def process(sid):
    row = at.d1(f"SELECT title, json_extract(meta, '$.timing') t FROM resources WHERE id = {sid}")[0]
    tm = json.loads(row['t'] or '{}') or {}
    tr = at.d1(f"SELECT id, file_id, file_name, delay_ms, caption FROM tg_audio WHERE song_id = {sid} AND channel = '-drive' AND file_id IS NOT NULL ORDER BY id")
    ck = next((x for x in tr if re.search(r'click|клік', x['file_name'], re.I)), None)
    if not ck: return 'немає доріжки Click'
    # фірмовий мультитрек має свої Click і Guide — не додаємо, не замінюємо, не зсуваємо
    if any(x['caption'] != 'analyzer' for x in tr): return 'оригінальний мультитрек — не чіпаємо (гід і клік лише для власних доріжок аналізатора)'
    if any(re.search(r'guide|гід', x['file_name'], re.I) and x['caption'] != 'analyzer' for x in tr): return 'у пісні вже є свій Guide'
    key = next((k for k in tm if re.fullmatch(r'tg\d+', k) and int(k[2:]) in {x['id'] for x in tr} and len((tm[k] or {}).get('m') or []) > 1), None)
    if not key: return 'під ці доріжки немає розмітки частин'
    t = tm[key]
    d = os.path.join(at.WORK, f'guide-{sid}'); os.makedirs(d, exist_ok=True)
    cp = os.path.join(d, 'Click.mp3')
    if not os.path.exists(cp): at.rcl(['backend', 'copyid', 'grace:', ck['file_id'], cp])
    wav = os.path.join(d, 'click.wav')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', cp, '-ar', '44100', '-ac', '1', wav], check=True)
    # Долі запам'ятовуємо: після заміни кліку на звук з набору (--click) їх уже не розпізнати за висотою тону
    bj = os.path.join(os.path.expanduser('~/.grace-analyzer/click-beats'), f'{sid}.json'); os.makedirs(os.path.dirname(bj), exist_ok=True)
    if os.path.exists(bj) and json.load(open(bj)).get('ver') == 2: beats, down = (lambda j: (j['beats'], j['down']))(json.load(open(bj)))
    else:
        if os.path.exists(bj): beats, down = (lambda j: (j['beats'], j['down']))(json.load(open(bj)))   # розпізнані зі старого кліку
        else: beats, down = click_beats(wav)
        if len(down) < 8: return f'у кліку не знайшлось сильних долей ({len(down)})'
        dr = next((x for x in tr if re.search(r'^drums?\b', x['file_name'], re.I)), None)
        dp = os.path.join(d, 'Drums.mp3')
        if dr and not os.path.exists(dp): at.rcl(['backend', 'copyid', 'grace:', dr['file_id'], dp])
        reg = regular(beats, down, sf.info(wav).duration, dp if dr and os.path.exists(dp) else None)
        if reg: beats, down = reg['beats'], reg['down']; log(f'   сталий темп {reg["bpm"]} уд/хв, у такті {reg["bpb"]} — рівна сітка')
        else: log('   темп не сталий — долі як розпізнано')
        json.dump({'beats': beats, 'down': down, 'ver': 2, **({'bpm': reg['bpm'], 'bpb': reg['bpb']} if reg else {})}, open(bj, 'w'))
    if len(down) < 8: return f'у кліку не знайшлось сильних долей ({len(down)})'
    off = (ck['delay_ms'] or 0) / 1000   # розмітка — у годиннику доріжок без зсуву; клік у міксері грає з delay_ms
    bar = float(np.median(np.diff(down)))
    n = sf.info(wav).frames
    if '--len' in sys.argv: n = int(float(sys.argv[sys.argv.index('--len') + 1]) * 44100)   # доріжки подовжено (такт відліку перед вступом) — гід і клік тієї самої довжини
    y = np.zeros(n, dtype=np.float32)
    said, prev_end = [], 0.0
    beats_a = np.array(beats)
    beat = float(np.median(np.diff(beats_a))); bpb = max(2, int(round(bar / beat)))   # долей у такті

    def fit(v, room):
        """Фраза довша за місце — стискаємо в часі (без зміни висоти), щонайбільше в 1,6 раза."""
        dur = len(v) / 44100
        if dur <= room or room <= 0.05: return v
        k = min(1.6, dur / room)
        r = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', '44100', '-ac', '1', '-i', '-', '-af', f'atempo={k:.3f}', '-f', 'f32le', '-'], input=v.astype(np.float32).tobytes(), capture_output=True, check=True)
        return np.frombuffer(r.stdout, dtype=np.float32)

    def put(v, st):
        i = int(st * 44100); v = v[:max(0, n - i)]; y[i:i + len(v)] += v * 0.95

    for a, si in t['m']:
        if si < 0: continue
        ph = phrase(t['s'][si][0])
        if not ph: continue
        v, sr = sf.read(speak(ph), dtype='float32')
        # Де насправді вступають: мітка частини зі словами стоїть до 1,5 с раніше співу (слова на екрані — завчасно), тому беремо перше
        # проспіване слово частини (караоке l); частина без слів — сама мітка. Музичний початок — найближча сильна доля (спів часто із затакту).
        nxt = min((x[0] for x in t['m'] if x[0] > a), default=a + 60)
        first = min((x[0] for x in t.get('l') or [] if x[1] == si and a - 0.5 <= x[0] < nxt), default=None)
        ta = (first if first is not None else a) - off
        ref = min(down, key=lambda x: abs(x - ta))
        if abs(ref - ta) > bar * 0.6: ref = ta
        # Такт перед частиною — рівно стільки долей кліку, скільки в такті (сильні долі в кліку подекуди збиті на пів такту): назва — на першу
        lead_in = a == t['m'][0][0] and first is None
        # …до першої сильної долі музики (вступ часто починається з тихого затакту: мітка стоїть на першому звуці, гурт вступає з долі)
        if lead_in and '--entry' in sys.argv: ref = min(down, key=lambda x: abs(x - float(sys.argv[sys.argv.index('--entry') + 1])))
        elif lead_in: ref = next((x for x in down if x >= ta - beat / 2), ref)
        k0 = int(np.argmin(np.abs(beats_a - ref)))
        inbar = beats_a[max(0, k0 - bpb):k0]
        if len(inbar) < bpb or inbar[0] < prev_end + 0.05:
            # Немає цілого такту перед частиною (вступ з першої секунди; частини впритул) — лише назва, одразу на початку частини
            st = max(a - off if first is None else ref, prev_end + 0.05, 0.0)
            put(v, st); prev_end = st + len(v) / 44100
            said.append(f'{int(st // 60)}:{st % 60:04.1f} «{ph}» (без рахунку — немає такту перед частиною) → частина {int(a // 60)}:{a % 60:04.1f}')
            continue
        D = float(inbar[0]); nb = len(inbar)
        cnt = list(inbar[-(4 if lead_in and nb >= 6 else 2):]) if nb >= 3 else []
        v = fit(v, (cnt[0] if cnt else ref) - D - 0.06)
        put(v, D)
        words = []
        for k, bt in enumerate(cnt):
            w = (lambda q: str(q) if VOICE_KIND == 'pack' else NUM[q])(nb - len(cnt) + k + 1 if nb <= 6 else 3 + k)
            cv, _ = sf.read(speak(w), dtype='float32')
            put(fit(cv, beat * 0.95), float(bt)); words.append(f'{w} {bt % 60:04.1f}')
        prev_end = ref
        said.append(f'{int(D // 60)}:{D % 60:04.1f} «{ph}» · {" · ".join(words) or "без рахунку"} → вступ {int(ref // 60)}:{ref % 60:04.1f}' + (f' (перше слово {int(first // 60)}:{first % 60:04.1f})' if first is not None else ''))
    log('   ' + '\n   '.join(said))
    out = os.path.join(d, 'Guide.mp3')
    sf.write(os.path.join(d, 'guide.wav'), np.stack([y, y], 1), 44100)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(d, 'guide.wav'), '-b:a', '192k', out], check=True)
    log(f'   такт {bar:.2f} с · фраз {sum(1 for x in said if "→" in x)} · {out}')
    ckind = sys.argv[sys.argv.index('--click') + 1] if '--click' in sys.argv else ''
    cout = None
    if ckind:
        cp_ = os.path.expanduser('~/.grace-analyzer/click-pack')
        acc, _ = sf.read(os.path.join(cp_, f'New Click -  {ckind}-accents.wav'), dtype='float32', always_2d=True)
        qua, _ = sf.read(os.path.join(cp_, f'New Click -  {ckind}-quarter.wav'), dtype='float32', always_2d=True)
        acc, qua = acc[:int(0.25 * 44100)] * (0.9 / float(np.abs(acc).max())), qua[:int(0.25 * 44100)] * (0.6 / float(np.abs(qua).max()))
        c2 = np.zeros((n, 2), dtype=np.float32); dset = {round(x, 3) for x in down}
        for bt in beats:
            v2 = acc if round(bt, 3) in dset else qua
            i = int(bt * 44100); v2 = v2[:max(0, n - i)]; c2[i:i + len(v2)] += v2
        sf.write(os.path.join(d, 'click-new.wav'), np.clip(c2, -0.98, 0.98), 44100)
        cout = os.path.join(d, 'Click-new.mp3')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(d, 'click-new.wav'), '-b:a', '192k', cout], check=True)
        log(f'   клік «{ckind}»: долей {len(beats)}, сильних {len(down)}')
    if '--apply' not in sys.argv: return None
    fo = f'{at.DRIVE}/{re.sub(chr(92) + "|[/:*?" + chr(34) + "<>|]", " ", row["title"]).strip()} (аналізатор)'
    if not json.loads(at.rcl(['lsjson', fo], text=True).stdout or '[]'): return f'теки «{fo}» на Диску немає'
    # Новий гід — новий файл і новий запис: застосунок тримає доріжку з Диска в кеші 30 днів за адресою з id і розміром, а MP3 тієї самої
    at.rcl(['deletefile', '--drive-use-trash=false', f'{fo}/{NAME}']) if any(x['file_name'] == NAME for x in tr) else None
    at.rcl(['copyto', out, f'{fo}/{NAME}'])
    f = next(x for x in json.loads(at.rcl(['lsjson', fo], text=True).stdout) if x['Name'] == NAME)
    r = run.api('/ext/drive', {'files': [{'drive_id': f['ID'], 'name': f['Name'], 'size': f['Size'], 'kind': 'track', 'song_id': sid, 'src': 'analyzer'}]})
    if (r.get('items') or [{}])[0].get('id'):
        for x in tr:
            if x['file_name'] == NAME and x['caption'] == 'analyzer' and x['id'] != r['items'][0]['id']: at.d1(f"DELETE FROM tg_audio WHERE id = {int(x['id'])}")
    log(f'   у міксері: {r}')
    if cout:   # новий клік — новий файл і запис (кеш застосунку), затримка — як у старого
        at.d1(f"DELETE FROM tg_audio WHERE id = {int(ck['id'])}")
        at.rcl(['deletefile', '--drive-use-trash=false', f'{fo}/{ck["file_name"]}'])
        at.rcl(['copyto', cout, f'{fo}/Click.mp3'])
        f = next(x for x in json.loads(at.rcl(['lsjson', fo], text=True).stdout) if x['Name'] == 'Click.mp3')
        r = run.api('/ext/drive', {'files': [{'drive_id': f['ID'], 'name': f['Name'], 'size': f['Size'], 'kind': 'track', 'song_id': sid, 'src': 'analyzer'}]})
        nid = (r.get('items') or [{}])[0].get('id')
        if nid and ck['delay_ms']: at.d1(f"UPDATE tg_audio SET delay_ms = {int(ck['delay_ms'])} WHERE id = {int(nid)}")
        log(f'   клік у міксері: {nid}')
    return None


if __name__ == '__main__':
    for sid in [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')]:
        log(f'{sid}')
        try: why = process(sid)
        except Exception as ex:
            import traceback; traceback.print_exc(); why = f'помилка: {str(ex)[:200]}'
        log(f'   {"✓ готово" if not why else "— " + why}')
