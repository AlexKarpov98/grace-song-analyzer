#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, time, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PY = sys.executable
HOME = os.path.expanduser('~/.grace-analyzer')
STATE = os.path.join(HOME, 'nightly-state.json')
REPORT = os.path.join(HOME, 'nightly-report.txt')
DRY = '--dry' in sys.argv
os.environ['GRACE_AUTO'] = '1'   # підтверджених пісень нічний прохід не чіпає (aligntracks.unlocked, fixtracks.locked_folders)
MAX_VIDEO = int(sys.argv[sys.argv.index('--max-video') + 1]) if '--max-video' in sys.argv else 12
lines = []


def log(*a):
    s = time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in a)
    print(s, flush=True); lines.append(s)


def step(name, args):
    """Окремий скрипт — окремий процес (свої моделі в пам'яті, падіння одного не зупиняє решту). Повертає останні рядки журналу."""
    log(f'— {name}')
    if DRY and '--apply' in args: args = [a for a in args if a != '--apply']
    r = subprocess.run([PY, os.path.join(HERE, args[0]), *args[1:]], capture_output=True, text=True, cwd=HERE)
    out = [l for l in (r.stdout + r.stderr).splitlines() if re.match(r'^\d\d:\d\d:\d\d ', l)]
    for l in out[-6:]: log('   ' + l[9:])
    if r.returncode: log(f'   (код {r.returncode})')
    return out


def video_songs():
    """Пісні з YouTube, без мультитреку й без жодної розмітки, з текстом."""
    import aligntracks as at
    return at.d1(f"""SELECT r.id, r.title, r.url, r.body, json_extract(r.meta, '$.links') AS links, json_extract(r.meta, '$.en') AS en,
        json_extract(r.meta, '$.original') AS original FROM resources r WHERE r.kind = 'song' AND trim(COALESCE(r.body, '')) <> ''
        AND instr(COALESCE(r.url, '') || COALESCE(json_extract(r.meta, '$.links'), ''), 'youtu') > 0
        AND NOT EXISTS (SELECT 1 FROM tg_audio a WHERE a.song_id = r.id AND a.channel IN ('-drive', '{os.environ.get("GRACE_TG_STEMS", "-drive")}'))
        AND NOT EXISTS (SELECT 1 FROM json_each(json_extract(r.meta, '$.timing')) j WHERE json_array_length(json_extract(j.value, '$.m')) > 1)
        ORDER BY r.id""")


def from_video(s):
    """Свій мультитрек з відео: run.analyze (BS-Roformer SW, долі, акорди BTC, слова) → частини (англійський вокал — Flash-Lite) → Диск."""
    import run, studio, aligntracks as at
    vid = next((m.group(1) for u in [s['url'] or '', *json.loads(s['links'] or '[]')] for m in [re.search(r'(?:v=|youtu\.be/|shorts/|embed/|live/)([\w-]{11})', str(u))] if m), '')
    if not vid: return 'немає id відео'
    out = os.path.join(at.WORK, f'video-{s["id"]}')
    run.analyze(f'https://youtu.be/{vid}', out, model=os.environ.get('GRACE_WHISPER', 'small'))
    words = json.load(open(os.path.join(out, 'words.json')))
    en = s['en'] or ''
    if not en and sum(bool(re.search(r'[a-z]', w['text'], re.I)) for w in words) > len(words) / 2:
        en = studio.gemini_lyrics(out, s['original'] or s['title'])   # лише для зіставлення частин з нашим текстом
    timing, rep = run.assemble(out, s['body'], en)
    share = rep['matched'] / max(1, rep['words'])
    log(f'   частин {len(rep["passes"])} · слів зіставлено {share:.0%} · тон {rep["key"]} · темп {rep["bpm"]}')
    if len(timing.get('m', [])) < 3 or share < 0.35: return f'частини з текстом не зіставились ({share:.0%})'
    if DRY: return None
    ids = run.upload_stems(out, s['title'], s['id']) if run.DRIVE and run.STEMS else []
    sources = [vid] + ([f'tg{ids[0]}'] if ids else [])
    chords = json.load(open(os.path.join(out, 'chords.json')))
    timing.setdefault('parts', 'sound')
    log('   застосунок:', run.api('/ext/song-analysis', {'song_id': s['id'], 'sources': sources, 'timing': timing, 'link': f'https://www.youtube.com/watch?v={vid}',
                                                      'key': chords.get('key', ''), 'bpm': run.bpm_of(out)}))
    if ids:   # доріжки розділено з того самого звуку — годинник той самий, відліку немає
        at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.tg{ids[0]}.clock', 'stems') WHERE id = {int(s['id'])} AND json_extract(meta, '$.timing.tg{ids[0]}.src') = 'analyzer'")
    for f in os.listdir(out):
        p = os.path.join(out, f)
        if f.endswith('.wav') or f == 'mp3': shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
    return None


def paused():
    """Пауза всіх нічних проходів — запис analyzer:pause у таблиці meta (причина). Немає зв'язку з базою — теж не починаємо: писати нікуди."""
    import aligntracks as at
    r = at.d1("SELECT value FROM meta WHERE key = 'analyzer:pause'")
    return r[0]['value'] if r else ''


def main():
    why = '' if '--force' in sys.argv else paused()
    if why: return print(f'нічний прохід на паузі: {why}', flush=True)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    since = st.get('last', '')
    started = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())
    log(f'нічний прохід · попередній: {since or "—"}{" · лише перевірка (--dry)" if DRY else ""}')
    tc = step('перевірка мультитреків', ['trackcheck.py', *(['--since', since] if since else [])])
    step('виправлення зсунутих доріжок', ['fixtracks.py', '--apply'])
    # 2) розмітка під треки (Guide / Flash-Lite). Пісні, що не вдались, — знову не щоночі, а за тиждень (тека могла змінитись — trackcheck бачить)
    tried = st.get('tried', {})
    week = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 7 * 86400))
    skip = [k for k, d in tried.items() if d > week]
    out = step('розмітка під треки', ['studio.py', '--apply', *(['--skip', ','.join(skip)] if skip else [])])
    cur = None
    for l in out:
        m = re.match(r'^\S+ (\d+) «', l)
        if m: cur = m.group(1)
        elif cur and re.search(r'   — ', l): tried[cur] = time.strftime('%Y-%m-%d')
        elif cur and '✓ записано' in l: tried.pop(cur, None)
    st['tried'] = tried
    lnt = st.get('lntried', {})
    lskip = [k for k, d in lnt.items() if d > week]
    out = step('початки рядків', ['studio.py', '--lines', '--all', '--apply', '--max', '25', *(['--skip', ','.join(lskip)] if lskip else [])])
    cur = None
    for l in out:
        m = re.match(r'^\S+ (\d+) «', l)
        if m: cur = m.group(1)
        elif cur and re.search(r'   — ', l): lnt[cur] = time.strftime('%Y-%m-%d')
        elif cur and '✓ записано' in l: lnt.pop(cur, None)
    st['lntried'] = lnt
    step('слова в такт', ['wordmarks.py', '--apply'])
    step('такти за кліком', ['clickbars.py', '--apply', '--max', '25'])
    # 3) свій мультитрек з відео
    log('— свій мультитрек з відео')
    import studio
    vs = video_songs()
    log(f'   пісень з відео без мультитреку й розмітки: {len(vs)} (за ніч — до {MAX_VIDEO})')
    done = 0
    for s in vs[:MAX_VIDEO]:
        t = time.time()
        try:
            why = from_video(s)
        except studio.Stop as ex:
            why = f'чекає Gemini: {ex}'
        except Exception as ex:
            why = f'помилка: {str(ex)[:160]}'
        done += not why
        log(f'   {"✓" if not why else "—"} {s["id"]} «{s["title"]}»{"" if not why else " · " + why} · {round(time.time() - t)} с')
    if not DRY: st['last'] = started
    json.dump(st, open(STATE, 'w'))
    log(f'готово · з відео: {done} з {min(len(vs), MAX_VIDEO)}')
    open(REPORT, 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
