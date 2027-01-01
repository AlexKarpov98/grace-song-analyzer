#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402

STATE = os.path.expanduser('~/.grace-analyzer/recoffsets-state.json')
SEEN = os.path.expanduser('~/.grace-analyzer/recoffsets-seen')
DRY = '--dry' in sys.argv


def pending(rows, tried):
    """Пісні, де є запис служіння / репетиції без зсуву, якого ще не міряли: {song_id: [rec_id…]}."""
    out = {}
    for r in rows:
        if r['id'] in tried: continue
        out.setdefault(r['song_id'], []).append(r['id'])
    return out


def cost(starts, ln, off):
    """Середня відстань (с, не більше 3) від початку кожної фрази співу запису (starts + off) до найближчого рядка розмітки (ln)."""
    return sum(min(min(abs(s + off - t) for t in ln), 3) for s in starts) / len(starts)


def by_voice(starts, ln, off):
    """"""
    if len(starts) < 4: return True, None, None   # співу майже не розпізнано — перевіряти нічим
    a = cost(starts, ln, off)
    best, at_ = min((cost(starts, ln, off + d / 4), off + d / 4) for d in range(-48, 49))
    if '--verify' in sys.argv: print(f'      найкраще за голосом — зсув {at_:+.2f} с', flush=True)
    return a <= best + 0.25 and a <= 2.0, round(a, 2), round(best, 2)


def cubase_ok(off, lag, n, of):
    """"""
    return lag is not None and of >= 6 and n >= 0.8 * of and -1.35 <= off + lag <= 0.35


def windows(text):
    """Журнал service.py → {зсув (с, до сотих): (вікон згодні, усього)}."""
    return {round(float(m.group(1)), 2): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r'зсув (-?[\d.]+) \((\d+) з (\d+) вікон\)', text)}


def voice_ok(rec, song_id):
    """Перші 150 с запису → фрази співу (words.py, small) → by_voice з виміряним delay_ms. Рядків у розмітці мало — не перевіряємо."""
    row = at.d1(f"SELECT a.file_id, a.delay_ms, json_extract(r.meta, '$.timing.mt.ln') ln FROM tg_audio a JOIN resources r ON r.id = a.song_id WHERE a.id = {int(rec)}")[0]
    ln = sorted(x[0] for x in json.loads(row['ln'] or '[]'))
    if not row['delay_ms'] or len(ln) < 4: return True, 0, 0
    with tempfile.TemporaryDirectory() as d:
        p, w = os.path.join(d, 'r.mp3'), os.path.join(d, 'r.wav')
        at.rcl(['backend', 'copyid', 'grace:', row['file_id'], p])
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-t', '150', '-ac', '1', '-ar', '16000', w], check=True)
        out = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'words.py'), w, 'small', 'uk'], capture_output=True, text=True, cwd=HERE).stdout
    starts = [float(m.group(1)) for m in re.finditer(r'^\s*([\d.]+)\s+\S', out, re.M)]
    ln = [t for t in ln if t <= 150 + row['delay_ms'] / 1000 + 5]
    return by_voice(starts, ln, row['delay_ms'] / 1000)


def verify(recs):
    for rec in recs:
        sid = at.d1(f"SELECT song_id FROM tg_audio WHERE id = {int(rec)}")[0]['song_id']
        try: ok, a, b = voice_ok(rec, sid)
        except Exception as ex: ok, a, b = False, 0, f'помилка: {str(ex)[:100]}'
        at.log(f'   запис {rec}: голос {"✓" if ok else "✗"} (фрази від рядків у середньому {a} с, найкраще можливе {b} с)')
        if not ok and '--dry' not in sys.argv: at.d1(f"UPDATE tg_audio SET delay_ms = 0 WHERE id = {int(rec)} AND channel = 'drive'")


def heartbeat():
    """"""
    if os.path.exists(SEEN) and time.time() - os.path.getmtime(SEEN) < 3600: return
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    at.d1(f"INSERT INTO meta(key, value) VALUES ('analyzer_seen', '{now}') ON CONFLICT(key) DO UPDATE SET value = excluded.value")
    open(SEEN, 'w').write(now)


def no_mark(items):
    """Записи без зсуву (не під цей трек чи голос не підтвердив) — у meta rec_nomark; сервер раз на день надсилає підсумок і очищає."""
    if not items: return
    cur = at.d1("SELECT value FROM meta WHERE key = 'rec_nomark'")
    try: lst = json.loads(cur[0]['value']) if cur else []
    except ValueError: lst = []
    lst = (lst + items)[-40:]
    v = json.dumps(lst, ensure_ascii=False).replace("'", "''")
    at.d1(f"INSERT INTO meta(key, value) VALUES ('rec_nomark', '{v}') ON CONFLICT(key) DO UPDATE SET value = excluded.value")


def main():
    if '--verify' not in sys.argv and not DRY:
        try: heartbeat()
        except Exception as ex: at.log(f'   позначка «на зв\'язку» не записана: {str(ex)[:100]}')
    if '--verify' in sys.argv: return verify([int(x) for x in sys.argv[sys.argv.index('--verify') + 1].split(',')])
    tried = set(json.load(open(STATE))) if os.path.exists(STATE) else set()
    rows = at.d1("""SELECT a.id, a.song_id FROM tg_audio a JOIN resources r ON r.id = a.song_id
        WHERE a.channel = 'drive' AND a.kind IN ('service', 'rehearsal') AND COALESCE(a.delay_ms, 0) = 0
        AND json_extract(r.meta, '$.timing.mt') IS NOT NULL
        AND EXISTS (SELECT 1 FROM tg_audio s WHERE s.song_id = a.song_id AND s.channel = '-drive')
        ORDER BY a.rec_date DESC, a.id DESC""")
    todo = pending(rows, tried)
    if not todo: return
    at.log(f'записів без зсуву: {sum(map(len, todo.values()))} у {len(todo)} піснях')
    if DRY:
        for sid, recs in todo.items(): at.log(f'   {sid}: {recs}')
        return
    rejected = set()
    for sid, recs in todo.items():
        r = subprocess.run([sys.executable, os.path.join(HERE, 'service.py'), '--offsets', '--partial', '--apply', '--ids', str(sid)],
                           capture_output=True, text=True, cwd=HERE)
        for l in (r.stdout + r.stderr).splitlines():
            if 'зсув' in l or '—' in l: at.log('   ' + l[9:] if l[:2].isdigit() else '   ' + l)
        wins = windows(r.stdout)
        for rec in recs:
            if r.returncode or not at.d1(f"SELECT 1 x FROM tg_audio WHERE id = {int(rec)} AND COALESCE(delay_ms, 0) <> 0"): continue
            got = at.d1(f"SELECT a.delay_ms ms, a.rate, json_extract(r.meta, '$.live_lag') lag FROM tg_audio a JOIN resources r ON r.id = a.song_id WHERE a.id = {int(rec)}")[0]
            if (got.get('rate') or 1) != 1: continue   # темп і місце — вже з Cubase (service.py stretched)
            off = int(got['ms']) / 1000; near = min(wins, key=lambda x: abs(x - off), default=None)
            if near is not None and abs(near - off) <= 0.02 and cubase_ok(off, got['lag'], *wins[near]):
                at.log(f'   запис {rec}: зсув {off} с підтверджує Cubase ({got["lag"]:+} с)'); continue
            try: ok, a, b = voice_ok(rec, sid)
            except Exception as ex: ok, a, b = False, 0, f'помилка: {str(ex)[:100]}'
            at.log(f'   запис {rec}: голос {"✓" if ok else "✗"} (фрази від рядків у середньому {a} с, найкраще можливе {b} с)')
            if not ok: at.d1(f"UPDATE tg_audio SET delay_ms = 0 WHERE id = {int(rec)} AND channel = 'drive'"); rejected.add(rec)
        if r.returncode == 0:
            left = at.d1(f"""SELECT a.id, a.kind, a.rec_date, r.title FROM tg_audio a JOIN resources r ON r.id = a.song_id
                WHERE a.id IN ({','.join(map(str, recs))}) AND COALESCE(a.delay_ms, 0) = 0""")
            no_mark([{'title': x['title'], 'date': f"{'служіння' if x['kind'] == 'service' else 'репетиція'} {x['rec_date']}",
                      'why': 'голос не збігся з розміткою' if x['id'] in rejected else 'запис грали не під цей трек'} for x in left])
        if r.returncode == 0:   # упав (мережа, Диск) — спробуємо наступного разу; інакше запис перевірено, хай і без зсуву
            tried.update(recs)
            json.dump(sorted(tried), open(STATE, 'w'))
        time.sleep(1)


if __name__ == '__main__':
    main()
