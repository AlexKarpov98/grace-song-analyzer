#!/usr/bin/env python3
""""""
import json, os, re, sqlite3, sys, time, urllib.request

try: import site_env   # свої адреса й тека; у публічному коді файлу немає — лише змінні середовища
except ImportError: pass
APP = os.environ.get('GRACE_URL', '').rstrip('/')
HDR = {'user-agent': 'grace-song-service', **({'x-grace-job': os.environ['GRACE_JOB']} if os.environ.get('GRACE_JOB') else {'x-grace-key': os.environ.get('GRACE_EXT_KEY', '')})}
MT = os.environ.get('GRACE_MT', os.path.expanduser('~/grace-mt'))
WORK = os.path.join(os.environ.get('GRACE_WORK', os.path.expanduser('~/grace-work')), 'align')


def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)


def get(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={**HDR, **({'content-type': 'application/json'} if body is not None else {})}, method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=300) as r: return r.read()


def save(src, path):
    if os.path.exists(path) and os.path.getsize(path) > 50_000: return
    for k in range(3):
        try:
            data = get(src)
            if len(data) < 50_000: raise RuntimeError(f'замалий файл ({len(data)} Б)')
            open(path, 'wb').write(data); return
        except Exception as ex:
            if k == 2: raise
            log(f'   {os.path.basename(path)}: {str(ex)[:100]} — ще раз'); time.sleep(10)


def fetch(sid):
    d = json.loads(get(f'{APP}/ext/song-files/{sid}'))
    folder = os.path.join(MT, re.sub(r'[/\\]', ' ', d['title']).strip())
    os.makedirs(folder, exist_ok=True)
    for t in d['tracks']:
        save(t['src'], os.path.join(folder, os.path.basename(t['name'])))
    rd = os.path.join(WORK, f'svc-{sid}'); os.makedirs(rd, exist_ok=True)
    if os.environ.get('GRACE_NO_RECS'): d['recs'] = []   # звірка акордів — лише за треками
    for r in d['recs']:
        save(r['src'], os.path.join(rd, f'rec-{r["id"]}.mp3'))
    log(f'«{d["title"]}»: треків {len(d["tracks"])} ({", ".join(t["name"] for t in d["tracks"])}), записів {len(d["recs"])} ({", ".join(r["kind"] + " " + r["date"] for r in d["recs"])})')


SONG = ('id', 'kind', 'title', 'url', 'body', 'meta')
AUDIO = ('id', 'song_id', 'channel', 'file_id', 'file_name', 'duration', 'delay_ms', 'caption', 'kind', 'rec_date', 'team_id')
base_of = lambda: os.environ['GRACE_DB'] + '.base'


def pull(sid):
    """Пісня → $GRACE_DB, і поруч незмінна копія (.base) — з нею порівнює push."""
    d = json.loads(get(f'{APP}/ext/song-db/{sid}'))
    if os.environ.get('GRACE_CHECK'):   # перевірка: підтверджену людиною теж розмітити (у застосунок нічого не піде)
        m = json.loads(d['song']['meta'] or '{}')
        for k in ('ok', 'hand', 'ready'): m.pop(k, None)
        d['song']['meta'] = json.dumps(m, ensure_ascii=False, separators=(',', ':'))
    for path in (os.environ['GRACE_DB'], base_of()):
        if os.path.exists(path): os.remove(path)
        c = sqlite3.connect(path)
        c.executescript(f"""CREATE TABLE resources({', '.join(SONG)}); CREATE TABLE tg_audio({', '.join(AUDIO)});
          CREATE TABLE meta(key, value); CREATE TABLE kv_cache(key, value); CREATE TABLE can(key);""")
        c.execute(f"INSERT INTO resources VALUES ({','.join('?' * len(SONG))})", [d['song'].get(k) for k in SONG])
        c.executemany(f"INSERT INTO tg_audio VALUES ({','.join('?' * len(AUDIO))})", [[a.get(k) for k in AUDIO] for a in d['audio']])
        c.execute("INSERT INTO meta VALUES ('stemchans', ?)", [d['stemchans']])
        c.executemany('INSERT INTO can VALUES (?)', [[x] for x in d.get('can') or []])   # що застосунок приймає назад, крім тексту й розмітки
        c.commit(); c.close()
    if os.environ.get('GRACE_WORDS'): words_open()


# service.py розставляє частини й рядки за записом співу, як завжди, а в застосунок ідуть лише вони
SLIDES = ('m', 's', 'ln', 'l', 'wa', 'parts', 'lines', 'rec', 'v', 'at')


def words_open():
    """Робоча копія: розмітка людини — теж відправна точка (запустила сама людина), а текст і структура — закон: нових частин не додавати."""
    c = sqlite3.connect(os.environ['GRACE_DB'])
    m = json.loads(c.execute('SELECT meta FROM resources').fetchone()[0] or '{}')
    m.pop('ready', None); m['hand'] = m.get('hand') or 1
    tm = m.setdefault('timing', {})
    ch = {r[0] for r in c.execute("SELECT value FROM json_each((SELECT value FROM meta WHERE key = 'stemchans'))")} | {'-drive'}
    sets = {}
    for i, chan, name, cap in c.execute('SELECT id, channel, file_name, caption FROM tg_audio ORDER BY id'):
        if chan in ch and cap != 'analyzer' and not re.match(r'\d{4}-\d\d-\d\d ', name or ''): sets.setdefault(chan == '-drive', []).append(i)
    for ids in sets.values():
        if len(ids) > 1 and not any(re.fullmatch(r'tg\d+', k) and int(k[2:]) in ids for k in tm) and tm.get('mt'): tm[f'tg{ids[0]}'] = dict(tm['mt'])
    for k, x in tm.items():
        if k == 'mt' or re.fullmatch(r'tg\d+', k): x['src'] = 'analyzer'
    c.execute('UPDATE resources SET meta = ?', (json.dumps(m, ensure_ascii=False, separators=(',', ':')),))
    c.commit(); c.close()


def words_only(old, new):
    """Стара розмітка з новими частинами й рядками; слова, які рухала людина (wd), лишаються, доки частини тексту ті самі."""
    if not old: return new
    out = {**{k: v for k, v in old.items() if k not in SLIDES}, **{k: new[k] for k in SLIDES if k in new}}
    if (old.get('s') or []) != (new.get('s') or []): out.pop('wd', None)
    return out


def state(path):
    c = sqlite3.connect(path)
    body, meta = c.execute('SELECT body, meta FROM resources').fetchone()
    dl = dict(c.execute("SELECT id, COALESCE(delay_ms, 0) FROM tg_audio WHERE channel = 'drive'").fetchall()); c.close()
    return body, json.loads(meta or '{}'), dl


def changes():
    """"""
    (b0, m0, d0), (b1, m1, d1) = state(base_of()), state(os.environ['GRACE_DB'])
    t0, t1 = m0.get('timing') or {}, m1.get('timing') or {}
    c = sqlite3.connect(base_of())
    was = lambda path: c.execute('SELECT CAST(json_extract(meta, ?) AS TEXT) FROM resources', (path,)).fetchone()[0]
    out = {'was': {'body': b0, **{k: was(f'$.{k}') for k in ('hand', 'ok', 'ready')}}}
    if b1 != b0:
        out['body'] = b1
        for k in ('order', 'en'):                                     # частини поділено — порядок і англійська йдуть за текстом
            if m1.get(k) != m0.get(k) and m1.get(k): out[k] = {'was': was(f'$.{k}'), 'now': m1[k]}
    tm = {k: {'was': was(f'$.timing."{k}"'), 'now': t1[k]} for k in t1 if t1[k] != t0.get(k)}
    if os.environ.get('GRACE_WORDS'):   # лише слайди: у розмітку, що вже є, — частини й рядки; текст, акорди й зсув записів — як були
        [out.pop(k, None) for k in ('body', 'order', 'en')]; d1 = d0
        tm = {k: {**v, 'now': words_only(t0.get(k), v['now'])} for k, v in tm.items() if (k in t0 or k == 'mt') and v['now'].get('lines') == 'service' and v['now'].get('ln') != (t0.get(k) or {}).get('ln')}
    if tm: out['timing'] = tm
    if m1.get('az') != m0.get('az') and m1.get('az'): out['az'] = m1['az']
    if (m1.get('ok') or {}).get('re') != (m0.get('ok') or {}).get('re'): out['re'] = m1['ok']['re']
    dl = [{'id': i, 'was': d0.get(i, 0), 'now': v} for i, v in d1.items() if v != d0.get(i, 0)]
    if dl: out['delay'] = dl
    c.close()
    return out


def push(sid, journal=''):
    ch = changes()
    if os.environ.get('GRACE_WORDS') and ch['was'].get('ok'): note(journal, '— слайди вже підтверджено — не змінюємо'); return False
    if len(ch) == 1: return True
    mt = (ch.get('timing') or {}).get('mt')
    if os.environ.get('GRACE_WORDS') and not mt: ch = {'was': ch['was']}
    if len(ch) == 1: return True
    r = json.loads(get(f'{APP}/ext/song-db/{sid}', ch))
    if r.get('locked'):
        if journal: note(journal, '— пісню підтверджено — нічого не змінено')
        return False
    if not r.get('ok') and journal: note(journal, '— пісню змінили під час аналізу, не записано — запустіть ще раз')
    if r.get('ok') and os.environ.get('GRACE_WORDS') and mt and journal: note(journal, f'✓ записано: частин {sum(x[1] >= 0 for x in mt["now"]["m"])}, рядків {len(mt["now"]["ln"])}')
    if r.get('ok'): pull(sid)
    return bool(r.get('ok'))


def note(journal, text):
    open(journal, 'a', encoding='utf8').write(time.strftime('%H:%M:%S ') + text + '\n')


def close(a, b, tol, same=lambda x, y: x[1:] == y[1:]):
    """Скільки міток з a мають таку саму в b не далі ніж tol секунд."""
    return sum(any(abs(x[0] - y[0]) <= tol and same(x, y) for y in b) for x in a)


def check(journal):
    """Нова розмітка проти тієї, що в застосунку (зроблена на макбуці): частини ±0,5 с, рядки ±0,3 с, акорди ±0,15 с."""
    (b0, m0, _), (b1, m1, _) = state(base_of()), state(os.environ['GRACE_DB'])
    o, n = [(m.get('timing') or {}).get('mt') or {} for m in (m0, m1)]
    if o == n: return note(journal, '— аналіз нічого не змінив у розмітці — порівнювати нема чого')
    part = [f'{w} {close(o.get(k) or [], n.get(k) or [], tol)} з {len(o.get(k) or [])}' for w, k, tol in (('частини', 'm', 0.5), ('рядки', 'ln', 0.3), ('акорди', 'c', 0.15)) if o.get(k)]
    note(journal, f'✓ збігається з наявною розміткою: {", ".join(part)}{"" if b0 == b1 else ", текст інший"}')


def result(path):
    """Підсумок пісні з журналу studio.py / service.py: (вдалось, причина)."""
    text = open(path, encoding='utf8', errors='replace').read() if os.path.exists(path) else ''
    lines = [re.sub(r'^\d+: ', '', l[9:].strip()) for l in text.splitlines() if re.match(r'^\d\d:\d\d:\d\d ', l)]
    res = [l for l in lines if re.match(r'^(✓|—) ', l) or l.startswith('чекає Gemini')]
    last = res[-1] if res else ''
    return last.startswith('✓'), (last[2:].split(' · ')[0] if last.startswith('—') else last) or (lines[-1] if lines else '')


def done(sid, studio_log, service_log):
    ok, why = result(service_log)
    s_ok, s_why = result(studio_log)
    # Частини під треки не вийшли — причина саме там (service.py тоді лише каже, що розмітки аналізатора немає)
    # Звірка акордів вдалась — теж сказати, що змінилось (чи що все вже на місці)
    text = (re.sub(r'^✓ (записано: )?', '', why) if studio_log == service_log else '') if ok else (s_why if not s_ok and s_why and 'розмітки аналізатора' in why else why) or 'аналіз упав — журнал у GitHub Actions'
    # Журнал GitHub публічний, тож подробиці невдачі — лише застосунку
    tail = '' if ok else '\n'.join(open(p, encoding='utf8', errors='replace').read()[-3000:] for p in dict.fromkeys((studio_log, service_log)) if os.path.exists(p))
    get(f'{APP}/ext/song-service-done/{sid}', {'ok': ok, 'note': text, **({'log': tail} if tail else {})})
    log('застосунок повідомлено:', 'готово' if ok else text)


def stage(sid, name):
    try: get(f'{APP}/ext/song-service-stage/{sid}', {'stage': name})
    except Exception as ex: log('крок не передано:', str(ex)[:100])   # статус на екрані — не причина зупиняти аналіз


if __name__ == '__main__':
    cmd, sid = sys.argv[1], int(sys.argv[2])
    if cmd == 'fetch': stage(sid, 'files'); fetch(sid)
    elif cmd == 'stage': stage(sid, sys.argv[3])
    elif cmd == 'db': pull(sid)
    elif cmd == 'push': push(sid, sys.argv[3] if len(sys.argv) > 3 else '')
    elif cmd == 'check': check(sys.argv[3])
    elif cmd == 'done': done(sid, sys.argv[3], sys.argv[4])
