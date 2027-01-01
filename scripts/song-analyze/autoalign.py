#!/usr/bin/env python3
# Auto й доріжки набору, міряє зсув Auto відносно їхньої суми і віддає результат (POST /ext/auto-align). Сервер записує delay_ms доріжкам
# лише коли verdict = 'stable'.
#   Удари: огинаюча початків нот (librosa onset_strength), спершу зсув по всій пісні (±40 с), далі відрізки по 20 с кожні 15 с —
#   у кожному найкращий зсув біля загального (±0,6 с). Стабільний — коли ≥ 60% відрізків дають той самий зсув (±0,1 с) зі схожістю ≥ 0,3,
#   гармонія (хрома) найкраще збігається на тому самому зсуві (±0,5 с) і так само в ≥ 60% відрізків (±0,3 с). Інакше — не записуємо (інша аранжування, інша тональність).
# Запуск: GitHub Actions (track-keys.yml, після keys.py; квиток job) чи вручну: GRACE_KEY=<EXT_KEY> python3 autoalign.py
import json, os, subprocess, time, urllib.request
import numpy as np, librosa
from scipy.signal import correlate

try: import site_env   # свої адреса й тека; у публічному коді файлу немає — лише змінні середовища
except ImportError: pass
APP = os.environ.get('GRACE_APP', '').rstrip('/')
HDR = {'user-agent': 'grace-auto-align'}
if os.environ.get('GRACE_KEY'): HDR['x-grace-key'] = os.environ['GRACE_KEY']
if os.environ.get('GRACE_JOB'): HDR['x-grace-job'] = os.environ['GRACE_JOB']
DEADLINE = time.time() + float(os.environ.get('GRACE_MINUTES', '40')) * 60
SR, HOP = 22050, 128
FPS = SR / HOP


def api(path, body=None):
    req = urllib.request.Request(f'{APP}{path}', data=json.dumps(body).encode() if body is not None else None,
                                 headers={**HDR, **({'content-type': 'application/json'} if body is not None else {})}, method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=90) as r: return json.loads(r.read())


def load(src):
    req = urllib.request.Request(src, headers=HDR)
    with urllib.request.urlopen(req, timeout=180) as r: raw = r.read()
    p = subprocess.run(['ffmpeg', '-v', 'quiet', '-i', 'pipe:0', '-ac', '1', '-ar', str(SR), '-f', 'f32le', 'pipe:1'], input=raw, capture_output=True)
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def z(x): return (x - x.mean()) / (x.std() + 1e-9)


def local(ea, er, t0, W, guess, rng):
    a0, aW = int(t0 * FPS), int(W * FPS)
    seg = er[a0:a0 + aW]
    if len(seg) < aW * 0.8 or seg.std() < 1e-6: return None
    lo = max(int((t0 + guess - rng) * FPS), 0); hi = min(int((t0 + guess + rng + W) * FPS), len(ea))
    if hi - lo < len(seg): return None
    win = ea[lo:hi]; s = z(seg); L = len(s)
    c = correlate(win, s, 'valid')
    cs = np.cumsum(np.r_[0, win]); cs2 = np.cumsum(np.r_[0, win ** 2])
    m = (cs[L:] - cs[:-L]) / L; v = (cs2[L:] - cs2[:-L]) / L - m ** 2
    r = c / (L * np.sqrt(np.maximum(v, 1e-12)))
    k = int(np.argmax(r))
    return (lo + k) / FPS - t0, float(r[k])


def chroma_best(a, mix, L, roll=0):
    H = 512; fps = SR / H
    ca = librosa.feature.chroma_cqt(y=a, sr=SR, hop_length=H); cm = librosa.feature.chroma_cqt(y=mix, sr=SR, hop_length=H)
    if roll: ca = np.roll(ca, roll, axis=0)   # Auto в іншому тоні — ноти Auto в тон треків
    def at(l):
        k = int(round(l * fps))
        A, B = (ca[:, k:], cm) if k >= 0 else (ca, cm[:, -k:])
        n = min(A.shape[1], B.shape[1]); A, B = A[:, :n], B[:, :n]
        return float((np.sum(A * B, 0) / (np.linalg.norm(A, axis=0) * np.linalg.norm(B, axis=0) + 1e-9)).mean())
    grid = {round(x, 2): at(x) for x in np.arange(L - 3, L + 3.01, 0.25)}
    # По відрізках 20 с: де гармонія Auto найкраще лягає на доріжки (сітка ±8 с) — частка відрізків, що згодні з L (±0,3 с).
    # (інша аранжування) — записаний зсув звучав гірше. Тож потрібна згода більшості відрізків, а не лише всієї пісні.
    ca_n = ca / (np.linalg.norm(ca, axis=0) + 1e-9); cm_n = cm / (np.linalg.norm(cm, axis=0) + 1e-9)
    def seg(l, t0, W=20):
        k = int(round(l * fps)); i0 = int(t0 * fps); i1 = i0 + int(W * fps); j0, j1 = i0 + k, i1 + k
        if j0 < 0: i0 -= j0; j0 = 0
        j1 = min(j1, ca_n.shape[1]); i1 = i0 + (j1 - j0)
        return float(np.sum(cm_n[:, i0:i1] * ca_n[:, j0:j1], 0).mean()) if i1 - i0 >= fps * 5 else -1
    wide = np.arange(-8, 8.001, 0.05); agree = total = 0; t0 = 0.0
    while t0 + 20 <= cm.shape[1] / fps:
        b = float(wide[int(np.argmax([seg(L + d, t0) for d in wide]))])
        total += 1; agree += abs(b) <= 0.3; t0 += 15
    return max(grid, key=grid.get), round(at(L), 3), (agree / total if total else 0)


def measure(it):
    ya = load(it['auto']['src'])
    ys = []
    for s in it['stems']:
        try: ys.append(load(s['src']))
        except Exception as e: print('   ! не завантажилась', s['name'], e, flush=True)
    if not ys: return {'verdict': 'доріжки не завантажились'}
    n = max(len(y) for y in ys); mix = np.zeros(n, dtype=np.float32)
    for y in ys: mix[:len(y)] += y
    er = librosa.onset.onset_strength(y=mix, sr=SR, hop_length=HOP); ea = librosa.onset.onset_strength(y=ya, sr=SR, hop_length=HOP)
    A, B = z(ea), z(er)
    c = correlate(A, B, 'full', method='fft') / min(len(A), len(B)); lags = np.arange(-(len(B) - 1), len(A))
    m = np.abs(lags) <= int(40 * FPS); k = int(np.argmax(c[m])); G = lags[m][k] / FPS; Gc = float(c[m][k])
    wins = []; t0 = 0.0
    while t0 + 20 <= len(mix) / SR:
        r = local(ea, er, t0, 20, G, 0.6)
        if r: wins.append(r)
        t0 += 15
    good = [w for w in wins if w[1] >= 0.3 and abs(w[0] - G) <= 0.1]
    med = float(np.median([w[0] for w in good])) if good else G
    frac = len(good) / max(len(wins), 1)
    best, ch, hfrac = chroma_best(ya, mix, med, int(it.get('roll') or 0))
    if Gc < 0.12 or frac < 0.3: v = 'не збігається'
    elif abs(best - med) > 0.5: v = 'удари й гармонія розходяться'
    elif hfrac < 0.6: v = 'гармонія по відрізках розходиться — інша аранжування?'
    elif frac < 0.6: v = 'збігається частково'
    else: v = 'stable'
    return {'shift': round(med, 3), 'verdict': v, 'windows_ok': f'{len(good)}/{len(wins)}', 'global_sim': round(Gc, 3), 'chroma': ch, 'harmony_ok': round(hfrac, 2)}


def main():
    done, failed = 0, set()
    while time.time() < DEADLINE:
        todo = [x for x in api('/ext/auto-align?limit=10').get('items') or [] if x['auto_id'] not in failed][:3]
        if not todo: print('Усе поміряно.'); break
        for it in todo:
            if time.time() > DEADLINE: break
            # Збій мережі чи файлу — не записуємо (поміряємо наступної ночі), лише пропускаємо до кінця цього запуску
            try: res = measure(it)
            except Exception as e: print('  !', it['song_id'], it['auto']['name'], e, flush=True); failed.add(it['auto_id']); continue
            r = api('/ext/auto-align', {'auto_id': it['auto_id'], **res})
            done += 1
            print(f"  {it['song_id']:>5} {it['auto']['name']}: {res.get('verdict')} {res.get('shift', '')} · {res.get('windows_ok', '')} → "
                  f"{'записано ' + str(r.get('applied')) + ' доріжкам' if r.get('applied') else r.get('why', '')}", flush=True)
    print(f'Готово: {done} Auto.')


if __name__ == '__main__':
    main()
