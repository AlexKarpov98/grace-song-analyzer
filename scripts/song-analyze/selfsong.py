""""""
import glob, json, os, re, subprocess, sys

sys.argv.append('--truth')   # до імпорту: частини й порядок — з самого запису
import service as S, aligntracks as at, run  # noqa: E402
from service import log  # noqa: E402


def process(sid, lang):
    row = at.d1(f"SELECT title, body, json_extract(meta, '$.timing') t, json_extract(meta, '$.ok') ok FROM resources WHERE id = {sid}")[0]
    if row['ok']: return 'розмітку підтверджено людиною — не чіпаємо'
    body, tm = row['body'] or '', json.loads(row['t'] or '{}') or {}
    own = [k for k in tm if re.fullmatch(r'tg\d+', k) and (tm[k] or {}).get('src') == 'analyzer']
    if not own: return 'під доріжками немає розмітки аналізатора'
    song = {'id': sid, 'title': row['title'], 'keys': own, 'body': body}
    d = os.path.join(at.WORK, f'svc-{sid}'); raw = os.path.join(d, 'raw'); os.makedirs(raw, exist_ok=True)
    wav = os.path.join(d, 'source.wav')
    if not os.path.exists(wav):
        files = at.d1(f"SELECT file_id, file_name FROM tg_audio WHERE song_id = {sid} AND channel = '-drive' AND file_id IS NOT NULL")
        ps = []
        for f in files:
            if re.search(r'click|клік', f['file_name'], re.I): continue
            p = os.path.join(raw, f['file_name'])
            if not os.path.exists(p): at.rcl(['backend', 'copyid', 'grace:', f['file_id'], p])
            if os.path.exists(p): ps.append(p)
        if not ps: return 'доріжки не завантажились'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', *sum((['-i', p] for p in ps), []), '-filter_complex', f'amix=inputs={len(ps)}:normalize=0', '-ac', '2', '-ar', '44100', wav], check=True)
    import soundfile as sf
    dur = sf.info(wav).duration
    rd = os.path.join(d, 'rself')
    plain = re.sub(r'\[[^\]]*\]', '', body)
    if not ('--reuse' in sys.argv and os.path.exists(os.path.join(rd, 'words.json'))):
        run.analyze(wav, rd, lang=lang, model=os.environ.get('SVC_MODEL', 'medium'), prompt=plain)
    t, rep = run.assemble(rd, body)
    log(f'   слів зіставлено {rep["matched"]} з {rep["words"]} ({rep["matched"] / max(1, rep["words"]):.0%})')
    if not t.get('ln'): return 'слова не зіставились'
    W = [(w[0], w[1], w[2]) for x in json.load(open(os.path.join(rd, 'words.json'))) for w in x['w']]
    cur = {**tm[own[0]], 'c': json.load(open(os.path.join(rd, 'chords.json')))['c']}
    S.HARM[sid] = S.harmony_on(d)
    return S.merge(song, own, cur, t, 0.0, dur, None, [], S.kind_list([x[0] for x in t['s']]), W, body)


if __name__ == '__main__':
    lang = sys.argv[sys.argv.index('--lang') + 1] if '--lang' in sys.argv else 'en'
    for sid in [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')]:
        log(f'{sid}')
        try: why = process(sid, lang)
        except Exception as ex:
            import traceback; traceback.print_exc(); why = f'помилка: {str(ex)[:200]}'
        log(f'   {"✓ записано" if not why and S.APPLY else "✓ знайдено" if not why else "— " + why}')
