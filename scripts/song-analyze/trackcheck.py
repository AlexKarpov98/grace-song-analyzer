#!/usr/bin/env python3
""""""
import json, os, re, shutil, subprocess, sys, time
import numpy as np, librosa
from scipy.signal import correlate

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402

SR, HOP = 22050, 128            # 5,8 мс на кадр
FPS = SR / HOP
MAXLAG = int(30 * FPS)
OUT = os.path.join(at.WORK, 'trackcheck.json')
FOLDER = sys.argv[sys.argv.index('--folder') + 1] if '--folder' in sys.argv else ''
# --since <ISO>: лише теки, змінені після цього часу (нічний запуск — нові й поповнені теки)
SINCE = sys.argv[sys.argv.index('--since') + 1] if '--since' in sys.argv else ''
log = at.log


def load(p):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def env(y):
    e = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    return e


def free_shift(c, lags, diff, z):
    """"""
    w = np.abs(lags) <= int((abs(diff) + 1) * FPS)
    k = int(np.argmax(np.where(w, c, -9)))
    L, v = lags[k] / FPS, float(c[k])
    return (L, v) if v > max(z * 2, z + 0.15) and abs(L) > 0.03 else None


def check(fo):
    d = os.path.join(at.WORK, 'tc'); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    files = [f['Name'] for f in json.loads(subprocess.run(['rclone', 'lsjson', f'{at.DRIVE}/{fo}'], capture_output=True, text=True, check=True).stdout)
             if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a', '.flac'))]
    if len(files) < 2: return None
    subprocess.run(['rclone', 'copy', f'{at.DRIVE}/{fo}', d], check=True, capture_output=True)
    ys = {f: load(os.path.join(d, f)) for f in files if os.path.exists(os.path.join(d, f))}
    shutil.rmtree(d, ignore_errors=True)
    es = {f: env(y) for f, y in ys.items()}
    n = max(len(e) for e in es.values())

    def corr_of(e, ref):
        a = (e - e.mean()) / (e.std() + 1e-9); b = (ref - ref.mean()) / (ref.std() + 1e-9)
        c = correlate(b, a, 'full', method='fft') / len(a)   # c[lag]: еталон у lag ≈ ця доріжка в 0
        lags = np.arange(-(len(a) - 1), len(b))
        m = np.abs(lags) <= MAXLAG
        return c[m], lags[m]

    def ref_without(skip):
        tot = np.zeros(n)
        for f, e in es.items():
            if f not in skip: tot[:len(e)] += e
        return tot

    other = set()
    for f, e in es.items():
        c, _ = corr_of(e, ref_without({f}))
        if c.max() < 0.08: other.add(f)
    rows = []
    mine = [f for f in es if f not in other]
    durs = [round(len(ys[f]) / SR, 1) for f in mine]
    D = max(set(durs), key=durs.count) if durs else 0
    longest = max(durs) if durs else 0

    def at_lag(c, lags, L):
        """Найкраща схожість біля зсуву L (±30 мс)."""
        m = np.abs(lags - int(round(L * FPS))) <= int(0.03 * FPS)
        return float(c[m].max()) if m.any() else -1.0
    for f, e in es.items():
        y = ys[f]; dur = len(y) / SR
        loud = float(np.sqrt(np.mean(y ** 2))) if len(y) else 0
        c, lags = corr_of(e, ref_without(other | {f}))
        z = at_lag(c, lags, 0)
        if loud < 1e-4: st = 'тиша'
        elif abs(dur - D) <= 0.15: st = 'разом'   # тягучий звук (пади) ударами не перевірити — та сама довжина важливіша
        elif f in other: st = 'ні з чим не збігається (інша версія / тон?)'
        else:
            # Коротша / довша: обрізано кінець (разом) чи початок (звучить раніше / пізніше на різницю довжин)
            diff = D - dur
            s0 = at_lag(c, lags, diff)
            if diff > 0 and s0 > max(z * 1.25, z + 0.05): st = f'початок обрізано на {diff:.1f} с — звучить раніше за всіх'
            elif diff < 0 and s0 > max(z * 1.25, z + 0.05): st = f'на початку зайві {-diff:.1f} с — звучить пізніше за всіх'
            elif free_shift(c, lags, diff, z):
                L, v = free_shift(c, lags, diff, z)
                st = f'зсув {L:+.2f} с — звучить {"раніше" if L > 0 else "пізніше"} за всіх (схожість {v:.2f})'
            elif z >= 0.08: st = f'{"коротша" if diff > 0 else "довша"} на {abs(diff):.1f} с, але разом (інший кінець)'
            else: st = f'{"коротша" if diff > 0 else "довша"} на {abs(diff):.1f} с — не зрозуміло, чи разом'
        rows.append({'file': f, 'dur': round(dur, 2), 'set': D, 'corr0': round(z, 3), 'state': st})
    return rows


def main():
    folders = json.loads(subprocess.run(['rclone', 'lsjson', at.DRIVE, '--dirs-only'], capture_output=True, text=True, check=True).stdout)
    names = [f['Name'] for f in folders if not SINCE or f.get('ModTime', '') > SINCE]
    if FOLDER: names = [x for x in names if x == FOLDER]
    elif at.ONLY:
        s = at.d1(f"SELECT id, title, json_extract(meta, '$.original') AS original FROM resources WHERE id = {at.ONLY}")[0]
        s['tracks'] = [{'name': r['file_name']} for r in at.d1(f"SELECT file_name FROM tg_audio WHERE song_id = {at.ONLY} AND channel = '{os.environ.get("GRACE_TG_STEMS", "-drive")}'")]
        names = [at.folder_of(s)]
    rep = json.load(open(OUT)) if os.path.exists(OUT) else {}   # окрема тека (--folder) лише оновлює свій рядок звіту
    bad_n = 0
    for i, fo in enumerate(names, 1):
        if not fo or (fo in rep and not (FOLDER or at.ONLY or SINCE)): continue
        t = time.time()
        try:
            rows = check(fo)
        except Exception as ex:
            log(f'[{i}/{len(names)}] {fo}: помилка {str(ex)[:150]}'); continue
        if not rows: continue
        rep[fo] = rows
        json.dump(rep, open(OUT, 'w'), ensure_ascii=False, indent=1)
        bad = [r for r in rows if r['state'] != 'разом' and 'але разом' not in r['state']]
        bad_n += bool(bad)
        log(f'[{i}/{len(names)}] {fo}: доріжок {len(rows)}, не разом {len(bad)} · {round(time.time() - t)} с')
        for r in bad: log(f'     {r["file"][:48]:48} {r["dur"]:7.1f} с (набір {r["set"]} с)  {r["state"]}  (схожість на нулі {r["corr0"]})')
    log(f'тек з проблемами: {bad_n} · звіт: {OUT}')


if __name__ == '__main__':
    main()
