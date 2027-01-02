"""Слух: які акорди грають у доріжках, коли в тексті їх бракує або вони не ті. Текст тут лише підказує назви.

Ознаки — модель акордів BTC (170 класів), гармонія й бас. Вага кожної ознаки (earmodel.json) вивчена на піснях, розмічених уважно вручну
і рахується відносно основи акорду, тож однакова в усіх тональностях.

  sense(ear.npz, bassp.npz, межі кроків)     — ознаки на кожному кроці
  hear(F, runs, per, voc)                    — акорди проходів: [[(крок, основа, мінор, бас)…], …]
  names(стани, акорди тексту, зсув, бемолі)  — назви: як у тексті пісні, решта — за тональністю
"""
import json, os, re, sys

import numpy as np

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
import bargrid as G  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); _m = os.environ.get('EAR_MODEL') or f'{HERE}/earmodel.json'
MODEL = json.load(open(_m)) if os.path.exists(_m) else None
Q = 14                      # якостей акорду в BTC на кожну основу
OWN = .4                    # власний звук проходу; решта — спільне всіх повторів
COST = (1.2, 1.6, 2.4, 4.)  # зміна на першій долі, на половині такту, на долі, між долями
MOVE, VOC, FLOOR = .35, .5, -6.
KEEP = .06                  # акорди тексту чути майже так само добре — лишаємо їх: у навчальних піснях це точніше за «завжди слух»
FLIP = 2.                   # мажор чи мінор того самого акорду: терції часто не чути (відкриті квінти) — тоді вірить тексту
ALIEN = 3.                  # акорд чужий і тексту, і тональності: лише коли звучить безсумнівно
TORN = .1                  # акорди тексту світяться не підряд частіше — у тексті бракує акордів на частині рядків
SURE = .55                  # чутно гірше — у доріжках майже тиша: там не вгадуємо, лишається текст


def pool(X, step, e):
    """Середнє кадрів (ознаки × кадри) між сусідніми межами e → кроки × ознаки."""
    c = np.concatenate([np.zeros((len(X), 1)), np.cumsum(X.astype(np.float64), 1)], 1); a = np.clip(np.round(np.asarray(e) / step).astype(int), 0, X.shape[1])
    lo, hi = a[:-1], np.minimum(np.maximum(a[1:], a[:-1] + 1), X.shape[1]); lo = np.minimum(lo, hi)
    return ((c[:, hi] - c[:, lo]) / np.maximum(1, hi - lo)).T


unit = lambda X: X / np.maximum(1e-6, np.linalg.norm(X, axis=1, keepdims=True))


def sense(z, bx, bstep, e):
    lp = pool(np.exp(z['lp'].astype(np.float32)), float(z['step']), e); hc = pool(z['hc'], float(z['step']), e); b = pool(bx, bstep, e)
    return {'b': (np.log(lp[:, :12 * Q].reshape(-1, 12, Q) + 1e-3) + 7).astype(np.float32), 'hc': unit(np.sqrt(hc)).astype(np.float32),
            'lo': unit(np.sqrt(pool(z['lo'], float(z['step']), e))).astype(np.float32), 'bn': (b / np.maximum(.05, b.sum(1, keepdims=True))).astype(np.float32),
            'mute': lp[:, 12 * Q:].sum(1) > .9}


KEYS = ('b', 'hc', 'lo', 'bn')


def share(F, runs):
    """Повтори тієї самої частини — разом: кожен крок проходу = своє + середнє всіх проходів."""
    o = {k: v.copy() for k, v in F.items()}; by = {}
    for si, a, b in runs: by.setdefault(si, []).append((a, b))
    for ks in by.values():
        if len(ks) < 2: continue
        n = max(b - a for a, b in ks)
        for k in KEYS:
            one = (-1,) + (1,) * (F[k].ndim - 1); M = np.zeros((n,) + F[k].shape[1:]); c = np.zeros(n)
            for a, b in ks: v = ~F['mute'][a:b]; M[:b - a] += F[k][a:b] * v.reshape(one); c[:b - a] += v
            M /= np.maximum(1, c).reshape(one)
            for a, b in ks: o[k][a:b] = OWN * F[k][a:b] + (1 - OWN) * M[:b - a]
    return o


def turn(F):
    """Ознаки відносно кожної з 12 основ: [крок, основа, ознаки] + лад пісні."""
    X = np.concatenate([F['b']] + [F[k][..., None] * 2 for k in KEYS[1:]], 2); R = np.stack([np.roll(X, -r, 1).reshape(len(X), -1) for r in range(12)], 1)
    k = F['hc'].mean(0) * 6; K = np.broadcast_to(np.stack([np.roll(k, -r) for r in range(12)]), (len(X), 12, 12))
    return np.concatenate([R, K], 2).astype(np.float32)


def emit(F, m=None):
    """log-імовірність кожного з 24 акордів (основа × 2 + мінор) на кожному кроці."""
    m = m or MODEL; s = (turn(F) @ np.asarray(m['W'], np.float32) + np.asarray(m['b'], np.float32)).reshape(-1, 24); x = s.max(1, keepdims=True)
    return np.maximum(s - x - np.log(np.exp(s - x).sum(1, keepdims=True)), FLOOR)


def moves(m=None):
    M = np.asarray((m or MODEL)['move']); return np.array([[M[j % 2][(k // 2 - j // 2) % 12][k % 2] for k in range(24)] for j in range(24)])


def steps(n, per, c=COST):
    q = max(1, per // 4) if per % 3 else max(1, per // 6)
    return np.array([c[0] if t % per == 0 else c[1] if t % per == per // 2 else c[2] if t % q == 0 else c[3] for t in range(n)])


def best(S, C, A):
    F = S[0].copy(); bk = []; I = np.arange(len(F))
    for t in range(1, len(S)):
        V = F[:, None] + A - C[t]; V[I, I] = F; j = V.argmax(0); bk.append(j); F = V[j, I] + S[t]
    j = int(np.argmax(F)); p = [j]
    for b in reversed(bk): j = int(b[j]); p.append(j)
    return p[::-1]


INV = 1.5                   # бас, який для цього акорду вже є в тексті пісні, трохи ймовірніший


def low(F, a, b, r, minor, m=None, voc=()):
    """Бас відрізка: на скільки півтонів вище за основу."""
    m = m or MODEL; g = lambda k: np.roll(F[k][a:b].mean(0), -r)
    own = np.array([INV * ((r, minor, (r + i) % 12) in voc) for i in range(12)])
    return int(np.argmax(np.stack([g('bn'), g('lo'), g('hc'), F['bn'][a:b].sum(1).mean() * np.ones(12)], 1) @ np.asarray(m['bw']) + np.asarray(m['bb'])[minor] + own))


def hear(F, runs, per, voc=None, m=None, E=None):
    """runs — [(частина, перший крок, за останнім)…]; voc — стани (основа × 2 + мінор), які є в тексті: вони трохи ймовірніші."""
    S = share(F, runs); E = emit(S, m) if E is None else E
    if voc: E = E - VOC * np.array([j not in voc for j in range(24)])
    if voc: E = E - FLIP * np.array([j not in voc and j ^ 1 in voc for j in range(24)])
    if voc: E = E - ALIEN * alien(E, voc)
    A = MOVE * moves(m); out = []
    for _, a, b in runs:
        if b <= a: out.append([]); continue
        p = best(E[a:b], steps(b, per)[a:], A); st = [t for t in range(len(p)) if t == 0 or p[t] != p[t - 1]]
        out.append([(a + t, p[t] // 2, p[t] % 2, (p[t] // 2 + low(S, a + t, a + u, p[t] // 2, p[t] % 2, m)) % 12) for t, u in zip(st, st[1:] + [len(p)])])
    return out


def line(R):
    """Сітка кроків: пів долі (повільні пісні) чи доля. R — (межі доль, які з них перші, доль у такті). → (межі кроків, кроків у такті, перший крок такту)"""
    edge, down, per = R; d = float(np.median(np.diff(edge)))
    if d > .42:
        mid = (edge[:-1] + edge[1:]) / 2; e = np.empty(2 * len(edge) - 1); e[::2] = edge; e[1::2] = mid; return e, 2 * per, np.flatnonzero(down) * 2
    return np.asarray(edge, float), per, np.flatnonzero(down)


def heardgrid(J, D):
    """Такти без кліка — долі, які чує beat_this: темп рівний; яка доля перша — скаже first()."""
    B = json.load(open(f'{D}/beats.json')); b = np.array(B['beats']); w = np.array(B['downbeats'])
    if len(b) < 32 or len(w) < 6: return None
    md = float(np.median(np.diff(b))); per = int(round(float(np.median(np.diff(w))) / md))
    if per == 2 and J.get('time') not in ('2/4', '6/8'): per = 4
    if per not in (2, 3, 4, 6): return None
    e = [b[0]]
    for x in b[1:]:                                                    # пропущені долі — рівно між сусідніми
        n = max(1, int(round((x - e[-1]) / md))); a = e[-1]; e += [a + (x - a) * k / n for k in range(1, n + 1)]
    return np.array(e), np.arange(len(e)) % per == 0, per


def first(E, e, per, beat, downs):
    """Перша доля такту, коли клік її не каже: та, з якої зміни акордів найчастіше потрапляють на початок і половину такту; голос — і за долями beat_this."""
    A = MOVE * moves(); ph = np.array([int(np.argmin(np.abs(e - x))) % per for x in downs]); out = []
    for p in range(0, per, beat):
        C = steps(len(E) + per, per)[per - p if p else 0:][:len(E)]; w = best(E, C, A); q = [(t, w[t]) for t in range(len(w)) if t == 0 or w[t] != w[t - 1]]
        out.append(value(E, C, A, q, 0, len(E)) + .15 * float((ph == p).sum()))
    return beat * int(np.argmax(out))


DIA = ((0, 0), (2, 1), (4, 1), (5, 0), (7, 0), (9, 1))


def alien(E, voc):
    """Акорди, яких немає ні в тексті пісні, ні в її тональності (за текстом, порівну — за звуком): 24 позначки."""
    w = np.exp(E).sum(0); w = w / w.sum(); fam = lambda k: {2 * ((k + r) % 12) + q for r, q in DIA}
    best = max(range(12), key=lambda k: (len(fam(k) & voc), sum(w[j] for j in fam(k)))); return np.array([j not in voc and j not in fam(best) for j in range(24)], float)


def meet(E, runs, per, top=1):
    """Мітка повтору буває на такт раніше чи пізніше за інші: зсуваємо його на цілий такт, коли так він звучить помітно схожіше на решту."""
    P = np.exp(E); R = [list(r) for r in runs]; by = {}
    for k, r in enumerate(R): by.setdefault(r[0], []).append(k)
    for ks in by.values():
        if len(ks) < 2: continue
        for _ in range(2):
            for k in ks:
                best_, at = None, 0
                for d in sorted(range(-top, top + 1), key=abs):
                    a, v = R[k][1] + d * per, []
                    if a < 0 or (k and a <= R[k - 1][1]): continue
                    for q in ks:
                        n = min(R[k][2] - a, R[q][2] - R[q][1])
                        if q != k and n >= 2 * per: v.append(float((P[a:a + n] * P[R[q][1]:R[q][1] + n]).sum(1).mean()))
                    if v and (best_ is None or np.mean(v) > best_ + .1): best_, at = np.mean(v), d
                if at:
                    R[k][1] += at * per
                    if k and R[k - 1][2] > R[k][1] or k and R[k - 1][2] == R[k][1] - at * per: R[k - 1][2] = R[k][1]
    return [tuple(r) for r in R]


def value(E, C, A, seq, a, b):
    """Скільки «чутності» набирає готова послідовність станів на відрізку a..b."""
    v = 0.0
    for i, (t, j) in enumerate(seq):
        u = seq[i + 1][0] if i + 1 < len(seq) else b; v += float(E[t:u, j].sum())
        if i: v += A[seq[i - 1][1], j] - C[t]
    return v


def usual(ns):
    """Звичайна довжина частини: та, що трапляється найчастіше; порівну — коротша (довший прохід — ще й програш після нього)."""
    return max(sorted(set(ns)), key=lambda n: (sum(abs(x - n) <= 1 for x in ns), -n))


def spans(runs, wa, e, words):
    """Скільки кроків від початку проходу до останнього слова частини — {частина: медіана проходів, де є і перше, і останнє слово}."""
    o = {}
    for si, a, b in runs:
        if si < 0 or b <= a or len(words[si]) < 2: continue
        A, Z = float(e[a]), float(e[min(b, len(e) - 1)]); w = {x[2]: x[0] for x in wa if x[1] == si and A - 1.5 <= x[0] < Z}
        if 0 in w and len(words[si]) - 1 in w: o.setdefault(si, []).append(int(np.searchsorted(e, w[len(words[si]) - 1])) - a)
    return {si: int(np.median(v)) for si, v in o.items()}


def together(F, runs, per, voc=None, m=None, alone=12., sung=(), low_=(), need=None):
    """sung — частини зі словами: їхня довжина — звичайна, а не найбільша; need — але не коротша, ніж співаються її слова (spans): повтор, обрізаний
    наступною міткою, частину не вкорочує.
    Акорди кожної частини — одні на всі повтори; прохід, де грають певно інше, має свої. → ({частина: [(крок, основа, мінор, бас)]}, [свої акорди проходу чи None])"""
    E = emit(F, m)
    if voc: E = E - VOC * np.array([j not in voc for j in range(24)])
    if voc: E = E - FLIP * np.array([j not in voc and j ^ 1 in voc for j in range(24)])
    if voc: E = E - ALIEN * alien(E, voc)
    A = MOVE * moves(m); by = {}; part, own = {}, [None] * len(runs)
    for k, (si, a, b) in enumerate(runs):
        if b > a: by.setdefault(si, []).append(k)
    for si, ks in by.items():
        ln = [runs[k][2] - runs[k][1] for k in ks]; n = usual([x for x in ln if x >= (need or {}).get(si, 0)] or [max(ln)]) if si in sung else max(ln); S = np.zeros((n, 24)); c = np.zeros(n); v = {x: np.zeros((n,) + F[x].shape[1:]) for x in KEYS}
        for k in ks:
            a, b = runs[k][1], min(runs[k][2], runs[k][1] + n); w = (~F['mute'][a:b]).astype(float); S[:b - a] += E[a:b] * w[:, None]; c[:b - a] += w
            for x in KEYS: v[x][:b - a] += F[x][a:b] * w.reshape((-1,) + (1,) * (F[x].ndim - 1))
        M = {x: v[x] / np.maximum(1, c).reshape((-1,) + (1,) * (v[x].ndim - 1)) for x in KEYS}; S = S / np.maximum(1, c)[:, None] * np.minimum(len(ks), 3) ** .5
        p = best(S, steps(n, per), A); st = [t for t in range(n) if t == 0 or p[t] != p[t - 1]]
        part[si] = [(t, p[t] // 2, p[t] % 2, (p[t] // 2 + low(M, t, u, p[t] // 2, p[t] % 2, m, low_)) % 12) for t, u in zip(st, st[1:] + [n])]
        for k in ks:
            a, b = runs[k][1], min(runs[k][2], runs[k][1] + n); X = E[a:b]; C = steps(b - a, per); mine = best(X, C, A); q = [(t, mine[t]) for t in range(b - a) if t == 0 or mine[t] != mine[t - 1]]
            if value(X, C, A, q, 0, b - a) - value(X, C, A, [(t, 2 * r + i) for t, r, i, _ in part[si] if t < b - a], 0, b - a) > alone * (1 + .02 * (b - a)):
                own[k] = [(t, j // 2, j % 2, (j // 2 + low(F, a + t, a + u, j // 2, j % 2, m, low_)) % 12) for (t, j), u in zip(q, [x[0] for x in q[1:]] + [b - a])]
            if runs[k][2] - a > n:                                       # довший прохід: далі — своє (програш під тією самою міткою чи ще одне коло)
                X = E[a + n:runs[k][2]]; w = best(X, steps(len(X), per), A); q = [(t, w[t]) for t in range(len(w)) if t == 0 or w[t] != w[t - 1]]
                more = [(n + t, j // 2, j % 2, (j // 2 + low(F, a + n + t, a + n + u, j // 2, j % 2, m, low_)) % 12) for (t, j), u in zip(q, [x[0] for x in q[1:]] + [len(w)])]
                head = own[k] or part[si]; own[k] = head + (more[1:] if more[0][1:3] == head[-1][1:3] else more)
    return part, own


NAME = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
FLAT, SHARP = {1: 'Db', 6: 'Gb'}, {3: 'D#', 8: 'G#', 10: 'A#'}


def state(ch):
    """Назва акорду → (основа, мінор, бас); sus — як мажор тієї самої основи."""
    p = G.parse(ch)
    return None if not p else (p[0], int((p[1][1] - p[0]) % 12 == 3), p[2])


def tune(E, text, c=(), mid=(), least=.1):
    """На скільки півтонів доріжки вище за текст — лише коли це чути помітно краще за «однаково». Спершу — за акордами, які вже стоять у часі (c):
    сусідні тональності мають майже ті самі акорди, і самого набору замало. Розмітка в часі не підходить у жодному тоні — за набором."""
    st = {state(x)[:2] for x in text if state(x)}
    if not st: return 0
    if len([x for x in c if state(x[1])]) >= 8:
        q = sorted(c, key=lambda x: x[0]); at = np.searchsorted([x[0] for x in q], mid, 'right') - 1; on = [state(q[j][1]) if j >= 0 else None for j in at]
        who = [np.array([x is not None and x[:2] == s for x in on]) for s in st]; who = [w for w in who if w.sum() > 1]   # кожен акорд важить однаково: один, що тягнеться пів пісні, тону не вирішує
        v = [float(np.mean([lit(c, E, mid, k)[w].mean() for w in who])) if who else 0. for k in range(12)]; k = int(np.argmax(v))
        if v[k] >= .25: return k if v[k] > v[0] + least else 0
    v = [float(E[:, sorted(2 * ((r + k) % 12) + q for r, q in st)].max(1).mean()) for k in range(12)]; k = int(np.argmax(v))
    return k if v[k] > v[0] + least else 0


def namer(text, heard):
    """Назва почутого акорду (у тоні тексту): така сама, як у тексті пісні; нового — за тональністю й тим, як пісню записано (дієзи чи бемолі)."""
    cnt = {}
    for c in text:
        s = state(c)
        if s: cnt.setdefault(s, {}).setdefault(c, 0); cnt[s][c] += 1
    sharp = sum(len(re.findall(r'[A-H]#', c)) for c in text); flat = sum(len(re.findall(r'[A-H]b', c)) for c in text)
    if sharp == flat:                                                    # з тексту не видно — за тональністю почутого
        h = np.zeros(12)
        for r, q, _ in heard: h[r] += 1; h[(r + (3 if q else 4)) % 12] += 1; h[(r + 7) % 12] += 1
        k = max(range(12), key=lambda k: sum(h[(k + x) % 12] for x in (0, 2, 4, 5, 7, 9, 11)) + .01 * h[k]); flat += k in (1, 3, 5, 8, 10); sharp += k in (2, 4, 6, 7, 9, 11)
    own = {}                                                             # ноту вже записано в тексті — тим самим знаком
    for c in text:
        for x in re.findall(r'(?:^|/)([A-H][#b]?)', c): own.setdefault(G.parse(x)[0], x)
    spell = lambda n: own.get(n) or (SHARP.get(n) if sharp > flat else FLAT.get(n) if flat > sharp else None) or NAME[n]

    def name(s):
        if s in cnt: return max(cnt[s], key=cnt[s].get)
        root = (s[0], s[1], s[0]); base = max(cnt[root], key=cnt[root].get) if root in cnt else spell(s[0]) + ('m' if s[1] else '')
        return base if s[2] == s[0] else f'{spell(s[0])}{"m" if s[1] else ""}/{spell(s[2])}'
    return name


def lit(c, E, mid, rot):
    """Чутність акорду, який світиться на кожному кроці (0 — нічого чи не акорд)."""
    P = np.exp(E); o = np.zeros(len(mid)); cur = sorted((x for x in c if state(x[1])), key=lambda x: x[0]); i = -1
    for k, t in enumerate(mid):
        while i + 1 < len(cur) and cur[i + 1][0] <= t + .02: i += 1
        if i >= 0: r, q, _ = state(cur[i][1]); o[k] = P[k, 2 * ((r + rot) % 12) + q]
    return o


def bars(n, seq, per):
    """Частина без слів — рядки тактів: «| [Bm] [G] | [D] | / |», по чотири."""
    cell = [' '.join(f'[{x}]' for t, x in seq if a <= t < a + per) or '/' for a in range(0, n, per)]
    return ['| ' + ' | '.join(cell[i:i + 4]) + ' |' for i in range(0, len(cell), 4)]


def sung(P, ks, runs, e, W, ears):
    """Час складів частини з записів: текст кладемо на літери, які чує модель (ukear), у кожному проході кожного запису. → [[час голосної кожного складу]…] від початку проходу"""
    import ukear
    got = []; most = max((len(P[k].get('at') or {}) for k in ks), default=0); ks = [k for k in ks if len(P[k].get('at') or {}) >= .7 * most]   # уривок частини не тягне склади повного проходу
    for k in ks:
        a, b = float(e[runs[k][1]]), float(e[min(runs[k][2], len(e) - 1)]); f = P[k].get('first'); n = P[k + 1].get('first') if k + 1 < len(P) else None
        lo = (f - .5 if f > a + 3 else min(a - .9, f - .3)) if f is not None and a - 4 < f < b else a - .9; hi = b + .25 if n is None or n > b else max(a + 1, n - .05)
        at = P[k].get('at') or {}; lit = sorted(at); some = [W[i] for i in lit] if len(W) > len(lit) >= max(3, .3 * len(W)) else W   # частину співають не всю — кладемо лише те, що звучить
        ids = lit if some is not W else list(range(len(W)))
        for em, off in ears:
            r = ukear.chars(some, lo - off, hi - off, em)
            if not r or any(x is None for x in r) or float(np.mean([x[1] for x in r])) < .25: r = None   # цей прохід співають інакше чи його не чути
            far = [abs(x[0][0][1] + off - at[i]) > .4 for i, x in zip(ids, r) if i in at] if r else []
            if len(at) >= .6 * len(ids) and (not r or np.mean(far) > .2): r = close(some, ids, at, em, off)   # літери розійшлись із часом слів, який звірено (на записі є чого в тексті немає)
            if not r: continue
            row = []
            for w, (ls, _) in zip(some, r):
                c = G.cuts(w); v = [i for i, x in enumerate(w) if x in G.VOW] or [0]; v = v[:len(c)] + [v[-1]] * (len(c) - len(v))
                row.append([max((x for x in ls if x[0] <= max(y, ls[0][0])), key=lambda x: x[0])[1] + off - a - .05 * (y > x0) for x0, y in zip(c, v)])
            got.append(row if some is W else [dict(zip(lit, row)).get(i) for i in range(len(W))])
    return [whole(W, got)] if any(x is None for r in got for x in r) else got


def close(W, ids, at, em, off):
    """Літери слів поруч із відомим часом слова: по кілька слів поспіль, кожен гурт — лише у своєму вікні. → як ukear.chars або None"""
    import ukear
    out = [None] * len(W); on = [j for j, i in enumerate(ids) if i in at]
    for n in range(0, len(on), 3):
        g = on[n:n + 3]; t = [at[ids[j]] for j in g]; b = at[ids[on[n + 3]]] if n + 3 < len(on) else t[-1] + 1.5; b = min(max(b, t[-1] + .3), t[-1] + 2.5); r = ukear.chars([W[j] for j in g], t[0] - .25 - off, b - off, em) or [None] * len(g)
        for j, x, y, z in zip(g, r, t, t[1:] + [b]):
            if x is None or abs(x[0][0][1] + off - y) > .4: m = max(1, len(W[j])); x = [[(q, y - off + min(z - y, 1.2) * .8 * q / m) for q in range(m)], .3]   # не чути — рівно до наступного слова
            out[j] = x
    if sum(x is not None for x in out) < len(out):                       # слово без часу — між сусідами
        for j, x in enumerate(out):
            if x is None: p = next((out[q][0][-1][1] for q in range(j - 1, -1, -1) if out[q]), None); n = next((out[q][0][0][1] for q in range(j + 1, len(out)) if out[q]), None); p = n - .4 if p is None else p; n = p + .6 if n is None else n; out[j] = [[(q, p + (n - p) * (q + 1) / (len(W[j]) + 1)) for q in range(max(1, len(W[j])))], .3]
    return out


def whole(W, rows):
    """Проходи, у кожному з яких частини слів немає: слово — медіана там, де його співають; якого не співають ніде — між сусідами."""
    o = [[float(np.median([r[i][j] for r in rows if r[i]])) for j in range(len(G.cuts(w)))] if any(r[i] for r in rows) else None for i, w in enumerate(W)]; on = [i for i, x in enumerate(o) if x]
    for i, w in enumerate(W):
        if o[i]: continue
        a = max([x for x in on if x < i], default=None); b = min([x for x in on if x > i], default=None); n = len(G.cuts(w))
        lo = o[a][-1] if a is not None else o[b][0] - .3 * (b + 1); hi = o[b][0] if b is not None else o[a][-1] + .3 * (len(W) - a); m = (b if b is not None else len(W)) - (a if a is not None else -1); q = i - (a if a is not None else -1)
        o[i] = [lo + (hi - lo) * (q + j / n) / m for j in range(n)]
    return o


def even(ln, W, T):
    """Часу слів немає зовсім (ще жодного запису): рядки ділять частину порівну, склади рядка — рівно в його перших трьох чвертях."""
    rows = [[w for w in l.split() if re.search(r'\w', w)] for l in ln]; rows = [r for r in rows if r]; out = []
    for i, r in enumerate(rows):
        n = sum(len(G.cuts(w)) for w in r); k = 0
        for w in r: m = len(G.cuts(w)); out.append([(i + .75 * (k + j) / n) * T / len(rows) for j in range(m)]); k += m
    return out


def intro(seq, t, per):
    """Програш під тією самою міткою, що й слова (перше слово — на кроці t, пізніше за такт): акорди, які відзвучали до співу, — окремим рядком тактів
    перед текстом, а не над першими складами. → (акорди над словами, [рядок тактів] або [])"""
    k = sum(b[0] <= t - .5 for b in seq[1:])
    return (seq, []) if t < 1.25 * per or k < 2 else (seq[k:], bars(seq[k][0], seq[:k], per))


def inword(P, ks, mid, c, base):
    """Акорди частини в годиннику її слів: у кожному проході акорд стоїть десь між двома словами, які там світяться, — туди ж він лягає й між їхніми
    складами (mid). Початок проходу й сталий крок для цього не потрібні: слова починають раніше чи пізніше, жива гра тягне. base — час акордів за сталим
    кроком: лише для тих, яких ніде не видно. → [с…] (медіана проходів) або None"""
    n = len(base); got = [[] for _ in range(n)]
    for k in ks:
        at = P[k].get('at') or {}; w = [(at[i], mid[i][0]) for i in sorted(at) if i < len(mid)]; w = [x for j, x in enumerate(w) if all(y[0] < x[0] for y in w[:j])]
        if len(w) < max(2, .5 * len(mid)): continue
        x, y = np.array(w).T
        for z in c:
            if len(z) > 2 and P[k]['t0'] - .35 <= z[0] < P[k]['t1'] - .05 and 0 <= z[2] < n: got[z[2]].append(float(np.interp(z[0], x, y)) + min(0, z[0] - x[0]) + max(0, z[0] - x[-1]))
    on = [j for j, g in enumerate(got) if g]
    if len(on) < max(1, .6 * n): return None
    t = [float(np.median(g)) if g else None for g in got]; d = {j: t[j] - base[j] for j in on}
    t = [x if x is not None else base[j] + float(np.interp(j, on, [d[q] for q in on])) for j, x in enumerate(t)]
    return t if all(a < b + .05 for a, b in zip(t, t[1:])) else None


def sits(lines, P, ks, c, skip=0):
    """Частка акордів, які в проходах звучать саме тоді, коли співають слово під ними (чи тягнуть попереднє аж до нього). skip — акорди програшу перед текстом."""
    at, n = [], 0
    for l in lines:
        w = [(m.start(), m.end()) for m in re.finditer(r'\S+', re.sub(r'\[[^\]]*\]', '', l)) if re.search(r'\w', re.sub(r'\[[^\]]*\]', '', l)[m.start():m.end()])]; x = 0
        for m in re.finditer(r'\[[^\]]*\]|[^\[]+', l):
            if m.group(0)[0] != '[': x += len(m.group(0)); continue
            j = next((j for j, (_, b) in enumerate(w) if x < b), None); at.append((n + j, 0) if j is not None else (n + len(w) - 1, 1))
        n += len(w)
    ok = []
    for k in ks:
        t = P[k].get('at') or {}; on = sorted(t.values())
        for z in c:
            if len(z) < 3 or not P[k]['t0'] - .35 <= z[0] < P[k]['t1'] - .05 or not 0 <= z[2] - skip < len(at): continue
            w, end = at[z[2] - skip]
            if w not in t: continue
            if end: ok.append(z[0] >= t[w] - .1); continue
            nxt = next((y for y in on if y > t[w]), 1e9); ok.append((t.get(w - 1, -1e9) + .1 <= z[0] or 0 <= t[w] - z[0] <= .2) and z[0] <= min(nxt, t[w] + 1.2) + .3)
    return float(np.mean(ok)) if ok else 0.


def retext(P, runs, seqs, e, song, take, per, ears=(), c=()):
    """Почуті акорди — над складами, які звучать під них (час слів — медіана всіх проходів); частина без слів — рядками тактів."""
    from ongrid import plain
    out, use = {}, {}
    for si in take:
        ks = [k for k, p in enumerate(P) if p['si'] == si and runs[k][2] > runs[k][1]]
        if not P[ks[0]]['words']: out[si] = bars(max(runs[k][2] - runs[k][1] for k in ks), seqs[si], per); continue
        if str(si) not in song: continue
        ln, _ = plain(song[str(si)]); W = [w for l in ln for w in l.split() if re.search(r'\w', w)]
        if W and ears:
            rs = sung(P, ks, runs, e, W, ears)
            if rs: use[si] = ln, rs, 'ear'; continue
        for key in ('ws', 'we'):                                          # слова, почуті в записі; немає — приблизний час із рядків
            got = [k for k in ks if len(P[k].get(key) or []) == len(W)]
            if got: break
        if not W: continue
        if not got: use[si] = ln, [even(ln, W, usual([runs[k][2] - runs[k][1] for k in ks]) * float(np.median(np.diff(e))))], ''; continue
        use[si] = ln, [[[x + .07 + (y - x) * j / n - float(e[runs[k][1]]) for j in range(n)] for w, (x, y) in zip(W, P[k][key]) for n in [len(G.cuts(w))]] for k in got], key
    lag = G.behind([([t for w in r for t in w], [float(t * np.median(np.diff(e))) for t, _ in seqs[si]]) for si, (_, rs, key) in use.items() if key == 'ws' for r in rs]); u = float(np.median(np.diff(e)))
    for si, (ln, rs, key) in use.items():
        mid = [[float(np.median([r[i][j] for r in rs])) for j in range(len(w))] for i, w in enumerate(rs[0])]
        for x, y in zip(mid, mid[1:]): y[:] = [max(v, x[-1] + .01) for v in y]
        q, row = intro(seqs[si], mid[0][0] / u if key else 0, per)
        new = G.onsyl(ln, mid, [[t * u, n] for t, n in q], lag if key == 'ws' else 0)
        ks = [k for k, p in enumerate(P) if p['si'] == si and runs[k][2] > runs[k][1]]; own = inword(P, ks, mid, c, [t * u for t, _ in seqs[si]]) if c and new else None; skip = len(seqs[si]) - len(q)
        if own:
            alt = G.onsyl(ln, mid, [[t, n] for t, (_, n) in zip(own[skip:], q)], 0)
            if alt and sits(alt, P, ks, c, skip) > sits(new, P, ks, c, skip) + .01: new = alt
        if new: out[si] = row + new
    return out


def blend(P, runs, new, old, take, e):
    """Частини зі слуху + решта, як була. Мітка частини — не пізніше за її перший акорд і не раніше за останній акорд попередньої."""
    T = lambda k: float(e[min(k, len(e) - 1)]); c, m = [], []
    lim = [(T(runs[k][1]) if p['si'] in take else p['t0']) for k, p in enumerate(P)] + [1e9]
    for k, p in enumerate(P):
        a, b = lim[k] - .05, lim[k + 1] - .05; c += [x for x in (new if p['si'] in take else old) if a <= x[0] < b]
    head = [x for x in old if x[0] < lim[0] - .05]; c = sorted(head + c, key=lambda x: x[0])
    for k, p in enumerate(P):
        t = min(p['t0'], lim[k] - .02) if p['si'] in take or k and P[k - 1]['si'] in take else p['t0']
        pre = max([x[0] for x in c if x[0] < lim[k] - .05], default=-9) + .06
        if t < pre and (p.get('first') is None or pre <= p['first'] - .05): t = min(pre, lim[k])
        m.append(round(max(t, m[-1] + .3 if m else t), 2))
    return c, m


def strangers(C, step, top=4.0):
    """Доріжки не з цієї пісні-версії: звучать в іншому тоні чи на пів секунди й більше осторонь решти (старий мікс, інша редакція).
    C — {назва: хрома 12×кадри, де мовчить — нулі}. → {назва: (зсув, с; тон)}; чужих не менше половини — невідомо, хто чужий: {}.
    Майже однакові доріжки (три редакції одного міксу) мають один голос."""
    def flat(x):
        on = x.any(0); y = np.where(on, x - x.mean(0), 0); return y / np.maximum(np.sqrt((y ** 2).sum(0)), 1e-9), on
    L = min((c.shape[1] for c in C.values()), default=0); C = {k: c[:, :L] / np.maximum(c[:, :L].sum(0), 1e-9) for k, c in C.items()}; out = {}; R = min(int(top / step), L // 2); same_ = {}
    for k in C:
        a, on = flat(C[k])
        for q in same_:
            b, om = flat(C[q])
            if (on & om).sum() > .5 * max(on.sum(), om.sum()) and float((a * b).sum() / (on & om).sum()) > .85: same_[q].append(k); break
        else: same_[k] = [k]
    C = {k: C[k] for k in same_}; n0 = len(C)
    while len(C) > 3:   # троє — ще не більшість
        worst = None
        for k in C:
            (x, on), (o, _) = flat(C[k]), flat(sum(C[q] for q in C if q != k))
            if on.mean() < .1: continue
            g = np.array([[float((np.roll(o[:, max(0, -d):L - max(0, d)], t, 0) * x[:, max(0, d):L - max(0, -d)]).sum() / max(1, on[max(0, d):L - max(0, -d)].sum())) for t in range(12)] for d in range(-R, R + 1)])
            d, t = np.unravel_index(int(g.argmax()), g.shape); lag = (d - R) * step; here = float(g[max(0, R - 1):R + 2, 0].max()); gain = float(g.max()) - here
            if g.max() >= .35 and (abs(lag) >= .5 and gain > .1 or t and gain > .15) and (worst is None or gain > worst[0]): worst = gain, k, (round(float(lag), 1), int(t))
        if not worst: break
        out[worst[1]] = worst[2]; del C[worst[1]]
    return {x: v for k, v in out.items() for x in same_[k]} if 2 * len(out) < n0 else {}


def hearing(files):
    """[[файл із літерами запису (ukear.cached), зсув запису, с]…] → [(літери, зсув)…]"""
    out = []
    for f, off in files:
        try: import ukear; em = ukear.cached(os.path.dirname(f))
        except Exception as ex: print(ex, file=sys.stderr); em = None
        if em: out.append((em, off))
        LOUD[id(em)] = os.path.dirname(f)
    return out


LOUD = {}   # літери запису → тека, де лежить його голос


def loudness(em):
    """Гучність голосу запису кроком .05 с: уже порахована (vox.json) або з vocals.wav; немає — None."""
    d = LOUD.get(id(em)); j, w = (f'{d}/vox.json', f'{d}/vocals.wav') if d else ('', '')
    if os.path.exists(j) and (v := json.load(open(j)).get('env')): return v
    if not os.path.exists(w): return None
    import soundfile as sf
    y, sr = sf.read(w, always_2d=True); y = y.mean(1); h = int(sr * .05); n = len(y) // h
    return np.sqrt((y[:n * h].reshape(n, h) ** 2).mean(1)).tolist()


def prolong(vo, ears):
    """Протяжні слова тривають, доки звучить голос (wordsure.held)."""
    import wordsure
    for em, off in ears:
        v = loudness(em)
        if v: vo['wa'], n = wordsure.held(vo['wa'], v, off); vo['moved'] += n; return n
    return 0


def inline(at, known, least=8):
    """Зсув запису міряно хибно: слова в ньому чути на сталу відстань від уже відомих. at, known — час тих самих слів. → поправка, с (0 — усе гаразд чи непевно)"""
    d = np.asarray(at, float) - np.asarray(known, float)
    if len(d) < least: return 0.
    m = float(np.median(d)); return m if abs(m) > .15 and (np.abs(d - m) < .35).mean() >= .6 else 0.


def agree(rel, near=.6):
    """Відступи слів від початку проходу в повторах частини: [{слово: с}…] → (спільний ритм {слово: с}, хто з ним згоден) або None — згодних менше двох."""
    def far(x, y):
        v = [y[i] - x[i] for i in x if i in y]; v = np.array(v)
        return float(np.median(v)) if len(v) >= max(3, .5 * min(len(x), len(y))) and (abs(v) < near).mean() >= .75 else None
    best = []
    for x in rel:
        ok = [k for k, y in enumerate(rel) if (f := far(x, y)) is not None and abs(f) < near]
        if len(ok) > len(best): best = ok
    if len(best) < 2 or 2 * len(best) < len([x for x in rel if x]): return None
    return {i: float(np.median([rel[k][i] for k in best if i in rel[k]])) for i in set().union(*(rel[k] for k in best))}, best


def rising(js, v):
    """Найдовший ряд зі зростанням: слова сусіднього проходу, що зайшли у вікно, у нього не потрапляють."""
    L = []
    for i, x in enumerate(v): L.append(max((L[q] for q in range(i) if v[q] < x), key=len, default=[]) + [js[i]])
    return max(L, key=len, default=[])


def closer(E, R, ks, a, x, b, least=.05):
    """Чи звучить прохід, початий з кроку x, схожіше на проходи ks, ніж початий з a."""
    if E is None or x < 0: return False
    Q = np.exp(E); v = [[], []]
    for k in ks:
        n = min(b - max(a, x), R[k][2] - R[k][1])
        if n > 0: [v[i].append(float((Q[s:s + n] * Q[R[k][1]:R[k][1] + n]).sum(1).mean())) for i, s in enumerate((a, x))]
    return bool(v[0]) and np.mean(v[1]) > np.mean(v[0]) + least


def square(P, runs, e, per, W, wa, hear, gone=None, E=None):
    """Повтор, що не сходиться з рештою повторів: або слова стоять не там (у записі їх чути на місці решти) — переставляємо слова, або мітка частини
    на кілька тактів осторонь — пересуваємо її до слів; на пів такту — лише коли й звук (E) там схожіший на решту повторів. hear(слова, від, до) → [{'t', 'p'}…]. → (проходи, слова)"""
    R = [list(r) for r in runs]; wa = [list(w) for w in wa]; bar = float(e[per] - e[0]); T = lambda k: float(e[min(k, len(e) - 1)]); by = {}
    for k, p in enumerate(P):
        if p['si'] >= 0 and R[k][2] > R[k][1] and p['si'] < len(W) and len(W[p['si']]) >= 4: by.setdefault(p['si'], []).append(k)
    for si, ks in by.items():
        if len(ks) < 3: continue   # двоє не згодні — невідомо, хто правий
        rel, at = [], []
        for k in ks:
            js = [j for j, w in enumerate(wa) if w[1] == si and P[k]['t0'] - .9 <= w[0] < P[k]['t1'] + .3]; h = {wa[j][2]: j for j in rising(js, [wa[j][2] for j in js])}
            at.append(h); rel.append({i: wa[j][0] - T(R[k][1]) for i, j in h.items()})
        g = agree(rel)
        if not g: continue
        beat, ok = g
        for q, k in enumerate(ks):
            if q in ok or not rel[q]: continue
            v = [rel[q][i] - beat[i] for i in rel[q] if i in beat]
            if len(v) < 3: continue
            off = float(np.median(v)); a0 = T(R[k][1]); got = []; sib = [ks[j] for j in ok]
            move = lambda x: (k == 0 or x > R[k - 1][1]) and x + per <= R[k][2]
            def shift(x):
                if x == R[k][1]: return
                R[k][1] = x; P[k]['t0'] = T(x)
                if k: R[k - 1][2] = x; P[k - 1]['t1'] = T(x)
            for n in (0, 1, -1, 2, -2):
                x = R[k][1] + n * per // 2
                if n and not move(x) or n % 2 and (per % 2 or not closer(E, R, sib, R[k][1], x, R[k][2])): continue
                a = T(x); r = hear(W[si], a + min(beat.values()) - .6, a + max(beat.values()) + 1.2) or []
                fit = [y is not None and i in beat and abs(y['t'] - a - beat[i]) < .5 for i, y in enumerate(r)]
                if len(r) == len(W[si]) and sum(fit) >= .7 * len(r): got.append((float(np.mean([y['p'] if y else 0 for y in r])) + .05 * (n == 0), x, a, r, fit))
            best = max(got, key=lambda g: g[0], default=None)
            if best and best[0] >= .3:
                _, x, a, r, fit = best; drop = set(at[q].values()); dur = {i: wa[j][3:] for i, j in at[q].items()}; z = next(iter(dur.values())); shift(x)
                wa = [w for j, w in enumerate(wa) if j not in drop] + [[round(y['t'] if f else a + beat[i], 2), si, i, *dur.get(i, z)] for i, (y, f) in enumerate(zip(r, fit)) if f or i in beat]
                wa.sort(key=lambda w: w[0])
                if gone is not None: gone.append((si, a0 + min(beat.values()) + min(off, 0) - .4, a0 + max(beat.values()) + max(off, 0) + .4))
                break   # номери слів змінились — решту повторів цієї частини побачить наступне коло
            n = round(2 * off / bar)
            if 1 <= abs(n) <= 8 and abs(off - n * bar / 2) < .6 and np.mean([abs(x - off) < .6 for x in v]) >= .6:
                x = R[k][1] + n * per // 2
                if move(x) and not (n % 2 and (per % 2 or not closer(E, R, sib, R[k][1], x, R[k][2]))): shift(x)
    return [tuple(r) for r in R], wa


def whose(D, P):
    """Слова й записи розходяться на сталий час D (по записах): хибні слова чи зсув запису? Кілька записів кажуть те саме — слова. Запис один — слова,
    якщо після зсуву вони лишаються у своїх частинах. → на скільки пересунути слова (0 — слова на місці, правимо зсуви записів)."""
    if not D or not all(D) or max(D) - min(D) > .25: return 0.
    d = float(np.median(D))
    if len(D) > 1: return d
    t = [(w[0] + d, p) for p in P for w in p.get('ws') or []]
    return d if t and np.mean([p['t0'] - .7 <= x < p['t1'] + .3 for x, p in t]) >= .95 else 0.


def slided(J, wa, l, ln):
    """Рядки слайдів за словами (wordsure.rows)."""
    import wordsure
    from ongrid import plain
    W = J['words']
    rows = [[re.findall(r'\S+', l) for l in plain(J['song'][str(si)])[0]] if str(si) in J['song'] else [] for si in range(len(W))]; rows = [[[w for w in r if re.search(r'\w', w)] for r in x] for x in rows]
    return wordsure.rows(l, ln, wa, [r if sum(map(len, r)) == len(W[i]) else [] for i, r in enumerate(rows)])


def ragged(rows):
    """Яка частка акордів проходів світиться не підряд: без номера або номер не наступний за попереднім. rows — [[номер чи None…] проходу…]."""
    bad = n = 0
    for r in rows:
        for a, b in zip([-1, *r], r): n += 1; bad += b is None or b != (a if a is not None else -9) + 1
    return bad / n if n else 0.


def number(row, seq, per, late):
    """Проходу з власними акордами — номери акордів тексту: та сама назва в тому самому місці частини (± пів такту). Немає такого — без номера:
    чужий номер світив би інший рядок. Довший прохід може піти по ще одному колу. row, seq — [[крок, назва]…]. → [номер чи None…]"""
    out, j, base = [], -1, 0
    for t, n in row:
        if j == len(seq) - 1 and j > 0 and seq[0][1] == n and not late(t): j, base = -1, t - seq[0][0]
        q = min((x for x in range(j + 1, len(seq)) if seq[x][1] == n and abs(seq[x][0] + base - t) <= per / 2), key=lambda x: abs(seq[x][0] + base - t), default=None)
        out.append(q); j = j if q is None else q
    return out


def late(vo, si, t, near=1.5):
    """Чи співають біля миті t другу половину частини: тоді перший акорд частини світити не можна — він стоїть над її початком."""
    w = [x[2] for x in (vo or {}).get('wa', []) if x[1] == si]; now = [x[2] for x in (vo or {}).get('wa', []) if x[1] == si and abs(x[0] - t) < near]
    return bool(now) and min(now) > max(w) / 2


def started(P, wa):
    for p in P:
        t = [w[0] for w in wa if w[1] == p['si'] and p['t0'] - .7 <= w[0] < p['t1'] - .05]
        if t: p['first'] = min(t)
        p['at'] = {w[2]: w[0] for w in sorted(wa, key=lambda x: -x[0]) if w[1] == p['si'] and p['t0'] - .7 <= w[0] < p['t1'] - .05}   # слово → коли його співають


def twice(J, least=4, most=.6):
    """Частину співають двічі поспіль під однією міткою: у часі слова йдуть майже до кінця тексту й починаються знову з перших. → скільки проходів додано
    (J['passes'] ділимо там, де починається нове коло)."""
    P, out, more = J['passes'], [], 0
    for p in P:
        n = len((J.get('words') or [[]] * (p['si'] + 1))[p['si']]) if p['si'] >= 0 else 0; w = sorted([x for x in J.get('wa') or [] if x[1] == p['si'] and p['t0'] - .7 <= x[0] < p['t1'] - .05], key=lambda x: x[0]); cut, seen, head = [], set(), w[0][0] if w else 0
        for j, x in enumerate(w):
            if n >= least and x[2] <= 1 and x[0] - head >= 3 and len(seen) >= most * n and max(seen) >= n - 2 and len({y[2] for y in w[j:] if y[0] < x[0] + 60}) >= most * n: cut.append(j); seen = set(); head = x[0]
            seen.add(x[2])
        t = [p['t0']] + [max(w[j][0] - .3, w[j - 1][0] + .05) for j in cut] + [p['t1']]
        for a, b in zip(t, t[1:]):
            q = {**p, 't0': a, 't1': b}
            if cut:
                own = [x for x in w if a - (.7 if a == p['t0'] else 0) <= x[0] < b]; q['first'] = own[0][0] if own else None; q.pop('ws', None); q.pop('we', None)
                if [x[2] for x in own] == list(range(n)): q['ws'] = [[x[0], x[0] + (x[3] if len(x) > 3 else .3)] for x in own]
            out.append(q)
        more += len(cut)
    J['passes'] = out; return more


def skipped(J, src, near=.4, sure=.75, heard=.35):
    """Частину заспівали, а в розмітці такого проходу немає: після останнього слова — довге місце без слів (чи ціла частина без слів), а в записі там
    усі слова іншої частини в тому самому ритмі, що й у її відомому проході. Додаємо прохід зі словами й акордами того відомого. src — як у wordsure.fill.
    → [(сек, частина)…]; J['passes'], J['wa'], J['c'] змінено на місці."""
    W, P, new = J.get('words') or [], J['passes'], []; wa = J['wa'] = [list(w) for w in J.get('wa') or []]; full = {}
    inside = lambda p: sorted([w for w in wa if w[1] == p['si'] and p['t0'] - .7 <= w[0] < p['t1'] - .05], key=lambda w: w[2])
    for p in P:
        w = inside(p)
        if p['si'] >= 0 and len(W[p['si']]) >= 6 and [x[2] for x in w] == list(range(len(W[p['si']]))): full.setdefault(p['si'], (p, w))
    k = 0
    while k < len(P) and len(new) < 12:
        p = P[k]; w = [x[0] for x in wa if p['t0'] - .7 <= x[0] < p['t1'] - .05]; a = max(w) + .25 if w else p['t0']; b = p['t1']; best = None
        if (p.get('words') and not w) or b - a < 6: k += 1; continue
        for si, (q, f) in full.items():
            n = len(f)
            if f[-1][0] - f[0][0] > b - a + .5: continue
            for em, off, align in src:
                if a - off < 0: continue
                r = align(W[si], a - off, b + .5 - off) or []
                if len(r) != n: continue
                d = [x['t'] + off - y[0] if x else None for x, y in zip(r, f)]; known = sorted(x for x in d if x is not None)
                if len(known) < .8 * n: continue
                mid = known[len(known) // 2]; ok = sum(x is not None and abs(x - mid) < near for x in d) / n; c = sum(x['p'] if x else 0 for x in r) / n
                if ok >= sure and c >= heard and a - .3 <= f[0][0] + mid and f[-1][0] + mid < b + .3 and (best is None or ok * c > best[0]): best = ok * c, si, q, f, mid
        own = [x for x in inside(p)] if p['si'] >= 0 and w else []; rest = W[p['si']][own[-1][2] + 1:] if own else []
        if best and len(rest) >= 2:                                       # тут доспівують саму цю частину: її кінця в розмітці просто бракує
            for em, off, align in src:
                r = align(rest, a - off, b + .5 - off) or [] if a - off >= 0 else []
                if len(r) == len(rest) and sum(x['p'] if x else 0 for x in r) / len(r) >= max(heard, .9 * best[0]): best = None; break
        if not best: k += 1; continue
        _, si, q, f, d = best; t0 = max(p['t0'], a - .2, q['t0'] + d); end = min(b, max(f[-1][0] + d + .6, q['t1'] + d)); add = {**q, 't0': t0, 't1': b, 'last': True, 'first': f[0][0] + d, 'hint': []}; add.pop('ws', None); add.pop('we', None)
        tail = [{**p, 't0': end, 't1': b}] if not p.get('words') and b - end >= 6 else []
        if tail: add['t1'] = end
        else: end = b
        P[k:k + 1] = ([{**p, 't1': t0}] if t0 - p['t0'] > 1 else []) + [add] + tail; wa += [[round(x[0] + d, 2), *x[1:]] for x in f]
        J['c'] = sorted([x for x in J['c'] if not t0 - .3 <= x[0] < end - .3] + [[round(x[0] + d, 2), *x[1:]] for x in J['c'] if q['t0'] - .3 <= x[0] < q['t1'] - .3 and t0 - .3 <= x[0] + d < end - .3], key=lambda x: x[0])
        new.append((round(t0, 2), si)); k = next(i for i, x in enumerate(P) if x is add)
    wa.sort(key=lambda x: x[0]); return new


def lay(wa, song, W, em, off, end, gap=8., sure=.45, one=.6, P=()):
    """Слова, яких у розмітці бракує довше за gap секунд чи які стоять урозкид (кінець частини, за ним — середина), — за картою рядків запису (ukear.sing).
    Проходи, де слова йдуть по порядку, не чіпаємо; уривок, менший за половину частини, не перебиває іншої частини (P — проходи розмітки), і менше слів, ніж
    стояло, не ставимо. → (слова, [проходи: [слово…]…], слова, що стояли не на місці)"""
    import ukear
    lines, part, base = [], [], []; runs = []
    for si in sorted(song, key=int):
        n = 0
        for l in song[si]:
            ws = [w for w in re.sub(r'\[[^\]]*\]', '', l).split() if re.search(r'\w', w)]
            if ws and not l.strip().startswith('|'): lines.append(ws); part.append(int(si)); base.append(n); n += len(ws)
        if n != len(W[int(si)]) and W[int(si)]: return wa, [], []
    for w in sorted(wa, key=lambda x: x[0]):
        r = runs[-1] if runs else None
        if r and r[-1][1] == w[1] and w[2] >= r[-1][2] and w[0] - r[-1][0] < gap:
            if w[2] != r[-1][2]: r.append(w)
        else: runs.append([w])
    good = [r for r in runs if len(r) >= min(12, .5 * len(W[r[0][1]]))]; kept = sorted((w for r in good for w in r), key=lambda x: x[0]); loose = [w for r in runs if not any(r is x for x in good) for w in r]
    a = max(0, off); E, dt, voc, bl = em; new = []; prev = None
    for w in kept + [None]:
        x = w[0] if w else end; lo, hi = a + (.15 if prev else 0), x - .15; t, a, q, prev = a, max(a, x), prev, w
        if x - t < gap: continue
        i0 = max(0, int((lo - off) / dt)); got = []
        for l, ws in ukear.sing(lines, part, (E[i0:max(0, int((hi - off) / dt))], dt, voc, bl), after=max([l for l in range(len(lines)) if q and part[l] == q[1] and base[l] <= q[2]], default=None)):
            if not ws: continue
            p = float(np.mean([y[2] for y in ws])); X = [[round(y[1] + i0 * dt + off, 2), part[l], base[l] + y[0], round(max(.06, y[3] - y[1]), 2)] for y in ws]
            if got and got[-1][0] == l - 1 and part[l - 1] == part[l] and X[0][0] - got[-1][2][-1][0] < gap: got[-1][0] = l; got[-1][1].append(p); got[-1][2] += X
            else: got.append([l, [p], X])
        host = lambda t: next((q for q in reversed(P) if q['t0'] <= t + .7), None); fits = lambda X: 2 * len(X) >= len(W[X[0][1]]) or not (host(X[0][0]) or {}).get('words') or host(X[0][0])['si'] == X[0][1]
        got = [X for l, p, X in got if np.mean(p) >= (sure if len(p) > 1 else one) and len(X) >= min(6, len(W[X[0][1]])) and fits(X)]
        if sum(map(len, got)) >= sum(lo <= w[0] < hi for w in loose): new += got
    t = [w[0] for X in new for w in X]; back = [w for w in loose if not t or min(abs(w[0] - y) for y in t) > 3]
    return sorted(kept + [w for X in new for w in X] + back, key=lambda x: x[0]), new, [w for w in loose if not any(w is b for b in back)]


def relay(J, wa, new):
    """Мітки частин і акорди під знайдені проходи (lay): прохід починається зі своїх слів, а не там, де стояла стара мітка."""
    P = J['passes']; old = [dict(p) for p in P]; mine = lambda p, w: [x for x in w if x[1] == p['si'] and p['t0'] - .7 <= x[0] < p['t1'] - .05]
    for X in new:
        si, a, b = X[0][1], X[0][0] - .3, X[-1][0] + .6; full = [q for q in old if q['si'] == si]; src = max(full, key=lambda q: len(mine(q, J.get('wa') or [])), default=None); k = max([j for j, p in enumerate(P) if p['t0'] <= a + .3], default=0); p = P[k]
        before = [x[2] for x in mine(p, wa) if x[0] < a]
        if p['si'] == si and before and max(before) < X[0][2]: continue  # та сама частина просто триває
        near = next((j for j in (k, k + 1) if j < len(P) and P[j]['si'] == si and abs(P[j]['t0'] - a) < 4), None)
        if near is not None:                                             # мітка вже поруч — лишається вона
            P[near]['first'] = X[0][0]; continue
        add = {**(src or p), 'si': si, 't0': a, 't1': p['t1'], 'first': X[0][0], 'last': True, 'hint': []}; add.pop('ws', None); add.pop('we', None)
        if src is None: add['toks'] = []; add['words'] = len((J.get('words') or [])[si])
        head = [{**p, 't1': a}] if a - p['t0'] > 1 and (not p.get('words') or any(x[0] < a for x in mine(p, wa))) else []
        if not head: add['t0'] = p['t0'] if a - p['t0'] < 1 or p.get('words') and a - p['t0'] < 8 else a
        gone = not head and add['t0'] > p['t0']
        tail = [{**p, 'si': p['si'] if not p.get('words') else -1, 'toks': [] if p.get('words') else p['toks'], 'words': 0, 't0': b, 't1': p['t1'], 'first': None}] if p['t1'] - b >= 8 and not any(b < x[0] < p['t1'] - .05 for x in wa) else []
        if tail: add['t1'] = b
        for x in tail: x.pop('ws', None); x.pop('we', None)
        P[k:k + 1] = ([{**p, 'si': -1, 'toks': [], 'words': 0, 't1': a, 'first': None}] if gone else head) + [add] + tail
        f = {x[2]: x[0] for x in mine(src, J.get('wa') or [])} if src else {}; d = [x[0] - f[x[2]] for x in X if x[2] in f]
        if len(d) >= 4:                                                  # акорди — ті, що в проході, який уже розмічено
            d = float(np.median(d)); lo, hi = add['t0'] - .3, add['t1'] - .3; c = [[round(x[0] + d, 2), *x[1:]] for x in J['c'] if src['t0'] - .3 <= x[0] < src['t1'] - .3 and lo <= x[0] + d < hi]
            if c: J['c'] = sorted([x for x in J['c'] if not lo <= x[0] < hi] + c, key=lambda x: x[0])
    for p, q in zip(P, P[1:]): p['t1'] = q['t0']


def mend(P, wa, ears, least=2, near=.5, full=.6):
    """Рядок між почутими рядками того самого проходу, якого не розібрали: співають (мовлення не менше full від того самого рядка в іншому проході),
    тож час слів — з того проходу, зсунутий за сусідніми словами. Тихо, сусідні слова розійшлись понад near с чи там чути щось інше — не чіпаємо. → (wa, [(с, частина, слів)…])"""
    V = [(1 - np.exp(np.asarray(em[0])[:, em[3]].astype(np.float64)), em[1], off) for em, off in ears]; R = []; out = []
    for p in P: R.append({w[2]: w[0] for w in wa if w[1] == p['si'] and p['t0'] - .7 <= w[0] < p['t1'] - .05} if p['si'] >= 0 and p.get('words') else {})
    def talk(a, b): return [float(x.mean()) if len(x := v[max(0, int((a - off) / st)):max(0, int((b - off) / st))]) else 0. for v, st, off in V]
    for k, p in enumerate(P):
        at = R[k]; i = 0; n = p.get('words') or 0
        while at and i < n:
            if i in at: i += 1; continue
            j = i
            while j + 1 < n and j + 1 not in at: j += 1
            best = None
            for q, r in enumerate(R):
                if q == k or P[q]['si'] != p['si'] or j - i + 1 < least or any(x not in r for x in range(i, j + 1)): continue
                side = [max((x for x in at if x < i and x in r), default=None), min((x for x in at if x > j and x in r), default=None)]; d = [at[x] - r[x] for x in side if x is not None and min(abs(x - i), abs(x - j)) <= 8]
                if not d or max(d) - min(d) > near: continue
                t = [r[x] + d[0] + (d[-1] - d[0]) * (x - i + 1) / (j - i + 2) for x in range(i, j + 1)]
                if t[0] < p['t0'] - .7 or t[-1] > p['t1'] - .05 or any(t[0] - .15 < w[0] < t[-1] + .15 for w in wa): continue
                v = [a / max(1e-6, b) for a, b in zip(talk(t[0], t[-1] + .4), talk(r[i], r[j] + .4))]
                if v and max(v) >= full and (best is None or len(d) > best[0]): best = (len(d), t)
            if best: out.append((best[1][0], p['si'], j - i + 1)); wa = wa + [[round(t, 2), p['si'], x, .5] for x, t in zip(range(i, j + 1), best[1])]
            i = j + 1
    return sorted(wa, key=lambda w: w[0]), out


def unsung(P, wa, ears, hush=.45, chat=2.):
    """Прохід частини зі словами, де не чути жодного слова: там грають без співу (мовлення менше за hush звичайного) або вже говорять (понад chat разів більше).
    Грають — це програш: безслівна частина з тими самими акордами (немає такої — лишаємо); говорять — частини немає (-1). Чути, та не розібрали, — не чіпаємо. → [(с, частина)…]"""
    lit = [len({w[2] for w in wa if w[1] == p['si'] and p['t0'] - .7 <= w[0] < p['t1'] - .05}) for p in P]; out = []; R = []
    for em, off in ears:
        v = 1 - np.exp(np.asarray(em[0])[:, em[3]].astype(np.float64)); d = []
        for p in P: x = v[max(0, int((p['t0'] + .3 - off) / em[1])):max(0, int((p['t1'] - .3 - off) / em[1]))]; d.append(float(x.mean()) if len(x) * em[1] > 1 else None)
        sung = [x for x, p, n in zip(d, P, lit) if x is not None and p.get('words') and n > .6 * p['words']]
        if len(sung) >= 3: R.append([x if x is None else x / max(1e-6, float(np.median(sung))) for x in d])
    for k, p in enumerate(P):
        r = [x[k] for x in R if x[k] is not None]
        if p['si'] < 0 or not p.get('words') or lit[k] or not r or not (max(r) < hush or min(r) > chat and p['words'] >= 10): continue
        same = next((q for q in P if q['si'] >= 0 and not q.get('words') and q['toks'] and [state(x) for x in q['toks']] == [state(x) for x in p['toks']]), None)
        if not same and max(r) < hush: continue                                # грають, а такої частини без слів немає: хай акорди лишаються видні
        out.append((p['t0'], p['si']))
        p.update(si=same['si'] if same else -1, toks=same['toks'] if same else [], words=0, first=None); p.pop('ws', None); p.pop('we', None)
    return out


def voiced(J, ears):
    """Час слів: чого в розмітці бракує — додаємо з записів, решту звіряємо (wordsure). → {'wa', 'l', 'ln'} або None"""
    import ukear, wordsure
    W = J.get('words') or []
    D = []
    for em, off in ears:
        at, known = [], []
        for p in J['passes']:
            ws = p.get('ws') or []; r = ukear.align(W[p['si']], p['t0'] - .9 - off, p['t1'] + 3.5 - off, em) if ws and W and len(ws) == len(W[p['si']]) else None
            for x, w in zip(r or [], ws):
                if x and x['p'] >= .5: at.append(x['t'] + off); known.append(w[0])
        D.append(inline(at, known))
    d = whose(D, J['passes'])
    if d:
        for k in ('wa', 'l', 'ln'): J[k] = [[round(x[0] + d, 2), *x[1:]] for x in J[k]] if J.get(k) else J.get(k)
        for p in J['passes']: p['ws'] = [[x + d for x in w] for w in p['ws']] if p.get('ws') else p.get('ws')
        print(f'час слів пересунуто на {d:+.2f} с: так їх чути в записах')
    else:
        for n, x in enumerate(D):
            if x: em, off = ears[n]; ears[n] = (em, off - x); print(f'зсув запису {off:+.2f} → {off - x:+.2f} с')
    src = [(em, off, lambda t, a, b, em=em: ukear.align(t, a, b, em)) for em, off in ears]
    if not W or not src: return None
    more = skipped(J, src)
    if more: print('співають, а в розмітці не було: ' + ', '.join(f'частина {si + 1} о {t:.0f} с' for t, si in more))
    marks = [[p['t0'], p['si']] for p in J['passes']] + [[J['passes'][-1]['t1'], -1]]; h = .3
    wa, n = wordsure.fill(J.get('wa') or [], W, marks, src, h); wa, n2 = wordsure.lend(wa, W, marks, src, h); n += n2; wa, m = wordsure.seams(wa, W, src, h); wa, k = wordsure.settle(wa, [wordsure.listen(wa, W, *x) for x in src], h)
    em, off = ears[0]; wa2, laid, out = lay(wa, J.get('song') or {}, W, em, off, min(J['passes'][-1]['t1'], len(em[0]) * em[1] + off), P=J['passes'])
    if laid:
        relay(J, wa2, laid); wa = wa2; print('слова за картою рядків: ' + ', '.join(f'частина {X[0][1] + 1} о {X[0][0]:.0f} с ({len(X)})' for X in laid) + (f'; не на місці стояло {len(out)}' if out else ''))
    wa = [w for j, w in enumerate(wa) if not any(w[1:3] == q[1:3] and w[0] - q[0] < .5 for q in wa[max(0, j - 3):j])]   # те саме слово двічі поспіль
    wa, gap = mend(J['passes'], wa, ears)
    if gap: print('рядки між почутими — за іншим проходом: ' + ', '.join(f'частина {si + 1} о {t:.0f} с ({c})' for t, si, c in gap))
    l, ln = slided(J, wa, J.get('l'), J.get('ln'))
    hush = unsung(J['passes'], wa, ears)
    if hush: print('не співають — програш: ' + ', '.join(f'частина {si + 1} о {t:.0f} с' for t, si in hush))
    started(J['passes'], wa)
    return {'wa': wa, 'l': l, 'ln': ln, 'add': n, 'found': len(more) + len(laid) + len(hush) + len(gap), 'moved': k + (len(wa) if d else 0)}


def main(D):
    import clickbars, ongrid as O
    J = json.load(open(f'{D}/ear-in.json')); again = twice(J); ears = hearing(J.get('ears') or []); vo = voiced(J, ears); P = J['passes']; z = np.load(f'{D}/ear.npz'); R = None
    bx, bs = (np.load(f'{D}/bassp.npz')['x'].astype(np.float32), 128 / 11025) if os.path.exists(f'{D}/bassp.npz') else (np.zeros((12, 1), np.float32), 1.)
    click = next(((p, dl) for p, dl, n, _ in J['files'] if re.search(r'click|клік', n, re.I) and os.path.exists(p)), None); text = [x for p in P for x in p['toks']]
    def grid(R): e, per, d = line(R); F = sense(z, bx, bs, e); return e, per, d, F
    def changes(e, E): p = best(E, steps(len(E), 1, (2.4,) * 4), MOVE * moves()); return [[round(float(e[t]), 3), str(p[t])] for t in range(len(p)) if t == 0 or p[t] != p[t - 1]]
    src = 'клік'
    if again: print(f'співають двічі під однією міткою: поділено {again}')
    if click:
        h = clickbars.hits(click[0]); find = lambda c: clickbars.bars(h, c, J.get('time') or '4/4', click[1] / 1000, float(J.get('bpm') or 0)); b = find(J['c'])
        for _ in range(2):                                               # перша доля — за змінами, які чути, а не за старою розміткою
            if not b: break
            e, per, d, F = grid(O.beats(b)); n = find([[t, x] for t, x in changes(e, emit(F))])
            if not n or n['sure'] <= b['sure']: break
            b = n
        if b: R = O.beats(b); sure = clickbars.trust(b)
    if R is None: R, src, sure = heardgrid(J, D), 'долі', False
    if R is None: raise SystemExit('тактів не чути')
    e, per, d, F = grid(R); E0 = emit(F)
    if not sure:
        p = first(E0, e, per, per // R[2], json.load(open(f'{D}/beats.json'))['downbeats']); d = np.arange(p, len(e) - 1, per); src += ', перша доля — за змінами'
        if p: e, d = e[p:], d - p; F = {k: v[p:] for k, v in F.items()}; E0 = E0[p:]
    rot = tune(E0, text, J['c'], (e[:-1] + e[1:]) / 2); voc = {2 * ((state(c)[0] + rot) % 12) + state(c)[1] for c in text if state(c)}
    # початок кожного проходу — такт, найближчий до його мітки; кінець — початок наступного
    bar = float(e[per] - e[0])
    def begin(p):
        k = int(np.argmin(np.abs(e[d] - p['t0']))); f = p.get('first')   # мітка не на такті — вона за словом: такт, найближчий до першого слова
        if f is not None and p['t0'] - .6 <= f < p['t1'] and abs(e[d[k]] - p['t0']) > .12 * bar: return int(d[np.argmin(np.abs(e[d] - f + .05 * bar))])
        return int(d[np.argmin(np.abs(e[d] - p['t0'] - .12 * bar))])
    st = [begin(p) for p in P]; end = min(len(E0), int(d[np.argmin(np.abs(e[d] - P[-1]['t1']))]) if len(d) else len(E0))
    for k in range(1, len(st)): st[k] = max(st[k], st[k - 1])
    runs = [(p['si'] if p['si'] >= 0 else -1 - k, a, max(a, b)) for k, (p, a, b) in enumerate(zip(P, st, [*st[1:], max(end, st[-1])]))]
    runs = meet(E0, runs, per)
    if vo:
        import ukear
        def hear(t, a, b):
            best = []
            for em, off in ears:
                r = ukear.align(t, a - off, b - off, em) if a >= off else None
                if r and (not best or np.mean([x['p'] if x else 0 for x in r]) > np.mean([x['p'] if x else 0 for x in best])): best = [x and {**x, 't': x['t'] + off} for x in r]
            return best
        gone, was = [], runs
        for _ in range(6):
            r, w = square(P, runs, e, per, J['words'], vo['wa'], hear, gone, E0)
            if r == runs and w == vo['wa']: break
            runs, vo['wa'] = r, w
        if gone:
            out_ = lambda x: not any(x[1] == si and a <= x[0] <= b for si, a, b in gone)
            vo['l'], vo['ln'] = slided(J, vo['wa'], J.get('l') and [x for x in vo['l'] if out_(x)], J.get('ln') and [x for x in vo['ln'] if out_(x)]); vo['moved'] += len(gone)
        if gone or runs != was: started(P, vo['wa']); print(f'повтори зведено: слова переставлено {len(gone)}, межі пересунуто {sum(x != y for x, y in zip(runs, was))}')
    if vo: prolong(vo, ears)
    part, own = together(F, runs, per, voc, sung={p['si'] for p in P if p['words']}, low_={((r + rot) % 12, q, (b + rot) % 12) for r, q, b in (state(c) for c in text if state(c))}, need=spans(runs, vo['wa'], e, J['words']) if vo else None); S = emit(share(F, runs)); mid = (e[:-1] + e[1:]) / 2
    flat = [(si, [x for x in part[si]]) for si in part]; name = namer(text, [((r - rot) % 12, q, (b - rot) % 12) for _, s in flat for _, r, q, b in s])
    N = lambda r, q, b: name(((r - rot) % 12, q, (b - rot) % 12)); T = lambda k: round(float(e[min(k, len(e) - 1)]), 2)
    seqs = {}
    for si, s in part.items():
        q = []
        for t, r, i, b in s:
            n = N(r, i, b)
            if not q or q[-1][1] != n: q.append([t, n])
        seqs[si] = q
    c = []
    for k, (si, a, b) in enumerate(runs):
        if b <= a: continue
        row, last = [], None
        for t, r, i, x in own[k] or []:
            if N(r, i, x) != last: last = N(r, i, x); row.append([t, last])
        names = [x[1] for x in seqs[si]]
        if own[k] is None: c += [[T(a + t), n, j] for j, (t, n) in enumerate(seqs[si]) if a + t < b]
        else:
            c += [[T(a + t), n] + ([] if q is None else [q]) for (t, n), q in zip(row, number(row, seqs[si], per, lambda t: late(vo, si, T(a + t))))]
    was, now = lit(J['c'], S, mid, rot), lit(c, S, mid, rot); good = {}
    for k, (si, a, b) in enumerate(runs):
        if b > a: w = good.setdefault(si, [0., 0., 0]); ok = ~F['mute'][a:b]; w[0] += float(was[a:b][ok].sum()); w[1] += float(now[a:b][ok].sum()); w[2] += int(ok.sum())
    part_ = {k: [w[0] / max(1, w[2]), w[1] / max(1, w[2]), w[2]] for k, w in good.items()}
    same = {p['si'] for p in P if p['toks'] and p['si'] in seqs and [state(x) for x in p['toks']] == [state(x) for _, x in seqs[p['si']]]}   # ті самі акорди — лишається тільки час
    torn = {si: ragged([[x[2] if len(x) > 2 else None for x in sorted(J['c'], key=lambda x: x[0]) if p['t0'] - .3 <= x[0] < p['t1'] - .3] for p in P if p['si'] == si]) for si in part_}
    take = {k for k, (w, n, m) in part_.items() if k >= 0 and m >= per and (n >= SURE and (w < n - KEEP or w <= n and torn.get(k, 0) > TORN) or k in same and w <= n)}; lines = retext(P, runs, seqs, e, J.get('song') or {}, take, per, ears, c); take &= set(lines)
    # решта частин: акорди ті самі, але місце над словом — за записом, якщо склади в ньому чути
    if ears:
        stay = {}
        for si in {p['si'] for p in P if p['si'] >= 0 and p['words'] and p['toks']} - take:
            ks = [k for k, p in enumerate(P) if p['si'] == si and runs[k][2] > runs[k][1]]; n = len(P[ks[0]]['toks']) if ks else 0; row = []
            for k in ks:
                own_ = {}
                for x in J['c']:
                    if len(x) > 2 and P[k]['t0'] - .3 <= x[0] < P[k]['t1'] - .05: own_.setdefault(x[2], x[0] - float(e[runs[k][1]]))
                if len(own_) == n: row.append([own_[j] for j in range(n)])
            if row: med = np.median(row, 0); stay[si] = [[float(t) / float(np.median(np.diff(e))), x] for t, x in zip(med, P[ks[0]]['toks'])]
            if row and any(y[0] < x[0] for x, y in zip(stay[si], stay[si][1:])): del stay[si]
        more = retext(P, runs, stay, e, J.get('song') or {}, set(stay), per, ears, J['c'])
    else: more = {}
    o, m = blend(P, runs, c, J['c'], take, e); tot = [sum(w[i] for w in good.values()) / max(1, sum(w[2] for w in good.values())) for i in (0, 1)]
    json.dump({'c': o, 'm': m, 'si': [p['si'] for p in P], 'found': again + (vo['found'] if vo else 0), 'words': vo, 'take': sorted(take), 'text': {str(k): v for k, v in sorted({**more, **{k: lines[k] for k in take}}.items())}, 'seq': {str(k): [x[1] for x in v] for k, v in seqs.items() if k >= 0}, 'own': sum(x is not None for x in own),
               'rot': rot, 'grid': src, 'was': round(tot[0], 3), 'now': round(tot[1], 3), 'part': {str(k): [round(v[0], 3), round(v[1], 3), v[2]] for k, v in part_.items() if k >= 0}}, open(f'{D}/ear.json', 'w'), ensure_ascii=False)


if __name__ == '__main__': main(sys.argv[1])
