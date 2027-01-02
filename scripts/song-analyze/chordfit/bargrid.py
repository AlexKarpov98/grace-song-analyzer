"""Акорди на долях такту.
Час акорду — не зі складу, над яким той стоїть у тексті (там він часто не на місці). Такти дає клік, акорди
стають на долі за звуком гармонії й басу, усі проходи частини слухаємо разом (повтори грають однаково), і вже потім акорд пишеться над
складом, на якому його беруть.

  emis(H, B, акорди, тон)        — наскільки кожен акорд чути на кожній долі
  place(імена, S, такт)          — доля, з якої грає кожен акорд частини (по порядку тексту)
  listen(S)                      — що чути без тексту (перша доля такту, перевірка самого тексту)
  together(проходи)              — ті самі долі для всіх повторів: чуємо їх разом
  steady(проходи слів)           — слова: спільне місце в такті, власний час проходу — лише коли почуто певно
  onsyl(рядки, склади, акорди)   — текст з акордами над складами, на яких їх беруть (behind — відставання голосу)
  heard(акорди, S, долі, імена)  — частка часу, коли світиться той акорд, що звучить (суддя «було / стало»)
"""
import re

import numpy as np

PC = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11, 'H': 11}
SOFT = 0.06        # два акорди звучать майже однаково — доля не свідчить ні за, ні проти
ENTER = {'down': 0.0, 'mid': -0.25, 'beat': -0.7}   # зміна на першій долі, на половині такту, деінде
LEAD = 1.5         # пропустити початок частини, де грає акорд не з її тексту, — лише коли це чути певно
VOW = 'аеєиіїоуюяАЕЄИІЇОУЮЯ'


def parse(ch):
    """Акорд → (основа, ноти, бас); не акорд — None."""
    m = re.match(r'^([A-H])([#b]?)([^/]*)(?:/([A-H])([#b]?))?$', str(ch or '').strip())
    if not m or not re.match(r'^(m(?!aj)|maj|min|sus|add|dim|aug|M|\d|\(|\+|-|$)', m.group(3)): return None
    acc = {'#': 1, 'b': -1, '': 0, None: 0}
    r = (PC[m.group(1)] + acc[m.group(2)]) % 12; q = m.group(3)
    iv = (0, 3, 6) if q.startswith('dim') else (0, 3, 7) if re.match(r'm(?!aj)', q) else (0, 2, 7) if 'sus2' in q else (0, 5, 7) if 'sus' in q else (0, 4, 7)
    return r, tuple((r + i) % 12 for i in iv), (PC[m.group(4)] + acc[m.group(5)]) % 12 if m.group(4) else r


def emis(H, B, names, rot=0):
    """H — гармонія, B — бас: [доля × 12], кожна доля з сумою 1 (тиша — нулі). rot — тон доріжок мінус тон тексту."""
    S = np.zeros((len(H), len(names)))
    for j, c in enumerate(names):
        _, iv, b = parse(c)
        S[:, j] = H[:, [(x + rot) % 12 for x in iv]].sum(1) + 0.45 * B[:, (b + rot) % 12]
    return S


def tone(H, B, names):
    """На скільки півтонів доріжки вище за текст: тон, у якому акорди тексту чути найкраще."""
    loud = H.sum(1) > 0
    return int(np.argmax([emis(H, B, names, r)[loud].max(1).mean() if loud.any() else 0 for r in range(12)]))


def place(n, S, per=4, least=1, free=None):
    """n акордів частини по порядку → долі, з яких вони грають. S[доля, номер акорду] — чутність; перший — з першої долі. free[доля] —
    чутність чужих акордів: грає те, чого в тексті частини немає (куплет починається з A, а записано лише F#m E D), — перший чекає свого."""
    T = len(S)
    if not n or T < n * least: return None
    cost = np.array([ENTER['down' if t % per == 0 else 'mid' if per % 2 == 0 and t % per == per // 2 else 'beat'] for t in range(T)])
    cs = np.vstack([np.zeros(S.shape[1]), np.cumsum(S, 0)])
    F = np.full((n, T + 1), -1e9); bk = np.zeros((n, T + 1), int)
    F[0, least:] = cs[least:, 0]
    if free is not None:
        lead = np.concatenate([[0], np.cumsum(free)]) + np.concatenate([[0], cost[1:], [0]]) - LEAD; lead[0] = 0; w = lead - cs[:, 0]; top = 0
        for e in range(least, T + 1):
            if w[e - least] > w[top]: top = e - least
            F[0, e] = cs[e, 0] + w[top]; bk[0, e] = top
    for j in range(1, n):
        w = F[j - 1, :T] - cs[:T, j] + cost; w[:j * least] = -1e9; top = 0   # найкращий початок акорду j серед доль до e
        for e in range((j + 1) * least, T + 1):
            if w[e - least] > w[top]: top = e - least
            F[j, e] = w[top] + cs[e, j]; bk[j, e] = top
    out, e = [], T
    for j in range(n - 1, -1, -1):
        if j or free is not None: e = int(bk[j, e]); out.append(e)
    return out[::-1] if free is not None else [0, *out[::-1]]


def listen(S, cost=0.35):
    """Які акорди й з якої долі чути самі по собі, без порядку тексту: [(доля, номер акорду)]."""
    if not len(S): return []
    F = S[0].copy(); bk = []
    for t in range(1, len(S)):
        j = int(np.argmax(F)); stay = F >= F[j] - cost; bk.append(np.where(stay, np.arange(len(F)), j)); F = np.where(stay, F, F[j] - cost) + S[t]
    j = int(np.argmax(F)); path = [j]
    for b in reversed(bk): j = int(b[j]); path.append(j)
    path.reverse(); return [(t, j) for t, j in enumerate(path) if t == 0 or j != path[t - 1]]


def together(names, runs, per=4):
    """runs — чутність акордів тексту на долях кожного проходу частини. Повтори тієї самої довжини слухаємо разом; тихий прохід
    (лише пад, самі голоси) бере ритм від гучних. Інша довжина — свій ритм."""
    out = [None] * len(runs); by = {}
    for k, S in enumerate(runs): by.setdefault(len(S), []).append(k)
    for ks in by.values():
        got = place(len(names), sum(runs[k] for k in ks), per)
        for k in ks: out[k] = got
    return out


def steady(runs, sure=0.3, near=0.35):
    """runs — проходи: [[початок, кінець, певність]…] у долях від початку частини. Слово стає на спільне місце (медіана, зважена
    певністю); прохід, де його чути певно й поруч, лишає свій час. Слова одного проходу йдуть по порядку."""
    if not runs: return []
    def mid(z, k):
        r = sorted((x[k][z], max(x[k][2], 0.01)) for x in runs); c = np.cumsum([w for _, w in r])
        return r[int(np.searchsorted(c, c[-1] / 2))][0]
    base = [(mid(0, k), mid(1, k)) for k in range(len(runs[0]))]; out = []
    for x in runs:
        row = [[w[0], w[1]] if w[2] >= sure and abs(w[0] - b[0]) < near else [b[0], max(b[1], b[0] + 0.1)] for w, b in zip(x, base)]
        for a, b in zip(row, row[1:]):
            if b[0] <= a[0]: b[0] = a[0] + 0.12
        for a, b in zip(row, row[1:]): a[1] = max(a[0] + 0.1, min(a[1] + 0.4, b[0]))
        out.append(row)
    return out


def cuts(word):
    """Де в слові можна поставити акорд: початки складів (номер літери) — ті самі правила, що в syll.mjs, і ще префікс: «від-ступлю»."""
    v = [i for i, c in enumerate(word) if c in VOW]; out = [0]; pre = re.match(r"(?i)[^\w]*(від|роз|без|над|під|об|перед)(?=[бвгґджзйклмнпрстфхцчшщ])", word)
    for a, b in zip(v, v[1:]):
        n = b - a - 1; hy = word.rfind('-', a, b)
        if hy > 0: k = hy + 1   # склади вже поділено дефісом: «Спа-се»
        elif pre and a < pre.end() <= b: k = pre.end()
        elif n < 2: k = b - n
        elif word[a + 2].lower() in "йь'’ʼ": k = min(b, a + 3)
        elif word[a + 1].lower() in 'рлмнвй': k = a + 2
        else: k = a + 1
        out.append(k)
    return out


def behind(runs):
    """На скільки секунд голос відстає від акорду: runs — [([час кожного складу], [час кожного акорду])…] у секундах. Склад, на якому беруть акорд,
    у записах чути на 0,2–0,45 с пізніше за сам акорд; короткий затакт перед долею — ще на старому акорді."""
    grid = np.arange(.1, .501, .05)
    n = sum(len(c) for s, c in runs if len(s))
    if not n: return .3
    # далі від звичайних 0,3 с — лише коли це помітно краще: у тихих місцях різниця випадкова
    cost = [sum(min(.4, abs(np.asarray(s) - t - L).min()) for s, c in runs if len(s) for t in c) / n + .2 * abs(L - .3) for L in grid]
    return float(grid[int(np.argmin(cost))])


STAY = .12   # с: на стільки ближчим має бути інший склад, щоб акорд переїхав


def onsyl(lines, syl, chords, lag=.3, was=()):
    """Акорди над складами: syl — час кожного складу кожного слова частини, chords — [[час, акорд]…], lag — відставання голосу. Усі акорди разом:
    кожен до свого складу якнайближче, порядок той самий, два на одному складі — лише коли іншого місця немає; на витягнутому слові — після нього.
    was — де акорди стоять тепер [[рядок, місце]…]: коли два склади майже однаково близько, акорд лишається на своєму."""
    toks = [(li, m.start(), m.group(0)) for li, l in enumerate(lines) for m in re.finditer(r'\S+', l) if re.search(r'\w', m.group(0))]
    if len(toks) != len(syl) or not toks: return None
    spot = []   # (рядок, місце в рядку, час, чи після слова)
    for k, ((li, s, w), ts) in enumerate(zip(toks, syl)):
        c = cuts(w)
        if len(ts) != len(c): return None
        spot += [(li, s + x, t, 0) for x, t in zip(c, ts)]
        nxt = syl[k + 1][0] if k + 1 < len(syl) else 1e9
        # після витягнутого слова — лише коли до наступного далеко; на межі рядків акорд належить початку нового рядка
        if nxt - ts[-1] > 1.5: spot.append((li, s + len(w), ts[-1], nxt - (0 if k + 1 < len(syl) and toks[k + 1][0] == li else .35)))
    def cost(t, x):
        if x[3]: return .5 if t > x[2] + .5 and x[3] - t - lag > 1 else 9
        d = x[2] - t - lag; d = -d if d < 0 else d * 1.15
        return min(d, 1.2) + .05 * d
    n = len(spot); best = None; back = []
    for k, (t, _) in enumerate(chords):
        c = np.array([cost(t, x) for x in spot])
        if len(was) == len(chords): c -= [STAY * (x[0] == was[k][0] and abs(x[1] - was[k][1]) <= 1) for x in spot]
        if best is None: best = c; back.append([-1] * n); continue
        now, b = [], []
        for j in range(n):
            pre = [(best[q], q) for q in range(j)] + [(best[j] + (.1 if spot[j][3] else 1.5), j)]
            v, q = min(pre); now.append(v + c[j]); b.append(q)
        best = np.array(now); back.append(b)
    if best is None: return list(lines)
    j = int(np.argmin(best)); at = []
    for b in reversed(back): at.append(j); j = b[j]
    out = list(lines)
    for j, (_, ch) in zip(at, reversed(chords)):
        li, x = spot[j][:2]
        out[li] = out[li][:x] + (' ' if spot[j][3] else '') + f'[{ch}]' + (out[li][x:].lstrip() if out[li][x:].lstrip()[:1] == '[' else out[li][x:])
    return out


def heard(c, S, t, names):
    """Частка часу, коли світиться той акорд, що звучить: c — [[с, акорд]…], S — чутність names на долях, t — початки доль (і кінець).
    Долі, де два акорди чути однаково чи тихо, не рахуємо. → (частка, скільки доль)."""
    key = lambda x: (parse(x) or (None, (), None))[:2]; kn = [key(x) for x in names]; ok = n = 0; cur = sorted(x for x in c if parse(x[1])); i = -1
    for k in range(len(S)):
        mid = (t[k] + t[k + 1]) / 2
        while i + 1 < len(cur) and cur[i + 1][0] <= mid: i += 1
        o = np.sort(S[k])[::-1]; j = int(np.argmax(S[k])); other = [S[k][q] for q in range(len(names)) if kn[q] != kn[j]]
        if i < 0 or o[0] <= 0.2 or not other or S[k][j] - max(other) <= SOFT: continue
        n += 1; ok += key(cur[i][1]) == kn[j]
    return (ok / n if n else 0.0), n


def landed(c, low):
    """Share of chord changes with a new bass note right on them: c — [[s, chord]…], low(a, b) — bass notes between a and b
    ([12], loudest = 1) or None when the bass is silent. Changes that keep the bass note and changes in silence do not count.
    A busy bass plays many notes inside a chord, so "which chord sounds" is vague near the edge, but the new root still lands on the change.
    → (share, how many changes were checked)."""
    cur = [(x[0], parse(x[1])) for x in sorted(c) if parse(x[1])]; ok = n = 0
    for (_, a), (t, b) in zip(cur, cur[1:]):
        if a[2] == b[2]: continue
        after = [q for q in (low(t + d, t + d + .26) for d in (.03, .16)) if q is not None]
        if not after: continue
        was = low(t - .28, t - .02); n += 1
        ok += any(q[b[2]] >= .9 for q in after) and (was is None or was[b[2]] < .7)
    return (ok / n if n else 0.0), n
