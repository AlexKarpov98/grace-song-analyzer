""""""
import sys, json, re, os
import numpy as np
D = sys.argv[1]
WBASS = float(os.environ.get('WBASS', 0.9))
PC = {'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3, 'E': 4, 'Fb': 4, 'E#': 5, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8, 'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11, 'Cb': 11, 'H': 11}


def parse(ch):
    m = re.match(r'^([A-H][#b]?)(.*?)(?:/([A-H][#b]?))?$', ch.strip())
    if not m or m.group(1) not in PC: return None
    q = m.group(2) or ''
    r = PC[m.group(1)]
    return r, bool(re.match(r'm(?!aj)', q)) or q.startswith('dim'), PC.get(m.group(3), r) if m.group(3) else r


J = json.load(open(f'{D}/rebuild-in.json')); PS = J['passes']
z = np.load(f'{D}/btc.npz'); P = np.exp(z['lp'])[:24]; tl = z['t']
bc = np.load(f'{D}/feat.npz')['bc'].astype(float); tb = np.arange(bc.shape[1]) * 512 / 22050
beats = np.array(json.load(open(f'{D}/beats.json'))['beats']); downs = np.array(json.load(open(f'{D}/beats.json'))['downbeats'])
det = 60 / np.median(np.diff(beats)); bpm = float(J.get('bpm') or 0)
SUB = 2 if bpm and det / bpm > 1.6 else 4                       # долі, знайдені вдвічі частіше, — це вже восьмі
if bpm and det / bpm < 0.62: SUB = 8
if len(beats) < 16: sys.exit('у треках не чути ритму')
grid, gpos = [], []
for i in range(len(beats) - 1):
    n = SUB * max(1, int(round((beats[i + 1] - beats[i]) / np.median(np.diff(beats)))))
    for j in range(n):
        grid.append(beats[i] + (beats[i + 1] - beats[i]) * j / n)
        gpos.append((0 if j % SUB == 0 else 1 if j % max(1, SUB // 2) == 0 else 2) if SUB > 2 else (0 if j == 0 and i % 2 == 0 else 1 if j == 0 else 2))
grid = np.array(grid); gpos = np.array(gpos); T = len(grid); U = float(np.median(np.diff(grid))) if T > 1 else 0.5; BEAT = 4 * U
isdown = np.array([len(downs) > 0 and np.min(np.abs(downs - g)) < 0.06 for g in grid])
edge = np.append(grid, grid[-1] + U)


def pool(X, tt):
    c = np.concatenate([np.zeros((X.shape[0], 1)), np.cumsum(X, 1)], 1)
    a = np.searchsorted(tt, edge[:-1]); b = np.searchsorted(tt, edge[1:]); b = np.maximum(b, np.minimum(a + 1, len(tt)))
    a = np.minimum(a, b - 1)
    return (c[:, b] - c[:, a]) / (b - a)


UP = pool(P, tl); UB = pool(bc, tb); UB = UB / np.maximum(1e-9, UB.sum(0))
sal = np.clip((UB.max(0) - 0.13) / 0.2, 0, 1) * 0.6              # бас чітко чути? (хрома розмазує час на ±0,2 с — вірити менше)
if os.path.exists(f'{D}/bassp.npz'):                             # ноти з самої басової доріжки — точні в часі
    bx = np.load(f'{D}/bassp.npz')['x'].astype(float); X = pool(bx, np.arange(bx.shape[1]) * 128 / 11025); e = X.sum(0)
    UB = np.where(e > 0.02, X / np.maximum(1e-9, e), UB); sal = np.where(e > 0.02, np.clip(e / 0.25, 0.3, 1) * WBASS, sal * 0.3)

# тональність треків − тональність тексту
h = np.bincount(UP.argmax(0)[UP.max(0) > 0.3], minlength=24).astype(float); tx = np.zeros(24)
for p in PS:
    for c in p['toks']:
        q = parse(c)
        if q: tx[2 * q[0] + q[1]] += 1
sc = [sum(h[2 * ((c // 2 + k) % 12) + c % 2] * tx[c] for c in range(24)) for k in range(12)]
SH = int(np.argmax(sc)) if max(sc) > 0 else 0


def emis(ch):
    r, mi, b = parse(ch); r = (r + SH) % 12; b = (b + SH) % 12
    c = 2 * r + int(mi)
    # той самий корінь інакше (мажор/мінор, sus) — теж трохи доказ; обернення (Eb/G) — і корінь акорду в басі
    pr = UP[c] + 0.35 * UP[2 * r + 1 - int(mi)]
    bs = UB[b] + (0.3 * UB[r] if b != r else 0)
    return np.log(np.minimum(pr, 1) + 0.03) * 0.5 + sal * np.log(bs + 0.04) * 0.45


FREE = np.log(0.35) * 0.5 + sal * np.log(0.2) * 0.45
G = lambda k, d: float(os.environ.get(k, d))
LOOPW, LOOP0, SKIP = G('LOOPW', 9), G('LOOP0', 1), G('SKIP', 10)
ENTER = np.where(gpos == 0, -G('E0', 1.2), np.where(gpos == 1, -G('E1', 2), -G('E2', 2.7))); ENTER[isdown] = -G('ED', .3)
HW, PW, HS, D1, D2 = G('HW', 1.2), G('PW', 2), G('HS', 0), G('D1', 1.5), G('D2', 0.5)   # D1, D2 — акорд лише на 16-ту, на восьму


def solve(plist, lo, hi, prior=None):
    """Вітербі по станах [вільно][акорди проходу]… на відрізку сітки lo..hi. → {(прохід, позиція): номер у сітці}, сума"""
    st = []; ex = []                                             # ex: (звідки від, до, куди) — вихід з повтору по колу будь-де
    for k, p, R in plist:
        st.append((k, -1, None)); n = len(p['toks']); a = len(st)
        for r in range(R):
            for j, c in enumerate(p['toks']): st.append((k, r * n + j, c))
        if R > 1: ex.append((a + n - 1, len(st) - 1, len(st)))
    st.append((-1, -1, None)); S = len(st); N = hi - lo; loop = {a + 1 for a, _, _ in ex}
    E = np.zeros((S, N)); EN = np.zeros((S, N)); g = grid[lo:hi]; cache = {}
    skip = np.zeros(S)
    for s, (k, j, c) in enumerate(st):
        if c is None: E[s] = FREE[lo:hi]; EN[s] = -1.0; skip[s] = 0; continue
        if c not in cache: cache[c] = emis(c)[lo:hi]
        p = PS[k]; n = len(p['toks'])
        e = cache[c].copy(); e[(g < p['t0'] - 0.6 * BEAT - 0.02) | (g > p['t1'] + 1.2 * BEAT)] = -40
        E[s] = e; EN[s] = ENTER[lo:hi].copy(); skip[s] = -SKIP
        ht = p['hint'][j % n]
        if s in loop: EN[s] -= LOOPW if p['words'] else LOOP0
        if ht is not None and p['words'] and j < n: d = np.abs(g - ht) / BEAT; EN[s] -= np.minimum(HW * d ** 2, 5) + HS * np.maximum(0, d - 2)   # далі від слова — дедалі дорожче
        if prior and (k, j) in prior: EN[s] -= np.minimum(PW * np.abs(g - prior[(k, j)]) / U, 3.5)
    dp = np.full(S, -1e9); dp[0] = E[0, 0]; bk = np.zeros((N, S), int)
    cs = np.concatenate([[0], np.cumsum(skip)]); ent = np.zeros(S, int); tok = np.array([x[2] is not None for x in st])
    for t in range(1, N):
        best = dp.copy(); arg = np.arange(S); age = t - ent; out_ = dp - np.where(tok, np.where(age <= 1, D1, np.where(age == 2, D2, 0)), 0)
        for d in range(1, 5):
            v = np.full(S, -1e9); v[d:] = out_[:-d] + EN[d:, t] + (cs[np.arange(d, S)] - cs[np.arange(1, S - d + 1)])
            m = v > best; best = np.where(m, v, best); arg = np.where(m, np.arange(S) - d, arg)
        for a, b, c in ex:
            i = a + int(np.argmax(dp[a:b + 1]))
            for q in (c, c + 1):
                if q < S and dp[i] + EN[q, t] > best[q]: best[q] = dp[i] + EN[q, t]; arg[q] = i
        dp = best + E[:, t]; bk[t] = arg; ent = np.where(arg == np.arange(S), ent, t)
    q = dp.copy(); keep = np.zeros(S, bool); keep[S - 2:] = True
    for a, b, c in ex:
        if c == S - 1: keep[a:b + 1] = True
    q[~keep] = -1e9; q[S - 1] += 4; s = int(np.argmax(q)); tot = dp[s]; path = [s]
    for t in range(N - 1, 0, -1): s = bk[t, s]; path.append(s)
    path = np.array(path[::-1]); on = {}
    for s in np.unique(path):
        if st[s][2] is not None: on[(st[s][0], st[s][1])] = lo + int(np.argmax(path == s))
    return on, tot


RR = []
for k, p in enumerate(PS):
    n = len(p['toks'])
    if n and not all(parse(c) for c in p['toks']): p['toks'] = []; p['hint'] = []; n = 0
    u = (p['t1'] - p['t0']) / U
    RR.append(1 if not n else max(1, min(3 if p['words'] else 8, int(u / (4 * n)))))
PL = [(k, p, RR[k]) for k, p in enumerate(PS)]
on, tot = solve(PL, 0, T)
# повтори тієї самої частини грають однаково: спільний ритм (медіана відступів від якоря) — підказка другому кроку
for _ in range(2):
    prior = {}
    for si in {p['si'] for p in PS if p['toks']}:
        ks = [k for k, p in enumerate(PS) if p['si'] == si and p['toks']]
        if len(ks) < 2: continue
        n = max(RR[k] * len(PS[k]['toks']) for k in ks)
        A = np.full((len(ks), n), np.nan)
        for a, k in enumerate(ks):
            for j in range(n):
                if (k, j) in on: A[a, j] = on[(k, j)]
        ref = int(np.argmax(np.isfinite(A).sum(1)))
        off = np.array([np.nanmedian(A[a] - A[ref]) if np.isfinite(A[a] - A[ref]).any() else np.nan for a in range(len(ks))])
        med = np.array([np.nanmedian(A[:, j] - off) if np.isfinite(A[:, j] - off).any() else np.nan for j in range(n)])
        for a, k in enumerate(ks):
            for j in range(RR[k] * len(PS[k]['toks'])):
                if np.isfinite(off[a]) and np.isfinite(med[j]):
                    u = int(round(med[j] + off[a]))
                    if 0 <= u < T: prior[(k, j)] = float(grid[u])
    on, tot = solve(PL, 0, T, prior)
# той самий акорд кілька разів поспіль — межі між ними не чути: ділимо порівну
seq = [(k, j) for k, p in enumerate(PS) for j in range(RR[k] * len(p['toks'])) if (k, j) in on]; tm = {q: float(grid[on[q]]) for q in seq}
nm = lambda q: parse(PS[q[0]]['toks'][q[1] % len(PS[q[0]]['toks'])])
i = 0
while i < len(seq):
    e = i + 1
    while e < len(seq) and seq[e][0] == seq[i][0] and nm(seq[e]) == nm(seq[i]): e += 1
    if e - i > 1:
        end = tm[seq[e]] if e < len(seq) and seq[e][0] - seq[i][0] <= 1 else PS[seq[i][0]]['t1']
        a = tm[seq[i]]
        if end > a + (e - i) * U:
            for x in range(i + 1, e): tm[seq[x]] = float(grid[np.argmin(np.abs(grid - (a + (end - a) * (x - i) / (e - i))))])
    i = e
def heard(a, b, ch):
    r, mi, bs = parse(ch); r = (r + SH) % 12; bs = (bs + SH) % 12
    u = np.arange(np.searchsorted(grid, a - 0.01), max(np.searchsorted(grid, b - 0.01), np.searchsorted(grid, a - 0.01) + 1)); u = u[u < T]
    if not len(u): return False
    m = sal[u] > 0.25                                            # бас чути — вирішує він, інакше корінь акорду
    return np.mean(np.where(m, UB[bs, u] >= 0.45, (UP[2 * r, u] + UP[2 * r + 1, u]) > 0.4)) >= 0.5


drop = set(); i = 0
while i < len(seq):
    e = i
    while e + 1 < len(seq) and seq[e + 1][0] == seq[i][0] and tm[seq[e + 1]] - tm[seq[e]] <= 0.55 * BEAT: e += 1
    if e - i >= 2:
        for x in range(i, e + 1):
            end = tm[seq[x + 1]] if x + 1 < len(seq) else tm[seq[x]] + BEAT
            if not heard(tm[seq[x]], min(end, tm[seq[x]] + BEAT), PS[seq[x][0]]['toks'][seq[x][1] % len(PS[seq[x][0]]['toks'])]): drop.add(seq[x])
    i = e + 1
out = []
for k, p in enumerate(PS):
    n = len(p['toks'])
    out.append([[round(tm[(k, j)], 2), j % n] for j in range(RR[k] * n) if (k, j) in on and (k, j) not in drop])
# що звучить у кожній клітинці сітки (для судді в rebuildlib.mjs): корінь акорду й нота басу — у тональності тексту, −1 — не чути
rt = UP[0::2] + UP[1::2]; hr = np.where(rt.max(0) > 0.35, (rt.argmax(0) - SH) % 12, -1); hb = np.where(sal > 0.25, (UB.argmax(0) - SH) % 12, -1)
units = [[round(float(g), 2), int(a), int(b)] for g, a, b in zip(grid, hr, hb)]


def fit(on):
    ev = sorted((u, parse(PS[k]['toks'][j % len(PS[k]['toks'])])) for (k, j), u in on.items())
    n = ok = 0; i = -1
    for u in range(T):
        while i + 1 < len(ev) and ev[i + 1][0] <= u: i += 1
        if i < 0 or (hr[u] < 0 and hb[u] < 0): continue
        n += 1; ok += ev[i][1][0] == hr[u] or ev[i][1][2] == hb[u]
    return ok / max(1, n)


# випадковий збіг: ті самі акорди в іншому порядку (навпаки, перемішані) — теж підганяються під звук; справжній порядок має помітно виграти
real = fit(solve(PL, 0, T)[0]); keep = [p['toks'] for p in PS]; hk = [p['hint'] for p in PS]; chance = []
for v in range(4):
    perm = {}
    for p in PS:
        n = len(p['toks'])
        if not n: continue
        if p['si'] not in perm: perm[p['si']] = list(range(n))[::-1] if v == 0 else list(np.random.default_rng(v * 100 + p['si']).permutation(n))
        p['toks'] = [p['toks'][x] for x in perm[p['si']]]; p['hint'] = [None] * n
    chance.append(fit(solve(PL, 0, T)[0]))
    for p, t, h in zip(PS, keep, hk): p['toks'], p['hint'] = t, h
json.dump({'dropped': len(drop), 'fit': real, 'chance': max(chance), 'units': units, 'shift': SH, 'beat': BEAT, 'reps': RR, 'passes': out, 'score': float(tot / T)}, open(f'{D}/rebuild.json', 'w'))
