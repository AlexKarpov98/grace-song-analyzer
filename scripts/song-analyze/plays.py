#!/usr/bin/env python3
""""""
import os, subprocess, sys, time

import numpy as np

SR, WIN = 8000, 0.25


def soft(db, ref):
    """Тиха гра: від 4 с поспіль до 26 дБ нижче звичайного й не згасає. Хвіст останньої ноти згасає — це вже пауза."""
    low = (db <= ref - 16) & (db > max(ref - 26, -58)); out = np.zeros(len(db), bool); a = None
    for i in range(len(db) + 1):
        if i < len(db) and low[i]: a = i if a is None else a
        elif a is not None:
            q = db[a:i]; k = len(q) // 3
            if len(q) * WIN >= 4 and np.median(q[-k:]) > np.median(q[:k]) - 6: out[a:i] = True
            a = None
    return out


def runs(y, sr=SR):
    """Уривки, де доріжка звучить: не тихіше ніж на 16 дБ за свою звичайну гучність, або тихіше, але рівно й довго (тихий куплет). Майже німа доріжка (просочування, шум) — порожньо."""
    n = int(sr * WIN); k = len(y) // n
    if not k: return []
    db = 20 * np.log10(np.sqrt((y[:k * n].reshape(k, n).astype(np.float64) ** 2).mean(1)) + 1e-6)
    loud = db[db > -75]
    if len(loud) < 4: return []
    ref = np.percentile(loud, 90)
    if ref < -50: return []
    out = []
    for i in np.flatnonzero((db > ref - 16) | soft(db, ref)):
        a = i * WIN
        if out and a - out[-1][1] < 1: out[-1][1] = a + WIN   # між ударами — не пауза
        else: out.append([a, a + WIN])
    return [[round(float(a), 2), round(float(b), 2)] for a, b in out]


def listen(t):
    import keys
    import urllib.request
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(t['src'], headers=keys.HDR), timeout=120) as r: raw = r.read()
            p = subprocess.run(['ffmpeg', '-v', 'quiet', '-i', 'pipe:0', '-ac', '1', '-ar', str(SR), '-f', 'f32le', 'pipe:1'], input=raw, capture_output=True)
            y = np.frombuffer(p.stdout, dtype=np.float32)
            if len(y) > SR * 8: return {'id': t['id'], 'runs': runs(y)}
        except Exception as e: print('  !', t['id'], type(e).__name__, flush=True)
        time.sleep(2 * k)
    return None


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import keys
    from concurrent.futures import ProcessPoolExecutor
    done, skip = 0, []
    with ProcessPoolExecutor(max_workers=keys.THREADS) as pool:
        while time.time() < keys.DEADLINE:
            items = keys.api('/ext/track-plays?skip=' + ','.join(map(str, skip))).get('items') or []
            if not items: break
            for s in items:
                got = list(pool.map(listen, s['tracks']))
                # Хоч одна доріжка не завантажилась — інструмент здався б німим: пісню лишаємо до наступної ночі
                if any(g is None for g in got): skip.append(s['id']); print(f"  {s['id']}: не завантажилось", flush=True); continue
                keys.api('/ext/track-plays', {'items': [{'id': s['id'], 'a': s['a'], 'tracks': got}]}); done += 1
                print(f"  {s['id']}: доріжок {len(got)}", flush=True)
                if time.time() > keys.DEADLINE: break
    print(f'Готово: {done} пісень, відкладено {len(skip)}.')


if __name__ == '__main__':
    main()
