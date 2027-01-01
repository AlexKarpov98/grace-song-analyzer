#!/usr/bin/env python3
""""""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import studio  # noqa: E402  (run.api → /ext/song-lyrics іде напряму до Flash-Lite)
import run, nightly, aligntracks as at  # noqa: E402

ids = [int(x) for x in sys.argv[1:] if x.isdigit()]
VID = dict(x.split('=') for x in sys.argv[sys.argv.index('--video') + 1].split(',')) if '--video' in sys.argv else {}
log = at.log


def song(i):
    return at.d1(f"""SELECT r.id, r.title, r.url, r.body, json_extract(r.meta, '$.links') AS links, json_extract(r.meta, '$.en') AS en,
        json_extract(r.meta, '$.original') AS original FROM resources r WHERE r.id = {i}""")[0]


def tracks_of(i):
    return at.d1(f"SELECT id, channel, file_name FROM tg_audio WHERE song_id = {i} AND channel IN ('-drive', '{os.environ.get("GRACE_TG_STEMS", "-drive")}')")


def video_to_tracks(s, vid):
    """Розмітка з відео тієї самої версії → і під треки (зсув за ударами, перевірений у трьох місцях)."""
    out = os.path.join(at.WORK, f'video-{s["id"]}')
    run.analyze(f'https://youtu.be/{vid}', out, model=os.environ.get('GRACE_WHISPER', 'small'))
    words = json.load(open(os.path.join(out, 'words.json')))
    en = s['en'] or ''
    if not en and sum(bool(re.search(r'[a-z]', w['text'], re.I)) for w in words) > len(words) / 2:
        en = studio.gemini_lyrics(out, s['original'] or s['title'])
    timing, rep = run.assemble(out, s['body'], en)
    share = rep['matched'] / max(1, rep['words'])
    log(f'   відео: частин {len(rep["passes"])} · слів зіставлено {share:.0%} · тон {rep["key"]} · темп {rep["bpm"]}')
    if len(timing.get('m', [])) < 3 or share < 0.35: return f'частини з текстом не зіставились ({share:.0%})'
    # Годинник треків: сума всіх доріжок набору (Диск) проти звуку відео
    tr = tracks_of(s['id']); drive = [t for t in tr if t['channel'] == '-drive']
    fo = at.folder_of({'title': s['title'], 'original': s['original'] or '', 'tracks': [{'name': t['file_name']} for t in tr]})
    if not fo: return 'немає теки на Диску'
    d = os.path.join(at.WORK, f'studio-{s["id"]}'); os.makedirs(d, exist_ok=True)
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    studio.prepare(fo, files, d)
    T = at.feats(at.load(os.path.join(d, 'source.wav')))
    off, conf, drift = studio.same(T, os.path.join(out, 'source.wav'))
    log(f'   треки проти відео: зсув {off} · впевненість {conf:.2f} · розбіжність {drift:.2f} с')
    if off is None: return 'треки й відео не збіглися одним зсувом'
    keys = sorted({f'tg{min(t["id"] for t in g)}' for g in [drive, [t for t in tr if t['channel'] != '-drive']] if len(g) > 1})
    chords = json.load(open(os.path.join(out, 'chords.json')))
    log('   відео →', run.api('/ext/song-analysis', {'song_id': s['id'], 'sources': [vid], 'timing': timing, 'link': f'https://www.youtube.com/watch?v={vid}',
                                                  'key': chords.get('key', ''), 'bpm': run.bpm_of(out)}))
    log('   треки →', run.api('/ext/song-analysis', {'song_id': s['id'], 'sources': keys, 'timing': at.shift_all(timing, lambda x: x + off)}))
    for k in keys:
        at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.clock', 'stems') WHERE id = {int(s['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer'")
    return None


def main():
    for i in ids:
        s = song(i); t0 = time.time()
        log(f'{i} «{s["title"]}»')
        try:
            if str(i) in VID:
                why = video_to_tracks(s, VID[str(i)])
            elif not (s['body'] or '').strip():
                vid = re.search(r'(?:v=|youtu\.be/|shorts/|embed/|live/)([\w-]{11})', (s['url'] or '') + ' ' + (s['links'] or ''))
                if not vid: why = 'немає відео'
                else:
                    run.process({'song_id': i, 'title': s['title'], 'url': f'https://youtu.be/{vid.group(1)}', 'body': '', 'en': s['en'] or ''},
                                os.path.join(at.WORK, 'prep')); why = None
            else:
                why = nightly.from_video(s)
        except studio.Stop as ex:
            why = f'чекає Gemini: {ex}'
        except Exception as ex:
            why = f'помилка: {str(ex)[:200]}'
        log(f'   {"✓ готово" if not why else "— " + why} · {round(time.time() - t0)} с')


if __name__ == '__main__':
    main()
