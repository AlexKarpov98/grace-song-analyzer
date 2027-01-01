#!/usr/bin/env python3
# (≈ 2–2,5 хв звуку, Range — не весь файл), ffmpeg → моно 22 кГц, хрома (CQT) → тональність (профілі Крумгансля, як key_of у chordlib.py),
# і віддає назад (POST /ext/track-keys). Сервер сам вирішує, які доріжки не в тональності з рештою пісні, і застосунок їх ховає.
# Тиша чи шум (немає чітких нот) — 'x' (не рахуємо). Запуск: GitHub Actions (track-keys.yml, квиток job) чи вручну з ключем:
#   GRACE_APP=https://… GRACE_KEY=<EXT_KEY> python3 keys.py      (або GRACE_JOB=<квиток>)
import json, os, subprocess, sys, time, urllib.request
import numpy as np, librosa

try: import site_env   # свої адреса й тека; у публічному коді файлу немає — лише змінні середовища
except ImportError: pass
APP = os.environ.get('GRACE_APP', '').rstrip('/')
HDR = {'user-agent': 'grace-track-keys'}
if os.environ.get('GRACE_KEY'): HDR['x-grace-key'] = os.environ['GRACE_KEY']
if os.environ.get('GRACE_JOB'): HDR['x-grace-job'] = os.environ['GRACE_JOB']
NOTES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
DEADLINE = time.time() + float(os.environ.get('GRACE_MINUTES', '50')) * 60

def api(path, body=None):
    req = urllib.request.Request(f'{APP}{path}', data=json.dumps(body).encode() if body is not None else None,
                                 headers={**HDR, **({'content-type': 'application/json'} if body is not None else {})}, method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())

def fetch(src):
    req = urllib.request.Request(src, headers={**HDR, 'range': 'bytes=0-2600000'})
    with urllib.request.urlopen(req, timeout=90) as r: return r.read()

REL = lambda k: (NOTES.index(k[:-1]) + 3) % 12 if k.endswith('m') else NOTES.index(k)   # споріднений мажор: Am = C

def scores(tot):
    return sorted([(np.corrcoef(np.roll(MAJ, k), tot)[0, 1], NOTES[k]) for k in range(12)] + [(np.corrcoef(np.roll(MIN, k), tot)[0, 1], NOTES[k] + 'm') for k in range(12)], reverse=True)

def chroma_tot(y):
    c = librosa.feature.chroma_cqt(y=y, sr=22050, hop_length=2048, n_octaves=6, fmin=librosa.note_to_hz('C1'))
    e = librosa.feature.rms(y=y, hop_length=2048)[0][:c.shape[1]]
    return (c[:, :len(e)] * e).sum(1)

def key_of(raw):
    """"""
    # Обрізаний MP3 ffmpeg декодує до місця обриву (помилки кінця — не страшні)
    p = subprocess.run(['ffmpeg', '-v', 'quiet', '-i', 'pipe:0', '-ac', '1', '-ar', '22050', '-f', 'f32le', 'pipe:1'], input=raw, capture_output=True)
    y = np.frombuffer(p.stdout, dtype=np.float32)
    if len(y) < 22050 * 8: return 'x', 0, []
    rms = librosa.feature.rms(y=y, hop_length=2048)[0]
    if float(np.percentile(rms, 90)) < 0.005: return 'x', 0, []   # майже тиша (доріжка починається пізніше)
    tot = chroma_tot(y)
    if tot.sum() <= 0: return 'x', 0, []
    if tot.max() / (tot.mean() + 1e-9) < 1.3: return 'x', 0, []   # нот не видно (шум, ударні) — не рахуємо
    sc = scores(tot)
    best = sc[0]
    if best[0] <= 0.45: return 'x', 0, prof(tot)
    other = next(v for v, k in sc if REL(k) != REL(best[1]))
    halves = []
    h = len(y) // 2
    for part in (y[:h], y[h:]):
        t = chroma_tot(part)
        halves.append(scores(t)[0][1] if t.sum() > 0 else 'x')
    sure = int(best[0] >= 0.6 and best[0] - other >= 0.08 and all(k != 'x' and REL(k) == REL(best[1]) for k in halves))
    return best[1], sure, prof(tot)

# Профіль нот доріжки (12 чисел, найбільше = 1): сервер порівнює його з рештою набору — чи справді зсув робить доріжку ближчою до пісні
prof = lambda tot: [round(float(v), 3) for v in tot / (tot.max() + 1e-9)]

def one(it):
    try: k, sure, pf = key_of(fetch(it['src']))
    except Exception as e: print('  !', it['id'], it['name'], e, flush=True); k, sure, pf = 'x', 0, []
    print(f"  {it['song_id']:>5} {k:<4} {'впевнено' if sure else '        '} {it['name']}", flush=True)
    return {'id': it['id'], 'key': k, 'sure': sure, 'prof': pf}

THREADS = max(1, int(os.environ.get('GRACE_THREADS', '3') or 3))
def main():
    from concurrent.futures import ProcessPoolExecutor
    done = 0
    with ProcessPoolExecutor(max_workers=THREADS) as pool:
        while time.time() < DEADLINE:
            todo = api('/ext/track-keys?limit=30')
            items = todo.get('items') or []
            if not items: print('Усе перевірено.'); break
            out = list(pool.map(one, items))
            r = api('/ext/track-keys', {'items': out}); done += len(out)
            sg = r.get('songs', {})
            print(f"записано {len(out)} · зсунуто до тональності пісні: {sg.get('shifted', 0)} · сховано: {sg.get('off', 0)} · лишилось ~{max(0, todo.get('left', 0) - len(out))}{'+' if todo.get('left', 0) >= 100 else ''}", flush=True)
    print(f'Готово: {done} доріжок.')


if __name__ == '__main__':
    main()
