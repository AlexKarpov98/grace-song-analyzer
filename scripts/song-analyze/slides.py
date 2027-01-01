""""""
import json, os, re, sys, time

LEAD = 0.5       # слайд — за пів секунди до першого слова (як ставить людина: 0,3–0,8)
SURE = 0.1       # рядок почуто: оцінка зіставлення зі звуком
NEED = 0.65      # стільки рядків має бути почуто
MID = 0.12


def log(t): print(time.strftime('%H:%M:%S ') + t, flush=True)


rowtext = lambda x: ' '.join(x) if isinstance(x, list) else str(x)


def hum(x):
    """"""
    s = re.sub(r'[\W\d_]', '', rowtext(x).lower())
    return len(s) >= 3 and len(set(s)) == 1 and s[0] in 'оауеиіoaeiu'


sung = lambda x: '' if hum(x) else rowtext(x)
norm = lambda n: re.sub(r'\s*[×xх]\s*\d+\s*$', '', str(n)).strip().lower()


def expected(order, names, SL):
    """"""
    idx, out = {}, []
    for i, n in enumerate(names): idx.setdefault(norm(n), i)
    for p in str(order or '').split(','):
        if not p.strip(): continue
        i = idx.get(norm(p)); k = re.search(r'[×xх]\s*(\d+)\s*$', p.strip())
        if i is None: return None
        if i < len(SL) and SL[i]: out += [i] * (int(k.group(1)) if k else 1)
    return out or None


def unfold(m, names, SL, order, ln=()):
    """"""
    want = expected(order, names, SL)
    if not want: return m
    same = lambda a, b: a == b or SL[a] == SL[b]
    sung = lambda si: 0 <= si < len(SL) and bool(SL[si])
    out, p = [], 0
    for k, (t, si) in enumerate(m):
        out.append([t, si])
        if not sung(si): continue
        if p >= len(want) or not same(want[p], si): return m
        p += 1; more = 0
        rest = [x for _, x in m[k + 1:] if sung(x)]
        while p + more < len(want) and same(want[p + more], si) and len(want) - p - more > len(rest) and not (rest and same(rest[0], si)): more += 1
        if not more or k + 1 >= len(m): continue
        end = m[k + 1][0]; at = [x[0] for x in ln if x[1] == si and x[2] == 0 and t + 1 < x[0] < end - 1]
        if len(at) != more: at = [round(t + (end - t) * i / (more + 1), 2) for i in range(1, more + 1)]
        out += [[a, si] for a in at]; p += more
    return out if p == len(want) else m


def missing(m, names, SL, order):
    """"""
    want = expected(order, names, SL)
    if not want: return None
    same = lambda a, b: a == b or SL[a] == SL[b]
    have = [(k, si) for k, (_, si) in enumerate(m) if 0 <= si < len(SL) and SL[si]]
    out, p, last = {}, 0, None
    for w in want:
        if p < len(have) and same(w, have[p][1]): last = have[p][0]; p += 1
        elif last is not None: out.setdefault(last, []).append(w)
        else: return None
    return out if out and p == len(have) else None


def fill(m, plan, SL, align, dur, off=0.0):
    """Мітки для частин з missing(): стару частину й нові, що за нею, шукаємо у звуці разом, по порядку рядків, у її часі; нова частина
    починається зі свого першого рядка. Рядок не почуто — частку часу за кількістю рядків."""
    text = lambda si: [sung(x) for x in SL[si]]
    add = []
    for k, extra in plan.items():
        if k + 1 >= len(m): continue
        lo, hi = m[k][0], m[k + 1][0]
        rows = text(m[k][1]) + [x for si in extra for x in text(si)]
        z = align(rows, max(0.0, lo - 1.5 - off), min(dur, hi + 0.5 - off)) if hi - lo > 1.5 else []
        n, prev = len(text(m[k][1])), lo
        for si in extra:
            r = z[n] if n < len(z) else None
            t = r['t'] + off - LEAD if r else lo + (hi - lo) * n / len(rows)
            prev = round(min(max(t, prev + 0.3), hi - 0.3), 2)
            add.append([prev, si]); n += len(text(si))
    return sorted([list(x) for x in m] + add, key=lambda x: x[0])


def why_not(m, names, SL, order):
    """Чому структура не готова ('' — готова): частини мають стояти в часі саме в порядку пісні."""
    have = [si for _, si in m if 0 <= si < len(SL) and SL[si]]
    if len(m) < 3 or not have: return 'частини пісні ще не розставлено в часі'
    if len(names) != len(SL): return 'частини в розмітці не ті, що в тексті'
    want = expected(order, names, SL)
    eq = lambda a, b: a == b or SL[a] == SL[b]
    if want and not (len(want) == len(have) and all(map(eq, want, have))):
        k = next((i for i, (a, b) in enumerate(zip(want, have)) if not eq(a, b)), min(len(want), len(have)))
        a, b = (names[x[k]] if k < len(x) else 'кінець' for x in (want, have))
        return f'частини в розмітці не в порядку пісні: за порядком «{a}», у розмітці «{b}»'
    return ''


TAIL = 6.0   # стільки спів може тягнутись у програш, що далі: ширше вікно знаходило останній рядок приспіву вже в кінцівці


def fit(m, SL, align, dur, off=0.0):
    """Частини m (секунди розмітки) + текст SL → [{t: початок співу, si, li, w: слова, p, k: номер мітки}]. align(рядки, від, до) — у часі запису."""
    out = []
    for k in range(len(m) - 1):
        si = m[k][1]
        if not (0 <= si < len(SL)) or not SL[si]: continue
        q = next((q for q in range(k + 1, len(m)) if m[q][1] < 0 or (m[q][1] < len(SL) and SL[m[q][1]])), len(m) - 1)
        # Частина починається з розспіву — запасу перед міткою не беремо: перший рядок зі словами знаходився в останньому рядку попередньої
        lo, hi = max(0.0, m[k][0] - (0.0 if hum(SL[si][0]) else 1.5) - off), min(dur, m[q][0] + 0.5 - off, m[k + 1][0] + TAIL - off)
        r = align([sung(x) for x in SL[si]], lo, hi) if hi - lo > 1.5 else [None] * len(SL[si])
        for li, x in enumerate(r):
            out.append({'k': k, 'si': si, 'li': li, 'hum': hum(SL[si][li]), 'nw': sum(1 for w in rowtext(SL[si][li]).split() if re.search(r'\w', w)), 't': x['t'] + off if x else None, 'p': x['p'] if x else 0.0, 'w': [[w[0] + off, w[1] + off] for w in x['w']] if x else []})
    return seam(tight(out), m, SL, align, dur, off)


def tight(rows):
    """"""
    for r in rows:
        w = r['w']
        if len(w) > 1 and w[1][0] - w[0][1] > 2.0:
            w[0] = [round(w[1][0] - 0.2, 2), round(w[1][0] - 0.05, 2)]; r['t'] = w[0][0]
    return rows


def seam(rows, m, SL, align, dur, off=0.0):
    """"""
    text = lambda si: [sung(x) for x in SL[si]]
    by = {}
    for r in rows: by.setdefault(r['k'], []).append(r)
    for k in sorted(by):
        a, b = by[k], by.get(k + 1)
        if not b or not a[-1]['w'] or not b[0]['w'] or a[-1]['w'][-1][1] <= b[0]['t'] - 0.7: continue   # впритул — вікно попередньої могло обрізати її останнє слово
        lo, hi = max(0.0, m[k][0] - 1.5 - off), min(dur, m[k + 2][0] + 0.5 - off)
        z = align(text(m[k][1]) + text(m[k + 1][1]), lo, hi)
        if len(z) <= len(a): continue
        x, y = z[len(a) - 1], z[len(a)]
        if not x or not y or x['p'] < max(0.03, a[-1]['p']) or y['t'] < x['w'][-1][1] - 0.05: continue
        for r, v in ((a[-1], x), (b[0], y)): r.update(t=v['t'] + off, p=v['p'], w=[[w[0] + off, w[1] + off] for w in v['w']])
        # Мітка частини не може стояти посеред слів попередньої
        if m[k + 1][0] < x['w'][-1][1] + off - 0.3: m[k + 1][0] = round(y['t'] + off, 2)
    return rows


def settle(rows, m):
    """Нечітко почутий рядок повторюваної частини — там само від її початку, де в найкраще почутому проході. Вертає частку рядків, яким віримо."""
    best = {}
    for r in rows:
        if r['t'] is not None and r['p'] > best.get((r['si'], r['li']), {'p': 0})['p']: best[(r['si'], r['li'])] = r
    ok = 0
    for r in rows:
        if r.get('hum'): continue
        b = best.get((r['si'], r['li']))
        if r['p'] >= SURE: ok += 1; continue
        if not b or b is r or b['p'] < SURE / 4: continue
        at, d = b['t'] - m[b['k']][0], m[r['k']][0] - m[b['k']][0]
        nxt = m[r['k'] + 1][0]
        if m[r['k']][0] + at >= nxt - 0.3: continue   # цей прохід коротший
        if r['t'] is not None and abs(r['t'] - m[r['k']][0] - at) <= 0.6: ok += 1   # почуто там само, хоч і нечітко
        r['t'] = b['t'] + d; r['w'] = [[a + d, e + d] for a, e in b['w']]
    return ok / max(1, sum(1 for r in rows if not r.get('hum')))


def even(rows, m):
    """Розспіви без слів (hum) — порівну між кінцем попереднього почутого рядка (чи початком частини) і наступним почутим (чи кінцем частини)."""
    by = {}
    for r in rows: by.setdefault(r['k'], []).append(r)
    for k, rs in by.items():
        S, E = m[k][0], (m[k + 1][0] if k + 1 < len(m) else None)
        i = 0
        while i < len(rs):
            if not rs[i].get('hum'): i += 1; continue
            j = i
            while j < len(rs) and rs[j].get('hum'): j += 1
            a = next((x for x in reversed(rs[:i]) if x['t'] is not None), None)
            A = None if a is None else (a['w'][-1][1] if a['w'] else a['t'])
            B = next((x['t'] for x in rs[j:] if x['t'] is not None), E)
            if B is not None and B > (S + LEAD if A is None else A) + 0.5 * (j - i):
                for n in range(j - i):
                    rs[i + n].update(w=[], p=0.0, t=round(S + LEAD + (B - S - LEAD) * n / (j - i), 2) if A is None else round(A + (B - A) * (n + 1) / (j - i + 1), 2))
            i = j
    return rows


def middle(rows):
    p = sorted(r['p'] for r in rows if not r.get('hum'))
    return p[len(p) // 2] if p else 0.0


def lines(rows, m):
    """→ (мітки частин, ln: рядок на екран, l: рядки співу, wa: слова). Перший рядок — разом з частиною; співати почали раніше — і частина раніше."""
    m = [list(x) for x in m]; ln, l, wa, cnt = [], [], [], {}
    for r in rows:
        if r['t'] is None: continue
        t = max(0.0, r['t'] - LEAD)
        if r['li'] == 0:
            a = m[r['k']][0]
            if r['t'] < a - 0.15: m[r['k']][0] = round(t, 2)
            elif r['t'] - a <= 2.5: t = a
        w0 = sum(cnt.get((r['si'], j), 0) for j in range(r['li']))
        n = cnt[(r['si'], r['li'])] = max(len(r['w']), cnt.get((r['si'], r['li']), 0), r.get('nw', 0) if r.get('hum') else 0)
        ln.append([round(t, 2), r['si'], r['li']])
        if r['w']: l.append([round(r['t'], 2), r['si'], w0, round(r['w'][-1][1] - r['t'], 2), w0 + n])
        for i, (a, e) in enumerate(r['w']): wa.append([round(a, 2), r['si'], w0 + i, round(max(0.1, e - a), 2)])
    ln.sort(); l.sort(); wa.sort()
    for i in range(1, len(ln)): ln[i][0] = max(ln[i][0], round(ln[i - 1][0] + 0.3, 2))
    return m, ln, l, wa


def late(rows, ln):
    """Рядки, яких на екрані менше секунди, — ознака, що частина стоїть не там."""
    return sum(1 for a, b in zip(ln, ln[1:]) if b[0] - a[0] < 0.7)


def main(sid):
    import service as sv, falign, run
    at = sv.at; at.ALL = True
    song = next(iter(at.candidates(need_video=False, ids=[sid])), None)
    row = at.d1(f"SELECT body, meta FROM resources WHERE id = {sid}")[0]
    body, meta = row['body'] or '', json.loads(row['meta'] or '{}')
    tm = meta.get('timing') or {}; mt = tm.get('mt') or {}
    if not song: return 'немає треків пісні'
    if not body.strip(): return 'немає тексту пісні'
    SL, names = sv.song_lines(body), [x[0] for x in mt.get('s') or []]
    if len(names) == len(SL): mt = {**mt, 'm': unfold(mt.get('m') or [], names, SL, meta.get('order'), mt.get('ln') or []), 'm0': mt.get('m') or []}
    plan = missing(mt.get('m') or [], names, SL, meta.get('order')) if len(names) == len(SL) else None
    bad = why_not(mt.get('m') or [], names, SL, None if plan else meta.get('order'))
    if bad: return bad
    d = os.path.join(at.WORK, f'svc-{sid}'); os.makedirs(d, exist_ok=True)
    fo = at.folder_of(song)
    if not fo: return 'немає теки на Диску'
    files = [f['Name'] for f in json.loads(at.rcl(['lsjson', f'{at.DRIVE}/{fo}'], text=True).stdout) if f['Name'].lower().endswith(('.mp3', '.wav', '.m4a'))]
    recs = at.d1(f"SELECT id, file_id, kind, rec_date FROM tg_audio WHERE song_id = {sid} AND channel = 'drive' AND kind IN ('service', 'rehearsal') ORDER BY kind = 'service' DESC, rec_date DESC LIMIT 3")
    if not recs: return 'записів служінь і репетицій немає'
    dur = sv.source(song, fo, files, d); T = at.feats(at.load(os.path.join(d, 'source.wav')))
    dl = [int(r['delay_ms']) / 1000 for r in at.d1(f"SELECT DISTINCT delay_ms FROM tg_audio WHERE song_id = {sid} AND channel = '-drive' AND delay_ms <> 0")]
    said, draft = 'запис не під ці треки', None

    def write(m, ln, l, wa, share, rows, fl):
        now = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime())
        new = {'m': m, 's': mt['s'], 'ln': ln, 'l': l, 'wa': wa, 'lines': 'service', 'at': now, 'parts': mt.get('parts') or 'service'}
        for k, t in tm.items():   # та сама розмітка під доріжками — на їхньому годиннику
            if k != 'mt' and (not re.fullmatch(r'tg\d+', k) or [v[1] for v in t.get('m') or []] != [v[1] for v in mt['m0']]): continue
            ds = sorted(a[0] - b[0] for a, b in zip(t['m'], mt['m0'])); sh = ds[len(ds) // 2]
            if ds[-1] - ds[0] > 1: continue
            mv = lambda v: [[round(max(0.0, y[0] + sh), 2), *y[1:]] for y in v]
            tm[k] = {**t, **new, 's': t['s'], **{f: mv(new[f]) for f in ('m', 'ln', 'l', 'wa')}}
        want = sum(1 for r in rows if not r.get('hum'))
        issues = [f'Рядків на екрані менше секунди: {fl} — послухайте {", ".join(short(ln)[:6])}'] if fl else []
        meta['az'] = {'st': 'check' if fl else 'good', **({'issues': issues} if fl else {}), 'found': round(share * want), 'want': want, 'at': now[:10], 'when': now, 'last': {'when': now, 'ok': True}}
        q = json.dumps(meta, ensure_ascii=False, separators=(',', ':')).replace("'", "''")
        at.d1(f"UPDATE resources SET meta = '{q}' WHERE id = {sid}")
        if fl: log(f'   записано з позначкою «перевірити»: {issues[0]}')
        return ''

    for rec in recs:
        p = os.path.join(d, f'rec-{rec["id"]}.mp3')
        if not os.path.exists(p): at.rcl(['backend', 'copyid', 'grace:', rec['file_id'], p])
        off, n, of = sv.offset(T, p)
        log(f'   {rec["kind"]} {rec["rec_date"]}: зсув {off if off is None else round(off, 2)} ({n} з {of} вікон)')
        if off is None: continue
        rd = os.path.join(d, f'r{rec["id"]}')
        os.makedirs(rd, exist_ok=True)
        if not os.path.exists(os.path.join(rd, 'em.npz')) and not os.path.exists(os.path.join(rd, 'vocals.wav')): run.step('sep.py', run.fetch(p, rd), rd)
        em = falign.cached(rd); end = em[0].shape[0] * em[1]
        tries, m1 = [], {}
        for x in dict.fromkeys([0.0, *dl]):   # доріжки зі зсувом у міксері: розмітка може стояти на годиннику міксера чи файлів
            m1[x] = [list(v) for v in mt['m']]
            if plan: m1[x] = fill(m1[x], plan, SL, lambda t, a, b: falign.align(None, t, a, b, em), end, off + x)
            rows = fit(m1[x], SL, lambda t, a, b: falign.align(None, t, a, b, em), end, off + x)
            mid = middle(rows)   # до settle: лише те, що справді почуто
            tries.append((mid, settle(rows, m1[x]), x, even(rows, m1[x])))
        mid, share, x, rows = max(tries, key=lambda v: v[0])
        m, ln, l, wa = lines(rows, m1[x]); fl = late(rows, ln)
        log(f'   почуто {share:.0%} рядків з {len(rows)}, збіг {mid:.2f}{f", годинник {x:+.2f} с" if x else ""}{f", надто коротких {fl}" if fl else ""}')
        if share < NEED: said = f'у записі почуто лише {share:.0%} рядків (потрібно {NEED:.0%})'; continue
        if mid < MID: said = 'спів на записі не збігається зі структурою пісні — перевірте порядок частин'; continue
        if fl:
            if not draft or fl < draft[-1]: draft = (m, ln, l, wa, share, rows, fl)
            said = f'{fl} рядків на екрані менше секунди'; continue
        return write(m, ln, l, wa, share, rows, 0)
    return write(*draft) if draft else said


def short(ln):
    """Де рядок на екрані менше секунди: ['4:36', …] — щоб людина знала, що послухати."""
    return [f'{int(b[0] // 60)}:{int(b[0] % 60):02d}' for a, b in zip(ln, ln[1:]) if b[0] - a[0] < 0.7]


if __name__ == '__main__':
    try: why = main(int(sys.argv[1]))
    except Exception as ex: why = f'помилка: {str(ex)[:200]}'
    log(f'   — {why}' if why else '   ✓ слайди розставлено за структурою пісні')
    sys.exit(1 if why else 0)
