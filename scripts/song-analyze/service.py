#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402
import studio  # noqa: E402
import trackfiles  # noqa: E402
import run  # noqa: E402

APPLY = '--apply' in sys.argv
AUDIT = '--audit' in sys.argv   # лише перевірити розмітку, що вже є (і підтверджену людиною), за словами запису; нічого не пише
TRUTH = '--truth' in sys.argv   # частини й порядок — з запису служіння, Guide — лише такти й частини без слів
log = at.log


def offset(T, path):
    """Зсув трек − запис (с) або None: запис грали не з цим треком чи не підряд."""
    V = at.in_key(T, at.feats(at.load(path))); nV, nT, F = len(V[0]), len(T[0]), at.FPS; w = int(12 * F)
    g, _ = at.find(T, V); lags = []
    for v0 in range(0, min(nV, nT) - w, int(10 * F)):
        c = v0 + g
        if c < 0 or c + w > nT: continue
        q, _ = at.find(T, at.cut(V, v0, v0 + w), c - int(2 * F), c + int(2 * F)); lags.append((q - v0) / F)
    ok = sorted(x for x in lags if abs(x - g / F) < 0.15)
    # трек 343 с, запис служіння 233 с, покриття 68%), годиться: бракує лише хвоста, а не початку пісні
    cover = (min(nV, nT - g) - max(0, -g)) / max(1, nT)
    # або ≥ 45% і жодна інша не збирає й половини від неї. Покриття — від чверті треку: решту частин розмітка бере з повторів
    if '--partial' in sys.argv and len(lags) >= 6 and cover >= 0.25:
        best = max(lags, key=lambda x: sum(abs(x - y) < 0.15 for y in lags))
        grp = sorted(x for x in lags if abs(x - best) < 0.15); rest = [x for x in lags if abs(x - best) >= 0.15]
        other = max((sum(abs(x - y) < 0.15 for y in rest) for x in rest), default=0)
        if len(grp) >= 0.6 * len(lags) or (len(grp) >= 0.45 * len(lags) and 2 * other <= len(grp)): return grp[len(grp) // 2], len(grp), len(lags)
        return None, len(grp), len(lags)
    if cover < 0.7 and not (cover >= 0.5 and g < 0.05 * nT): return None, len(ok), len(lags)
    if len(lags) >= 6 and len(ok) >= 0.6 * len(lags): return ok[len(ok) // 2], len(ok), len(lags)
    # Вікна по 12 с у рівній пісні чіпляються за сусідню долю (±1–2 долі) — тоді перевіряємо трьома довгими шматками запису:
    # усі три лягають у той самий зсув (±0,15 с) і з ним згодна хоча б третина вікон — запис іде з треком
    if len(lags) >= 6 and len(ok) >= 0.3 * len(lags):
        a0, b0 = max(0, -g), min(nV, nT - g); n3 = (b0 - a0) // 3; long = []
        for k in range(3):
            v0 = a0 + k * n3
            q, _ = at.find(T, at.cut(V, v0, v0 + n3), v0 + g - int(2 * F), v0 + g + int(2 * F)); long.append((q - v0) / F)
        if n3 > 40 * F and all(abs(x - g / F) < 0.15 for x in long): return ok[len(ok) // 2], len(ok), len(lags)
    # зсуві, а будь-який інший зсув збирає щонайбільше половину від того — запис іде з треком. Лише для delay_ms: розмітка — суворіше
    if '--offsets' in sys.argv and len(lags) >= 12 and len(ok) >= 0.45 * len(lags):
        rest = [x for x in lags if abs(x - g / F) >= 0.15]
        if 2 * max((sum(abs(x - y) < 0.15 for y in rest) for x in rest), default=0) <= len(ok): return ok[len(ok) // 2], len(ok), len(lags)
    return None, len(ok), len(lags)


def cubase_pace(maps):
    """stage_maps.map пісні → [(at, k)] проєктів, де доріжки йдуть одним шматком в іншому темпі: файл = (час пісні − at) × k."""
    out = []
    for m in maps:
        s = json.loads(m or '[]')
        if len(s) == 1 and len(s[0]) > 3 and s[0][3] and abs(s[0][3] - 1) > 0.002 and abs(s[0][3] - 1) < 0.1: out.append((float(s[0][0]), float(s[0][3])))
    return sorted(set(out))


def stretched(T, V, paces):
    """"""
    import numpy as np
    F = at.FPS
    def curve(A):
        c, l = at.xcorr(A[0], V[0])
        for q in range(12): c = c + 0.5 * at.xcorr(A[1][q], V[1][q])[0] / 12
        n = np.minimum(len(A[0]), l + len(V[0])) - np.maximum(0, l)
        return l / F, np.where(n > 30 * F, c / np.sqrt(np.maximum(n, 1)), -9.0)
    plain, best = float(np.max(curve(T)[1])), None
    for a, k in paces:
        i, g = np.arange(int(len(T[0]) / k)) * k, np.arange(len(T[0]))
        l, c = curve((np.interp(i, g, T[0]), np.array([np.interp(i, g, x) for x in T[1]])))
        w = (l >= -a - 1.35) & (l <= -a + 0.5)
        if not w.any(): continue
        j = int(np.argmax(np.where(w, c, -9.0)))
        if c[j] >= 0.95 * float(np.max(c)) and (best is None or c[j] > best[0]): best = (float(c[j]), float(l[j]), k)
    return (best[1] * best[2], best[2]) if best and best[0] >= 1.25 * plain else None


def keep_offset(rec_id, off, own=None, d=None):
    """"""
    # Доріжки зі своїм зсувом у міксері (delay_ms — стоять за Auto групи): розмітку tg<id> застосунок показує вже на годиннику міксера
    if d and os.path.exists(os.path.join(d, 'source.full')): own = None
    ids = [int(k[2:]) for k in own or [] if re.fullmatch(r'tg\d+', k)]
    st = at.d1(f"SELECT delay_ms FROM tg_audio WHERE id IN ({','.join(map(str, ids)) or '0'}) AND channel = '-drive' AND delay_ms <> 0") if ids else []
    ms = int(round(off * 1000)) + (int(st[0]['delay_ms']) if st else 0)
    at.d1(f"UPDATE tg_audio SET delay_ms = {ms or 1} WHERE id = {int(rec_id)} AND channel = 'drive'")


def trim_words(rd, off, dur, plain):
    """"""
    full, cut = os.path.join(rd, 'words-full.json'), os.path.join(rd, 'words.json')
    src = full if os.path.exists(full) else cut
    segs = json.load(open(src))
    vocab = {wkey(w)[:5] for w in plain.split() if len(wkey(w)) >= 3}
    def song_like(sg):
        ws = [wkey(x[2])[:5] for x in sg.get('w') or [] if len(wkey(x[2])) >= 3]
        return len(ws) >= 2 and sum(w in vocab for w in ws) >= 0.6 * len(ws)
    a, b = -off - 1.0, dur - off + 1.0   # межі треку в часі запису
    inside = [sg for sg in segs if sg['e'] > a and sg['t'] < b]
    keep = set(id(sg) for sg in inside)
    edge = b
    for sg in [sg for sg in segs if sg['t'] >= b]:
        if sg['t'] - edge > 20 or not song_like(sg): break
        keep.add(id(sg)); edge = sg['e']
    edge = a
    for sg in reversed([sg for sg in segs if sg['e'] <= a]):
        if edge - sg['e'] > 20 or not song_like(sg): break
        keep.add(id(sg)); edge = sg['t']
    out = [sg for sg in segs if id(sg) in keep]
    if len(out) == len(segs): return
    if src == cut: os.replace(cut, full)
    json.dump(out, open(cut, 'w'), ensure_ascii=False)
    drop = [sg for sg in segs if id(sg) not in keep]
    mm = lambda x: f'{int(x // 60)}:{x % 60:04.1f}'
    log(f'   поза треком не співають — не зіставляємо {len(drop)} фрагментів запису ({", ".join(mm(sg["t"]) for sg in drop[:4])}{"…" if len(drop) > 4 else ""})')


def offsets(song, fo, files, d):
    """--offsets: лише виміряти й записати зсув кожного запису служіння / репетиції відносно треків (без розпізнавання слів)."""
    recs = at.d1(f"SELECT id, file_id, kind, rec_date FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = 'drive' AND kind IN ('service', 'rehearsal') AND COALESCE(delay_ms, 0) = 0 ORDER BY rec_date DESC LIMIT 6")
    if not recs: return 'записів без зсуву немає'
    source(song, fo, files, d)
    mix = mixer_ref(song, fo, files, d)   # доріжки зі своїм зсувом — еталон на годиннику міксера (mixclock.py)
    T = at.feats(at.load(mix or os.path.join(d, 'source.wav'))); n_ok = 0; paces = None
    for rec in recs:
        p = os.path.join(d, f'rec-{rec["id"]}.mp3')
        if not os.path.exists(p): at.rcl(['backend', 'copyid', 'grace:', rec['file_id'], p])
        off, n, of = offset(T, p)
        log(f'   {rec["kind"]} {rec["rec_date"]}: зсув {off if off is None else round(off, 2)} ({n} з {of} вікон)')
        if off is None and paces is None and not mix:   # доріжки зі своїми зсувами — карта на іншому годиннику
            try: paces = cubase_pace([r['map'] for r in at.d1(f"SELECT map FROM stage_maps WHERE song_id = {int(song['id'])}")])
            except Exception: paces = []   # хмара: карт у робочій копії немає
        z = stretched(T, at.feats(at.load(p)), paces) if off is None and paces else None
        if z:
            log(f'   {rec["kind"]} {rec["rec_date"]}: інший темп, як у Cubase: ×{z[1]:.5f}, зсув {z[0]:.2f}'); n_ok += 1
            if APPLY: at.d1(f"UPDATE tg_audio SET delay_ms = {int(round(z[0] * 1000)) or 1}, rate = {z[1]} WHERE id = {int(rec['id'])} AND channel = 'drive'")
        if off is not None and APPLY: keep_offset(rec['id'], off, None if mix else song.get('keys'), d)   # з mix — уже годинник міксера
        n_ok += off is not None
    return None if n_ok else 'жоден запис не грали під ці треки'


def mixer_ref(song, fo, files, d):
    """Еталон --offsets так, як звучить міксер: кожна партія на своєму delay_ms (mixclock.py). None — усі зсуви 0, еталон source.wav."""
    import mixclock
    dl = {r['file_name']: int(r['delay_ms'] or 0) for r in at.d1(f"SELECT file_name, delay_ms FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = '-drive'")}
    lay = mixclock.layout([f for f in files if studio.group_of(f)], dl)
    if not lay: return None
    wav, kp = os.path.join(d, 'mixer.wav'), os.path.join(d, 'mixer.key')
    key = json.dumps(sorted(lay.items()), ensure_ascii=False)
    if os.path.exists(wav) and os.path.exists(kp) and open(kp).read() == key: return wav
    import numpy as np, soundfile as sf
    raw = os.path.join(d, 'raw'); os.makedirs(raw, exist_ok=True)
    for f in lay:
        if not os.path.exists(os.path.join(raw, f)): at.rcl(['copy', f'{at.DRIVE}/{fo}/{f}', raw])
    aud = {f: studio.read2(os.path.join(raw, f)) for f in lay if os.path.exists(os.path.join(raw, f))}
    for f in studio.other_set(fo, files, d, aud): aud.pop(f, None)
    if not aud: return None
    parts = {f: mixclock.place(len(y), lay[f]) for f, y in aud.items()}
    n = max(b + k for a, b, k in parts.values())
    out = np.zeros((n, 2), np.float32)
    for f, (a, b, k) in parts.items(): out[b:b + k] += aud[f][a:a + k]
    sf.write(wav, out / max(1e-9, float(np.max(np.abs(out)))) * 0.9, 44100)
    open(kp, 'w').write(key)
    log(f'   еталон — годинник міксера: {sum(1 for f in aud if lay[f])} доріжок зі своїм зсувом, {sum(1 for f in aud if not lay[f])} без')
    return wav


def source(song, fo, files, d):
    """"""
    wav = os.path.join(d, 'source.wav')
    late = {r['file_name'] for r in at.d1(f"SELECT file_name FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = '-drive' AND delay_ms > 0")}
    mark = os.path.join(d, 'source.full')
    if not os.path.exists(wav) or (late and not os.path.exists(mark)):
        try:
            studio.prepare(fo, files, d)
            if late:
                import numpy as np, soundfile as sf
                raw = os.path.join(d, 'raw')
                keep = [f for f in os.listdir(raw) if trackfiles.audio(f) and f not in late and studio.group_of(f)]
                if keep:
                    ys = [studio.read2(os.path.join(raw, f)) for f in keep]
                    n = max(len(y) for y in ys)
                    mix = sum(np.pad(y, ((0, n - len(y)), (0, 0))) for y in ys)
                    sf.write(wav, mix / max(1e-9, float(np.max(np.abs(mix)))) * 0.9, 44100)
                    open(mark, 'w').write('\n'.join(keep))
        except RuntimeError:
            full = [f for f in files if studio.FULL.search(f) and not studio.SKIP.search(f)]
            if not full: raise
            at.rcl(['copy', f'{at.DRIVE}/{fo}/{full[0]}', d])
            import subprocess
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(d, full[0]), '-ac', '2', '-ar', '44100', wav], check=True)
    import soundfile as sf
    return sf.info(wav).duration


def part_at(m, t):
    """Номер частини розмітки в момент t (остання мітка ≤ t + 1 с)."""
    cur = None
    for a, si in m:
        if a <= t + 1.0: cur = si
        else: break
    return cur


def process(song):
    d = os.path.join(at.WORK, f'svc-{song["id"]}'); os.makedirs(d, exist_ok=True)
    fo = at.folder_of(song)
    if not fo: return 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    if '--offsets' in sys.argv: return offsets(song, fo, files, d)
    row = at.d1(f"SELECT body, json_extract(meta, '$.timing') t FROM resources WHERE id = {int(song['id'])}")[0]
    body, tm = row['body'] or '', json.loads(row['t'] or '{}') or {}
    if not AUDIT and at.d1(f"SELECT 1 x FROM resources WHERE id = {int(song['id'])} AND json_extract(meta, '$.ok') IS NOT NULL"): return 'розмітку підтверджено людиною — не чіпаємо'
    if not body.strip(): return 'немає тексту пісні'
    song['body'] = body
    own = [k for k in song['keys'] if (tm.get(k) or {}).get('src') == 'analyzer' or (AUDIT and (tm.get(k) or {}).get('ln'))]
    # перелік частин тексту, щоб решта коду мала з чим порівнювати
    if not own and '--seed' in sys.argv and TRUTH and song['keys'] and not (tm.get(song['keys'][0]) or {}).get('src'):
        secs = re.findall(r'^\s*\[([^\]]+)\]\s*$', body, re.M)
        tm[song['keys'][0]] = {'s': [[x, ''] for x in secs if not re.fullmatch(r'[A-H][#b]?\S*', x)], 'm': [[0, 0], [1, -1]], 'src': 'analyzer'}
        own = [song['keys'][0]]
    if not own: return 'під треками немає розмітки аналізатора (людську не чіпаємо)'
    cur = tm[own[0]]
    # до неділі важить, як співають зараз, а не служіння кількамісячної давності)
    only = f" AND id = {int(sys.argv[sys.argv.index('--rec') + 1])}" if '--rec' in sys.argv else ''
    recs = at.d1(f"SELECT id, file_id, kind, rec_date FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = 'drive' AND kind IN ('service', 'rehearsal'){only} ORDER BY kind = 'service' DESC, rec_date DESC LIMIT 4")
    # він у часі треків (зсув 0) і співає наш текст. Вокал MultiTracks (Lead, BGVS) — англійською, його не беремо
    if '--stem' in sys.argv:
        recs = at.d1(f"SELECT id, file_id, 'stem' kind, '' rec_date FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = '-drive' AND (file_name LIKE '%Vocals AI%' OR file_name LIKE '%AI Vocals%') LIMIT 1")
        if not recs: return 'у наборі немає вокалу з відео (Vocals AI)'
    if not recs: return 'записів служінь і репетицій немає'
    words_of = lambda rd, off: [(w[0] + off, w[1] + off, w[2]) for w in join_syl(json.load(open(os.path.join(rd, 'words.json'))))]
    ac = os.path.join(d, 'audit.json')   # зсув і довжина вже відомі з минулого разу — перевірка без завантаження звуку
    if AUDIT and os.path.exists(ac):
        a = json.load(open(ac))
        if os.path.exists(os.path.join(d, a['rd'], 'words.json')):
            voice(song, d, os.path.join(d, a['rd']), a['off'])
            return audit(cur, words_of(os.path.join(d, a['rd']), a['off']), body, a['dur'])
    dur = source(song, fo, files, d)
    T = at.feats(at.load(os.path.join(d, 'source.wav')))
    plain = re.sub(r'\[[^\]]*\]', '', body)
    for rec in recs:
        p = os.path.join(d, f'rec-{rec["id"]}.mp3')
        if not os.path.exists(p): at.rcl(['backend', 'copyid', 'grace:', rec['file_id'], p])
        off, n, of = (0.0, 0, 0) if rec['kind'] == 'stem' else offset(T, p)
        # переносить warp.py частина за частиною; keep_offset тоді не пишемо
        if '--off' in sys.argv:   # запис довший за трек (група співала довше) — межа пісні — увесь запис, а не довжина треку
            off = float(sys.argv[sys.argv.index('--off') + 1])
            import librosa
            dur = max(dur, librosa.get_duration(path=p) + off)
        log(f'   {rec["kind"]} {rec["rec_date"]}: зсув {off if off is None else round(off, 2)} ({n} з {of} вікон)')
        if off is None: continue
        if APPLY and rec['kind'] != 'stem' and '--off' not in sys.argv: keep_offset(rec['id'], off, song.get('keys'), d)
        rd = os.path.join(d, f'r{rec["id"]}')
        if not ('--reuse' in sys.argv and os.path.exists(os.path.join(rd, 'words.json')) and (os.path.exists(os.path.join(rd, 'em.npz')) or os.path.exists(os.path.join(rd, 'vocals.wav')))):   # --reuse: запис уже розпізнано — не повторюємо
            if os.path.exists(os.path.join(rd, 'words-full.json')): os.remove(os.path.join(rd, 'words-full.json'))   # розпізнаємо наново — обрізаємо нові слова
            run.analyze(p, rd, lang='uk', model=os.environ.get('SVC_MODEL', 'medium'), prompt=plain)
        # --relisten: сумнівні місця — ще раз, короткими вікнами й без підказки (relisten.py; раз на запис; ~5 хв)
        if '--relisten' in sys.argv and not AUDIT and not os.path.exists(os.path.join(rd, 'words0.json')) and os.path.exists(os.path.join(rd, 'vocals.wav')):
            try: run.step('relisten.py', os.path.join(rd, 'vocals.wav'), os.environ.get('SVC_MODEL', 'medium'), 'uk')
            except Exception as ex: log(f'   друге прослуховування: {str(ex)[:120]}')
        trim_words(rd, off, dur, plain)
        t, rep = run.assemble(rd, body)
        share = rep['matched'] / max(1, rep['words'])
        log(f'   слів зіставлено {rep["matched"]} з {rep["words"]} ({share:.0%})')
        if share < 0.6 or not t.get('ln'): continue
        json.dump({'rd': os.path.basename(rd), 'off': off, 'dur': dur}, open(ac, 'w'))
        voice(song, d, rd, off)
        if AUDIT: return audit(cur, words_of(rd, off), body, dur)
        gt = studio.guide_timing(song, fo, files, d) if any(studio.is_guide(f) for f in files) else None
        cues, kinds = guide_cues(os.path.join(d, 'guide-in.json'), [x[0] for x in (cur['s'] if [x[1] for x in t['s']] == [x[1] for x in cur['s']] else t['s'])]) if gt else ([], kind_list([x[0] for x in (cur['s'] if [x[1] for x in t['s']] == [x[1] for x in cur['s']] else t['s'])]))
        W = [(w[0] + off, w[1] + off, w[2]) for w in join_syl(json.load(open(os.path.join(rd, 'words.json'))))]
        HARM[song['id']] = harmony_on(d)
        # Акорди зі звуку — щоразу з самого треку (не з попередньої розмітки: там уже акорди тексту минулого проходу)
        if not os.path.exists(os.path.join(d, 'chords.json')):
            run.step('beats.py', os.path.join(d, 'source.wav'), os.path.join(d, 'beats.json'))
            if not all(os.path.exists(os.path.join(d, f'{p}.wav')) for p in ('bass', 'guitar', 'piano', 'other')):
                run.step('sep.py', os.path.join(d, 'source.wav'), d)
            run.step('chords.py', d)
        cur = {**cur, 'c': json.load(open(os.path.join(d, 'chords.json')))['c']}
        # --rec-chords: група грає пісню інакше, ніж треки (скорочена версія), — акорди зі звуку самого запису
        if '--rec-chords' in sys.argv and os.path.exists(os.path.join(rd, 'chords.json')):
            cur['c'] = [[round(x[0] + off, 2), x[1]] for x in json.load(open(os.path.join(rd, 'chords.json')))['c']]
        USED.clear(); USED.update({'kind': rec['kind'], 'date': rec['rec_date']})
        return merge(song, own, cur, t, off, dur, gt, cues, kinds, W, body)
    return 'жоден запис не підійшов (не з цим треком чи не зіставились слова)'


def merge(song, own, cur, t, off, dur, gt=None, cues=(), kinds=(), W=(), body=''):
    sh = lambda x: round(float(x) + off, 2)
    prints = [x[1] for x in cur['s']]
    same_s = [x[1] for x in t['s']] == prints   # той самий текст — номери частин збігаються
    # Змінили лише слова в частинах, а самі частини ті самі й у тому самому порядку — мітки лишаються на своїх частинах, слова беремо
    if not same_s and not TRUTH and [x[0] for x in t['s']] == [x[0] for x in cur['s']]:
        log('   текст змінили (слова в частинах) — частини ті самі, розмітку переносимо на новий текст')
        cur = {**cur, 's': t['s']}; prints = [x[1] for x in cur['s']]; same_s = True
    if not same_s:
        if not TRUTH: return 'текст пісні змінився з часу розмітки — перерахуйте її (studio.py або --truth)'
        # Текст змінили — структура й так наново з запису й Guide за поточним текстом; стара розмітка частин не годиться
        cur = {**cur, 's': t['s'], 'm': [], 'parts': 'service'}; prints = [x[1] for x in t['s']]
    guide = cur.get('parts') == 'guide'
    if guide and not TRUTH: m = cur['m']
    else: m = truth_marks(t, cur if guide else ({**cur, 'm': gt['m']} if gt else None), sh, dur, prints)
    # Кінець — з Guide (останній удар Click), інакше довжина треку
    end = next((a for a, si in (cur['m'] if guide else (gt or {}).get('m') or []) if si == -1), dur)
    m = [x for x in m if x[1] != -1 and x[0] < end]
    if m: m.append([round(end, 2), -1])
    fits = lambda a, si: 0 <= a <= dur and (pg := part_at(m, a)) is not None and pg >= 0 and prints[pg] == prints[si]
    ln = [[sh(a), si, li] for a, si, li in t.get('ln') or [] if fits(sh(a), si)]
    l = [[sh(x[0]), *x[1:]] for x in t.get('l') or [] if fits(sh(x[0]), x[1])]
    wa = [[sh(x[0]), *x[1:]] for x in t.get('wa') or [] if fits(sh(x[0]), x[1])]   # слова в такт (assemble.mjs) — окремо від рядків
    # Акорди: у тих частинах, де співали й частина та сама, — з тексту над словами; поза ними — розпізнані зі звуку (як були)
    sung = []
    lined = {x[1] for x in t.get('ln') or []}
    marks = [[sh(a), si] for a, si in t['m']]
    for i, (a, si) in enumerate(marks):
        b = marks[i + 1][0] if i + 1 < len(marks) else dur
        if si >= 0 and si in lined and fits(a + 0.5, si): sung.append((a, b))
    inside = lambda x: any(a <= x < b for a, b in sung)
    tc = [[sh(a), c] for a, c in t.get('c') or [] if inside(sh(a))] if t.get('ct') else []
    # Акорди зі звуку (вступ, програші) — у тональності треку; переводимо в тональність тексту (той зсув, за якого акорди звуку в співаних
    # місцях найкраще збігаються з акордами тексту там само), тож уся розмітка — в тональності тексту (застосунок її вже не зсуває)
    d = text_shift([x for x in cur.get('c') or [] if inside(x[0])], tc)
    if d: log(f'   акорди зі звуку → тональність тексту: {d:+d} півтонів')
    outside = [[a, transpose(ch, d, tc)] for a, ch in cur.get('c') or [] if not inside(a)]
    if tc:
        nm = chord_names(tc)   # акорди зі звуку поза співаними частинами — написані як у тексті (D#m, а не Ebm), якщо це прості тризвуки
        outside = [[a, nm.get(studio.chord_key(ch), ch) if re.fullmatch(r'[A-H][#b]?m?', str(ch)) else ch] for a, ch in outside]
        tc = snap_chords(tc, [[a, transpose(ch, d, tc)] for a, ch in cur.get('c') or [] if inside(a)])
    c = sorted(outside + tc) if tc else cur.get('c') or []
    m, ln, c, s2, body2 = polish(m, ln, c, list(cur['s']), list(kinds), list(cues), list(W), body, end, song)
    m, ln, FA = refine(m, ln, s2, body2, list(W), dur)
    m = order_gaps(m, list(W), song_lines(body2), [x[0] for x in s2], song)
    m, ln = order_passes(m, ln, s2, song_lines(body2), song, log, lambda t: f'{int(t // 60)}:{t % 60:04.1f}')
    if guide and TRUTH: cur = {**cur, 's': s2}
    log(f'   рядків {len(ln)} з {len(t.get("ln") or [])} · слів караоке {len(l)} · акордів з тексту {len(tc)} · частини — {"з Guide (лишаємо)" if guide and not TRUTH else "з запису служіння"}')
    if True:   # що вийшло — завжди в журнал (нічний звіт)
        nm = lambda si: (s2[si][0] or '(без назви)') if si >= 0 else 'кінець'
        log('   рядки: ' + ' | '.join(f'{int(round(x[0], 1) // 60)}:{round(x[0], 1) % 60:04.1f} {x[1]}.{x[2]}' for x in ln))
        log('   було:  ' + ' | '.join(f'{int(round(a, 1) // 60)}:{round(a, 1) % 60:04.1f} {(cur["s"][si][0] if si < len(cur["s"]) else "?") if si >= 0 else "кінець"}' for a, si in cur['m']))
        log('   стало: ' + ' | '.join(f'{int(round(a, 1) // 60)}:{round(a, 1) % 60:04.1f} {nm(si)}' for a, si in m))
    if '--dump' in sys.argv:
        json.dump({'m': m, 'ln': ln, 's': [x[0] for x in s2], 'off': off}, open(sys.argv[sys.argv.index('--dump') + 1], 'w'), ensure_ascii=False)
    if len(ln) < 4: return f'у свої частини лягло лише {len(ln)} рядків — не записуємо'
    # --gate (нічний прохід без людини): пишемо лише коли рядки справді знайдені в записі за словами
    def gate():
        pct = REL['found'] / REL['want']
        if os.environ.get('GRACE_WORDS') and body2 == body:
            import slides
            sl, od = song_lines(body), json.loads(at.d1(f"SELECT meta FROM resources WHERE id = {int(song['id'])}")[0]['meta'] or '{}').get('order')
            if bad := slides.why_not(slides.unfold(m, [x[0] for x in s2], sl, od), [x[0] for x in s2], sl, od): return bad
        log(f'   за словами запису знайдено {REL["found"]} з {REL["want"]} рядків ({pct:.0%})')
        # Рядки, знайдені у звуці за самим текстом (refine): ≥ 90% упевнених — структура підтверджена й без розпізнаних слів
        if pct < 0.8 and not (FA and (FA['conf'] >= 0.9 or (pct >= 0.75 and FA['conf'] >= 0.85))): return f'знайдено лише {pct:.0%} рядків за словами запису{f", у звуці — {FA[chr(99) + chr(111) + chr(110) + chr(102)]:.0%}" if FA else ""} — не записуємо (потрібно ≥ 80%, ≥ 75% і ≥ 85% у звуці, або ≥ 90% у звуці)'
        # Частина зі словами, якої не чути зовсім, чи рядки, що мигають на екрані (< 1 с), — ознака, що частину поставили не туди
        if FA and FA.get('unheard'): return f'частину {", ".join(FA["unheard"][:3])} не чути в записі — не записуємо'
        if FA and FA.get('flash', 0) >= 1: return f'{FA["flash"]} рядків на екрані менше секунди — не записуємо'
        if FA and FA['conf'] < (0.65 if pct >= 0.95 else 0.8): return f'у звуці впевнено знайдено лише {FA["conf"]:.0%} рядків — не записуємо (потрібно ≥ 80%, або ≥ 65%, коли за словами ≥ 95%)'
        late, early = [], []
        for t_s, si, li in REL.get('heard', REL.get('sung')) or []:
            shown = [x[0] for x in ln if x[1] == si and x[2] == li and t_s - 6 <= x[0] <= t_s + 3]
            if not shown: continue
            # рядок поставлено за словами, що справді звучать (line_words: промовили й заспівали, доспівують попередній, переплутані слова)
            if FA and any(x[1] == si and x[2] == li and abs(x[0] - t_s) <= 4 for x in FA.get('trust') or []): continue
            d = t_s - min(shown, key=lambda x: abs(x - t_s + 0.5))
            if d < -0.15: late.append(f'{int(t_s // 60)}:{t_s % 60:04.1f}')
            elif d > 2.5 and not unheard(t_s - d, t_s, W): early.append(f'{int(t_s // 60)}:{t_s % 60:04.1f}')
        log(f'   слова: запізно {len(late)}{" (" + ", ".join(late[:6]) + ")" if late else ""} · зарано {len(early)}{" (" + ", ".join(early[:6]) + ")" if early else ""}')
        if late: return f'{len(late)} рядків вмикаються пізніше, ніж їх співають — не записуємо'
        if early: return f'{len(early)} рядків вмикаються зарано (> 2,5 с) — не записуємо'
        cov = REL.get('used', 0) / max(1, REL.get('words', 0))
        log(f'   у рядки розмітки лягло {cov:.0%} проспіваних слів')
        if cov < 0.6: return f'у розмітку лягло лише {cov:.0%} проспіваних слів — структура неповна (потрібно ≥ 60%; спробуйте --truth)'
        return None
    gwhy = gate() if '--gate' in sys.argv and REL.get('want') else None
    if gwhy and not ('--draft' in sys.argv and APPLY): return gwhy
    if APPLY:
        prev = at.d1(f"SELECT json_extract(meta, '$.timing') t FROM resources WHERE id = {int(song['id'])}")
        hd = os.path.join(os.path.expanduser('~/.grace-analyzer/history'), str(int(song['id']))); os.makedirs(hd, exist_ok=True)
        with open(os.path.join(hd, time.strftime('%Y-%m-%d_%H-%M-%S') + '.json'), 'w') as f:
            json.dump({'id': int(song['id']), 'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'v': VER, 'timing': json.loads(prev[0]['t'] or '{}') if prev else {}}, f, ensure_ascii=False)
        if body2 != body:
            at.d1(f"UPDATE resources SET body = '{body2.replace(chr(39), chr(39) * 2)}' WHERE id = {int(song['id'])} AND json_extract(meta, '$.hand') IS NULL AND json_extract(meta, '$.ready') IS NULL")
            log('   у текст додано порожні частини (вступ / програш)')
        remap = POLISH_REMAP.pop(song['id'], None)
        l = [[x[0], remap.get(x[1], x[1]), *x[2:]] for x in l] if remap else l
        wa = [[x[0], remap.get(x[1], x[1]), *x[2:]] for x in wa] if remap else wa
        wa, sure = word_ears(song, d, wa, body2, m)
        if sure and sure.pop('add', 0):
            import wordsure
            l, ln = wordsure.rows(l, ln, wa, song_lines(body2))
        new = {**cur, 'at': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), 's': s2, 'm': m, 'ln': ln, 'l': l, 'wa': wa, 'c': c, **({'ct': 1} if tc else {}), 'parts': cur.get('parts') if guide and not TRUTH else 'service', 'lines': 'service', **({'cf': {**(cur.get('cf') or {}), **sure}} if sure else {}), **({'v': VER} if VER else {}), **({'rec': dict(USED)} if USED else {})}
        q = lambda o: json.dumps(o, ensure_ascii=False).replace(chr(39), chr(39) * 2)
        for k in own:
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}', json('{q({**new, 'clock': (cur.get('clock') or 'stems')})}')) WHERE id = {int(song['id'])} AND json_extract(meta, '$.timing.{k}.src') = 'analyzer'")
        if '--gate' in sys.argv and REL.get('want'):
            az = {'st': 'check' if gwhy else 'good', **({'issues': [gwhy.split(' — не записуємо')[0]]} if gwhy else {}), 'found': REL['found'], 'want': REL['want'], 'cov': round(REL.get('used', 0) / max(1, REL.get('words', 0)), 2),
                  **({'fa': round(FA['conf'], 2)} if FA else {}), **({'struct': REL['struct']} if REL.get('struct') else {}), 'at': time.strftime('%Y-%m-%d'),
                  'when': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), **({'v': VER} if VER else {}), **({'rec': dict(USED)} if USED else {})}
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.az', json('{q(az)}')) WHERE id = {int(song['id'])}")
        # …але доріжки зі своїм зсувом у міксері (delay_ms — стоять за Auto) звучать на цей зсув раніше/пізніше за свої файли, а розмітка
        ids = [int(k[2:]) for k in own if re.fullmatch(r'tg\d+', k)]
        st = at.d1(f"SELECT delay_ms FROM tg_audio WHERE id IN ({','.join(map(str, ids)) or '0'}) AND channel = '-drive' AND delay_ms <> 0") if ids else []
        mt = to_cubase(new, -int(st[0]['delay_ms']) / 1000 if st else 0.0)
        if '--cubase' in sys.argv: at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.mt', json('{q(mt)}')) WHERE id = {int(song['id'])} AND (json_extract(meta, '$.timing.mt') IS NULL OR json_extract(meta, '$.timing.mt.src') = 'analyzer')")
        if gwhy: return 'записано чернеткою (треба перевірити): ' + gwhy.split(' — не записуємо')[0]
    return None


NAMES_S = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
NAMES_B = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']


def text_shift(audio, text):
    """"""
    if len(audio) < 4 or len(text) < 4: return 0
    ta = sorted(text)
    def at_time(t):
        k = max((i for i, x in enumerate(ta) if x[0] <= t), default=None)
        return studio.chord_key(ta[k][1]) if k is not None else None
    pairs = [(studio.chord_key(ch), at_time(t)) for t, ch in audio]
    pairs = [(a, b) for a, b in pairs if a and b]
    names = {b for b in (studio.chord_key(x[1]) for x in ta) if b}
    if sum(a in names for a, _ in pairs) >= 0.9 * max(1, len(pairs)): return 0
    score = lambda d: sum(1 for a, b in pairs if (a[0] + d) % 12 == b[0] and a[1] == b[1])
    best = max(range(12), key=score)
    return (best if best <= 6 else best - 12) if best and score(best) > 1.3 * max(1, score(0)) else 0


def chord_names(tc):
    """Як акорд пишеться в тексті пісні (D#m, а не Ebm) — за основою й ладом."""
    names = {}
    for _, ch in tc:
        m = re.match(r'[A-H][#b]?(?:m(?!aj))?', str(ch))
        if studio.chord_key(ch) and '/' not in str(ch) and m: names.setdefault(studio.chord_key(ch), m.group(0))
    return names


def snap_chords(tc, audio):
    """"""
    key = studio.chord_key
    tc, au = sorted([list(x) for x in tc]), sorted(x for x in audio if key(x[1]))
    if len(au) < 4: return tc
    used, last, moved = set(), -1, 0
    for x in tc:
        k = key(x[1])
        cand = [(abs(a - x[0]), j) for j, (a, ch) in enumerate(au) if j > last and j not in used and abs(a - x[0]) <= 2.0 and key(ch) == k]
        if not cand: continue
        _, j = min(cand); used.add(j); last = j
        if abs(au[j][0] - x[0]) > 0.05: moved += 1
        x[0] = round(au[j][0], 2)
    tc.sort()
    names = chord_names(tc)
    add = []
    for i in range(len(tc) - 1):
        a, b = tc[i][0], tc[i + 1][0]
        if b - a < 4: continue
        prev = key(tc[i][1])
        for j, (t, ch) in enumerate(au):
            if j in used or not (a + 1 <= t <= b - 1) or key(ch) == prev: continue
            # той самий акорд тексту стоїть одразу далі — звук почув його раніше чи пропустив сусідній: не дублюємо
            if i + 2 < len(tc) and key(tc[i + 2][1]) == key(ch) and tc[i + 2][0] - t < 4.5: continue
            add.append([round(t, 2), names.get(key(ch), ch)]); prev = key(ch)
    if moved or add: log(f'   акорди тексту — на зміну акорду в треку: {moved} · додано зі звуку там, де рядок не почуто: {len(add)}')
    return sorted(tc + add)


def transpose(ch, d, text):
    if not d or not ch: return ch
    flats = sum('b' in str(c)[1:2] for _, c in text) > sum('#' in str(c) for _, c in text)
    names = NAMES_B if flats else NAMES_S
    def one(x):
        m = re.match(r'([A-H][#b]?)(.*)', x)
        if not m or studio.SEMI.get(m.group(1)) is None: return x
        return names[(studio.SEMI[m.group(1)] + d) % 12] + m.group(2)
    return '/'.join(one(x) for x in ch.split('/'))


def second_ear(song, d):
    """Ще один запис пісні — другий незалежний свідок для слів: лише голос та імовірності звуків, без розпізнавання. Раз на запис."""
    main = os.path.basename(VOX.get('rd') or '')
    have = [x for x in os.listdir(d) if re.fullmatch(r'r\d+', x) and x != main and os.path.exists(os.path.join(d, x, 'em.npz'))]
    if have or not main: return
    recs = at.d1(f"SELECT id, file_id, duration FROM tg_audio WHERE song_id = {int(song['id'])} AND channel = 'drive' AND kind IN ('service', 'rehearsal') AND COALESCE(delay_ms, 0) <> 0 AND id <> {int(main[1:])} ORDER BY rec_date DESC LIMIT 4")
    import falign
    for r in recs:
        p, rd = os.path.join(d, f'rec-{r["id"]}.mp3'), os.path.join(d, f'r{r["id"]}'); os.makedirs(rd, exist_ok=True)
        try:
            if not os.path.exists(p): at.rcl(['backend', 'copyid', 'grace:', r['file_id'], p])
            src = os.path.join(rd, 'source.wav')
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', p, '-ac', '2', '-ar', '44100', src], check=True)
            run.step('sep.py', src, rd); falign.cached(rd); log(f'   другий запис для слів: {r["id"]}'); return
        except Exception as ex: log(f'   другий запис {r["id"]}: {str(ex)[:120]}')


def free_words(rd):
    """Слова того самого голосу від Whisper без підказки текстом пісні (раз на запис, free.json) → [[початок, кінець, слово]…]."""
    f, v = os.path.join(rd, 'free.json'), os.path.join(rd, 'vocals.wav')
    if not os.path.exists(f):
        if not os.path.exists(v): return []
        env = {k: x for k, x in os.environ.items() if k != 'GRACE_PROMPT'}
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'words.py'), v, 'medium', 'uk'], env={**env, 'GRACE_WORDS_OUT': 'free.json'}, check=True, stdout=subprocess.DEVNULL)
    return [w for x in json.load(open(f)) for w in x['w']]


def word_ears(song, d, wa, body, marks=()):
    """Час слів і певність за всіма вже прослуханими записами пісні (em.npz у теках r<номер>) → (wa, {'w': %, 'nw': [[частина, слово]…]}).
    Зсув інших записів — з міксера (delay_ms); запису без зсуву не слухаємо."""
    if not wa: return wa, None
    try:
        import falign, wordsure
        if os.environ.get('GRACE_EARS'): second_ear(song, d)
        rds = [x for x in sorted(os.listdir(d)) if re.fullmatch(r'r\d+', x) and any(os.path.exists(os.path.join(d, x, f)) for f in ('em.npz', 'uk.npz', 'vocals.wav'))]
        if not rds: return wa, None
        ms = {int(r['id']): r for r in at.d1(f"SELECT id, channel, COALESCE(delay_ms, 0) ms FROM tg_audio WHERE song_id = {int(song['id'])} AND channel IN ('drive', '-drive')")}
        tg = [int(k[2:]) for k in song.get('keys') or [] if re.fullmatch(r'tg\d+', k)]
        base = next((int(ms[k]['ms']) for k in tg if k in ms and ms[k]['channel'] == '-drive'), 0)
        uk = True   # український слух певніший: і поріг почутого вищий
        words, src = [[w for l in sec for w in l] for sec in song_lines(body)], []
        for x in rds:
            i = int(x[1:]); own = os.path.basename(VOX.get('rd') or '') == x
            if not own and not (ms.get(i) or {}).get('ms'): continue
            off = float(VOX.get('off') or 0) if own else (int(ms[i]['ms']) - base) / 1000
            rd = os.path.join(d, x); em = None
            try:
                import ukear
                em = ukear.cached(rd)
            except Exception as ex: log(f'   український слух: {str(ex)[:120]} — міряє багатомовний')
            if em: src.append((em, off, lambda txt, a, b, em=em: ukear.align(txt, a, b, em))); continue
            uk, em = False, falign.cached(rd)
            if not em: continue
            src.append((em, off, lambda txt, a, b, em=em: falign.align(None, txt, a, b, em)))
        if uk and src:   # голос самого мультитреку, якщо він співає наш текст, — ще один свідок (чистий, без гурту)
            try:
                import stemear, ukear
                own = stemear.find(os.path.join(d, 'raw')); em = ukear.cached(stemear.voice(own, os.path.join(d, 'stemvox'))) if own else None
                one = (em, 0.0, lambda txt, a, b, em=em: ukear.align(txt, a, b, em)) if em else None
                if one and stemear.same_words(wordsure.listen(wa, words, *one), len(wa), 0.3): src.append(one); log(f'   слова: слухаємо й голос мультитреку — {os.path.basename(own)}')
            except Exception as ex: log(f'   голос мультитреку: {str(ex)[:120]}')
        if not src: return wa, None
        h = 0.3 if uk else wordsure.HEARD
        wa, add = wordsure.fill(wa, words, marks, src, h); wa, more = wordsure.lend(wa, words, marks, src, h); add += more; wa, n = wordsure.seams(wa, words, src, h); ears = [wordsure.listen(wa, words, *x) for x in src]
        if n or add: log(f'   слова на стиках частин: {n}, додано без часу: {add}')
        wa2, moved = wordsure.settle(wa, ears, h)
        if moved: ears = [wordsure.listen(wa2, words, *x) for x in src]   # пересунуті слова слухаємо ще раз на новому місці
        vx = VOX.get('now') or {}
        if vx.get('env'):
            wa2, longer = wordsure.held(wa2, vx['env'], float(vx.get('off') or 0), ENV_HOP)
            if longer: log(f'   протяжні слова: подовжено {longer}')
        pct, weak = wordsure.sure(wa2, words, ears, h)
        if uk and len(src) == 1 and weak and pct < 97:   # запис один: тихі слова перевіряє друга модель, без підказки нашим текстом
            said, off1 = free_words(VOX.get('rd') or os.path.join(d, rds[0])), src[0][1]
            if said:
                ears[0], more = wordsure.agree(wa2, words, ears[0], said, off1, h)
                if more: pct, weak = wordsure.sure(wa2, words, ears, h); log(f'   слова: ще {more} підтвердила друга модель')
        log(f'   слова: чути {pct}% за {len(ears)} записами, пересунуто {moved}, не чути {len(weak)}')
        odd = wordsure.unsung(wa2, words, ears, h)
        notes = [f'«{words[si][k].strip(".,!?:;«»")}» не чути в жодному з {n} повторів — можливо, співають інше слово' for si, k, n in odd[:4]]
        for x in notes: log(f'   {x}')
        return wa2, {'w': pct, 'nw': weak, **({'n': notes} if notes else {}), **({'add': add} if add else {})}
    except Exception as ex:
        log(f'   певність слів: {str(ex)[:160]}'); return wa, None


def to_cubase(t, off):
    """Розмітка на годиннику треку → на годиннику Cubase (запису служіння): + (−off)."""
    sh = lambda x: max(0.0, round(float(x) - off, 2))
    out = {k: v for k, v in t.items() if k not in ('m', 'ln', 'l', 'wa', 'c', 'clock')}
    out['m'] = [[sh(a), si] for a, si in t['m']]
    for k in ('ln', 'l', 'wa', 'c'):
        if t.get(k): out[k] = [[sh(x[0]), *x[1:]] for x in t[k]]
    return {**out, 'src': 'analyzer', 'cubase_off': round(-off, 2)}


POLISH_REMAP = {}
HARM = {}
VOX = {}   # пісня → {'segs': відрізки співу в часі треку, 'bar': довжина такту}; 'now' — пісня, що в роботі (для audit)


ENV_HOP = 0.05


def envelope(wav):
    """Гучність вокалу кроком 0,05 с (у часі запису) — щоб знайти сам вступ голосу, коли розпізнавання ставить слово пізно."""
    import numpy as np, soundfile as sf
    y, sr = sf.read(wav, always_2d=True); y = y.mean(axis=1)
    h = int(sr * ENV_HOP); n = len(y) // h
    return [round(float(v), 5) for v in np.sqrt((y[:n * h].reshape(n, h) ** 2).mean(axis=1))]


def voice(song, d, rd, off):
    """Де на записі справді співають (вокал, відділений від музики; voxcheck.segments) — у часі треку. Рахується раз на запис."""
    VOX['now'] = None; VOX['rd'] = rd; VOX['off'] = off
    try:
        import falign
        if not os.path.exists(os.path.join(rd, 'em.npz')) and os.path.exists(os.path.join(rd, 'vocals.wav')): falign.cached(rd)
    except Exception as ex: log(f'   зіставлення тексту зі звуком: {str(ex)[:120]}')
    try:
        vj = os.path.join(rd, 'vox.json'); vw = os.path.join(rd, 'vocals.wav'); env = None
        if os.path.exists(vj):
            vx = json.load(open(vj)); segs, env = vx['segs'], vx.get('env')
            if env is None and os.path.exists(vw): env = envelope(vw); json.dump({'segs': segs, 'env': env}, open(vj, 'w'))
        elif os.path.exists(vw):
            import voxcheck
            segs = voxcheck.segments(vw); env = envelope(vw); json.dump({'segs': segs, 'env': env}, open(vj, 'w'))
        else: return
        bar = None
        bj = os.path.join(d, 'beats.json')
        if os.path.exists(bj):
            db = json.load(open(bj)).get('downbeats') or []
            g = sorted(y - x for x, y in zip(db, db[1:]))
            bar = g[len(g) // 2] if len(g) > 8 else None
        VOX[song['id']] = VOX['now'] = {'segs': [[a + off, b + off] for a, b in segs], 'bar': bar, 'env': env, 'off': off}
    except Exception as ex: log(f'   голос запису: {str(ex)[:120]}')
def analyzer_ver():
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        h = subprocess.run(['git', 'log', '-1', '--format=%h|%cd', '--date=format:%Y-%m-%d %H:%M', '--', '.'], cwd=here, capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(['git', 'status', '--porcelain', '--', '.'], cwd=here, capture_output=True, text=True, timeout=10).stdout.strip()
        if not h: return None
        c, d = h.split('|', 1)
        return {'c': c + ('+' if dirty else ''), 'd': d}
    except Exception: return None
VER = analyzer_ver()
USED = {}   # запис, за яким розмічено пісню: {'kind', 'date'}
REL = {}   # останній relocate: скільки рядків співаних частин знайдено за словами запису (для --gate)


def harmony_on(d):
    """Де грають гармонічні інструменти (не лише барабани): [(с, так/ні)] кроком 0,5 с — з доріжок треку без затримки."""
    import numpy as np
    raw = os.path.join(d, 'raw')
    late = set(open(os.path.join(d, 'source.full')).read().split('\n')) if os.path.exists(os.path.join(d, 'source.full')) else None
    fs = [f for f in os.listdir(raw) if trackfiles.audio(f) and studio.group_of(f) in ('bass', 'guitar', 'piano', 'other', 'vocals') and (late is None or f in late)] if os.path.isdir(raw) else []
    if not fs: return None
    ys = [studio.read2(os.path.join(raw, f)).mean(axis=1) for f in fs]
    n = max(len(y) for y in ys); y = sum(np.pad(v, (0, n - len(v))) for v in ys)
    hop = 22050
    rms = np.array([float(np.sqrt(np.mean(y[i:i + hop] ** 2))) for i in range(0, len(y) - hop, hop)])
    thr = 0.12 * float(np.median(rms[rms > 1e-4])) if (rms > 1e-4).any() else 0
    return [(i * 0.5, bool(v > thr)) for i, v in enumerate(rms)]
EMPTY_KINDS = ('intro', 'inter', 'inst', 'ending', 'outro', 'turn')


def kind_of(name):
    """Вид частини за назвою (як partOf у guide.mjs)."""
    n = str(name or '').lower()
    for rx, k in [(r'передприспів|перед\s*-?\s*приспів|pre-?\s*chorus', 'pre'), (r'післяприспів|post-?\s*chorus', 'post'), (r'рефрен|refrain', 'refrain'),
                  (r'приспів|chorus', 'chorus'), (r'куплет|verse', 'verse'), (r'брідж|бридж|bridge', 'bridge'), (r'вамп|vamp', 'vamp'), (r'тег|tag', 'tag'),
                  (r'вступ|інтро|intro', 'intro'), (r'аутро|outro', 'outro'), (r'кінцівк|фінал|ending', 'ending'), (r'програш|interlude', 'inter'),
                  (r'інструментал|instrumental|solo|соло', 'inst')]:
        if re.search(rx, n): return k
    return ''


kind_list = lambda names: [kind_of(n) for n in names]
FAM = {'refrain': 'chorus', 'tag': 'chorus', 'post': 'chorus'}


def guide_cues(path, names):
    import subprocess
    try:
        r = json.loads(subprocess.run(['node', os.path.join(HERE, 'cues.mjs'), path, json.dumps(names)], capture_output=True, text=True, check=True).stdout)
        return r['cues'], r['kinds']
    except Exception as ex:
        log(f'   підказки Guide: {str(ex)[:120]}'); return [], kind_list(names)


def polish(m, ln, c, s, kinds, cues, W, body, end, song):
    """"""
    names = [x[0] for x in s]
    kinds = kinds or kind_list(names)
    W3 = sorted(W)
    SL = song_lines(body)
    m = relabel(m, SL, W3, s)
    m, ln = relocate(m, SL, W3, end, names, ln)
    m, ln = by_order(m, ln, SL, W3, end, names, song)
    ln = [x for x in ln if x[0] >= 0]; W3 = [x for x in W3 if x[0] >= 0]
    ln = retime(ln, W3, SL, cues, kinds, VOX.get(song['id']))
    W = [(st, e) for st, e, *_ in W3]
    sung_end = lambda a: max((e for st, e in W if e <= a - 0.2 and e - st < 3), default=0)   # слова, що закінчились до початку частини
    first_word = lambda a, b: min((st for st, e in W if a - 1.0 <= st < b), default=None)
    # Порожні частини в тексті (вступ, програш, кінцівка): є — беремо, немає — додаємо (текст, змінений людиною, не чіпаємо)
    hand = bool(at.d1(f"SELECT 1 x FROM resources WHERE id = {int(song['id'])} AND (json_extract(meta, '$.hand') IS NOT NULL OR json_extract(meta, '$.ready') IS NOT NULL)"))
    def empty_of(k, title):
        nonlocal body, s, names, kinds
        for i, (n, pr) in enumerate(s):
            if (not pr or (k == 'intro' and i < len(SL) and not SL[i])) and kinds[i] == k: return i   # вступ лише з акордами — теж порожній
        if k == 'inter':
            for i, (n, pr) in enumerate(s):
                if kinds[i] in ('inst', 'inter') and i < len(SL) and not SL[i] and not any(x[1] == i and x[0] < 80 for x in m): return i
            for i, (n, pr) in enumerate(s):
                if kinds[i] in ('inst', 'inter') and i < len(SL) and not SL[i]: return i
        if hand: return None
        if k == 'intro':   # вступ — перед першою частиною тексту; номери частин зсуваються
            h = re.search(r'(?m)^\[', body)
            body = body[:h.start()] + f'[{title}]\n\n' + body[h.start():] if h else f'[{title}]\n\n' + body
            at0 = next((i for i, (n, _) in enumerate(s) if n), len(s))
            s.insert(at0, [title, '']); names.insert(at0, title); kinds.insert(at0, k)
            for x in m: x[1] = x[1] + 1 if x[1] >= at0 else x[1]
            for x in ln: x[1] = x[1] + 1 if x[1] >= at0 else x[1]
            POLISH_REMAP[song['id']] = {**POLISH_REMAP.get(song['id'], {}), **{i: i + 1 for i in range(at0, len(s))}}
            return at0
        body = body.rstrip() + f'\n\n[{title}]\n'
        s.append([title, '']); names.append(title); kinds.append(k)
        return len(s) - 1
    sec = [list(x) for x in m if x[1] >= 0]
    if os.environ.get('RDBG'): log(f'   DBG sec {sec[:6]}')
    # 1. Паузи без співу → програш / кінцівка
    out = []
    for i, (a, si) in enumerate(sec):
        out.append([a, si])
        if not s[si][1] or (si < len(SL) and not SL[si]): continue   # частина без рядків слів (лише акорди) — сама порожня
        b = sec[i + 1][0] if i + 1 < len(sec) else end
        w = [e for st, e in W if a - 0.5 <= st < b - 0.3 and e - st < 3]
        # Guide назвав частину зі словами — програшу не ставимо, але лише коли після підказки справді заспівали (≤ 4 с): у церкві перший прохід
        lyric_cue = any(a < cu['t'] < b - 4 and FAM.get(cu['k'], cu['k']) not in EMPTY_KINDS and any(cu['t'] - 1 <= st <= cu['t'] + 4 for st, e in W)
                        for cu in cues if cu['t'] > max(w or [a]))
        if w and b - max(w) > 5 and not lyric_cue:
            k = 'ending' if i + 1 == len(sec) else 'inter'
            j = empty_of(k, 'Ending (Кінцівка)' if k == 'ending' else 'Interlude (Програш)')
            if j is not None: out.append([round(max(w) + 0.6, 2), j])
        elif w and si < len(SL):
            # Частину не доспівали: останніх рядків (від двох) немає, а до наступної частини ще понад 5 с співають інше (вільний спів, вигуки:
            # слів цих рядків серед почутого майже немає) — теж порожня частина, щоб на екрані не висіли слова, яких не співають
            mine = sorted((x[0], x[2]) for x in ln if x[1] == si and a - 4 <= x[0] < b)
            if mine and len(SL[si]) - 1 - mine[-1][1] >= 2:
                t0, l0 = mine[-1]
                run = [x for x in W3 if x[0] >= t0 - 0.3 and wkey(x[2])][:len([1 for x in SL[si][l0] if wkey(x)])]
                e0 = max((x[1] for x in run), default=t0)
                heard = {wkey(x[2]) for x in W3 if e0 <= x[0] < b - 0.3 and wkey(x[2])}
                want = {wkey(x) for l in SL[si][l0 + 1:] for x in l if wkey(x)}
                if b - e0 > 5 and want and len({x for x in want if any(x[:4] == h[:4] for h in heard)}) < 0.2 * len(want) and i + 1 < len(sec):
                    j = empty_of('inter', 'Interlude (Програш)')
                    if j is not None: out.append([round(e0 + 0.6, 2), j])
    out = [x for i, x in enumerate(out) if not (i and not s[x[1]][1] and not s[out[i - 1][1]][1])]
    first_sung = next((a for a, si in out if s[si][1]), None)
    if first_sung and first_sung > 6 and not any(not s[si][1] and a < first_sung for a, si in out):
        ci = [cu for cu in cues if cu['k'] == 'intro' and cu['e'] < first_sung]
        j = empty_of('intro', 'Intro (Вступ)')
        if j is not None and ci: out.insert(0, [round(ci[0]['e'] + 0.4, 2), j])
    # 3. Початок частини зі словами — за Guide / за 1,5 с до співу, не раніше, ніж доспівали попереднє
    res = []
    for i, (a, si) in enumerate(out):
        if not s[si][1] or (si < len(SL) and not any(wkey(w) for l in SL[si] for w in l)):
            # Порожня частина (перехід, програш) — не раніше, ніж доспівали останній рядок попередньої: його починають за секунду до
            if res and s[res[-1][1]][1]:
                b = out[i + 1][0] if i + 1 < len(out) else end
                tail = [x for x in ln if x[1] == res[-1][1] and res[-1][0] - 0.05 <= x[0] < a + 1]
                if tail:
                    t0, _, l0 = max(tail)
                    n = len([1 for w in SL[res[-1][1]][l0] if wkey(w)]) + 1 if res[-1][1] < len(SL) and l0 < len(SL[res[-1][1]]) else 6
                    run, e = [x for x in W3 if x[0] >= t0 - 0.3 and wkey(x[2])][:n], None
                    for k, x in enumerate(run):
                        if k and x[0] - run[k - 1][1] > 1.5: break
                        e = min(x[1], x[0] + 4)
                    if e is not None and a - 0.3 < e < a + 8: a = round(min(e + 0.4, b - 0.5), 2)
            res.append([a, si]); continue
        b = out[i + 1][0] if i + 1 < len(out) else end
        mine0 = [x[0] for x in ln if x[1] == si and a - 4 <= x[0] < b]
        li0 = min((x[2] for x in ln if x[1] == si and a - 4 <= x[0] < b), default=0)
        if li0 > 0 and si < len(SL) and all(vocalise(SL[si][k]) for k in range(li0)): res.append([a, si]); continue
        fw = min(mine0) if mine0 else a   # перше слово частини в записі
        prev = res[-1][0] if res else 0
        last = max((x[0] for x in ln if prev - 0.05 <= x[0] < min(a, fw) - 0.8), default=None)   # не перший рядок самої частини (він біля a)
        done = (max((e for st, e in W if last - 0.5 <= st <= last + 3 and e <= a - 0.2 and e - st < 3), default=last) + 0.2) if last is not None else prev
        cs = [cu for cu in cues if FAM.get(cu['k'], cu['k']) == FAM.get(kinds[si], kinds[si]) and fw - 10 <= cu['e'] <= fw + 0.3 and cu['e'] > prev + 0.5]
        want = max(cs[-1]['e'], fw - 1.5) if cs else fw - 1.5
        before = max((e for st, e in W if st < fw - 0.05), default=0)
        # …але завжди хоч трохи раніше першого слова частини (слова в розпізнаванні стоять впритул)
        res.append([round(max(0, min(fw - 0.1, max(prev + 0.3, before + 0.15, min(fw, max(want, done))))), 2), si])
    if os.environ.get('RDBG'): log(f'   DBG out {out[:6]} res {res[:6]}')
    res.append([round(end, 2), -1])
    # 4. Рядки: перший — з частиною, пропущені — вставляємо, решта — на 0,5 с раніше співу
    nlines = {}
    for _, si, li in ln: nlines[si] = max(nlines.get(si, 0), li + 1)
    ln2 = []; bare = []; full = {}
    for i, (a, si) in enumerate(res[:-1]):
        if not s[si][1]: continue
        b = res[i + 1][0]
        mine = sorted([x for x in ln if x[1] == si and a - 4 <= x[0] < b])
        have = {x[2]: x[0] for x in mine}
        if not have: bare.append((a, b, si)); continue
        lo, hi, t_prev = 0, max(max(have), len(SL[si]) - 1 if si < len(SL) else 0), a - 0.3
        # проспівали наполовину, кінцівка — два рядки приспіву; решту рядків тулило купою по 0,3 с). Місце — за темпом рядків цієї частини.
        ts = sorted(have.values()); gaps = sorted(y - x for x, y in zip(ts, ts[1:]))
        med = gaps[len(gaps) // 2] if gaps else 3.0
        tail0 = max(have.values()) + med   # тут закінчується останній почутий рядок
        if hi > max(have) and b - tail0 < 0.6 * med * (hi - max(have)): hi = max(have)
        for li in range(lo, hi + 1):
            if li in have: tt = a if li == min(have) and li == 0 else have[li] - 0.5
            else:   # пропущений — рівномірно між сусідніми відомими (або від початку частини; останні — від кінця останнього почутого)
                prv = max((k for k in have if k < li), default=None); nxt = min((k for k in have if k > li), default=None)
                if prv is None and nxt is not None and si < len(SL) and all(vocalise(SL[si][k]) for k in range(nxt)): tt = a + (have[nxt] - 0.5 - a) * li / nxt
                elif prv is None: tt = a + 0.3 * li
                elif nxt is None: tt = tail0 + (b - tail0) * (li - prv - 1) / (hi - prv)
                else: tt = have[prv] + (have[nxt] - 0.5 - have[prv]) * (li - prv) / (nxt - prv) if all(vocalise(SL[si][k]) for k in range(prv + 1, nxt)) else have[prv] + (have[nxt] - have[prv]) * (li - prv) / (nxt - prv)
            tt = max(a, tt, t_prev + 0.3)   # рядки частини — строго по порядку
            ln2.append([round(tt, 2), si, li]); t_prev = tt
        if si < len(SL) and len(have) == len(SL[si]): full.setdefault(si, []).append((a, [x for x in ln2 if x[1] == si and x[0] >= a]))
    # так само, як у повторі цієї частини, де почуто всі рядки.
    if cues:
        cp = []
        for a, b, si in bare:
            don = min(full.get(si) or [], key=lambda d: abs(d[0] - a), default=None)
            if not don or don[1][-1][0] - don[0] > b - a - 1.0: continue
            ln2 += [[round(a + x[0] - don[0], 2), si, x[2]] for x in don[1]]; cp.append(f'{int(a // 60)}:{a % 60:04.1f}')
        if cp: log(f'   рядків не почуто — як у повторі частини, де почуто всі: {", ".join(cp)}')
    ln2.sort()
    # перша без жодного рядка — зайва, слайд перемикався б двічі
    res = [x for i, x in enumerate(res) if not (i + 1 < len(res) and res[i + 1][1] == x[1] and x[1] >= 0 and s[x[1]][1] and res[i + 1][0] - x[0] < 6
                                                and not any(x[0] - 0.05 <= y[0] < res[i + 1][0] - 0.05 for y in ln2))]
    for k in range(1, len(ln2)): ln2[k][0] = max(ln2[k][0], round(ln2[k - 1][0] + 0.3, 2))
    # 5. Акорди — лише де грають гармонічні інструменти (на самих барабанах і відліку — ні)
    ci = [cu for cu in cues if cu['k'] == 'intro']
    if ci: c = [x for x in c if x[0] >= ci[0]['e'] - 0.3]
    H = HARM.get(song['id'])
    if H:
        on = lambda t: any(v for tt, v in H if t - 0.25 <= tt <= t + 1.5)
        c = [x for x in c if on(x[0])]
    return res, ln2, c, s, body


def refine(m, ln, s, body, W, dur):
    """"""
    rd, off = VOX.get('rd'), VOX.get('off') or 0
    try:
        import falign
        em = falign.cached(rd) if rd else None
    except Exception as ex:
        log(f'   зіставлення тексту зі звуком: {str(ex)[:160]}'); return m, ln, None
    if not em or not ln: return m, ln, None
    SL = song_lines(body)
    ln = sorted([list(x) for x in ln]); m = [list(x) for x in m]
    txt = [' '.join(SL[si][li]) if si < len(SL) and li < len(SL[si]) else '' for _, si, li in ln]
    a, b = max(0.0, -off), max(0.0, dur - off)   # запис у межах треку (після пісні на записі говорять)
    # Кожен прохід частини — у своєму вікні (від її мітки до наступної частини зі словами, ±2,5 с): у суцільному зіставленні всієї пісні
    seg_of = []
    for t, si, li in ln:
        seg_of.append(max((k for k in range(len(m) - 1) if m[k][0] <= t + 0.05 and m[k][1] == si), default=-1))
    res = [None] * len(ln)
    try:
        for k in sorted(set(seg_of)):
            js = [j for j in range(len(ln)) if seg_of[j] == k]
            if k < 0:
                lo, hi = ln[js[0]][0] - 3, ln[js[-1]][0] + 8
            else:
                q = next((q for q in range(k + 1, len(m)) if m[q][1] < 0 or s[m[q][1]][1]), None)
                nx = m[q][0] if q is not None else dur
                # далі — повтор тієї самої частини: її слова там знову, тож за межу не заходимо (рядок перескакував на наступний прохід)
                rep = q is not None and m[q][1] >= 0 and m[q][1] < len(SL) and m[k][1] < len(SL) and SL[m[q][1]] == SL[m[k][1]]
                lo, hi = m[k][0] - 2.5, nx + (0.3 if rep else 2.5)
            lo, hi = max(a, lo - off), min(b, hi - off)
            if hi - lo < 1.5: continue
            for j, r in zip(js, falign.align(None, [txt[j] for j in js], lo, hi, em)): res[j] = r
    except Exception as ex:
        log(f'   зіставлення тексту зі звуком: {str(ex)[:160]}'); return m, ln, None
    same = lambda x, y: x[:3] == y[:3] or (len(x) > 4 and len(y) > 4 and x[:5] == y[:5])
    ws = [(st, wkey(tx)) for st, e, tx in W if wkey(tx)]
    # Прохід частини без останніх рядків, а наступна частина починається пізніше, ніж мітка (Guide назвав її раніше): ці рядки співають
    try:
        added = []
        for k in sorted(set(seg_of)):
            if k < 0: continue
            si = m[k][1]
            js = [j for j in range(len(ln)) if seg_of[j] == k and res[j]]
            if not js or si >= len(SL): continue
            lj = max(js, key=lambda j: ln[j][2]); last = ln[lj][2]
            miss = list(range(last + 1, len(SL[si])))
            nj = next((j for j in range(len(ln)) if seg_of[j] > k and res[j] and ln[j][0] > ln[lj][0]), None)
            if not miss or nj is None or not res[lj] or not res[nj] or res[nj]['p'] < 0.2: continue
            lo, hi = res[lj]['e'] + 0.1, res[nj]['t'] - 0.1   # секунди запису
            if hi - lo < 1.2 * len(miss): continue
            got = falign.align(None, [' '.join(SL[si][li]) for li in miss], lo, hi, em)
            ok = []
            for li, r in zip(miss, got):
                if not r: break
                k0 = next((wkey(w) for w in SL[si][li] if wkey(w)), '')
                heard = any(abs(st - (r['t'] + off)) <= 1.2 and same(kk, k0) for st, kk in ws)
                if not (r['p'] >= 0.2 or heard): break
                ok.append((li, r))
            if not ok: continue
            for li, r in ok: added.append(([round(r['t'] + off, 2), si, li], r, ' '.join(SL[si][li]), k))
            # мітка наступної частини — не раніше, ніж доспівали вставлене
            k2 = seg_of[nj]; end_added = ok[-1][1]['e'] + off
            if k2 >= 0 and m[k2][0] < end_added + 0.15:
                log(f'   рядки, які співають до наступної частини, — додано {len(ok)}; її мітка {int(m[k2][0] // 60)}:{m[k2][0] % 60:04.1f} → {int((end_added + 0.15) // 60)}:{(end_added + 0.15) % 60:04.1f}')
                m[k2][0] = round(min(end_added + 0.15, res[nj]['t'] + off - 0.5), 2); ln[nj][0] = m[k2][0]   # рядок — разом з міткою (інакше відійшов би до попереднього проходу)
        if added:
            rows = sorted([(ln[j], res[j], txt[j], seg_of[j]) for j in range(len(ln))] + added, key=lambda x: (x[1]['t'] + off) if x[1] else x[0][0])   # за часом у звуці: старий час рядка наступної частини — ще на ранній мітці
            ln = [x[0] for x in rows]; res = [x[1] for x in rows]; txt = [x[2] for x in rows]; seg_of = [x[3] for x in rows]
    except Exception as ex:
        log(f'   рядки до наступної частини: {str(ex)[:160]}')
    mm = lambda t: f'{int(t // 60)}:{t % 60:04.1f}'
    fa, conf, clashes, clash_at, word_at = [], [], [], [], []
    for (t, si, li), r, tx in zip(ln, res, txt):
        if not r: fa.append(None); conf.append(False); clash_at.append(False); word_at.append(None); continue
        ft = r['t'] + off
        k0 = next((wkey(w) for w in tx.split() if wkey(w)), '')
        heard = any(abs(st - ft) <= 1.2 and same(k, k0) for st, k in ws)
        # цей рядок уже знайдено за розпізнаними словами (REL['sung']) в іншому місці (> 2 с) — звук і слова розходяться: не впевнено
        sung = [x[0] for x in REL.get('sung') or [] if x[1] == si and x[2] == li and abs(x[0] - 0.5 - t) <= 1.0]
        clash = bool(sung) and abs(sung[0] - ft) > 2.0
        if clash: clashes.append(f'{mm(t)} «{tx[:20]}» слова {mm(sung[0])} / звук {mm(ft)}')
        # рядок знайдено й за розпізнаними словами в тому самому місці — упевнений, навіть коли у звуці його чути слабо (тягнуть, хор:
        fa.append((ft, r['e'] + off, r['p'])); clash_at.append(sung[0] if clash else False); conf.append(not clash and (r['p'] >= 0.2 or heard or bool(sung)))
        word_at.append(sung[0] if sung and not clash else None)
    n = len(ln); new = [x[0] for x in ln]; moved = []; weak = []; bywords = set(); bysound = []; snd_rows = []   # bysound — перевірка за словами цих рядків не судить (слово зсунуте)
    for j in range(n):
        if not fa[j]: weak.append(j); continue
        inner = 0 < j < n - 1 and conf[j - 1] and conf[j + 1]
        if clash_at[j]:
            # слова кажуть одне, звук інше: старий час лишає попередньому рядку менше секунди на екрані — він хибний, беремо звук
            if j and ln[j][0] - new[j - 1] < 1.0 and fa[j][0] - 0.5 - new[j - 1] >= 1.0: new[j] = round(fa[j][0] - 0.5, 2)
            # звук раніше на 2–5 с і в ньому досить певно (≥ 0,15), а між ним і словом розпізнавання не почуло нічого, хоч голос звучить, —
            # співу; там, де помилявся звук, його певність 0–0,03)
            elif fa[j][2] >= 0.15 and 2.0 < clash_at[j] - fa[j][0] <= 5.0 and not any(fa[j][0] + 0.3 < st < clash_at[j] - 0.3 for st, _ in ws):
                new[j] = round(fa[j][0] - 0.5, 2); conf[j] = True; bysound.append([clash_at[j], ln[j][1], ln[j][2]]); snd_rows.append(ln[j]); continue
            weak.append(j)
        elif word_at[j] is not None and fa[j][2] < 0.2: pass   # у звуці чути слабо, а слова розпізнано — лишається час за словами
        elif word_at[j] is not None and 0.3 < fa[j][0] - word_at[j]: new[j] = min(new[j], round(fa[j][0] - 0.5, 2))
        elif conf[j]: new[j] = round(fa[j][0] - 0.5, 2)
        elif inner and (wt := next((st for st, k in ws if fa[j][0] + 2.0 < st <= fa[j][0] + 5 and same(k, next((wkey(w) for w in txt[j].split() if wkey(w)), ''))), None)) is not None:
            new[j] = round(max(new[j], wt - 0.5), 2); bywords.add(j)
        elif inner: new[j] = round(fa[j][0] - 0.5, 2)
        else: weak.append(j)
    # перший рядок частини — разом з частиною: мітка не пізніше за рядок і не раніше, ніж доспівали попередній
    starts = {}
    for j, (t, si, li) in enumerate(ln):
        i = max((k for k in range(len(m) - 1) if m[k][0] <= t + 0.05 and m[k][1] == si), default=None)
        if i is not None and i not in starts: starts[i] = j
    for i, j in starts.items():
        if j in weak: continue
        prev_end = fa[j - 1][1] if j and fa[j - 1] and conf[j - 1] and fa[j - 1][2] >= 0.2 else None   # кінець попереднього рядка — лише коли його чути впевнено
        want = min(m[i][0], new[j])
        if prev_end is not None: want = max(want, min(prev_end + 0.15, new[j] + 0.3))
        want = round(max(0.0, min(want, new[j] if j in bywords else fa[j][0] - 0.2)), 2)
        if abs(want - m[i][0]) > 0.05: m[i][0] = want
        new[j] = want
    for j in range(1, n): new[j] = max(new[j], round(new[j - 1] + 0.3, 2))
    for j in range(n):
        if abs(new[j] - ln[j][0]) >= 0.4: moved.append(f'{mm(ln[j][0])} → {mm(new[j])}')
        ln[j][0] = new[j]
    # Порожня частина (програш), після якої ще йдуть упевнені рядки тієї самої частини, що й перед нею, — не програш: слова там просто
    drop = set()
    for i in range(1, len(m) - 1):
        if m[i][1] < 0 or s[m[i][1]][1]: continue
        pi = m[i - 1][1]
        if pi < 0 or not s[pi][1]: continue
        nxt = m[i + 1][0]
        if any(j not in weak and ln[j][1] == pi and m[i][0] - 0.3 <= ln[j][0] < nxt for j in range(n)) and any(ln[j][1] == pi and ln[j][0] < m[i][0] for j in range(n)):
            drop.add(i)
    if drop:
        log('   програш посеред частини, де далі співають її рядки, — прибрано: ' + ', '.join(mm(m[i][0]) for i in sorted(drop)))
        m = [x for i, x in enumerate(m) if i not in drop]
    # Частина зі словами, жодного рядка якої не чути ні у звуці, ні в розпізнаних словах, — схоже, її не співають (у звіт; саму не чіпаємо)
    unheard_parts, gone = [], []
    for i in range(len(m) - 1):
        js = [j for j in range(n) if m[i][0] - 0.05 <= ln[j][0] < m[i + 1][0] and ln[j][1] == m[i][1]]
        if len(js) >= 2 and not any(conf[j] for j in js):
            # Після програшу частину не співають, а в розпізнаних словах — лише уривки (< 30% слів частини): вільний спів чи молитва
            si = m[i][1]; pv = m[i - 1][1] if i else -1
            keys = {k for l in (SL[si] if si < len(SL) else []) for w in l if (k := wkey(w)) and not k.isdigit()}
            heard = [k for st, e, tx in W if m[i][0] - 0.3 <= st < m[i + 1][0] - 0.3 and (k := wkey(tx))]
            got = sum(any(same_word(k, h) for h in heard) for k in keys)
            if keys and got >= 0.5 * len(keys): continue
            if pv >= 0 and not s[pv][1] and keys and got < 0.3 * len(keys):
                gone.append((m[i], [ln[j] for j in js]))
                log(f'   частину {mm(m[i][0])} {s[si][0]} не співають (почули {got} з {len(keys)} слів) — програш триває до {mm(m[i + 1][0])}')
                continue
            unheard_parts.append(mm(m[i][0])); log(f'   ! частину {mm(m[i][0])} {s[m[i][1]][0]} не чути в записі ({len(js)} рядків) — перевірте, чи її співають')
    # мітки — по порядку (порожня частина, яку наздогнав рядок, — одразу після нього не стоїть: лишаємо її час, але не раніше попередньої)
    for i in range(1, len(m)): m[i][0] = max(m[i][0], round(m[i - 1][0] + 0.1, 2))
    # Співають там, де в розмітці порожня частина (програш, кінцівка), — слова, яких немає в структурі: у звіт
    for i in range(len(m) - 1):
        if m[i][1] < 0 or s[m[i][1]][1]: continue
        a0 = max(m[i][0] + 0.5, max((fa[j][1] for j in range(n) if fa[j] and conf[j] and ln[j][0] < m[i][0]), default=0) + 0.3)
        seg = [tx for st, e, tx in W if a0 <= st < m[i + 1][0] - 0.8 and wkey(tx)]
        if len(seg) >= 3: log(f'   ! у порожній частині {mm(m[i][0])} {s[m[i][1]][0]} співають: «{" ".join(map(str, seg))[:80]}» — цих слів немає в структурі')
    flash = [j for j in range(n - 1) if ln[j + 1][0] - ln[j][0] < 0.9 and len(txt[j].split()) >= 2]
    for j in flash: conf[j] = False
    if flash: log('   ! рядок на екрані менше секунди: ' + '; '.join(f'{mm(ln[j][0])} «{txt[j][:22]}»' for j in flash[:8]))
    share = sum(conf) / max(1, n)
    low = [f'{mm(ln[j][0])} «{txt[j][:22]}»' for j in range(n) if not conf[j]]
    log(f'   рядки за звуком (текст ↔ вокал запису): упевнено {sum(conf)} з {n} ({share:.0%}) · пересунуто на ≥ 0,4 с: {len(moved)}'
        + (f' ({", ".join(moved[:12])}{"…" if len(moved) > 12 else ""})' if moved else ''))
    if clashes: log(f'   звук і розпізнані слова розходяться (рядок невпевнений): {"; ".join(clashes[:8])}')
    if low: log(f'   невпевнені рядки (тихо, хор чи не співають): {"; ".join(low[:12])}{"…" if len(low) > 12 else ""}')
    json.dump({'lines': [[ln[j][1], ln[j][2], fa[j][0] if fa[j] else None, fa[j][2] if fa[j] else None, bool(conf[j])] for j in range(n)]}, open(os.path.join(rd, 'fa.json'), 'w'))
    # Звук ставить рядок на 1–4 с раніше за розпізнані слова, і саме там у голосі вдих (провал гучності перед рядком), а біля часу зі слів
    vx = VOX.get('now') or {}
    env, eoff = vx.get('env') or [], vx.get('off') or 0
    def E(a, b):
        xs = env[max(0, int((a - eoff) / 0.05)):max(0, int((b - eoff) / 0.05))]
        return sum(xs) / len(xs) if xs else 0.0
    def breath(t):   # перед t — провал гучності голосу (вдих), після — спів
        after = E(t, t + 0.75)
        return after > 0 and min(E(t - 0.8 + k * 0.1, t - 0.55 + k * 0.1) for k in range(8)) < 0.45 * after
    early, by_sound = [], []
    for j in range(n):
        if conf[j] or not fa[j] or not env: continue
        F = fa[j][0]
        if not (1.0 <= ln[j][0] - F <= 4.0) or (j and F - 0.5 < ln[j - 1][0] + 1.0): continue
        if breath(F) and not breath(ln[j][0] + 0.5):
            t2 = round(F - 0.5, 2)
            for i in range(len(m)):
                if m[i][1] == ln[j][1] and abs(m[i][0] - ln[j][0]) < 0.05: m[i][0] = t2
            early.append(f'{mm(ln[j][0])} → {mm(t2)} «{txt[j][:22]}»'); ln[j][0] = t2; conf[j] = True; by_sound.append(ln[j])
    if early: log('   рядок — за звуком (перед ним вдих), а не за пізніше розпізнаними словами: ' + '; '.join(early))
    # Перший рядок частини, якого не впізнали ні слова, ні звук упевнено, а поруч (до 3 с раніше) розпізнано слово, схоже на нього
    from difflib import SequenceMatcher
    for j in range(n):
        if conf[j] or ln[j][2] != 0 or ln[j][1] >= len(SL): continue
        key = ''.join(wkey(w) for w in SL[ln[j][1]][0] if wkey(w))
        if len(key) < 4: continue
        prev = max((ln[q][0] for q in range(n) if ln[q][0] < ln[j][0] - 0.05), default=-1e9)
        cand = [st for st, e, tx in W if max(prev + 1.0, ln[j][0] - 3) <= st < ln[j][0] + 0.3 and SequenceMatcher(None, wkey(tx), key).ratio() >= 0.6]
        if cand and cand[0] - 0.5 < ln[j][0] - 0.2:
            t2 = round(max(prev + 0.5, cand[0] - 0.5), 2)
            for i in range(len(m)):
                if m[i][1] == ln[j][1] and abs(m[i][0] - ln[j][0]) < 0.6: m[i][0] = t2
            log(f'   перший рядок частини — за схожим розпізнаним словом: {mm(ln[j][0])} → {mm(t2)} «{txt[j][:22]}»'); ln[j][0] = t2
    # Частина зі словами, де не проспівано жодного її рядка, на самому початку — це вступ, а дві частини без співу впритул (< 2 с) — одна
    has = lambda i: any(m[i][0] - 0.3 <= ln[j][0] < (m[i + 1][0] if i + 1 < len(m) else 1e9) for j in range(n))
    first = min((x[0] for x in ln), default=None)
    intro = next((k for k, x in enumerate(s) if re.search(r'intro|вступ', x[0], re.I)), None)
    for i in range(len(m) - 1):
        if m[i][1] >= 0 and first is not None and m[i + 1][0] <= first + 0.5 and not has(i) and intro is not None and m[i][1] != intro:
            log(f'   {mm(m[i][0])} {s[m[i][1]][0]} — до першого співу, слів немає: вступ'); m[i][1] = intro
    keep = [0] if m else []
    for i in range(1, len(m)):
        if m[i][1] >= 0 and m[keep[-1]][1] >= 0 and not has(keep[-1]) and not has(i) and m[i][0] - m[keep[-1]][0] < 2: continue
        if m[i][1] >= 0 and m[keep[-1]][1] == m[i][1] and not has(i): continue   # та сама частина ще раз без рядків
        keep.append(i)
    if len(keep) < len(m): m = [m[i] for i in keep]
    # Де в розмітці порожня частина (програш, аутро) чи вже кінець, а в розпізнаних словах звучить частина тексту рядок за рядком
    # (≥ 80% слів кожного рядка, по порядку) — ставимо цю частину туди стільки разів, скільки проспівали; кінець — після останнього співу.
    # Слова лише з тексту: чого в тексті немає, не додаємо (у звіт — як і раніше).
    if gone:
        gm = [id(x) for x, _ in gone]; gl = [id(y) for _, ys in gone for y in ys]
        m = [x for x in m if id(x) not in gm]; ln = [y for y in ln if id(y) not in gl]; n = len(ln)
    m, ln, n = sung_extra(m, ln, s, SL, W, n, log, mm)
    ln = fill_repeats(m, ln, SL, W, log, mm, by_sound + snd_rows); n = len(ln)
    m, ln = hold_and_end(m, ln, SL, W, log, mm)
    m, ln = backfill_passes(m, ln, s, SL, W, log, mm); n = len(ln)
    m, ln = voice_gaps(m, ln, s, SL, W, log, mm); n = len(ln)
    m, ln = breath_lead(m, ln, log, mm)
    trust = list(bysound)
    m, ln = line_words(m, ln, s, SL, W, log, mm, trust)
    orig = {nm for nm in re.findall(r'(?m)^\s*\[([^\]\n]+)\]\s*$', body)}
    runs, part = [], []
    for i in range(len(m) - 1):
        si = m[i][1]
        if si < 0 or si >= len(s): continue
        nm = re.sub(r'\s*\(\s*[×x]\s*\d+\s*\)\s*$', '', s[si][0]).strip()
        full = next((o for o in orig if re.sub(r'\s*\(\s*[×x]\s*\d+\s*\)\s*$', '', o).strip() == nm), None)
        if not full: continue   # порожню частину додав аналізатор (програш, де не співають) — не з тексту
        if (si >= len(SL) or not SL[si]) and re.search(r'interlude|instrumental|turn|програш|інструментал|перехід', nm, re.I): continue   # програші без слів — там, де не співають; у порядок не йдуть
        if runs and runs[-1][0] == nm: runs[-1][1] += 1
        else: runs.append([nm, 1])
        if si < len(SL) and len(SL[si]) >= 2:
            got = sorted({ln[j][2] for j in range(n) if ln[j][1] == si and m[i][0] - 0.3 <= ln[j][0] < m[i + 1][0]})
            if got and len(got) < len(SL[si]):
                miss = [' '.join(SL[si][li]) for li in range(len(SL[si])) if li not in got]
                part.append({'t': round(m[i][0], 1), 'n': sum(k for _, k in runs) - 1, 'name': nm, 'got': len(got), 'of': len(SL[si]), 'miss': [x[:60] for x in miss[:4]]})
    order = ', '.join(f'{nm} ×{k}' if k > 1 else nm for nm, k in runs)
    REL['struct'] = {'order': order, **({'part': part[:12]} if part else {})}
    if part: log('   співали не всю частину: ' + '; '.join(f'{mm(x["t"])} {x["name"]} — {x["got"]} з {x["of"]} рядків' for x in part[:8]))
    # рядки, що мигають (< 0,9 с), — по остаточних рядках (після всіх виправлень вище)
    lw = lambda x: len(SL[x[1]][x[2]]) if 0 <= x[1] < len(SL) and x[2] < len(SL[x[1]]) else 0
    ls = sorted(ln)
    flash_end = [x for x, y in zip(ls, ls[1:]) if y[0] - x[0] < 0.9 and lw(x) >= 2]
    return m, [x for x in ln], {'conf': share, 'n': n, 'moved': len(moved), 'weak': len(low), 'unheard': unheard_parts, 'flash': len(flash_end), 'trust': trust}


def fill_repeats(m, ln, SL, W, log, mm, by_sound=()):
    """"""
    from difflib import SequenceMatcher
    WK = [(st, wkey(tx)) for st, e, tx in W if wkey(tx)]
    add, moves, new_m = [], [], []
    for i in range(len(m) - 1):
        si, a, b = m[i][1], m[i][0], m[i + 1][0]
        if si < 0 or si >= len(SL): continue
        lines = [[wkey(w) for w in l if wkey(w)] for l in SL[si]]
        lines = [l for l in lines if l]
        if len(lines) < 2 or any(vocalise(l) for l in lines): continue
        mine = sorted(x for x in ln if x[1] == si and a - 0.05 <= x[0] < b)
        if not mine: continue
        sc = lambda k, li: SequenceMatcher(None, ''.join(w for _, w in WK[k:k + len(lines[li])]), ''.join(lines[li])).ratio()
        t, li = mine[0][0], mine[0][2]   # від першого рядка проходу: повтори бувають і між уже поставленими рядками
        # від слова, з якого почався останній рядок, — далі на стільки слів, скільки в ньому
        q = next((k for k, w in enumerate(WK) if w[0] >= t + 0.2), len(WK)) + max(1, len(lines[li]) - 2)
        def find(q, li, lim=12):
            ks = [k for k in range(q, len(WK)) if WK[k][0] < min(b - 1.0, WK[q][0] + lim)] if q < len(WK) else []
            first = lambda k: same_word(WK[k][1], lines[li][0])
            hit = next((k for k in ks if first(k) and sc(k, li) >= 0.65), None)
            return None if hit is None else max((k for k in ks if hit <= k <= hit + 2 and first(k)), key=lambda k: sc(k, li))   # найкращий збіг поруч
        heard = []
        if li > 0:
            q0 = next((k for k, w in enumerate(WK) if w[0] >= a - 0.6), len(WK))
            h0 = find(q0, 0, 6) if q0 < len(WK) else None
            own = find(next((k for k, w in enumerate(WK) if w[0] >= t - 1.0), len(WK)), li, 2.5)
            if h0 is not None and WK[h0][0] < t + 4 and (own is None or WK[own][0] > WK[h0][0] + 3):
                li, q = len(lines) - 1, h0
        while q < len(WK) and WK[q][0] < b - 1.0:
            li = (li + 1) % len(lines)
            hit = find(q, li)
            if hit is None and li != 0 and (h0 := find(q, 0)) is not None and not any(find(q, x) is not None and WK[find(q, x)][0] < WK[h0][0] for x in range(li, len(lines))):
                li, hit = 0, h0   # наступного рядка немає, а частину почали знову — новий прохід
            if hit is None: break
            t2 = round(WK[hit][0] - 0.5, 2)
            heard.append((t2, li))
            # той самий рядок цього проходу вже стоїть поруч (до 6 с), але не там, де його почули, — переносимо, а не додаємо другий
            near = [x for x in ln if x[1] == si and x[2] == li and 2.0 <= abs(x[0] - t2) <= 6 and a - 0.05 <= x[0] < b]
            if near and any(near[0] is y for y in by_sound):
                pass
            elif near and not any(x[1] == si and x[2] != li and min(near[0][0], t2) < x[0] < max(near[0][0], t2) for x in ln):
                if os.environ.get('DBG'): log(f'DBG move {mm(near[0][0])} -> {mm(t2)}')
                for y in m:
                    if y[1] == si and abs(y[0] - near[0][0]) < 0.05: y[0] = t2
                moves.append(f'{mm(near[0][0])} → {mm(t2)}'); near[0][0] = t2
            elif not any(x[1] == si and abs(x[0] - t2) < 2.0 and (x[2] == li or any(abs(x[0] - h) < 0.05 for h, _ in heard[:-1]) or x in add) for x in ln + add):   # інший рядок, якого не почули, — приберемо нижче
                add.append([t2, si, li])
                # новий прохід — своя мітка частини: сторінка й Presenter показують кожен рядок лише раз на мітку (брідж ×4 під
                near_m = [y for y in m if y[1] == si and abs(y[0] - t2) < 1.0]
                if li == 0 and not near_m: new_m.append([t2, si])
                elif li == 0: near_m[0][0] = t2   # мітка проходу — разом з його першим рядком (далі їх зсувають разом)
            q = hit + max(1, len(lines[li]) - 2)
        # рядок цього проходу, якого не почули, впритул (< 1,2 с) до почутого рядка іншого номера — стоїть не там: геть
        stray = [x for x in ln if x[1] == si and a - 0.05 <= x[0] < b and not any(abs(x[0] - h) < 0.05 and x[2] == hl for h, hl in heard)
                 and any(abs(x[0] - h) < 1.2 and x[2] != hl for h, hl in heard)]
        for x in stray:
            ln.remove(x); moves.append(f'{mm(x[0])} {si}.{x[2]} — геть')
    if add: log('   повтори частини — рядки за схожістю: ' + ', '.join(f'{mm(x[0])} {x[1]}.{x[2]}' for x in sorted(add)))
    if moves: log('   рядок проходу — туди, де його почули: ' + ', '.join(moves))
    if new_m: m[:] = sorted(m + new_m, key=lambda x: (x[0], x[1] < 0))
    return sorted(ln + add)


def backfill_passes(m, ln, s, SL, W, log, mm):
    """"""
    from difflib import SequenceMatcher
    WK = [(st, wkey(tx)) for st, e, tx in W if wkey(tx)]
    segs = (VOX.get('now') or {}).get('segs') or []
    share = lambda a, b: sum(max(0.0, min(b, y) - max(a, x)) for x, y in segs) / max(0.1, b - a)
    ln = sorted(ln)
    out, new_m = [], []
    for i in range(len(m) - 1):
        e, P = m[i][1], m[i + 1][1]
        if P < 0 or P >= len(SL) or P == e or len([l for l in SL[P] if l]) < 2 or all(vocalise(l) for l in SL[P] if l): continue
        mt = re.search(r'\(×(\d+)\)', s[P][0] or '')
        if not mt: continue
        N = int(mt.group(1))
        T = m[i + 1][0]
        # звідки могли співати пропущені проходи: з порожньої частини перед нею (програш) чи через ~7 с після останнього рядка
        # попередньої частини (мітки програшу може вже не бути — розмітка, записана раніше)
        last = max((x[0] for x in ln if x[0] < T - 0.5), default=m[i][0])
        a = m[i][0] if 0 <= e < len(SL) and (not any(SL[e]) or all(vocalise(l) for l in SL[e] if l)) else last + 7.0
        # крок — між першими рядками сусідніх проходів цієї частини деінде в пісні
        z = sorted(x[0] for x in ln if x[1] == P and x[2] == 0)
        steps = sorted(b - c for c, b in zip(z, z[1:]) if 8 <= b - c <= 25)
        # частину розмічено одним проходом — крок = довжина проходу: від першого рядка до останнього + середній крок рядків
        if not steps:
            o1 = sorted(x[0] for x in ln if x[1] == P and T - 0.05 <= x[0] < T + 30)
            gaps = [b - c for c, b in zip(o1, o1[1:]) if b - c < 12]
            if len(o1) >= 2 and gaps: steps = [o1[-1] - o1[0] + sum(gaps) / len(gaps)]
        if not steps or not 8 <= steps[0] <= 40: continue
        C = steps[len(steps) // 2]
        if T - a < 0.6 * C or share(max(a, T - C), T) < 0.8: continue
        end = min((x[0] for x in m if x[0] > T + 0.05 and x[1] != P), default=1e9)
        have = len([x for x in ln if x[1] == P and x[2] == 0 and T - 0.05 <= x[0] < end])
        offs = {x[2]: x[0] - T for x in ln if x[1] == P and T - 0.05 <= x[0] < T + C - 0.5}
        k_max = N - have
        if k_max <= 0 or 0 not in offs: continue
        # прохід k — лише якщо його перший рядок почули (схожі слова на початку проходу, ±2 с); проходи — поспіль назад від T
        l0w = [wkey(w) for w in SL[P][0] if wkey(w)]; l0 = ''.join(l0w)
        def heard(t0):   # де біля t0 (±3 с) почули перший рядок частини: час його першого слова мінус 0,5 с, інакше None
            ks = [k for k, (st, w) in enumerate(WK) if t0 - 3.0 <= st <= t0 + 3.0 and same_word(w, l0w[0])]
            ks = [k for k in ks if SequenceMatcher(None, ''.join(w for _, w in WK[k:k + len(l0w)]), l0).ratio() >= 0.6]
            if ks: return round(WK[ks[0]][0] - 0.5, 2)
            # першого рядка не почули, а слова інших рядків проходу — кожне на місці свого рядка (≥ 3 різні слова з ≥ 4 літер): прохід співали
            got = set()
            for li, o in offs.items():
                if li == 0 or li >= len(SL[P]): continue
                lw = [x for w in SL[P][li] if len(x := wkey(w)) >= 4]
                got |= {(li, x) for st, w in WK if t0 + o - 3.0 <= st <= t0 + o + 4.0 for x in lw if same_word(w, x)}
            return round(t0, 2) if len(got) >= 3 else None
        starts, nxt = [], T
        # прохід — лише де почули його перший рядок, не раніше початку частини перед ним (розспів, програш)
        while len(starts) < k_max and (h := heard(nxt - C)) is not None and h < nxt - 0.6 * C and h >= a - 1.0: starts.append(h); nxt = h
        if not starts: continue   # жодного не почули — нічого не пишемо (голос є, а рядка не чути — так і є)
        if False: log(f'   пропущені проходи {s[P][0]} перед {mm(T)}: голос є, а рядка не чути — не ставимо ({k_max - len(starts)})')
        k_max = len(starts)
        if k_max <= 0: continue
        add = []
        for k, t0 in enumerate(starts, 1):
            add += [[round(t0 + o, 2), P, li] for li, o in offs.items()]
            if k < k_max: new_m.append([t0, P])   # кожен прохід — своя мітка (найраніший — перенесена мітка частини)
        first = starts[-1]
        new_m.append([T, P])
        m[i + 1][0] = first
        if first - m[i][0] < 3: m[i][0] = -1
        ln += add
        out.append(f'{mm(first)}–{mm(T)} {s[P][0]}: ще {k_max} прох.')
    if out:
        m = sorted([x for x in m if x[0] >= 0] + new_m, key=lambda x: (x[0], x[1] < 0))
        log('   у порожній частині співають пропущені проходи (крок як у пісні): ' + '; '.join(out))
    return m, sorted(ln)


def voice_gaps(m, ln, s, SL, W, log, mm):
    """"""
    vox = VOX.get('now') or {}
    segs, env, off = vox.get('segs') or [], vox.get('env') or [], float(vox.get('off') or 0)
    if not segs: return m, ln
    share = lambda a, b: sum(max(0.0, min(b, y) - max(a, x)) for x, y in segs) / max(0.1, b - a)
    lvl = lambda a, b: (lambda v: sum(v) / len(v) if v else 0.0)(env[max(0, int((a - off) / ENV_HOP)):max(0, int((b - off) / ENV_HOP))])
    def onset(a, b):   # перший вдих у [a, b] (0,3 с удвічі тихіше за спів навколо; немає — найтихіше місце) — і спів одразу після нього
        ts = [a + 0.05 * i for i in range(max(1, int((b - a) / 0.05)))]
        v = [lvl(t, t + 0.3) for t in ts]; thr = 0.5 * lvl(a - 2, b + 2)
        k = next((i for i in range(len(v)) if v[i] < thr and (i + 1 == len(v) or v[i] <= v[i + 1])), min(range(len(v)), key=v.__getitem__))
        return round(ts[k] + 0.3, 2)
    em = None
    try:
        import falign
        em = falign.cached(VOX.get('rd')) if VOX.get('rd') else None
    except Exception as ex: log(f'   розспів — без перевірки звуком: {str(ex)[:80]}')
    def fa_p(lines, a, b):   # наскільки рядки лягають на вокал у [a, b] (0…1; час треку)
        if em is None: return None
        try: r = falign.align(None, lines, a - off, b - off, em)
        except Exception: return None
        ps = [x['p'] for x in r if x]
        return sum(ps) / len(ps) if ps else 0.0
    ln, out, out_no = sorted(ln), [], []
    real = sorted((st, e) for st, e, tx in W if wkey(tx) and not vocalise([tx]))
    voc = [si for si in range(min(len(s), len(SL))) if SL[si] and all(vocalise(l) for l in SL[si] if l) and any(SL[si])]
    if voc:
        short = [i for i in range(len(m) - 1) if m[i][1] in voc and m[i + 1][0] - m[i][0] < 4.0]
        if short:
            out_no.append('коротка мітка розспіву — геть: ' + ', '.join(mm(m[i][0]) for i in short))
            gone = {(round(m[i][0], 2), m[i][1]) for i in short}
            ln = [x for x in ln if not (x[1] in voc and any(abs(x[0] - a) < 0.6 and x[1] == si for a, si in gone))]
            m = [x for i, x in enumerate(m) if i not in short]
    if voc and real:
        add_m, add_ln = [], []
        for (st0, e0), (st1, _) in zip(real, real[1:]):
            if st1 - e0 < 7 or share(e0 + 0.5, st1 - 0.5) < 0.7: continue
            if any(e0 + 1.0 < x[0] < st1 - 1.5 and x[1] not in voc for x in ln): continue   # там уже стоїть рядок (повтор, якого розпізнавання не почуло)
            t0 = onset(e0 + 0.2, min(st1 - 2.0, e0 + 5.0))
            nxt = min((x for x in ln if x[0] >= st1 - 1.5), default=None)
            cur = max((y for y in m if y[0] <= t0), key=lambda y: y[0], default=None)
            if cur is not None and cur[1] in voc: continue
            inner = [y for y in m if y[1] in voc and t0 < y[0] < st1 - 0.5]
            if inner:
                y = inner[0]
                for x in ln:
                    if x[1] == y[1] and abs(x[0] - y[0]) < 0.6: x[0] = round(t0 - 0.5, 2)
                out.append(f'{mm(y[0])} → {mm(t0 - 0.5)}'); y[0] = round(t0 - 0.5, 2)
                continue
            pl = max((x for x in ln if x[0] <= e0), default=None)
            if pl and 0 <= pl[1] < len(SL) and pl[2] < len(SL[pl[1]]) and not vocalise(SL[pl[1]][pl[2]]):
                vl = ' '.join(SL[voc[0]][0]); pv, pt = fa_p([vl, vl], t0, st1 - 0.3), fa_p([' '.join(SL[pl[1]][pl[2]])] * 2, t0, st1 - 0.3)
                if pv is not None and pt is not None and pv <= pt:
                    out_no.append(f'{mm(t0)} звучить рядок, а не розспів ({pt:.2f} ≥ {pv:.2f})'); continue
            add_m.append([round(t0 - 0.5, 2), voc[0]]); add_ln.append([round(t0 - 0.5, 2), voc[0], 0])
            if nxt and not any(abs(y[0] - nxt[0]) < 0.6 for y in m): add_m.append([nxt[0], nxt[1]])   # далі — знову частина зі словами
            out.append(f'{mm(t0 - 0.5)}–{mm(st1)}')
        if out_no: log('   розспів — ні: ' + ', '.join(out_no))
        if out:
            log('   голос без слів тексту — розспів ' + s[voc[0]][0] + ': ' + ', '.join(out))
            m = sorted(m + add_m, key=lambda x: (x[0], x[1] < 0)); ln = sorted(ln + add_ln)
    # кінець співу → кінцівка
    if m and m[-1][1] < 0 and ln:
        lt = max(x[0] for x in ln)
        vend = max((y for x, y in segs if y > lt), default=None)
        end = m[-1][0]
        if vend is not None and end - vend > 4:
            t = round(vend + 1.0, 2)
            ending = next((si for si in range(len(s)) if kind_of(s[si][0]) in ('ending', 'outro') and not (si < len(SL) and any(SL[si]))), None)
            m = [x for x in m if not (x[0] > t and x[1] >= 0 and not any(y[1] == x[1] and y[0] >= x[0] - 0.05 for y in ln))]   # порожні мітки після співу
            # кінцівка, що стоїть ще під час співу (Guide: 3:30.3, спів до 3:31.3), — теж на кінець співу, не дві мітки поспіль
            if ending is not None: m = [x for x in m if x[1] != ending or x[0] < lt] + [[t, ending]]
            else: m = [x for x in m if x[1] >= 0] + [[t, -1]]
            m = sorted(m, key=lambda x: (x[0], x[1] < 0))
            if m[-1][1] >= 0: m.append([round(end, 2), -1])
            log(f'   спів закінчився {mm(vend)} — {"кінцівка" if ending is not None else "кінець"} з {mm(t)} (далі лише музика {end - vend:.0f} с)')
    return m, ln


def breath_lead(m, ln, log, mm):
    """"""
    vox = VOX.get('now') or {}
    env, off = vox.get('env') or [], float(vox.get('off') or 0)
    if not env: return m, ln
    at = lambda t: env[int((t - off) / ENV_HOP)] if 0 <= int((t - off) / ENV_HOP) < len(env) else 0.0
    loud = lambda a, b: sorted(at(a + 0.05 * i) for i in range(int((b - a) / 0.05)))[int(0.8 * int((b - a) / 0.05))] if b - a > 0.5 else 0.0
    ln, out = sorted(ln), []
    for q, x in enumerate(ln):
        thr = 0.3 * loud(x[0] - 4, x[0] + 4)
        if thr <= 0 or at(x[0]) > thr: continue   # рядок не в тиші — не чіпаємо
        on = next((x[0] + 0.05 * i for i in range(1, 40) if at(x[0] + 0.05 * i) > thr and at(x[0] + 0.05 * (i + 1)) > thr), None)   # спів після вдиху
        if on is None or on - x[0] >= 0.5: continue
        b0 = x[0]
        while b0 > x[0] - 1.0 and at(b0 - 0.05) <= thr: b0 -= 0.05   # початок вдиху
        prev = ln[q - 1][0] if q else -1e9
        t2 = round(max(b0 + 0.1, on - 0.6, x[0] - 0.5, prev + 1.0), 2)
        if t2 > x[0] - 0.1: continue
        for y in m:
            if y[1] == x[1] and abs(y[0] - x[0]) < 0.05: y[0] = t2
        out.append(f'{mm(x[0])} → {mm(t2)}'); x[0] = t2
    if out: log('   рядок — на вдих перед співом: ' + ', '.join(out))
    return m, ln


def line_words(m, ln, s, SL, W, log, mm, trust=None):
    """"""
    WK = [(st, e, k) for st, e, tx in W if (k := wkey(tx)) and not k.isdigit()]
    keys = lambda si, li: [k for w in SL[si][li] if (k := wkey(w)) and not k.isdigit()] if 0 <= si < len(SL) and li < len(SL[si]) else []
    ln, out = sorted(ln), []
    def move(x, t):
        for y in m:
            if y[1] == x[1] and abs(y[0] - x[0]) < 0.05: y[0] = t
        x[0] = t
        if trust is not None: trust.append(x)   # перевірка за розпізнаними словами цей рядок не судить: саме слова тут і помиляються
    after = lambda t: next((q for q, w in enumerate(WK) if w[0] >= t), len(WK))
    for j in range(1, len(ln)):
        x, p = ln[j], ln[j - 1]
        L, P = keys(x[1], x[2]), keys(p[1], p[2])
        if len(L) < 2 or len(P) < 2 or x[0] - p[0] < 1.5: continue
        nx = ln[j + 1][0] if j + 1 < len(ln) else x[0] + 30
        # перші слова рядка вже звучать: попередній рядок доспівано по порядку, далі — початок цього
        q, k, skip = after(p[0] - 0.3), 0, 0
        while q < len(WK) and k < len(P) and WK[q][0] < x[0] + 0.5:
            if same_word(WK[q][2], P[k]): q += 1; k += 1
            elif skip < 1 and k + 1 < len(P) and same_word(WK[q][2], P[k + 1]): k += 2; q += 1; skip += 1
            else: break
        n3 = min(3, len(L))
        if k == len(P) and not (len(L) >= len(P) and all(same_word(a, b) for a, b in zip(L, P))) and q + n3 <= len(WK) and all(same_word(WK[q + i][2], L[i]) for i in range(n3)):
            t = round(WK[q][0] - 0.5, 2)
            if p[0] + 1.0 < t < x[0] - 0.8:
                out.append(f'{mm(x[0])} → {mm(t)} (почали рядок)'); move(x, t); continue
        # останнє слово попереднього рядка ще звучить після початку цього, а сам рядок ще не почали
        last = next((w for w in WK if x[0] < w[0] < min(x[0] + 3.0, nx - 1.0) and same_word(w[2], P[-1]) and w[1] - w[0] >= 0.3 and not any(same_word(w[2], l) for l in L)), None)
        if last and not any(x[0] - 0.3 <= w[0] < last[0] and same_word(w[2], L[0]) for w in WK):
            nw = next((w for w in WK if w[0] > last[0] + 0.05), None)
            t = round(max(last[0] + 0.3, min(last[1], nw[0] - 0.5 if nw else last[1])), 2)
            if nw and nw[0] - x[0] >= 1.5 and x[0] + 0.3 < t < nx - 1.0:   # сам рядок співають щонайменше за 1,5 с після мітки
                out.append(f'{mm(x[0])} → {mm(t)} (доспівують попередній)'); move(x, t); continue
    # промовили перші слова частини — і заспівали
    for x in ln:
        L = keys(x[1], x[2])
        if x[2] != 0 or len(L) < 3 or any(L[i:i + 2] == L[:2] for i in range(1, len(L) - 1)): continue
        hits = [q for q, w in enumerate(WK) if x[0] - 1.0 <= w[0] < x[0] + 5.0 and same_word(w[2], L[0]) and q + 1 < len(WK) and same_word(WK[q + 1][2], L[1])]
        if len(hits) < 2: continue
        a, b = hits[0], hits[1]
        if not (WK[a][0] < x[0] + 1.5 and 1.0 < WK[b][0] - WK[a][0] <= 4.0 and b - a <= 4): continue
        if WK[b][0] - WK[b - 1][1] < 0.8: continue   # між ними — пауза (промовили, а потім заспівали)
        t = round(WK[b][0] - 0.5, 2)
        out.append(f'{mm(x[0])} → {mm(t)} (спершу промовили)'); move(x, t)
    # голос після останнього почутого рядка частини — наступний її рядок, а не порожня частина
    vox = VOX.get('now') or {}
    env, off = vox.get('env') or [], float(vox.get('off') or 0)
    lvl = lambda a, b: (lambda v: sum(v) / len(v) if v else 0.0)(env[max(0, int((a - off) / ENV_HOP)):max(0, int((b - off) / ENV_HOP))])
    em = None
    try:
        import falign
        em = falign.cached(VOX.get('rd')) if VOX.get('rd') and env else None
    except Exception: em = None
    def fa_p(lines, a, b):
        try: r = falign.align(None, lines, a - off, b - off, em)
        except Exception: return None
        ps = [x['p'] for x in r if x]
        return sum(ps) / len(ps) if ps else 0.0
    add = []
    if em is not None:
        m.sort(key=lambda y: (y[0], y[1] < 0))
        for i in range(1, len(m) - 1):
            si = m[i][1]
            if si < 0 or s[si][1] or (si < len(SL) and any(SL[si])): continue   # порожня частина
            pv = m[i - 1][1]
            if pv < 0 or pv >= len(SL) or len(SL[pv]) < 2: continue
            mine = [x for x in ln if x[1] == pv and m[i - 1][0] - 0.05 <= x[0] < m[i][0]]
            if not mine: continue
            li = max(x[2] for x in mine) + 1
            if li >= len(SL[pv]) or vocalise(SL[pv][li]): continue
            t0, base = m[i][0], lvl(m[i][0] - 10, m[i][0])
            if base <= 0: continue
            e = t0
            while e < m[i + 1][0] - 1.0 and lvl(e, e + 0.5) >= 0.45 * base: e += 0.25
            if e - t0 < 3.0: continue
            line = ' '.join(SL[pv][li])
            pt, po = fa_p([line], t0, e), fa_p(['О о о о о о'], t0, e)
            if pt is None or po is None or pt <= po: continue
            add.append([round(t0, 2), pv, li])
            if trust is not None: trust.append(add[-1])
            out.append(f'{mm(t0)} рядок {pv}.{li} — голос до {mm(e)} ({pt:.2f} > {po:.2f}), {s[si][0]} з {mm(e + 0.3)}')
            m[i][0] = round(e + 0.3, 2)
    m.sort(key=lambda y: (y[0], y[1] < 0))
    # порожня частина (програш) коротша за 1,5 с перед частиною зі словами — екран лише блимає порожнім: геть
    blink = [i for i in range(1, len(m) - 1) if m[i][1] >= 0 and not (m[i][1] < len(SL) and any(SL[m[i][1]]))
             and m[i + 1][1] >= 0 and m[i + 1][0] - m[i][0] < 1.5]
    if blink:
        out.append('коротка порожня частина — геть: ' + ', '.join(mm(m[i][0]) for i in blink))
        m = [y for i, y in enumerate(m) if i not in blink]
    if out: log('   рядок — за словами, що звучать: ' + ', '.join(out))
    return m, sorted(ln + add)


def hold_and_end(m, ln, SL, W, log, mm):
    """"""
    vox = VOX.get('now') or {}
    segs = vox.get('segs') or []
    share = lambda a, b: sum(max(0.0, min(b, y) - max(a, x)) for x, y in segs) / max(0.1, b - a)
    starts = sorted(w[0] for w in W)
    lns = sorted(ln)
    twins = []
    for x in list(lns):
        si, li = x[1], x[2]
        if not (0 <= si < len(SL) and li + 1 < len(SL[si])): continue
        k1 = [wkey(w) for w in SL[si][li] if wkey(w)]
        if not k1 or k1 != [wkey(w) for w in SL[si][li + 1] if wkey(w)] or vocalise(SL[si][li]): continue
        pass_m = max((y for y in m if y[1] == si and y[0] <= x[0] + 0.05), key=lambda y: y[0], default=None)
        nx_of = lambda y: min((z[0] for z in lns if z[0] > y[0] + 0.05), default=1e9)
        bad = [y for y in lns if y[1] == si and y[2] == li + 1 and x[0] < y[0] < x[0] + 15 and nx_of(y) - y[0] < 1.0]   # впритул до наступного — не почуто
        if pass_m is None or any(y[1] == si and y[2] == li + 1 and x[0] < y[0] < x[0] + 15 and y not in bad for y in lns): continue
        for y in bad: lns.remove(y)
        prev = [y[0] for y in lns if y[1] == si and y[2] == li - 1 and pass_m[0] - 0.05 <= y[0] < x[0]]
        step = (x[0] - prev[-1]) if prev and 3 <= x[0] - prev[-1] <= 12 else 6.0
        t2 = round(x[0] + step, 2)
        nxt = min((y[0] for y in lns if y[0] > x[0] + 0.05), default=1e9)
        if t2 > nxt - 1.5 or share(x[0], t2 + 2) < 0.7: continue
        gone = [y for y in m if x[0] < y[0] < t2 + 1 and y[1] >= 0 and y[1] != si and not any(z[1] == y[1] and y[0] - 0.05 <= z[0] < nxt for z in lns)]
        for y in gone: m.remove(y)
        lns.append([t2, si, li + 1]); twins.append(f'{mm(t2)} {si}.{li + 1}' + (f' (прибрано {", ".join(mm(y[0]) for y in gone)})' if gone else ''))
    if twins: log('   повтор того самого рядка — з кроком попередніх: ' + ', '.join(twins)); lns.sort()
    # 1а. Рядок стоїть на 1,5–6 с пізніше чи раніше, ніж його цілком (усі слова по порядку) почули в записі, і там ще не стоїть інший рядок —
    # пізніше співу)
    WK = [(st, wkey(tx)) for st, e, tx in W if wkey(tx)]
    eq = lambda a, b: a == b or (len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4])
    def full_at(k, key):
        return k + len(key) <= len(WK) and all(eq(WK[k + q][1], key[q]) for q in range(len(key))) and WK[k + len(key) - 1][0] - WK[k][0] < 1.2 * len(key) + 2
    fixed = []
    for q, x in enumerate(lns):
        if not (0 <= x[1] < len(SL) and x[2] < len(SL[x[1]])): continue
        key = [wkey(w) for w in SL[x[1]][x[2]] if wkey(w)]
        if len(key) < 3 or vocalise(SL[x[1]][x[2]]): continue
        if any(full_at(k, key) for k, w in enumerate(WK) if x[0] - 0.2 <= w[0] <= x[0] + 1.5): continue   # уже на своєму місці
        prev_t = lns[q - 1][0] if q else -1e9
        # почуте цілком місце — до 6 с раніше чи пізніше, і там ще не стоїть інший рядок (той самий рефрен двічі: перше місце — вже за першим)
        same_prev = q > 0 and 0 <= lns[q - 1][1] < len(SL) and lns[q - 1][2] < len(SL[lns[q - 1][1]]) and [wkey(w) for w in SL[lns[q - 1][1]][lns[q - 1][2]] if wkey(w)] == key
        hs = [w[0] for k, w in enumerate(WK) if (x[0] - 6 <= w[0] <= x[0] - 1.5 or (same_prev and x[0] + 1.5 < w[0] <= x[0] + 6)) and w[0] - 0.5 > prev_t + 1.0 and full_at(k, key)
              and not any(y is not x and w[0] - 1.5 <= y[0] <= w[0] + 0.3 for y in lns)]
        nxt_t = lns[q + 1][0] if q + 1 < len(lns) else 1e9
        hs = [h for h in hs if h - 0.5 < nxt_t - 1.0]
        if not hs: continue
        h = min(hs, key=lambda h: abs(h - x[0]))
        t2 = round(h - 0.5, 2)
        fixed.append(f'{mm(x[0])} → {mm(t2)}')
        for y in m:
            if y[1] == x[1] and abs(y[0] - x[0]) < 0.05: y[0] = t2
        x[0] = t2
    if fixed: log('   рядок — туди, де його почули цілком: ' + ', '.join(fixed))
    lns.sort()
    # 1б. Перший рядок частини після паузи в співі (≥ 1 с тиші перед ним) — за 0,5 с до співу, не раніше: на екрані ще має бути
    late = []
    for x in lns:
        if not any(y[1] == x[1] and abs(y[0] - x[0]) < 0.05 for y in m): continue
        if x[1] < len(SL) and x[2] < len(SL[x[1]]) and vocalise(SL[x[1]][x[2]]): continue
        h = next((w for w in starts if x[0] <= w <= x[0] + 2.5), None)
        if h is not None and h - 0.5 > x[0] + 0.3 and share(x[0], h - 0.3) <= 0.2: t2 = h - 0.5
        else:
            # Слів не розпізнано, а голос вступає після паузи (≥ 1 с тиші) біля рядка — за 0,7 с до вступу голосу: тихий початок вокал
            on = next((a for a, b in segs if x[0] - 1.5 <= a <= x[0] + 2.5 and share(a - 1.0, a) <= 0.1), None)
            if on is None or abs(on - 0.7 - x[0]) < 0.3: continue
            t2 = on - 0.7
        if lns and any(y[0] < x[0] and y[0] > t2 - 0.5 for y in lns): continue   # не наїжджати на попередній рядок
        late.append((mm(x[0]), mm(t2)))
        for y in m:
            if y[1] == x[1] and abs(y[0] - x[0]) < 0.05: y[0] = round(t2, 2)
        x[0] = round(t2, 2)
    if late: log('   початок частини після паузи — перед самим співом: ' + ', '.join(f'{a} → {b}' for a, b in late))
    # 2. Після останнього рядка спів закінчився, пауза ≥ 2,5 с, а далі говорять (слова не з пісні) — кінець через 1,5 с після співу
    if m and m[-1][1] < 0 and lns:
        # останній спів — і за мітками частин зі словами: рядки пізніших проходів додають кроки після цього, і за самими рядками
        lt = max([x[0] for x in lns] + [y[0] for y in m if 0 <= y[1] < len(SL) and any(SL[y[1]])])
        after = [(x, y) for x, y in segs if y > lt]
        for k in range(len(after) - 1):
            e1, nx = after[k][1], after[k + 1][0]
            if nx - e1 >= 2.5 and e1 + 1.5 < m[-1][0] - 1:
                log(f'   кінець — де закінчився спів (далі пауза й промова): {mm(m[-1][0])} → {mm(e1 + 1.5)}')
                m[-1][0] = round(e1 + 1.5, 2)
                m[:] = [y for y in m[:-1] if not (y[0] > m[-1][0] - 2 and not (0 <= y[1] < len(SL) and any(SL[y[1]])))] + [m[-1]]
                break
    return m, lns


def sung_extra(m, ln, s, SL, W, n, log, mm):
    """Частини тексту, які проспівали в порожній частині чи після кінця розмітки (див. виклик у refine)."""
    from difflib import SequenceMatcher
    same = lambda a, b: a == b or (len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4]) or (len(a) >= 8 and len(b) >= 8 and SequenceMatcher(None, a, b).ratio() >= 0.6)
    WK = [(st, e, wkey(tx)) for st, e, tx in W if wkey(tx)]
    lyr = [si for si in range(min(len(s), len(SL))) if s[si][1] and SL[si] and any(SL[si]) and not all(vocalise(x) for x in SL[si] if x)]
    used = {x[1] for x in m}
    vox = VOX.get('now') or {}
    bar = float(vox.get('bar') or 2.0)
    def sung_share(a, b):   # частка часу [a, b], коли звучить голос (відрізки співу вокалу запису, час треку)
        segs = vox.get('segs') or []
        return sum(max(0.0, min(b, y) - max(a, x)) for x, y in segs) / max(0.1, b - a)
    def rep_like(si):
        ks = [wkey(w) for line in SL[si] for w in line if wkey(w)]
        return bool(ks) and all(re.fullmatch(r'(\w{1,4}?)\1{2,}\w{0,4}', k) or vocalise([k]) for k in ks)
    def line_at(i, line):
        """Рядок, що починається зі слова i: (кінець, наступне слово) або None — ≥ 80% слів рядка по порядку, без великих пропусків."""
        ks = [wkey(w) for w in line if wkey(w)]
        if not ks or not same(WK[i][2], ks[0]): return None
        j, hit = i, 0
        for k in ks:
            for q in range(j, min(j + 3, len(WK))):
                if same(WK[q][2], k): hit += 1; j = q + 1; break
        return (WK[j - 1][1], j) if hit >= max(1, round(0.8 * len(ks))) and j > i else None
    def part_at(i, si):
        t0, j, end = WK[i][0], i, None
        for line in SL[si]:
            if not line: continue
            r = line_at(j, line) if j < len(WK) else None
            if not r: return None
            end, j = r
        return t0, end, j
    spans = []
    for i in range(len(m)):
        si = m[i][1]
        if si < 0 and i == len(m) - 1: spans.append((i, m[i][0], m[i][0] + 40))
        elif si >= 0 and i + 1 < len(m) and not (s[si][1] and si < len(SL) and SL[si]): spans.append((i, m[i][0], m[i + 1][0]))
    add_m, add_ln, end_to = [], [], None
    for i, a, b in spans:
        tail = m[i][1] < 0
        # слова, що вже належать рядкам перед цим місцем, не беремо: від останнього рядка розмітки
        a0 = max([a - 6] + [t for t, *_ in ln if t < a])
        # де закінчились слова останнього рядка перед цим місцем — після цього вже новий спів (тег міг початись трохи раніше мітки)
        prev = max((x for x in ln if x[0] < a), default=None)
        lim = a - 0.5
        if prev and prev[1] < len(SL) and prev[2] < len(SL[prev[1]]):
            for q, w in enumerate(WK):
                if abs(w[0] - (prev[0] + 0.5)) <= 1.5 and (r := line_at(q, SL[prev[1]][prev[2]])): lim = min(lim, r[0] - 0.1); break
        k = next((q for q, w in enumerate(WK) if w[0] >= a0), None)
        got, last = [], None
        while k is not None and k < len(WK) and WK[k][0] < b:
            if last is not None and WK[k][0] - last > 6: break
            # спершу — частини, яких ще немає в розмітці (тег, кінцівка), далі — решта
            hit = next(((si, r) for si in sorted(lyr, key=lambda x: x in used) if (r := part_at(k, si))), None)
            if not hit: k += 1; continue
            si, (t0, t1, k2) = hit
            lead = 2.5 if rep_like(si) else 0.5
            if t0 >= lim and not any(x[1] == si and abs(x[0] - (t0 - lead)) < 1.5 for x in add_m): got.append((max(t0 - lead, lim, a if not got else 0), si, t1))   # раніше — це ще попередня частина (останній рядок приспіву)
            last, k = t1, k2
        if not got:
            # Слів не почули, а голос у порожній частині (програш, вступ) звучить ≥ 60% часу і пісня має розспів, який співали деінде, — це
            voc = sorted(x for x in used | {y[1] for y in add_m} if 0 <= x < len(SL) and SL[x] and rep_like(x))   # і розспів, знайдений щойно вище
            nm = (s[m[i][1]][0] or '').lower() if not tail else ''
            if voc and not tail and b - a >= 4 and re.search(r'interlude|intro|instrumental|програш|вступ|інструментал', nm) and sung_share(a, b) >= 0.6:
                t0 = round(next((max(a, x) for x, y in (vox.get('segs') or []) if y > a + 0.5 and x < b), a), 2)
                if t0 - a > 3: add_m.append([round(a, 2), m[i][1]])
                add_m.append([t0, voc[0]]); add_ln.append([t0, voc[0], 0]); m[i][0] = -1
                log(f'   у порожній частині {mm(a)} {s[m[i][1]][0]} звучить голос — розспів {s[voc[0]][0]} з {mm(t0)}')
            continue
        # Розспів, а перед ним у цій порожній частині голос звучить майже весь час, — розспів почали ще там, просто розпізнавання не почуло
        ext = rep_like(got[0][1]) and got[0][0] - a > 3 and sung_share(a, got[0][0]) >= 0.7 and not tail
        if ext: got[0] = (a, got[0][1], got[0][2])
        if tail and got[-1][2] < a + 1:
            if got[-1][2] + 1 > (end_to or 0) and add_m: end_to = round(got[-1][2] + 1.0, 2)
            continue
        for t0, si, t1 in got:
            add_m.append([round(t0, 2), si])
            # рядки — за першим словом кожного рядка
            j = next((q for q, w in enumerate(WK) if w[0] >= t0 + 0.4), None)
            for li, line in enumerate(x for x in SL[si] if x):
                while j is not None and j < len(WK) and not line_at(j, line): j += 1
                if j is None or j >= len(WK) or WK[j][0] > t1: break
                add_ln.append([round(t0 if ext and li == 0 and t0 == got[0][0] else max(WK[j][0] - (2.5 if rep_like(si) else 0.5), t0), 2), si, li])
                j += 1
        names = ', '.join(s[g[1]][0] for g in got)
        if tail:
            end_to = round(got[-1][2] + 1.0, 2)
            log(f'   доспівали після кінця розмітки {mm(a)}: {names} — кінець {mm(end_to)}')
        else:
            if b - got[-1][2] > 3:
                t3 = round(got[-1][2] + 0.3, 2)
                # далі в цій порожній частині голос звучить майже весь час, а співали розспів — це ще один його прохід (слів розпізнавання
                if rep_like(got[-1][1]) and sung_share(t3, b) >= 0.7:
                    add_m.append([t3, got[-1][1]]); add_ln.append([t3, got[-1][1], 0])
                    log(f'   {mm(t3)}: голос звучить і далі — ще один прохід розспіву')
                else: add_m.append([t3, m[i][1]])
            if got[0][0] - a > 3 and not ext: add_m.append([round(a, 2), m[i][1]])   # до співу — та сама порожня частина (програш, вступ)
            if got[-1][2] + 0.5 > b and i + 1 == len(m) - 1: end_to = round(got[-1][2] + 1.0, 2)   # доспівали за кінець треку
            log(f'   у порожній частині {mm(a)} {s[m[i][1]][0]} співають частину тексту: {names}')
            m[i][0] = -1   # саму порожню частину замінили (решту після співу — додали вище)
    if not add_m: return m, ln, n
    m = [x for x in m if x[0] >= 0]
    if end_to: m = [x for x in m if x[1] >= 0] + [[end_to, -1]]
    m = sorted(m + add_m, key=lambda x: (x[0], x[1] < 0))
    if m[-1][1] >= 0: m.append([round(max(x[0] for x in m) + 2, 2), -1])
    ln = sorted([x for x in ln] + add_ln)
    return m, ln, len(ln)



def order_passes(m, ln, s, SL, song, log, mm):
    """"""
    r = at.d1(f"SELECT json_extract(meta, '$.order') o FROM resources WHERE id = {int(song['id'])}")
    o = (r[0]['o'] if r else '') or ''
    if not o.strip(): return m, ln
    norm = lambda n: re.sub(r'\s*\(\s*[×xх]\s*\d+\s*\)\s*$', '', str(n)).strip().lower()
    idx = {}
    for i, x in enumerate(s): idx.setdefault(norm(x[0]), i)
    seq = []
    for x in o.split(','):
        mt_ = re.match(r'^(.*?)\s*[×xх]\s*(\d+)\s*$', x.strip())
        nm, k = (mt_.group(1), int(mt_.group(2))) if mt_ else (x.strip(), 1)
        if norm(nm) in idx: seq += [idx[norm(nm)]] * min(k, 8)
    marks = [k for k, (a, si) in enumerate(m) if si >= 0]
    A, B = [m[k][1] for k in marks], seq
    if not A or not B: return m, ln
    L = [[0] * (len(B) + 1) for _ in range(len(A) + 1)]
    for i in range(len(A) - 1, -1, -1):
        for j in range(len(B) - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if A[i] == B[j] else max(L[i + 1][j], L[i][j + 1])
    pair, i, j = {}, 0, 0
    while i < len(A) and j < len(B):
        if A[i] == B[j]: pair[i] = j; i += 1; j += 1
        elif L[i + 1][j] >= L[i][j + 1]: i += 1
        else: j += 1
    words = lambda si: si < len(SL) and bool(SL[si])
    end = lambda k: m[k + 1][0] if k + 1 < len(m) else m[k][0]
    def passes(si):   # тривалості знайдених проходів частини
        return [end(marks[i]) - m[marks[i]][0] for i in pair if A[i] == si]
    out, add, done = [list(x) for x in m], [], []
    i = 0
    while i < len(A):
        if i in pair: i += 1; continue
        e = i
        while e < len(A) and e not in pair: e += 1
        j0 = pair[i - 1] + 1 if i > 0 else 0
        j1 = pair[e] if e < len(A) else len(B)
        if j1 - j0 == e - i:
            for q in range(e - i):
                k, want = marks[i + q], B[j0 + q]
                a, b, si = m[k][0], end(k), m[k][1]
                if words(si) or not words(want): continue
                if any(a - 0.3 <= x[0] < b and x[1] == si for x in ln): continue
                ds = passes(want)
                if not ds: continue
                med = sorted(ds)[len(ds) // 2]
                if not (0.6 * med <= b - a <= 1.6 * med): continue
                out[k][1] = want
                # рядки — як у найближчому попередньому проході цієї частини
                prev = [marks[p] for p in range(i + q) if m[marks[p]][1] == want]
                if prev:
                    pk = prev[-1]; pa, pb = m[pk][0], end(pk)
                    for x in ln:
                        if x[1] == want and pa - 0.3 <= x[0] < pb and x[0] - pa + a < b - 0.5: add.append([round(x[0] - pa + a, 2), want, x[2]])
                done.append(f'{mm(a)} {s[si][0]} → {s[want][0]}')
        i = e
    if not done: return m, ln
    log('   проходи зі структури пісні: ' + ', '.join(done))
    return out, sorted(ln + add)

def order_gaps(m, W, SL, names, song):
    """"""
    r = at.d1(f"SELECT json_extract(meta, '$.order') o, json_extract(meta, '$.hand') h FROM resources WHERE id = {int(song['id'])}")[0]
    if not r['h'] or not r['o']: return m
    norm = lambda n: re.sub(r'\s*[×xх]\s*\d+\s*$', '', str(n)).strip().lower()
    idx = {}
    for i, n in enumerate(names): idx.setdefault(norm(n), i)
    seq = [idx.get(norm(x)) for x in r['o'].split(',')]
    seq = [x for x in seq if x is not None]
    words = lambda i: i < len(SL) and bool(SL[i])
    between, prev, gap = [], None, None   # частини зі словами в порядку й порожня між ними
    for x in seq:
        if not words(x): gap = x; continue
        if x == prev and gap is None: continue
        between.append((x, gap)); prev, gap = x, None
    rec = [k for k, (a, si) in enumerate(m) if si >= 0 and words(si)]
    if [m[k][1] for k in rec] != [x for x, _ in between]: return m
    add = []
    for (k0, k1), (_, g) in zip(zip(rec, rec[1:]), between[1:]):
        if g is None or k1 != k0 + 1: continue   # порожня частина там уже є
        e = max((x[1] for x in W if m[k0][0] <= x[0] < m[k1][0] - 0.5), default=None)
        if e is not None and m[k1][0] - e >= 2.5: add.append([round(e + 0.3, 2), g])
    if add: log('   порожні частини з порядку пісні: ' + ', '.join(f'{int(t // 60)}:{t % 60:04.1f} {names[g]}' for t, g in add))
    return sorted([*m, *add], key=lambda x: x[0])


def relabel(m, SL, W, s):
    """"""
    same = lambda a, b: a[:3] == b[:3] or (len(a) > 4 and len(b) > 4 and a[:5] == b[:5])
    voc = {}
    for si in range(min(len(s), len(SL))):
        ks = [wkey(w) for line in SL[si] for w in line if wkey(w)]
        if s[si][1] and ks and not all(vocalise(line) for line in SL[si] if line): voc[si] = ks
    def score(seg, ks):
        p = sum(any(same(w, k) for k in ks) for w in seg) / len(seg)
        uk = list(dict.fromkeys(ks))
        r = sum(any(same(w, k) for w in seg) for k in uk) / len(uk)
        return 0.6 * p + 0.4 * r
    mm = lambda t: f'{int(t // 60)}:{t % 60:04.1f}'
    out, ch = [list(x) for x in m], []
    for i, (a, si) in enumerate(out[:-1]):
        if si not in voc: continue
        b = out[i + 1][0]
        seg = [wkey(x[2]) for x in W if a - 0.5 <= x[0] < b - 0.1 and wkey(x[2])]
        if len(seg) < 2: continue
        cur = score(seg, voc[si])
        best = max((k for k in voc if s[k][1] != s[si][1]), key=lambda k: (score(seg, voc[k]), -abs(k - si)), default=None)
        if best is None: continue
        sb = score(seg, voc[best])
        # відрізок помітно коротший, ніж ця частина триває в інших місцях (на весь приспів часу немає — співають лише вигук).
        if sum(any(same(w, k) for k in voc[si]) for w in seg) / len(seg) >= 0.6:
            oth = sorted(out[j + 1][0] - out[j][0] for j in range(len(out) - 1) if j != i and out[j][1] >= 0 and s[out[j][1]][1] == s[si][1] and m[j][1] == out[j][1])
            oth = [x for x in oth if x > 1.3 * (b - a)] or ([] if any(abs(x - (b - a)) <= 0.3 * (b - a) for x in oth) else oth)
            if not oth or (b - a) >= 0.7 * oth[len(oth) // 2]: continue
        if sb >= 0.75 and sb - cur >= 0.25:
            ch.append(f'{mm(a)} {s[si][0]} → {s[best][0]} ({cur:.0%} → {sb:.0%})'); out[i][1] = best
    if ch: log('   частина за словами запису (не та, що в Guide): ' + '; '.join(ch))
    return out


def retime(ln, W3, SL, cues, kinds, vox):
    """"""
    ln = sorted([list(x) for x in ln])
    mm = lambda t: f'{int(t // 60)}:{t % 60:04.1f}'
    # 0. Рядок почуто без перших слів — починається раніше на стільки, скільки ці слова тривають там, де рядок почуто цілком (REL['head'])
    hd, ch0 = REL.get('head') or {}, []
    for j, (t, si, li) in enumerate(ln):
        d = hd.get((round(t, 3), si, li))
        if d and (not j or t - d > ln[j - 1][0] + 0.5): ch0.append(f'{mm(t)} → {mm(t - d)}'); ln[j][0] = round(t - d, 2)
    if ch0: log(f'   рядок почуто без перших слів — раніше, як там, де почуто цілком: {", ".join(ch0)}')
    if not vox or not ln: return ln
    S = sorted(vox['segs'])
    words = [x for x in W3 if wkey(x[2])]
    lastw = lambda si, li: next((wkey(x) for x in reversed(SL[si][li]) if wkey(x)), '') if si < len(SL) and li < len(SL[si]) else ''
    ch = []
    for j, (t, si, li) in enumerate(ln):
        lo = ln[j - 1][0] + 1.0 if j else 0
        pw = [x for x in words if x[0] < t - 0.15]
        for a, b in S:
            if not (t - 4.5 <= a <= t - 0.8 and b >= t - 0.6 and a >= lo): continue
            if any(x[0] >= a - 0.3 or x[1] > a + 0.4 for x in pw[-3:]): continue   # у цьому голосі слова розпізнано — це не початок рядка
            if j and pw and pw[-1][2] and wkey(pw[-1][2])[:4] != lastw(ln[j - 1][1], ln[j - 1][2])[:4]: continue   # попередній рядок не доспівано — може, це його кінець
            ch.append(f'{mm(t)} → {mm(a)}'); ln[j][0] = round(a, 2); break
    if ch: log(f'   голос перед рядком (слів не розпізнано) — рядок раніше: {", ".join(ch)}')
    # Рядок — на вступ голосу: неперервний спів, що тягнеться до першого слова й почався після кінця попереднього слова.
    env, off = vox.get('env'), vox.get('off') or 0
    if env:
        lvl = lambda a, b: env[max(0, int((a - off) / ENV_HOP)):max(0, int((b - off) / ENV_HOP))]
        ch = []
        for j, (t, si, li) in enumerate(ln):
            if not j: continue
            w = next((x for x in words if t - 0.15 <= x[0] <= t + 1.0), None)
            pw = [x for x in words if w and x[0] < w[0]]
            if not w or not pw or not 0.5 <= w[0] - pw[-1][1] <= 3: continue
            loc = sorted(lvl(w[0] - 6, w[0] + 4))
            if len(loc) < 40: continue
            thr = 0.3 * loc[int(len(loc) * 0.75)]
            k = int((w[0] - off) / ENV_HOP)
            if k >= len(env) or min(env[k], env[min(k + 1, len(env) - 1)]) < thr: continue   # на самому слові тихо — слово стоїть не на співі
            while k > 0 and (env[k - 1] >= thr or (k > 1 and env[k - 2] >= thr)): k -= 1   # дірка в один крок — той самий спів
            a = k * ENV_HOP + off
            q = lvl(a - 0.25, a)
            if not q or max(q) >= thr: continue
            if not (0.45 <= w[0] - a <= 2.5 and a >= pw[-1][1] - 0.3): continue
            nt = round(max(a, ln[j - 1][0] + 0.5), 2)   # звичне випередження рядка додається далі, як і для слів
            if nt <= t - 0.3: ch.append(f'{mm(t)} → {mm(nt)}'); ln[j][0] = nt
        if ch: log(f'   голос вступив раніше за розпізнане слово — рядок на вступ голосу: {", ".join(ch)}')
    # 2. сітка тактів за підказками Guide
    cu = sorted(c['e'] for c in cues); bar = vox.get('bar')
    if len(cu) < 4 or not bar: return ln
    for _ in range(2):
        n = [round((c - cu[0]) / bar) for c in cu]
        sl = sorted((cu[j] - cu[i]) / (n[j] - n[i]) for i in range(len(cu)) for j in range(i + 1, len(cu)) if n[j] > n[i])
        if not sl: return ln
        bar = sl[len(sl) // 2]
    r0 = sorted(c - k * bar for c, k in zip(cu, n)); a0 = r0[len(r0) // 2]
    if sorted(abs(c - a0 - k * bar) for c, k in zip(cu, n))[len(cu) // 2] > 0.3: return ln   # підказки не на рівній сітці (темп плаває)
    grid = lambda c: a0 + round((c - a0) / bar) * bar
    fam = lambda k: FAM.get(k, k)
    passes = []
    for j, (t, si, li) in enumerate(ln):
        if passes and ln[passes[-1][-1]][1] == si and li > ln[passes[-1][-1]][2]: passes[-1].append(j)
        else: passes.append([j])
    E = {}
    for p in passes:
        t0, si = ln[p[0]][0], ln[p[0]][1]
        cs = [c['e'] for c in cues if fam(c['k']) == fam(kinds[si]) and t0 - 40 <= c['e'] <= t0 + 1]
        if not cs: continue
        A = grid(max(cs))
        for j in p:
            t = ln[j][0]
            E.setdefault((ln[j][1], ln[j][2]), []).append({'j': j, 'A': A, 'r': t - A, 'conf': any(abs(a - t) <= 0.45 for a, b in S)})
    med = lambda v: sorted(v)[len(v) // 2]
    new = {}
    for key, es in E.items():
        for e in es:
            if e['conf']: continue
            peers = [p for p in es if p is not e and abs(p['r'] - e['r']) <= 4.6]
            pc = [p['r'] for p in peers if p['conf']]
            rh, lim = None, 4.6
            if len(pc) >= 2 and max(pc) - min(pc) <= 0.7: rh = med(pc)
            elif len(peers) >= 3 and not pc:
                rs = sorted(p['r'] for p in peers)
                best = max(([x for x in rs if 0 <= x - y <= 0.6] for y in rs), key=len)
                if len(best) >= 3 and len(best) >= 0.7 * len(rs): rh, lim = med(best), 2.0
            if rh is None or not 0.5 < abs(e['r'] - rh) <= lim: continue
            j, nt = e['j'], e['A'] + rh
            if not any(a - 0.3 <= nt <= b - 0.3 for a, b in S): continue   # у цей момент не співають
            if (j and nt < ln[j - 1][0] + 0.5) or (j + 1 < len(ln) and nt > ln[j + 1][0] - 0.5): continue
            new[j] = round(nt, 2)
    if new: log(f'   як в інших повторах частини (сітка тактів {bar:.2f} с): ' + ', '.join(f'{mm(ln[j][0])} → {mm(t)}' for j, t in sorted(new.items())))
    for j, t in new.items(): ln[j][0] = t
    return sorted(ln)


def by_order(m, ln, SL, W3, end, names, song):
    """"""
    o = at.d1(f"SELECT json_extract(meta, '$.order') o FROM resources WHERE id = {int(song['id'])}")[0]['o'] or ''
    base = lambda n: re.sub(r'\s*\(.*$', '', str(n)).strip().lower()
    idx = {}
    for i, n in enumerate(names): idx.setdefault(base(n), i)
    seq = []
    for part in o.split(','):
        mm = re.match(r'\s*(.*?)\s*(?:[×xх]\s*(\d+))?\s*$', part)
        i = idx.get(base(mm.group(1)))
        if i is not None and i < len(SL) and SL[i]: seq += [i] * int(mm.group(2) or 1)
    sung = [i for i, (a, si) in enumerate(m) if 0 <= si < len(SL) and SL[si]]
    if not seq: return m, ln
    if len(sung) != len(seq):
        one = [x for k, x in enumerate(seq) if not k or x != seq[k - 1]]
        if len(one) == len(sung): seq = one
    if len(sung) != len(seq):
        log(f'   порядок оригіналу: частин зі словами {len(seq)}, у записі {len(sung)} — лишаємо як у записі'); return m, ln
    m, ch = [list(x) for x in m], []
    for i, sj in zip(sung, seq):
        si = m[i][1]
        if si == sj: continue
        k1, k2 = [wkey(w) for w in SL[si][0] if wkey(w)], [wkey(w) for w in SL[sj][0] if wkey(w)]
        n = min(len(k1), len(k2), 3)
        if n and k1[:n] == k2[:n]: m[i][1] = sj; ch.append(f'{names[si]} → {names[sj]}')
    if not ch: return m, ln
    log(f'   за порядком оригіналу: {", ".join(ch)}')
    return relocate(m, SL, W3, end, names)


def vocalise(words):
    """"""
    ks = [k for w in words if (k := wkey(w)) and not k.isdigit()]
    return bool(ks) and all(re.fullmatch(r'[аоуеіиaoeiu]+|м+|ла+|на+', k) for k in ks)


def join_syl(segs):
    """"""
    out = []
    for x in segs:
        for w in x.get('w') or []:
            t, e, tx = w[0], w[1], str(w[2])
            if out and t - out[-1][1] <= 0.55 and (re.match(r'\s*[-–‑]', tx) or re.search(r'[-–‑]\s*$', out[-1][2])):
                out[-1] = [out[-1][0], e, out[-1][2].rstrip() + tx.strip()]
            else: out.append([t, e, tx])
    return out


def wkey(w):
    k = re.sub(r'[^\w]', '', str(w).lower().replace('’', '').replace("'", '')).replace('_', '')
    return k.translate(str.maketrans('иїйєы', 'ііііі'.replace('ііііі', 'іііеі')))


def stem(k):
    """"""
    return re.sub(r'[аеіоуяюєї]+$', '', k) if len(k) > 4 else k


def same_word(a, b):
    """"""
    from difflib import SequenceMatcher
    return a[:3] == b[:3] or SequenceMatcher(None, stem(a), stem(b)).ratio() >= 0.55


def song_lines(body):
    """Слова кожного рядка кожної частини (lines.mjs — та сама нумерація, що в assemble.mjs і караоке)."""
    import subprocess, tempfile
    f = tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False); f.write(body); f.close()
    try: return json.loads(subprocess.run(['node', os.path.join(HERE, 'lines.mjs'), f.name], capture_output=True, text=True, check=True).stdout)
    finally: os.unlink(f.name)


def unheard(shown, t_s, W):
    """Рядок на екрані раніше за розпізнане слово, бо співати почали раніше, ніж розпізнано (retime): у проміжку інших слів немає, а голос є."""
    vox = VOX.get('now')
    if not vox or any(shown + 1.0 <= x[0] <= t_s - 0.2 for x in W): return False
    a0, b0 = shown + 1.5, t_s
    return sum(max(0, min(b, b0) - max(a, a0)) for a, b in vox['segs']) >= 0.6 * (b0 - a0)


def audit(cur, W, body, dur):
    """"""
    SL = song_lines(body)
    if len(SL) != len(cur['s']):
        REL['az'] = {'st': 'text'}
        return f'текст пісні змінився з часу розмітки ({len(SL)} частин у тексті, {len(cur["s"])} у розмітці)'
    end = next((a for a, si in cur['m'] if si == -1), dur)
    relocate([list(x) for x in cur['m']], SL, sorted(W), end, [x[0] for x in cur['s']])
    ln = cur.get('ln') or []
    pct = REL['found'] / max(1, REL['want'])
    late, early, miss = [], [], []
    prints = [x[1] for x in cur['s']]
    if not ln:   # рядки без свого часу: на екрані вся частина — перевіряємо, що в момент співу рядка ввімкнена саме вона
        for t_s, si, li in REL['sung']:
            pg = part_at(cur['m'], t_s - 0.85)   # part_at бере мітку до t + 1 с; тут допуск 0,15 с
            if pg is None or pg < 0 or prints[pg] != prints[si]: late.append(f'{int(t_s // 60)}:{t_s % 60:04.1f}')
    for t_s, si, li in (REL['sung'] if ln else []):
        shown = [x[0] for x in ln if x[1] == si and x[2] == li and t_s - 6 <= x[0] <= t_s + 3]
        at_ = f'{int(t_s // 60)}:{t_s % 60:04.1f}'
        if not shown: miss.append(at_); continue
        d = t_s - min(shown, key=lambda x: abs(x - t_s + 0.5))
        if d < -0.15: late.append(f'{at_} ({-d:.1f} с)')
        elif d > 2.5 and not unheard(t_s - d, t_s, W): early.append(f'{at_} ({d:.1f} с)')
    cov = REL.get('used', 0) / max(1, REL.get('words', 0))
    log(f'   частини розмітки: знайдено {REL["found"]} з {REL["want"]} рядків ({pct:.0%}) · у рядки лягло {cov:.0%} проспіваних слів')
    if not ln: log(f'   рядків зі своїм часом немає (на екрані — частина цілком): частина не та в момент співу — {len(late)}{" — " + ", ".join(late[:8]) if late else ""}')
    else: log(f'   слова: запізно {len(late)}{" — " + ", ".join(late[:8]) if late else ""} · зарано {len(early)}{" — " + ", ".join(early[:8]) if early else ""} · рядка немає на екрані {len(miss)}{" — " + ", ".join(miss[:8]) if miss else ""}')
    n = max(1, len(REL['sung'])); few = max(1, 0.05 * n)
    bad = []
    if ln and late: bad.append(f'запізно {len(late)}')
    if not ln and len(late) > few: bad.append(f'частина не та в момент співу: {len(late)}')
    if len(early) > max(1, 0.1 * n): bad.append(f'зарано {len(early)}')
    if len(miss) > few: bad.append(f'немає на екрані {len(miss)}')
    if cov < 0.6: bad.append(f'співали те, чого немає в розмітці (у неї лягло {cov:.0%} слів)')
    iss = []
    if late: iss.append((f'запізно {len(late)}: ' if ln else f'не та частина на екрані в {len(late)} місцях: ') + ', '.join(late[:6]))
    if len(early) > max(1, 0.1 * n): iss.append(f'зарано {len(early)}: ' + ', '.join(early[:6]))
    if len(miss) > few: iss.append(f'співають, а на екрані немає — {len(miss)}: ' + ', '.join(miss[:6]))
    if cov < 0.6: iss.append(f'співали те, чого немає в розмітці (у неї лягло {cov:.0%} слів)')
    REL['az'] = {'st': 'check' if bad else 'good' if pct >= 0.8 else 'part', 'found': REL['found'], 'want': REL['want'], 'cov': round(cov, 2), **({'issues': iss} if bad else {})}
    if bad: return 'ПЕРЕВІРИТИ: ' + ', '.join(bad)
    REL['note'] = '' if pct >= 0.8 else f' там, де перевірено; {REL["want"] - REL["found"]} з {REL["want"]} рядків на записі не розпізнано'
    return None


def relocate(m, lines, W, end, names, ln0=None):
    """"""
    ws = []
    for st, e, tx in W:
        if ws and str(tx)[:1] in "'’" : ws[-1] = (ws[-1][0], e, ws[-1][2] + wkey(tx))
        elif wkey(tx): ws.append((st, e, wkey(tx)))
    same = lambda a, b: a[:3] == b[:3] or (len(a) > 4 and len(b) > 4 and a[:5] == b[:5])
    def score(k, key):   # найдовший спільний ланцюжок слів рядка й запису (розпізнавання пропускає, зливає, перекручує слова)
        n = len(key) + 3
        seg = [x[2] for x in ws[k:k + n]]
        D = [[0] * (len(seg) + 1) for _ in range(len(key) + 1)]
        for a in range(len(key)):
            for b in range(len(seg)):
                D[a + 1][b + 1] = D[a][b] + 1 if same(seg[b], key[a]) else max(D[a][b + 1], D[a + 1][b])
        last = min(b for b in range(len(seg) + 1) if D[len(key)][b] == D[len(key)][len(seg)])
        return D[len(key)][len(seg)] / len(key), k + last
    def ok(k, key):
        sc, j2 = score(k, key)
        ins = (j2 - k) - round(sc * len(key))
        return ((same(ws[k][2], key[0]) and sc >= (1 if len(key) <= 2 and len(key[0]) <= 2 else 0.5)) or sc >= 0.7) and ins <= max(1, len(key) // 2), sc, j2
    def find(key, k0, until):
        for k in range(k0, len(ws)):
            if ws[k][0] > until: return None
            good, sc, j2 = ok(k, key)
            if not good: continue
            # Збіглась лише частина рядка, а слова там летять швидко, як у мові (≥ 6 слів за 3 с), — це говорять після пісні, не співають
            if sc < 1 and sum(1 for x in ws[k:k + 10] if x[0] < ws[k][0] + 3) >= 6: continue
            for _ in range(len(key) + 3):   # не на слово (чи кілька) раніше: поки наступне місце збігається не гірше, а це слово — не перше рядка
                if same(ws[k][2], key[0]) or k + 1 >= len(ws): break
                g2, sc2, j22 = ok(k + 1, key)
                if not ((g2 or ws[k + 1][2] == key[0]) and sc2 >= sc): break
                k, sc, j2 = k + 1, sc2, j22
            if k + 1 < len(ws) and ws[k][2] == key[0] and ws[k + 1][2] == key[0]:
                g2, sc2, j22 = ok(k + 1, key)
                if g2 and sc2 >= sc: k, sc, j2 = k + 1, sc2, j22
            if ws[k][2] != key[0] and same(ws[k][2], key[0]):
                for d in (1, 2, 3):
                    if k + d < len(ws) and ws[k + d][2] == key[0]:
                        g2, sc2, j22 = ok(k + d, key)
                        if g2 and sc2 >= sc: k, sc, j2 = k + d, sc2, j22
                        break
            if not same(ws[k][2], key[0]) and len(key) > 1 and same(ws[k][2], key[1]):
                for _ in range(2):
                    if k - 1 >= k0 and ws[k][0] - ws[k - 1][0] < 1.6: k -= 1
                    else: break
            return k, j2
        return None
    same_part = lambda x, y: x == y or (0 <= x < len(lines) and 0 <= y < len(lines) and lines[x] and lines[x] == lines[y])
    m = [x for k, x in enumerate(m) if not (k and x[1] >= 0 and same_part(x[1], m[k - 1][1]) and x[0] - m[k - 1][0] < 3)]
    passes = [(i, a, si) for i, (a, si) in enumerate(m) if si >= 0 and si < len(lines) and lines[si]]
    ln, drop, cur, prev_end, prev_k = [], set(), 0, None, None
    info, guess, heard, mine = [], set(), {}, {}   # guess — рядки з часом зіставлення (не почуті словами): не свідчення, коли їх співали
    m = [list(x) for x in m]
    p = -1
    while p + 1 < len(passes):
        p += 1
        i, a, si = passes[p]
        if i in drop: continue
        kA = next((k for k in range(cur, len(ws)) if ws[k][0] >= a - 4), len(ws))
        def scan(until):
            k0, found, ends = kA, {}, {}
            for li, words in enumerate(lines[si]):
                key = [wkey(w) for w in words if wkey(w)]
                r = find(key, k0, until) if key else None
                if r is None: continue
                k, j2 = r
                # Такий самий рядок є далі в частині, а наступний рядок звучить раніше за знайдене місце — це місце того, дальшого
                kn = [wkey(w) for w in lines[si][li + 1] if wkey(w)] if li + 1 < len(lines[si]) else []
                if kn and kn != key and any([wkey(w) for w in l if wkey(w)] == key for l in lines[si][li + 2:]):
                    rn = find(kn, k0, ws[k][0] - 0.1)
                    if rn is not None: continue
                found[li] = (ws[k][0], k); ends[li] = j2; k0 = max(k + 1, j2 - 1)
            return found, ends, k0
        # рядки другої половини губились: 49% знайдених) чи це справжній повтор? Продовження — коли до мітки проспівано лише початок
        # частини, а одразу за нею йдуть наступні її рядки (а не знову перший)
        while not AUDIT and p + 1 < len(passes) and passes[p + 1][2] == si:
            j, b, _ = passes[p + 1]
            f2, _, _ = scan((passes[p + 2][1] if p + 2 < len(passes) else end) + 2)
            pre = [li for li in f2 if f2[li][0] <= b - 0.5]; tail = [li for li in f2 if f2[li][0] > b - 0.5]
            key0 = [wkey(w) for w in lines[si][0] if wkey(w)]
            kb = next((k for k in range(len(ws)) if ws[k][0] >= b - 0.5), len(ws))
            if not (pre and tail and min(tail) > max(pre) and f2[min(tail)][0] < b + 8 and (not key0 or find(key0, kb, f2[min(tail)][0] - 0.1) is None)): break
            if [wkey(w) for w in lines[si][min(tail)] if wkey(w)] == key0: break
            drop.add(j); passes.pop(p + 1)
        nxt2 = passes[p + 2][1] if p + 2 < len(passes) else end
        if p + 1 < len(passes) and passes[p + 1][2] == si: nxt2 = passes[p + 1][1] + 1   # повтор тієї самої частини — не шукаємо в ньому
        nxt1 = passes[p + 1][1] if p + 1 < len(passes) else end
        found, ends, k0 = scan(nxt2 + 2)
        if os.environ.get("RDBG"): log(f"   DBG {a:.1f} {si} nxt1={nxt1:.1f} nxt2={nxt2:.1f} next={passes[p + 1][1:] if p + 1 < len(passes) else None} {[(li, round(t, 1)) for li, (t, _) in sorted(found.items())]}")
        nxt1 = passes[p + 1][1] if p + 1 < len(passes) else end
        if len(found) >= 2 and len(lines[si]) >= 2 and not AUDIT:   # перевірка: мітки вже остаточні — нічого не додаємо й не прибираємо
            key0 = [wkey(w) for w in lines[si][0] if wkey(w)]
            r = find(key0, k0, nxt1 - 3) if key0 else None
            # …і лише до наступної частини: пошук міг дійти до слова за межею, а там уже інша частина з тими самими першими словами
            if r and ws[r[0]][0] > nxt1 - 3: r = None
            if r and ws[r[0]][0] > max(t for t, _ in found.values()) + 2 and not any(sx == si and abs(ax - ws[r[0]][0]) < 3 for _, ax, sx in passes[p + 1:]):
                m.append([ws[r[0]][0], si]); passes.insert(p + 1, (len(m) - 1, ws[r[0]][0], si))
                for li in [li for li in found if found[li][0] >= ws[r[0]][0]]: found.pop(li)
        if p + 1 < len(passes):
            j, b, sj = passes[p + 1]
            tail = [li for li in found if found[li][0] > b - 0.5]
            texts = lambda x: [' '.join(map(wkey, l)) for l in lines[x]]
            if tail and not AUDIT and all(t in texts(si) for t in texts(sj)): drop.add(j)
            elif tail:
                # Наступна частина насправді починається пізніше (її перший рядок чути після цих рядків) — рядки наші
                keyn = [wkey(w) for w in lines[sj][0] if wkey(w)]
                keep = [li for li in found if li not in tail]
                rn = find(keyn, (max(found[li][1] for li in keep) + 1) if keep else k0, nxt2 + 2) if keyn and not AUDIT else None
                real = ws[rn[0]][0] if rn else b
                for li in tail:
                    if found[li][0] > max(b, real) - 0.5 or real <= b: found.pop(li)
        if found and 0 not in found and prev_end is not None and prev_end < len(ws):
            if prev_k is not None:
                prev_end = next((i for i in range(prev_k + 1, prev_end) if ws[i][0] - ws[i - 1][1] > 3 and ws[i][0] - ws[i - 1][0] > 4), prev_end)
            t0 = ws[prev_end][0]
            if a - 4 <= t0 < min(t for t, _ in found.values()): found[0] = (t0, prev_end)
        # губив три рядки з чотирьох і переїжджав на 20 с пізніше — на четвертий рядок; на вступі співали, а слів не було)
        heard[i] = bool(found)   # почули за словами хоч рядок (до рядків з часом зіставлення)
        for t, s0, li in (ln0 or []):
            if s0 != si or li in found or not (a - 4 <= t < nxt1): continue
            before = [found[x][0] for x in found if x < li]; after = [found[x][0] for x in found if x > li]
            if (not before or max(before) < t - 0.5) and (not after or t < min(after) - 0.5):
                found[li] = (t, next((k for k in range(len(ws)) if ws[k][0] >= t - 0.3), len(ws) - 1)); guess.add((round(t, 3), si, li))
        if found:
            lk = max(found, key=lambda li: found[li][1])
            cur = max(found[lk][1] + 1, ends.get(lk) or 0)
        prev_end = ends.get(max(found), None) if found else None
        prev_k = found[max(found)][1] if found else None
        ln += [[t, si, li] for li, (t, _) in found.items()]; mine[i] = [(t, si, li) for li, (t, _) in found.items()]
        info += [(t, si, li, kk) for li, (t, kk) in found.items()]
    offs, part = {}, []
    for t, si, li, k in info:
        key = tuple(wkey(w) for w in lines[si][li] if wkey(w))
        if len(key) < 2 or k >= len(ws): continue
        if same(ws[k][2], key[0]):
            pos = k
            for j in range(1, min(len(key), 4)):
                q = next((x for x in range(pos + 1, min(len(ws), pos + 4)) if same(ws[x][2], key[j])), None)
                if q is None: break
                offs.setdefault((key, j), []).append(ws[q][0] - t); pos = q
        else:
            j = next((j for j in range(1, min(len(key), 4)) if same(ws[k][2], key[j])), None)
            if j: part.append((t, si, li, key, j))
    # Останній прохід після частини без слів (кінцівка, програш), де за словами не почуто жодного рядка, — це вже не пісня
    if not AUDIT:
        live = [x for x in passes if x[0] not in drop]
        while len(live) > 1 and not heard.get(live[-1][0], True):
            i, a, si = live[-1]
            bare = [x for x in m if live[-2][1] < x[0] < a and not (0 <= x[1] < len(lines) and lines[x[1]])]
            # мітка за мить до кінця (< 3 с) — не чіпаємо: на екрані її майже не видно, а порядок частин (by_order) з нею зіставляється
            if not bare or a > end - 3: break
            drop.add(i); live.pop()
            for t, s0, li in mine.get(i, []):
                if [t, s0, li] in ln: ln.remove([t, s0, li])
            info = [x for x in info if (x[0], x[1], x[2]) not in mine.get(i, [])]
            log(f'   {int(a // 60)}:{a % 60:04.1f} {names[si]} — після частини без слів, жодного рядка не почуто: не пісня')
    REL['head'] = {}
    for t, si, li, key, j in part:
        v = sorted(offs.get((key, j)) or [])
        if v and 0.3 < v[len(v) // 2] < 6: REL['head'][(round(t, 3), si, li)] = v[len(v) // 2]
    REL['sung'] = sorted(ln)
    REL['heard'] = sorted(x for x in ln if (round(x[0], 3), x[1], x[2]) not in guess)
    REL['found'] = len(ln); REL['want'] = sum(len([l for l in lines[si] if not vocalise(l)]) for i, a, si in passes if i not in drop)
    REL['words'] = len([w for w in ws if w[0] <= end]); REL['used'] = sum(len(lines[si][li]) for _, si, li in ln)
    m2 = sorted(x for idx, x in enumerate(m) if idx not in drop)
    if drop: log(f'   частини-продовження прибрано: {", ".join(names[m[i][1]] for i in drop)}')
    return m2, sorted(ln)


def truth_marks(t, cur, sh, dur, prints):
    """Частини з запису служіння (що й у якому порядку співали). Guide (cur) — допомога: початок частини — його мітка поруч
    (з такту, а не з першого слова), а частини без слів (вступ, програш, модуляція), де в записі не співають, — з нього."""
    svc = [[max(0.0, sh(a)), si] for a, si in t['m'] if si >= 0 and -1.5 <= sh(a) <= dur]
    if not cur: return svc
    g = [[a, si] for a, si in cur['m'] if si >= 0]
    out = []
    gn = [x[0] for x in cur['s']]
    fam = lambda n: re.sub(r'\s*\d+$', '', re.sub(r'\s*\(.*', '', n or '').strip()).lower()
    lns = [[sh(x[0]), x[1], x[2]] for x in (t.get('ln') or [])]
    nlines = {}
    for _, si2, li in lns: nlines[si2] = max(nlines.get(si2, 0), li + 1)
    svc_end = [b for b, _ in svc[1:]] + [dur]
    for (a, si), b in zip(svc, svc_end):
        near = [x for x in g if a - 1.5 <= x[0] <= a + 0.5]   # Guide буває на такт раніше (до відліку) — далі не тягнемо
        other = [x for x in g if a - 3 <= x[0] <= a + 3 and fam(gn[x[1]]) != fam(gn[si] if si < len(gn) else '')]
        got = len({li for b0, si2, li in lns if si2 == si and a - 1 <= b0 < b})
        # зникав, і номери всіх частин зсувались на одну)
        if any(a - 3 <= x[0] <= a + 3 and x[1] == si for x in g): other = []
        if other and got * 2 < nlines.get(si, 1):
            x = min(other, key=lambda x: abs(x[0] - a)); out.append([x[0], x[1]]); continue
        out.append([min(near, key=lambda x: abs(x[0] - a))[0] if near else a, si])
    taken, sung = [a for a, _ in out], {si for _, si in svc}
    names = [x[0] for x in cur['s']]
    first = min(taken) if taken else dur
    for a, si in g:   # частини без слів з Guide (вступ до першого співу, програш), де запис не співає
        bare = not prints[si] or not names[si] or si not in sung or a < first - 4
        if bare and all(abs(a - x) > 4 for x in taken): out.append([a, si])
    out.sort()
    return [x for i, x in enumerate(out) if i == 0 or x[0] - out[i - 1][0] > 0.5]


def main():
    ids = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else []
    skip = {int(x) for x in sys.argv[sys.argv.index('--skip') + 1].split(',')} if '--skip' in sys.argv else set()   # підтверджені людиною
    at.ALL = True
    songs = at.candidates(need_video=False, ids=ids)
    if not ids and AUDIT:   # перевірка: усі пісні з розміткою рядків під треками і записом служіння чи репетиції
        have = {r['song_id'] for r in at.d1("SELECT DISTINCT song_id FROM tg_audio WHERE channel = 'drive' AND kind IN ('service', 'rehearsal') AND song_id IS NOT NULL")}
        songs = [s for s in songs if s['id'] in have]
    elif not ids:   # усі: є розмітка аналізатора під треками, рядків з запису ще немає, і є запис служіння чи репетиції
        have = {r['song_id'] for r in at.d1("SELECT DISTINCT song_id FROM tg_audio WHERE channel = 'drive' AND kind IN ('service', 'rehearsal') AND song_id IS NOT NULL")}
        songs = [s for s in songs if s['id'] in have]
        rows = {r['id']: json.loads(r['t'] or '{}') or {} for r in at.d1(f"SELECT id, json_extract(meta, '$.timing') t FROM resources WHERE id IN ({','.join(str(s['id']) for s in songs) or '0'})")}
        songs = [s for s in songs if any((rows.get(s['id'], {}).get(k) or {}).get('src') == 'analyzer' and (rows[s['id']][k] or {}).get('lines') != 'service' for k in s['keys'])]
    songs = [s for s in songs if s['id'] not in skip]
    if '--max' in sys.argv: songs = songs[:int(sys.argv[sys.argv.index('--max') + 1])]
    log(f'пісень із записами служінь: {len(songs)}')
    ok = 0
    for s in songs:
        log(f'{s["id"]} «{s["title"]}»')
        REL.pop('az', None); REL.pop('note', None); REL.pop('struct', None)
        try: why = process(s)
        except Exception as ex: why = f'помилка: {str(ex)[:200]}'
        if AUDIT and APPLY:   # стан перевірки — у пісню (лише meta.az; розмітку перевірка не змінює)
            az = {**(REL.get('az') or {'note': why or ''}), 'at': time.strftime('%Y-%m-%d')}
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.az', json('{json.dumps(az, ensure_ascii=False).replace(chr(39), chr(39) * 2)}')) WHERE id = {int(s['id'])}")
        # json з результатами лишається, а аудіо за потреби знову завантажиться з Диска
        if '--keep-audio' not in sys.argv:
            import shutil
            d = os.path.join(at.WORK, f'svc-{s["id"]}')
            for root, _, fs in os.walk(d):
                for f in fs:
                    if f.lower().endswith(('.wav', '.mp3', '.m4a', '.flac', '.npz', '.ogg')) and f != 'em.npz': os.remove(os.path.join(root, f))   # em.npz — звуки вокалу для рядків за звуком (~1 МБ): без нього повторний прохід знову ділить запис
            shutil.rmtree(os.path.join(d, 'raw'), ignore_errors=True)
        # коли й якою версією пробували і чому не записали (розмітка лишилась попередня)
        if APPLY and not AUDIT and '--gate' in sys.argv:
            last = json.dumps({'when': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), 'ok': not why or why.startswith('записано чернеткою'), **({'why': why[:200]} if why else {}),
                               **({'v': VER} if VER else {}), **({'rec': dict(USED)} if USED else {})}, ensure_ascii=False).replace(chr(39), chr(39) * 2)
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.az', json_set(COALESCE(json_extract(meta, '$.az'), json('{{}}')), '$.last', json('{last}'))) WHERE id = {int(s['id'])}")
        USED.clear()
        log(f'   {"✓ розмітка вірна" + REL.get("note", "") if not why and AUDIT else "✓ записано" if not why and APPLY else "✓ знайдено" if not why else "✎ " + why if why.startswith("записано чернеткою") else "— " + why}')
        ok += not why
    log(f'готово: {ok} з {len(songs)}{"" if APPLY else " · нічого не записано (--apply)"}')


if __name__ == '__main__':
    main()
