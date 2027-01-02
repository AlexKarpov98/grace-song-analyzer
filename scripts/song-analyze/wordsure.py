"""Чи звучить кожне слово там, де стоїть його мітка, і наскільки ми в цьому певні: за одним записом або кількома записами тієї самої пісні.
Слова — wa: [[сек, частина, № слова, тривалість]…]; свідок — { (прохід, № слова): (певність 0…1, час) } одного запису в часі доріжок.
Чути слово досить хоч в одному записі; далекий зсув — лише коли його підтверджує ще один запис або повтор тієї самої частини."""
import collections, statistics

HEARD = 0.2        # певність, від якої слово вважаємо почутим (falign)
TWIN = 0.06
NEAR, FAR = 0.12, 0.5   # ближче — не рухаємо; далі — потрібен другий доказ


def runs(wa):
    """Проходи частин: слова поспіль однієї частини, № слова лише росте."""
    out = []
    for w in sorted(wa, key=lambda x: x[0]):
        if out and out[-1][-1][1] == w[1] and w[2] > out[-1][-1][2]: out[-1].append(w)
        else: out.append([w])
    return out


def passes(wa):
    """Проходи частин, навіть коли мітки сусідніх частин перемішались на стику: слово йде у свій ще відкритий прохід."""
    out = []
    for w in sorted(wa, key=lambda x: x[0]):
        p = next((p for p in reversed(out[-2:]) if p[-1][1] == w[1] and p[-1][2] < w[2] and w[0] - p[-1][0] < 6), None)
        if p and not (p is not out[-1] and out[-1][0][1] == w[1]): p.append(w)
        else: out.append([w])
    return out


def rows(l, ln, wa, lines):
    """Рядки слайдів за словами: рядок, чиї слова є в часі, а самого рядка немає, → додати. lines[частина] — [[слова рядка]…] → (l, ln)."""
    l, ln = [list(x) for x in l or []], [list(x) for x in ln or []]
    for p in passes(wa):
        si = p[0][1]; at = {w[2]: w for w in p}; i = 0
        for k, row in enumerate(lines[si] if si < len(lines) else []):
            a, b = i, i + len(row); i = b; got = [at[j] for j in range(a, b) if j in at]
            if a not in at or len(got) < 0.6 * max(1, b - a): continue
            t, e = at[a][0], got[-1][0] + (got[-1][3] if len(got[-1]) > 3 else 0.3)
            if l and not any(x[1] == si and x[2] == a and abs(x[0] - t) < 2.5 for x in l): l.append([t, si, a, round(e - t, 2), b])
            if ln and not any(x[1] == si and x[2] == k and abs(x[0] - t) < 2.5 for x in ln): ln.append([t, si, k])
    return sorted(l, key=lambda x: x[0]), sorted(ln, key=lambda x: x[0])


def seams(wa, words, ears, heard=HEARD):
    """Стик частин: нова починається раніше, ніж скінчилась попередня (затакт) → (нові wa, скільки стиків виправлено).
    Кінець однієї й початок другої слухаємо одним рядком — порядок слів тоді сталий. ears — [(em, off, align)…]. Не чути — як було (може, співають разом)."""
    out = [list(w) for w in sorted(wa, key=lambda x: x[0])]; P = passes(out); n = 0
    for p, q in zip(P, P[1:]):
        if q[0][0] > p[-1][0] + 1e-6: continue
        row = [w for w in p if w[0] > q[0][0] - 2.5][-5:]; k = len(row); row = row + q[:4]
        if not k or any(w[1] >= len(words) or w[2] >= len(words[w[1]]) for w in row): continue
        txt = [words[w[1]][w[2]] for w in row]; a = min(w[0] for w in row) - 0.5; b = max(w[0] for w in row) + 1.2; best = None
        for em, off, align in ears:
            if a - off < 0: continue
            r = align(txt, a - off, b - off) or []
            if len(r) != len(row) or not all(r): continue
            # обидва слова на стику мають бути чутні, не лише середнє
            c = min(sum(x['p'] for x in r) / len(r), r[k - 1]['p'] + r[k]['p'])
            if c >= heard and (best is None or c > best[0]): best = (c, [x['t'] + off for x in r])
        if not best or any(y - x < 0.04 for x, y in zip(best[1], best[1][1:])): continue
        t = best[1]; lo = [x for x in p if x not in row]; hi = q[4:]
        if lo and t[0] <= lo[-1][0] or hi and t[-1] >= hi[0][0]: continue
        for i, w in enumerate(row):
            w[0] = round(t[i], 2)
            if len(w) > 3 and i + 1 < len(row): w[3] = round(max(0.06, min(w[3], t[i + 1] - t[i])), 2)
        n += 1
    return sorted(out, key=lambda x: x[0]), n


def fill(wa, words, marks, ears, heard=HEARD):
    """Слова, які в цьому проході частини співають, а часу в них немає (розпізнавання їх пропустило) → (нові wa, скільки додано).
    marks — [[сек, частина]…]; ears — [(em, off, align)…]. Увесь текст проходу слухаємо разом; додаємо лише чутні пропуски, що стають між відомими словами."""
    out = [list(w) for w in sorted(wa, key=lambda x: x[0])]; add = []
    M = sorted([m for m in marks], key=lambda m: m[0])
    for k, m in enumerate(M):
        si = m[1]
        if si < 0 or si >= len(words) or not words[si]: continue
        a, b = m[0], M[k + 1][0] if k + 1 < len(M) else m[0] + 60
        have = {}
        for w in out:
            if w[1] == si and a - 1.5 <= w[0] < b + 0.5: have.setdefault(w[2], w)
        miss = [i for i in range(len(words[si])) if i not in have]
        if not miss: continue
        best = None
        for em, off, align in ears:
            if a - 0.7 - off < 0: continue
            r = align(words[si], a - 0.7 - off, b + 0.5 - off) or []
            if len(r) != len(words[si]) or not all(r): continue
            # прохід без жодного слова в часі: лише коли чути майже все, а не поодинокі збіги
            if not have and (sum(x['p'] >= heard for x in r) < 0.7 * len(r) or len(r) < 4): continue
            known = [abs(r[i]['t'] + off - have[i][0]) for i in have]
            # зіставлення, що не збігається з уже відомими словами, — не доказ
            if sum(d <= 0.5 for d in known) < 0.6 * len(known): continue
            c = sum(r[i]['p'] for i in miss) / len(miss)
            if best is None or c > best[0]: best = (c, r, off)
        if not best: continue
        _, r, off = best; runs_ = []
        for i in miss:
            if runs_ and runs_[-1][-1] == i - 1: runs_[-1].append(i)
            else: runs_.append([i])
        for g in runs_:
            t = [round(r[i]['t'] + off, 2) for i in g]
            if sum(r[i]['p'] for i in g) / len(g) < heard: continue
            lo = max([have[i][0] for i in have if i < g[0]], default=-1e9); hi = min([have[i][0] for i in have if i > g[-1]], default=1e9)
            if t[0] <= lo or t[-1] >= hi: continue
            nx = t[1:] + [min(hi, t[-1] + 0.6)]
            add += [[x, si, i, round(max(0.06, min(1.5, y - x)), 2)] for x, i, y in zip(t, g, nx)]
    return sorted(out + add, key=lambda x: x[0]), len(add)


def lend(wa, words, marks, ears, heard=HEARD, near=0.4):
    """Прохід, де чути не все, бере час слів із повного проходу тієї самої частини: ритм той самий, відступ — спільний для всіх слів. Лише коли
    почуте в цьому проході лягає на той ритм (≥ 60 % слів). → (нові wa, скільки додано)."""
    out = [list(w) for w in sorted(wa, key=lambda x: x[0])]; add = []; M = sorted(marks, key=lambda m: m[0]); own = []
    for k, m in enumerate(M):
        a, b = m[0], M[k + 1][0] if k + 1 < len(M) else m[0] + 60; h = {}
        for w in out:
            if w[1] == m[1] and a - 1.5 <= w[0] < b + 0.5: h.setdefault(w[2], w)
        own.append((a, b, h))
    gone = set()
    for k, m in enumerate(M):
        si = m[1]; a, b, have = own[k]; n = len(words[si]) if 0 <= si < len(words) else 0
        if n < 4 or len(have) == n: continue
        # далі програш без слів — останнє слово може доспівуватись уже під ним: межу поставлено зарано
        far = 3.5 if k + 2 < len(M) and 0 <= M[k + 1][1] < len(words) and not words[M[k + 1][1]] else 0.5
        full = [own[q][2] for q in range(len(M)) if q != k and M[q][1] == si and len(own[q][2]) == n]; best = None
        for f in full:
            for em, off, align in ears:
                if a - 0.7 - off < 0: continue
                r = align(words[si], a - 0.7 - off, b + far - off) or []
                if len(r) != n: continue
                d = [r[i]['t'] + off - f[i][0] if r[i] else None for i in range(n)]; known = sorted(x for x in d if x is not None)
                if len(known) < 0.8 * n: continue
                mid = known[len(known) // 2]; ok = [x is not None and abs(x - mid) < near for x in d]; bad = {i for i in have if abs(have[i][0] - f[i][0] - mid) > 0.6}
                # слова, що вже стоять, сперечаються з ритмом: вірять запису, коли він згоден з ритмом майже весь, а таких слів меншість
                if bad and (sum(ok) < 0.75 * n or 2 * len(have) > n): continue
                if sum(ok) >= 0.6 * n and (best is None or sum(ok) > best[0]): best = (sum(ok), [round(r[i]['t'] + off if ok[i] and r[i]['p'] >= heard else f[i][0] + mid, 2) for i in range(n)], f, bad)
        if not best: continue
        keep = {i: w for i, w in have.items() if i not in best[3]}; t = [keep[i][0] if i in keep else x for i, x in enumerate(best[1])]
        if any(y <= x for x, y in zip(t, t[1:])) or t[0] < a - 1.5 or t[-1] >= b + far: continue
        new = [[t[i], si, i, *best[2][i][3:4]] for i in range(n) if i not in keep]; add += new; gone |= {id(have[i]) for i in best[3]}
        own[k] = (a, b, {**keep, **{w[2]: w for w in new}})
    out = [w for w in out if id(w) not in gone]
    return sorted(out + add, key=lambda x: x[0]), len(add)


def listen(wa, words, em, off, align):
    """Свідок з одного запису. words[частина] — слова; em — імовірності звуків (falign.cached); off — час треку мінус час запису."""
    got = {}
    for k, r in enumerate(runs(wa)):
        txt = [words[w[1]][w[2]] if w[1] < len(words) and w[2] < len(words[w[1]]) else '' for w in r]
        a, b = r[0][0] - 0.7 - off, r[-1][0] + (r[-1][3] if len(r[-1]) > 3 else 0.3) + 0.9 - off
        if b <= 0.3: continue
        # кожне слово — свій рядок: між словами може бути пауза чи вигук
        for w, x in zip(r, align(txt, max(0.0, a), b) or []):
            if x: got[(k, w[2])] = (x['p'], round(x['t'] + off, 3))
    return got


def slowed(r, k, ears, heard=HEARD, limit=4.0):
    """Прохід, який співають повільніше за решту повторів (останній приспів): {№ слова: зсув}. Доказ — два записи чують слово в ту саму мить
    далі за FAR від мітки, і таких слів поруч щонайменше два з однаковим за знаком зсувом. Нечуті слова між ними йдуть за сусідами."""
    d = {}
    for i, w in enumerate(r):
        t = [e[(k, w[2])][1] for e in ears if (k, w[2]) in e and e[(k, w[2])][0] >= heard]
        if len(t) > 1 and max(t) - min(t) <= 0.2: d[i] = statistics.median(t) - w[0]
    far = {i: x for i, x in d.items() if FAR < abs(x) < limit}
    far = {i: x for i, x in far.items() if any(j != i and abs(j - i) <= 3 and x * y > 0 and abs(y - x) <= 0.1 + 0.35 * abs(j - i) for j, y in far.items())}
    if len(far) < 2: return {}
    known = sorted({**{i: x for i, x in d.items() if abs(x) <= FAR}, **far}.items()); out = {}
    for (i, x), (j, y) in zip(known, known[1:]):
        if i in far or j in far:
            for n in range(i + 1, j): out[r[n][2]] = x + (y - x) * (n - i) / (j - i)
    return {**out, **{r[i][2]: x for i, x in far.items()}}


def settle(wa, ears, heard=HEARD):
    """Час слів за всіма свідками → (нові wa, скільки пересунуто)."""
    R = runs(wa); first = [r[0][0] for r in R]; rel = collections.defaultdict(list)
    for e in ears:
        for (k, w), (p, t) in e.items():
            if p >= heard: rel[(R[k][0][1], w)].append((k, t - first[k]))
    out, moved = [], 0
    for k, r in enumerate(R):
        row = []; slow = slowed(r, k, ears, heard)
        for w in r:
            if w[2] in slow: row.append([w[0] + slow[w[2]], *w[1:]]); continue
            t = w[0]; every = [e[(k, w[2])] for e in ears if (k, w[2]) in e]; mine = [x for x in every if x[0] >= heard]
            # тихе на кожному записі, але почалося в ту саму мить на двох — час справжній (у певність не рахуємо)
            if not mine and len(every) > 1 and max(x[1] for x in every) - min(x[1] for x in every) <= TWIN and sum(x[0] for x in every) >= 1.2 * heard: mine = every
            if mine and not any(abs(x[1] - t) <= 0.2 for x in mine):   # хоч один запис згоден з міткою — лишаємо
                new = statistics.median([x[1] for x in mine]) if max(x[1] for x in mine) - min(x[1] for x in mine) <= 0.35 else max(mine)[1]
                d = new - t; reps = [x for q, x in rel[(w[1], w[2])] if q != k]
                proof = sum(abs(x[1] - new) < 0.35 for x in mine) + sum(abs(x - (new - first[k])) < 0.35 for x in reps)
                stay = sum(abs(x - (t - first[k])) < 0.35 for x in reps)
                # перше слово частини зіставлення тягне на хвіст попередньої — раніше не рухаємо
                if NEAR < abs(d) < 1.5 and not (w is r[0] and d < -0.3) and (abs(d) <= FAR or proof >= 2 and proof > stay): t = new
            row.append([t, *w[1:]])
        # зсув не має штовхати сусіда: зайшли за наступне слово чи перед попереднє — лишаємо, як було
        for i in range(len(row)):
            if abs(row[i][0] - r[i][0]) > 1e-6 and (i + 1 < len(row) and row[i][0] > row[i + 1][0] - 0.05 or i and row[i][0] < row[i - 1][0] + 0.05): row[i][0] = r[i][0]
        for i in range(1, len(row)): row[i][0] = max(row[i][0], row[i - 1][0] + 0.06)
        for i in range(len(row) - 1):
            if len(row[i]) > 3: row[i][3] = round(max(0.06, min(row[i][3], row[i + 1][0] - row[i][0])), 2)
        for w, x in zip(r, row): x[0] = round(x[0], 2); moved += abs(x[0] - w[0]) > NEAR
        out += row
    return sorted(out, key=lambda x: x[0]), moved


def held(wa, env, off, step=0.05, longest=8.0):
    """Протяжне слово перед паузою: триває, доки голос справді звучить, а не доки його почуло розпізнавання → (нові wa, скільки подовжено).
    env — гучність вокалу кроком step у часі запису. Лише подовжуємо, і не далі наступного слова."""
    out = [list(w) for w in sorted(wa, key=lambda x: x[0])]; n = 0
    at = lambda t: env[int((t - off) / step)] if 0 <= int((t - off) / step) < len(env) else 0.0
    floor = 0.05 * sorted(env)[int(0.95 * (len(env) - 1))] if env else 0.0   # тихіше за це — у записі тут не співають
    for i, w in enumerate(out):
        if len(w) < 4: continue
        hi = min(out[i + 1][0] if i + 1 < len(out) else 1e9, w[0] + longest); e = w[0] + w[3]
        if hi - e < 0.6: continue
        own = sorted(at(w[0] + step * k) for k in range(max(1, int(w[3] / step)))); thr = 0.3 * own[int(0.8 * (len(own) - 1))]
        if thr <= 0.3 * floor: continue
        quiet, t = 0.0, e
        while t < hi and quiet < 0.25:   # коротше за чверть секунди — приголосний чи подих у слові
            if at(t) > thr: e, quiet = t + step, 0.0
            else: quiet += step
            t += step
        d = round(min(e, hi) - w[0], 2)
        if d - w[3] > 0.4: w[3] = d; n += 1
    return out, n


def sure(wa, words, ears, heard=HEARD):
    """→ (% слів, які чути на своєму місці, [[частина, № слова]…] решти). Слово важить стільки, скільки в ньому літер; тихий повтор не страшний,
    якщо те саме слово чути в іншому повторі. Слова, яких немає в часі жодного разу, — не чути."""
    R = runs(wa); best = {(si, i): 0.0 for si in {w[1] for w in wa} if si < len(words) for i in range(len(words[si])) if any(c.isalpha() for c in words[si][i])}
    for e in ears:
        for (k, w), (p, _) in e.items():
            key = (R[k][0][1], w)
            if key in best: best[key] = max(best[key], p)
    n = lambda key: max(1, sum(c.isalpha() for c in words[key[0]][key[1]]))
    tot = sum(map(n, best)) or 1
    return round(100 * sum(n(k) for k, p in best.items() if p >= heard) / tot), [list(k) for k, p in sorted(best.items()) if p < heard]


def agree(wa, words, ear, said, off, heard=HEARD, near=0.35):
    """One recording only: a quiet word counts as heard when another model, not prompted with our text, wrote the same word at the same
    moment the first one found it. said - [[start, end, word]...] on the recording's clock. Returns (the witness with such words, how many)."""
    import difflib, re
    norm = lambda w: re.sub(r'[^\w]', '', w.lower())
    same = lambda u, v: bool(u) and (u == v or (min(len(u), len(v)) >= 4 and difflib.SequenceMatcher(None, u, v).ratio() >= 0.75))
    R = runs(wa); S = [(w[0] + off, norm(w[2])) for w in said]; out, n = dict(ear), 0
    for (k, w), (p, t) in ear.items():
        si = R[k][0][1]
        if p >= heard or si >= len(words) or w >= len(words[si]): continue
        if any(abs(a - t) <= near and same(norm(words[si][w]), x) for a, x in S): out[(k, w)] = (heard, t); n += 1
    return out, n


def unsung(wa, words, ears, heard=HEARD, passes=3):
    """Слова, яких не чути в ЖОДНОМУ з кількох проходів частини, хоч сусідні чути: майже завжди співають інше слово, ніж у тексті →
    [[частина, № слова, проходів]…]. Один тихий прохід чи короткі «з», «й», «та» — не доказ."""
    R = runs(wa); best = {}
    for e in ears:
        for (k, w), (p, _) in e.items(): best[(R[k][0][1], w, k)] = max(p, best.get((R[k][0][1], w, k), 0))
    out = []
    for si, w in sorted({(a, b) for a, b, _ in best}):
        ps = [p for (a, b, _), p in best.items() if (a, b) == (si, w)]
        near = [p for (a, b, _), p in best.items() if a == si and 0 < abs(b - w) <= 2]
        if si < len(words) and w < len(words[si]) and len(ps) >= passes and max(ps) < heard and sum(c.isalpha() for c in words[si][w]) > 2 \
           and near and sum(p >= heard for p in near) >= len(near) / 2: out.append([si, w, len(ps)])
    return out
