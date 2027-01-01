"""Час акордів за тактами: python ongrid.py <тека> — ongrid-in.json (run.mjs: проходи, розмір, вирізані треки) → ongrid.json
у тому самому вигляді, що rebuild.json: його судить rebuildSong, і береться він лише тоді, коли світиться більше того, що звучить.
Такти дає доріжка Click; акорди частини — з тексту, по порядку, на долях; повтори тієї самої частини слухаємо разом."""
import json, os, re, subprocess, sys

import numpy as np

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')]
import bargrid as G  # noqa: E402
import clickbars  # noqa: E402

SR = 11025
NOT = re.compile(r'click|клік|guide|cue|count|vocal|вокал|voc|vox|bgv|choir|alto|tenor|sopran|lead|drum|perc|tom|loop|sfx|\bfx|cymb|auto|playback|full|\bmix', re.I)
BASS = re.compile(r'bass|бас', re.I)


def sound(path, delay):
    y = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True).stdout, np.float32)
    s = int(round(delay / 1000 * SR)); return y[-s:] if s < 0 else np.pad(y, (s, 0))


def notes(x, a, b, lo, hi, over=0.0):
    """Які ноти звучать між a і b: [12] з найгучнішою = 1, і гучність."""
    s = x[max(0, int(a * SR)):int(b * SR)]; c = np.zeros(12)
    if len(s) < 800: return c, 0.0
    X = np.abs(np.fft.rfft(s * np.hanning(len(s)), 1 << 15)); df = SR / (1 << 15); top = lambda f: X[int(f * .977 / df):int(f * 1.023 / df) + 1].max()
    for m in range(lo, hi):
        f = 440 * 2 ** ((m - 69) / 12); c[m % 12] += top(f) + (over * top(2 * f) if over else 0)
    return c / (c.max() + 1e-9), float(np.sqrt((s ** 2).mean()))


def lowest(x, a, b):
    """Низькі ноти одного інструмента відносно найгучнішої його ноти: [12], і гучність. Писк гітари без низу дає нулі."""
    s = x[max(0, int(a * SR)):int(b * SR)]; c = np.zeros(12)
    if len(s) < 800: return c, 0.0
    X = np.abs(np.fft.rfft(s * np.hanning(len(s)), 1 << 15)); df = SR / (1 << 15); top = lambda m: X[int(440 * 2 ** ((m - 69) / 12) * .977 / df):int(440 * 2 ** ((m - 69) / 12) * 1.023 / df) + 1].max()
    v = {m: top(m) for m in range(28, 85)}; mx = max(v.values()) + 1e-9
    for m in range(29, 52):
        if v[m] > .12 * mx and v[m] >= max(v[m - 1], v[m + 1]): c[m % 12] = max(c[m % 12], v[m] / mx)
    return c, float(np.sqrt((s ** 2).mean()))


def lows(x, a, b):
    """Bass notes between a and b: [12], loudest = 1, or None in silence. The third harmonic of a bass note sounds like its fifth — take it off."""
    s = x[max(0, int(a * SR)):max(0, int(b * SR))]
    if len(s) < 800 or np.sqrt((s ** 2).mean()) < .002: return None
    X = np.abs(np.fft.rfft(s * np.hanning(len(s)), 1 << 15)); df = SR / (1 << 15); top = lambda m: X[int(440 * 2 ** ((m - 69) / 12) * .971 / df):int(440 * 2 ** ((m - 69) / 12) * 1.03 / df) + 1].max()
    v = [top(m) for m in range(25, 56)]; c = np.zeros(12)
    for k, y in enumerate(v): c[(25 + k) % 12] = max(c[(25 + k) % 12], y - (v[k - 19] if k >= 19 else 0))
    return c / (c.max() + 1e-9)


def feats(har, bas, edge, keep=''):
    """Гармонія й бас на кожній долі (edge — межі доль): два [доля × 12] з сумою 1. keep — файл: ті самі долі вдруге не рахуємо."""
    if keep and os.path.exists(keep):
        z = np.load(keep)
        if len(z['e']) == len(edge) and np.abs(z['e'] - edge).max() < .005: return [z['H'], z['B']]
    out = []
    for xs, lo, hi, over, quiet in ((har, 48, 84, 0, .003), (bas, 26, 52, .6, .005)):
        M = np.zeros((len(edge) - 1, 12))
        for k, (a, b) in enumerate(zip(edge, edge[1:])):
            for x in xs:
                c, r = notes(x, a + .03, b, lo, hi, over)
                if r > quiet: M[k] += c * min(1, r / .03)
        if xs is bas:
            # бас мовчить (вступ, тихий брідж) — низ бере ліва рука піаніно чи пад
            for k, (a, b) in enumerate(zip(edge, edge[1:])):
                if M[k].any(): continue
                for x in har:
                    c, r = lowest(x, a + .03, b)
                    if r > quiet: M[k] += c * min(1, r / .03)
        out.append(M / np.maximum(1e-9, M.sum(1, keepdims=True)))
    if keep: np.savez(keep, e=edge, H=out[0], B=out[1])
    return out


BT = lambda edge: float(np.median(np.diff(edge)))


def beats(bars):
    """Такти з clickbars.bars → межі доль, які з них перші, скільки доль у такті."""
    e, down, per = [], [], 4
    for t, ln, n, k in bars['s']:
        per = int(k)
        if e and t <= e[-1] + .1: e, down = e[:-1], down[:-1]
        for i in range(int(n)):
            for j in range(per): e.append(t + ln * (i + j / per)); down.append(j == 0)
    return np.array(e), np.array(down), per


def starts(P, edge, down):
    """Перша доля кожного проходу: такт, найближчий до мітки частини (мітка — перше слово, часто з затакту)."""
    d = np.flatnonzero(down); return [int(d[np.argmin(np.abs(edge[d] - p['t0'] - .25 * np.median(np.diff(edge))))]) for p in P]


def circle(S, col, at, n, per, most=8, edge=.03):
    """Акорди col на n долях від кожного з at разом: (оцінка, скільки кіл, долі акордів)."""
    R = sum(S[a:a + n] for a in at); best = None
    for r in range(1, 1 + max(1, min(most, n // max(per, len(col))))):
        m = n // r
        if r > 1 and (n % r or m % per): continue
        full = sum(R[i * m:(i + 1) * m] for i in range(r)); one = full[:, col]; pos = G.place(len(col), one, per, free=.9 * full.max(1) if r == 1 else None)
        if not pos: continue
        v = sum(one[a:b, j].sum() for j, (a, b) in enumerate(zip(pos, [*pos[1:], m]))) + .5 * full[:pos[0]].max(1).sum()
        if best is None or v > best[0] + edge * n * len(at) * (1 if best[1] == 1 else .3): best = (v, r, [i * m + x for i in range(r) for x in pos])
    return best


def fit(P, S, names, at, end, per, memo):
    """Долі акордів кожного проходу й спільна оцінка. Проходи однієї частини тієї самої довжини — разом. Прохід удвічі-втричі довший —
    акорди йдуть колом (приспів ×2 під однією міткою), якщо так їх чути помітно краще."""
    out = [None] * len(P); tot = 0.0; by = {}
    for k, p in enumerate(P):
        n = (at[k + 1] if k + 1 < len(P) else end) - at[k]
        if p['toks'] and n >= len(p['toks']): by.setdefault((p['si'], tuple(p['toks']), n), []).append(k)
        elif n > 0: tot += float(S[at[k]:at[k] + n].max(1).sum()) * (.8 if not p['toks'] else .3)
    for (_, toks, n), ks in by.items():
        key = (toks, n, *(at[k] for k in ks))
        if key in memo: best = memo[key]
        else:
            # слова під однією міткою двічі (приспів ×2): половина має бути не набагато коротша за інший прохід тієї самої частини
            lim = (8, .03); long = lambda p: p['t1'] - p['t0']; p = P[ks[0]]; oth = [long(q) for i, q in enumerate(P) if q['si'] == p['si'] and i not in ks]
            if p['words']: lim = (min(3, int(long(p) / (.7 * min(oth)))) if oth else 1, .04)
            best = memo[key] = circle(S, [names.index(x) for x in toks], [at[k] for k in ks], n, per, *lim)
        if not best: continue
        tot += best[0]
        for k in ks: out[k] = (best[1], best[2])
    return out, tot


def solve(P, S, names, edge, down, per):
    """Де насправді починається кожен прохід: мітка буває на першому слові, а акорди частини — на кілька тактів раніше."""
    at = starts(P, edge, down); end = min(len(S), int(np.argmin(np.abs(edge - P[-1]['t1'])))); end = at[-1] + max(per, int(round((end - at[-1]) / per)) * per)
    end = min(end, len(S))
    for k in range(1, len(at)): at[k] = max(at[k], at[k - 1] + per)
    memo = {}; pos, best = fit(P, S, names, at, end, per, memo)
    for _ in range(3):
        moved = False
        for k in range(len(P)):
            for d in (-per, per, -2 * per, 2 * per, -3 * per):
                x = at[k] + d
                if x < 0 or (k and x <= at[k - 1]) or x >= (at[k + 1] if k + 1 < len(P) else end): continue
                late = (edge[x] - P[k]['t0']) / (per * (edge[1] - edge[0]))   # частина починається після свого першого слова — лише на затакт
                if late > .8: continue
                a2 = [*at[:k], x, *at[k + 1:]]; p2, s2 = fit(P, S, names, a2, end, per, memo)
                if s2 > best + .1 * abs(d) / per + .15: at, pos, best, moved = a2, p2, s2, True
        if not moved: break
    return at, pos, end


def unheard(P, at, S, per, end):
    """Частини без акордів у тексті (вступ, програш): що там грають. Лише певно: усі проходи однакової довжини слухаємо разом, кожен
    акорд помітно гучніший за інші, зміни — на долях 1 і 3. {частина: (скільки долей, [(доля, номер акорду)])}"""
    out, by = {}, {}
    for k, p in enumerate(P):
        n = (at[k + 1] if k + 1 < len(P) else end) - at[k]
        if p['si'] >= 0 and not p['toks'] and not p['words'] and n >= per: by.setdefault(p['si'], {}).setdefault(n, []).append(k)
    for si, L in by.items():
        n, ks = max(L.items(), key=lambda x: (len(x[1]), x[0])); R = np.mean([S[at[k]:at[k] + n] for k in ks], 0)
        if (R.max(1) < .3).mean() > .2: continue   # тиша чи самі ударні
        h = max(1, per // 2); Q = np.stack([R[i:i + h].mean(0) for i in range(0, n, h)]); seq = [(t * h, j) for t, j in G.listen(Q, .2)]
        ok = []
        for (a, j), b in zip(seq, [x[0] for x in seq[1:]] + [n]):
            v = R[a:b].mean(0); ok.append(v[j] - max([v[i] for i in range(len(v)) if i != j], default=0) >= .05)
        if all(ok): out[si] = (n, seq)
    return out


def bars(n, seq, names, per):
    """[(доля, акорд)] → рядки «| [Bm] [G] | [D] |», по чотири такти; такт, де тримають попередній, — «/»."""
    cell = [' '.join(f'[{names[j]}]' for t, j in seq if a <= t < a + per) or '/' for a in range(0, n, per)]
    return ['| ' + ' | '.join(cell[i:i + 4]) + ' |' for i in range(0, len(cell), 4)]


CHORD = re.compile(r'\[[A-H][#b]?[^\]\s]*\]')


def plain(raw):
    """Рядки з акордами → (рядки без акордів, [[рядок, місце]…] кожного акорду)."""
    tidy = lambda x: re.sub(r' +', ' ', CHORD.sub('', x)); out, at = [], []
    for k, l in enumerate(raw):
        out.append(tidy(l).strip()); at += [[k, len(tidy(l[:m.start()]).lstrip())] for m in CHORD.finditer(l)]
    return out, at


def retext(P, at, pos, edge, song):
    """Акорди тексту — над складами, на яких їх беруть. song — {частина: рядки, можна з акордами}; p['ws'] — час кожного слова проходу.
    Лише там, де час усіх слів відомий і проходи згодні: слово в різних проходах стоїть у такті однаково."""
    use = {}
    for si, raw in song.items():
        lines, old = plain(raw)
        W = [w for l in lines for w in l.split() if re.search(r'\w', w)]
        ks = [k for k, p in enumerate(P) if str(p['si']) == si and pos[k] and pos[k][0] == 1 and len(p.get('ws') or []) == len(W)]
        if not W or not ks or len({tuple(pos[k][1]) for k in ks}) > 1: continue
        # склади слова — рівномірно; голосну чути на 0,07 с пізніше за початок слова
        runs = [([[a + .07 + (b - a) * j / n - edge[at[k]] for j in range(n)] for w, (a, b) in zip(W, P[k]['ws']) for n in [len(G.cuts(w))]],
                 [edge[at[k] + t] - edge[at[k]] for t in pos[k][1]]) for k in ks]
        use[si] = (lines, runs, P[ks[0]]['toks'], old)
    lag = G.behind([([t for w in r for t in w], c) for _, runs, *_ in use.values() for r, c in runs]); out = {}
    for si, (lines, runs, toks, old) in use.items():
        mid = [[float(np.median([r[i][j] for r, _ in runs])) for j in range(len(w))] for i, w in enumerate(runs[0][0])]
        if np.median([abs(r[i][0] - mid[i][0]) for r, _ in runs for i in range(len(mid))]) > .25: continue
        if any(b[0] < a[0] for a, b in zip(mid, mid[1:])): continue
        new = G.onsyl(lines, mid, [[float(np.median([c[j] for _, c in runs])), ch] for j, ch in enumerate(toks)], lag, old)
        if new: out[si] = new
    return out


def main(D):
    J = json.load(open(f'{D}/ongrid-in.json')); P = J['passes']; har, bas, click = [], [], None
    for p, dl, name, fid in J['files']:
        if NOT.search(name) and not re.search(r'click|клік', name, re.I): continue
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p), exist_ok=True); subprocess.run(['rclone', 'backend', 'copyid', 'grace:', fid, p], capture_output=True, timeout=900)
            if not os.path.exists(p): sys.exit(f'трек не завантажився: {name}')
        if re.search(r'click|клік', name, re.I): click = click or (p, dl)
        else: (bas if BASS.search(name) else har).append(sound(p, dl))
    if not click: sys.exit('доріжки Click немає')
    if not har: sys.exit('гармонії в треках немає')
    h = clickbars.hits(click[0]); find = lambda c: clickbars.bars(h, c, J.get('time') or '4/4', click[1] / 1000, float(J.get('bpm') or 0))
    b = find(J['c'])
    if not b: sys.exit('тактів за кліком не видно')
    names = list(dict.fromkeys(x for p in P for x in p['toks']))
    if not names or any(not G.parse(x) for x in names): sys.exit('у тексті є незнайомий акорд')
    edge, down, per = beats(b); H, B = feats(har, bas, edge, f'{D}/grid.npz'); rot = G.tone(H, B, names); S = G.emis(H, B, names, rot)
    # яка доля перша — кажуть зміни, які справді чути, а не стара розмітка: вона якраз і може бути хибна
    b2 = find([[round(float(edge[k]), 3), names[j]] for k, j in G.listen(S)])
    if b2 and b2['sure'] > b['sure']:
        b = b2; edge, down, per = beats(b); H, B = feats(har, bas, edge, f'{D}/grid2.npz'); S = G.emis(H, B, names, rot)
    if not clickbars.trust(b): sys.exit('перша доля такту непевна')
    at, pos, end = solve(P, S, names, edge, down, per); new = unheard(P, at, S, per, end); T = lambda x: round(float(edge[min(x, len(edge) - 1)]), 2); c, m = [], []
    for k, (p, a, f) in enumerate(zip(P, at, pos)):
        r, x = f or (1, []); n = ((at[k + 1] if k + 1 < len(P) else end) - a) // r
        # мітка частини — на її такт або на перше слово, якщо воно із затакту; повтор під тією самою міткою отримує свою
        m += [[round(min(T(a), p['first'] - .05) if p.get('first') and abs(T(a) - p['first']) < 1.2 * per * BT(edge) else T(a), 2) if not i else T(a + i * n), p['si']] for i in range(r if p['words'] else 1)]
        c += [[T(a + t), p['toks'][j % len(p['toks'])], j % len(p['toks'])] for j, t in enumerate(x)]
        if p['si'] in new: c += [[T(a + t), names[j], i] for i, (t, j) in enumerate(new[p['si']][1]) if t < n]
    for x, y in zip(m, m[1:]): y[0] = max(y[0], round(x[0] + .3, 2))
    # акорди, яких у тексті частини немає, хоч їх чути (приспів записано самим D, а грають Bm G D): лише підказка в журнал
    ask = []
    for si in sorted({p['si'] for p in P if p['toks'] and p['si'] >= 0}):
        ks = [k for k, p in enumerate(P) if p['si'] == si]; hear = [[names[j] for _, j in G.listen(S[at[k]:at[k + 1] if k + 1 < len(P) else end])] for k in ks]
        ok = [G.heard([x for x in ([T(at[k] + t), P[k]['toks'][j % len(P[k]['toks'])]] for j, t in enumerate((pos[k] or (1, []))[1]))], S[at[k]:at[k + 1] if k + 1 < len(P) else end], edge[at[k]:], names) for k in ks]
        n = sum(x[1] for x in ok)
        if n >= 2 * per and sum(x[0] * x[1] for x in ok) / n < .6: ask.append([si, max(hear, key=len)[:16]])
    was, n = G.heard([x[:2] for x in J['c']], S, edge, names); now, _ = G.heard(c, S, edge, names)
    # bass notes right on the changes: settles it when "what sounds" scores both timings about the same
    hit = [0.0, 0.0, 0]
    if bas:
        mix = np.zeros(max(map(len, bas)), np.float32)
        for x in bas: mix[:len(x)] += x
        low = lambda a, b: (lambda q: None if q is None else np.roll(q, -rot))(lows(mix, a, b)); h0, n0 = G.landed([x[:2] for x in J['c']], low); h1, n1 = G.landed([x[:2] for x in c], low); hit = [round(h0, 3), round(h1, 3), min(n0, n1)]
    json.dump({'c': c, 'm': m, 'was': round(was, 3), 'now': round(now, 3), 'n': n, 'hit': hit, 'b': round(per * BT(edge), 3), 'shift': rot, 'ask': ask, 'text': retext(P, at, pos, edge, J.get('song') or {}),
               'bare': {str(si): bars(n, q, names, per) for si, (n, q) in new.items()}}, open(f'{D}/ongrid.json', 'w'))


if __name__ == '__main__': main(sys.argv[1])
