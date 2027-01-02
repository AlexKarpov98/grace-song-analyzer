#!/usr/bin/env python3
""""""
import json, os, re, subprocess, sys, tempfile, time

import numpy as np


CUT = 5   # штраф за вставку в пів такту


def hits(path):
    sr, h = 22050, 64
    y = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(sr), '-'], capture_output=True).stdout, dtype=np.float32)
    if len(y) < sr or np.abs(y).max() < 1e-3: return []
    n = len(y) // h; e = np.sqrt((y[:n * h].reshape(n, h) ** 2).mean(1))
    th = np.percentile(e[e > e.max() * .02], 98) * .12; out = []; i = 1; last = -1.0
    while i < n:
        if e[i] > th and e[max(0, i - 6):i].max(initial=0) < e[i:i + 4].max() * .35 and i * h / sr - last > .09:
            a = max(0, i * h - 32); w = y[a:a + 1024]; s = np.abs(np.fft.rfft(w * np.hanning(len(w)), 4096))
            out.append([round(i * h / sr, 3), round(float(np.argmax(s[20:]) + 20) * sr / 4096), round(float(e[i:i + 12].max()), 4)])
            last = i * h / sr; i += 12
        else: i += 1
    return out


def follow(t, md):
    """Іде за ударами: доки вони на своїй рівній сітці — той самий уривок. Вертає ([(крок, початок, від, до)], звідки далі)."""
    n = min(len(t), 40); k = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(np.diff(t[:n]) / md)))])
    if np.abs(np.diff(t[:n]) / md - np.diff(k)).max(initial=0) * md > .06: return None, 1
    a, b = np.polyfit(k, t[:n], 1); end = n; miss = 0; K = list(k)
    if np.abs(a * k + b - t[:n]).max() > .06: return None, 1
    for i in range(n, len(t)):
        x = (t[i] - b) / a; r = abs(x - round(x)) * a
        if r > .04:
            miss += 1
            if miss >= 3: break   # один-два збиті удари — не новий темп
            K.append(None); continue
        miss = 0; K.append(round(x)); end = i + 1
        if i % 20 == 0:
            z = [(q, t[m]) for m, q in enumerate(K) if q is not None]; a, b = np.polyfit([q for q, _ in z], [v for _, v in z], 1)
    z = [(q, t[m]) for m, q in enumerate(K[:end]) if q is not None]; a, b = np.polyfit([q for q, _ in z], [v for _, v in z], 1)
    return (float(a), float(b), float(t[0]), float(t[end - 1])), end


def ticks(h):
    """Уривки рівної сітки ударів [(крок, початок, від, до)]. Клік переступив чи сповільнився — новий уривок; темп пливе — порожньо."""
    t = np.array([x[0] for x in h]); iv = np.diff(t); md = float(np.median(iv))
    if np.mean(np.abs(iv - md) < .03) < .8:   # вісімки зі свінгом: рівна лише кожна друга
        t = t[::2]; md = float(np.median(np.diff(t)))
    out = []; i = 0
    while len(t) - i >= 24:
        g, n = follow(t[i:], md)
        if g and n >= 24: out.append(g)
        i += n
    if out and abs(out[0][2] - out[0][0]) < .06: out[0] = (*out[0][:2], out[0][2] - out[0][0], out[0][3])   # удар у першу мить файлу не видно
    return out if len(out) <= 3 and sum(g[3] - g[2] for g in out) > .8 * (t[-1] - t[0]) else []


def path(on, L, half, first=None):
    """Перші долі: такт L ударів, зрідка вставка в пів такту (штраф). on — скільки змін акорду на ударі; first — удари, з яких починаються частини пісні."""
    N = len(on); mid = L // 2 if L % 2 == 0 else 0
    full = score(on, L, mid); hl = score(on, half, 0) if half else None
    if first is not None: full = full + 2 * first[:N]; hl = hl + 2 * first[:N] if half else None
    F = np.zeros(N + L + 1); st = np.full(N, L)
    for i in range(N - 1, -1, -1):
        F[i] = full[i] + F[i + L]
        if half and i + half < N - 4 * L and hl[i] - CUT + F[i + half] > F[i]: F[i] = hl[i] - CUT + F[i + half]; st[i] = half
    p = int(np.argmax(F[:L])); d = []; i = p
    while i < N: d.append((i, int(st[i]))); i += int(st[i])
    return d


def score(on, L, mid):
    """Такт з кожного удару: зміна на першій долі +1, на половині −0,15, деінде −0,5."""
    N = len(on); w = np.full(L, -.5); w[0] = 1
    if mid: w[mid] = -.15
    x = np.concatenate([on, np.zeros(L)]); return np.array([float((x[i:i + L] * w).sum()) for i in range(N)])


def piece(g, ct, L, sub, n, t0, t1, parts=()):
    a, b = g[:2]
    k0 = int(np.floor((t0 - b) / a + .3)); k1 = int(np.ceil((t1 - b) / a)) + 1
    on = np.zeros(max(L * 4, k1 - k0 + 1))
    for c in ct:
        k = int(round((c - b) / a))
        if abs((c - b) / a - k) * a <= .12 and 0 <= k - k0 < len(on): on[k - k0] += 1
    fst = np.zeros(len(on))
    for c in parts:
        k = int(round((c - b) / a))
        if abs((c - b) / a - k) * a <= .12 and 0 <= k - k0 < len(on): fst[k - k0] = 1
    tot = on.sum()
    if tot < 8: return None
    d = path(on, L, sub * n // 2 if n in (2, 4) else 0, fst); idx = np.array([x[0] for x in d]); S = score(on, L, L // 2 if L % 2 == 0 else 0)
    at = lambda j, w=0: float(sum(S[i + j] + w * fst[i + j] for i in idx if 0 <= i + j < len(on)))
    gap = max(at(0, w) - max(at(j, w) for j in range(-(L // 2), L // 2 + 1) if j) for w in (0, 2))   # самі акорди чи разом із початками частин
    first = (g[2] - b) / a - k0   # перший удар кліку
    out = []
    for i, s in d:
        if out and out[-1][3] == s: out[-1][2] += 1
        else: out.append([a * (i + k0) + b, a * s, 1, s])
    lead = abs(((first - d[0][0]) + L / 2) % L - L / 2) < .3
    return {'s': [[round(x[0], 3), round(x[1], 4), x[2], round(x[3] / sub)] for x in out], 'sure': round(gap / float(tot), 2), 'n': int(tot), 'lead': bool(lead),
            'on': round(float(sum(on[i] for i in idx) / tot), 2)}


def openings(chords, marks, near=.35, pick=1.3):
    """Де починаються частини: акорд біля мітки частини (мітка буває на затакті чи на слові — такі не беремо)."""
    t = np.array([c[0] for c in chords if c[1]]); out = []
    for m in marks:
        if not len(t) or m[1] < 0: continue
        nxt = t[t >= m[0] - .05]   # слова зайшли раніше за частину (затакт): частина — перший акорд після мітки
        if np.abs(t - m[0]).min() <= near: out.append(float(t[np.argmin(np.abs(t - m[0]))]))
        elif len(nxt) and nxt[0] - m[0] <= pick: out.append(float(nxt[0]))
    return sorted(set(out))


def bars(h, chords, time='', delay=0.0, bpm=0, marks=()):
    if len(h) < 40: return None
    G = [(a, b + delay, x + delay, y + delay) for a, b, x, y in ticks(h)]
    ct = [c[0] for k, c in enumerate(chords) if c[1] and (k == 0 or c[1] != chords[k - 1][1])]
    if not G or len(ct) < 10: return None
    a = G[0][0]; q = 60 / a; six = time in ('6/8', '12/8', '9/8'); n = 2 if six else 3 if time == '3/4' else 4
    if six: sub = min((3, 6, 1), key=lambda s: abs(np.log(s * a * 2 / 2.4)))   # такт 6/8 — близько 2–3 с; клік — вісімками
    elif bpm: sub = min((1, 2, 4), key=lambda s: abs(np.log(q / s / bpm)))   # чвертка — найближче до темпу картки
    else: sub = next((s for s in (1, 2, 4) if q / s <= 135), 4)
    L = n * sub
    if not 1.2 <= L * a <= 6.5: return None
    P = [piece(g, [c for c in ct if (i == 0 or c >= g[2] - .1) and (i == len(G) - 1 or c < G[i + 1][2] - .1)], L, sub, n,
               min(ct[0], g[2]) if i == 0 else g[2], (max(ct[-1], g[3]) if g[3] > h[-1][0] + delay - 2 else g[3]) if i == len(G) - 1 else G[i + 1][2] - a, openings(chords, marks)) for i, g in enumerate(G)]
    P = [p for p in P if p]   # короткий уривок без акордів — без рисок
    if not P: return None
    w = sum(p['n'] for p in P)
    for p, z in zip(P, P[1:]):   # уривок закінчується там, де починається наступний: огризок такту перед ним — без своєї риски
        while p['s'] and p['s'][-1][0] + (p['s'][-1][2] - .4) * p['s'][-1][1] > z['s'][0][0]:
            p['s'][-1][2] -= 1
            if not p['s'][-1][2]: p['s'].pop()
    S = [s for p in P for s in p['s']]; S = tail(np.array([x[0] + delay for x in h]), S, G[-1][0], L, G[-1][3])
    return {'s': S, 'sure': min(p['sure'] for p in P), 'lead': all(p['lead'] for p in P), 'on': round(sum(p['on'] * p['n'] for p in P) / w, 2),
            'cuts': sum(1 for p in P for s in p['s'] if s[3] != n), 'bpm': round(q / sub, 2), 'sub': sub, 'parts': len(P)}


def tail(t, s, a, L, end):
    """Клік плавно сповільнюється в кінці: далі рівної сітки такти йдуть за самими ударами — кожні L ударів, доки між ними немає дірки."""
    if not s or t[-1] - end < 1.5 * a: return s
    x = s[-1]; keep = max(1, min(x[2], int((end - x[0]) / x[1] + .02)))   # такти, що цілком на рівній сітці
    j = int(np.argmin(np.abs(t - (x[0] + keep * x[1]))))
    if abs(t[j] - (x[0] + keep * x[1])) > .2 * a or abs(x[1] - L * a) > .05: return s
    out = s[:-1] + [[x[0], x[1], keep, x[3]]]
    while j + L < len(t):
        iv = np.diff(t[j:j + L + 1])
        if iv.min() < .6 * a or iv.max() > 2 * a: break
        out.append([round(float(t[j]), 3), round(float(t[j + L] - t[j]), 4), 1, x[3]]); j += L
    return out if len(out) > len(s) else s


PART = re.compile(r'outro|intro|ending|bridge|verse|chorus|\btag\b|кінцівк|вступ|брідж|куплет|приспів', re.I)


def order(files):
    """Several click tracks of one song: a click made for a single part (Outro, Intro…) goes last, longer files first."""
    return sorted(files, key=lambda f: (bool(PART.search(re.sub(r'[_\W]+', ' ', f['file_name']))), -(f.get('duration') or 0)))


def covers(h, chords):
    """Share of the song (first to last chord) where the click is heard."""
    if not h or len(chords) < 2: return 0.0
    a, b = chords[0][0], chords[-1][0]; t = [x[0] for x in h if a - 4 <= x[0] <= b + 4]
    return round(sum(min(y - x, 4) for x, y in zip(t, t[1:])) / max(1e-9, b - a), 3)


def trust(b):
    """Чи досить певно: перша доля явно краща за сусідні, або клік сам починається з неї."""
    return bool(b) and (b['sure'] >= .25 or b['lead'] and b['sure'] >= .1)


def tact(b, click):
    """Що пишемо в пісню: такти й за яким кліком (замінять чи зсунуть — порахуємо знову)."""
    return {'s': b['s'] if trust(b) else [], 'a': click['id'], 'd': click['delay_ms'] or 0, 'n': click['duration'] or 0}


SQL = """SELECT r.id, r.title, json_extract(r.meta, '$.timing.mt.c') AS c, json_extract(r.meta, '$.timing.mt.m') AS m, json_extract(r.meta, '$.time') AS time, json_extract(r.meta, '$.bpm') AS bpm,
  json_extract(r.meta, '$.tact') AS tact, a.id AS aid, a.file_name, a.file_id, a.duration, a.delay_ms
  FROM tg_audio a JOIN resources r ON r.id = a.song_id WHERE a.channel = '-drive' AND (a.file_name LIKE '%click%' OR a.file_name LIKE '%Клік%')
  AND json_extract(r.meta, '$.timing.mt.c') IS NOT NULL ORDER BY r.id, a.id"""


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import aligntracks as at
    arg = lambda k, d='': sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    ids = {int(x) for x in arg('--ids').split(',') if x}; mx = int(arg('--max', '0')); done = 0; seen = set()
    rows = at.d1(SQL); own = {}
    for r in rows: own.setdefault(r['id'], []).append(r)
    for r in rows:
        if r['id'] in seen or ids and r['id'] not in ids: continue
        seen.add(r['id']); many = order(own[r['id']]); r = many[0]; was = json.loads(r['tact'] or '{}')
        if not ids and (was.get('a'), was.get('d'), was.get('n')) in [(f['aid'], f['delay_ms'] or 0, f['duration'] or 0) for f in many]: continue
        if mx and done >= mx: break
        done += 1
        with tempfile.TemporaryDirectory() as d:
            best = None
            for n, f in enumerate(many[:3]):   # the first click that runs through the whole song, else the one heard longest
                p = os.path.join(d, f'click{n}.mp3'); subprocess.run(['rclone', 'backend', 'copyid', 'grace:', f['file_id'], p], capture_output=True)
                if not os.path.exists(p): continue
                x = hits(p); share = covers([[z[0] + (f['delay_ms'] or 0) / 1000] for z in x], json.loads(r['c']))
                if not best or share > best[0] + .05: best = (share, x, f)
                if best[0] >= .8: break
            if not best: print(f'{r["id"]} «{r["title"]}»: клік не завантажився', flush=True); continue
            _, h, r = best
        try: bpm = float(r['bpm'] or 0)
        except ValueError: bpm = 0
        b = bars(h, json.loads(r['c']), r['time'] or '', (r['delay_ms'] or 0) / 1000, bpm, json.loads(r['m'] or '[]'))
        t = tact(b, {'id': r['aid'], 'delay_ms': r['delay_ms'], 'duration': r['duration']})
        print(f'{r["id"]} «{r["title"]}»: ' + (f'{b["bpm"]} уд/хв, тактів {sum(x[2] for x in b["s"])}, певність {b["sure"]}' if t['s'] else 'не певні — без рисок'), flush=True)
        if '--apply' in sys.argv:
            q = json.dumps(t, separators=(',', ':'))
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.tact', json('{q}')) WHERE id = {int(r['id'])}")
    print(f'готово: {done}')


if __name__ == '__main__':
    main()
