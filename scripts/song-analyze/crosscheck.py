""""""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402
import service as S  # noqa: E402

TOL = 1.6


def norm(words): return ' '.join(w for w in (S.wkey(x) for x in words) if w)
def mmss(t): return f'{int(t // 60)}:{t % 60:04.1f}'
def med(v): v = sorted(v); return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def check(tm, SL):
    """→ (перевірено проміжків, [(час, текст рядка, на скільки розходиться, скільки разів звірено)])"""
    marks = sorted(x for x in tm['m'])
    ln = sorted(x for x in tm.get('ln') or [])
    occ = {}   # (текст a, текст b) → [(проміжок, час b, час a)]
    for i, (a, si) in enumerate(marks):
        if si < 0 or si >= len(SL): continue
        b = marks[i + 1][0] if i + 1 < len(marks) else a + 600
        mine = sorted((x[2], x[0]) for x in ln if x[1] == si and a - 0.6 <= x[0] < b)
        for (l1, t1), (l2, t2) in zip(mine, mine[1:]):
            if l2 != l1 + 1 or l2 >= len(SL[si]): continue
            k = (norm(SL[si][l1]), norm(SL[si][l2]))
            if k[0] and k[1]: occ.setdefault(k, []).append((t2 - t1, t2, t1, l1 == 0))
    n, votes = 0, {}
    for k, v in occ.items():
        if len(v) < 2: continue
        n += len(v); m0 = med([x[0] for x in v])
        for g, t2, t1, first in v:
            d = g - m0
            if abs(d) > TOL + (1.5 if first else 0):
                for t, txt, sign in ((t2, k[1], d), (t1, k[0], -d)): votes.setdefault(round(t, 2), []).append((txt, sign, len(v)))
    bad = []
    for t, vs in sorted(votes.items()):
        # рядок підозрілий, коли обидва його проміжки (до і після) кажуть те саме, або сусіда немає з чим звірити
        if len(vs) >= 2 and vs[0][1] * vs[1][1] > 0: bad.append((t, vs[0][0], sum(x[1] for x in vs) / len(vs), max(x[2] for x in vs)))
    single = [(t, vs[0][0], vs[0][1], vs[0][2]) for t, vs in sorted(votes.items()) if len(vs) == 1]
    for t, txt, d, c in single:
        if not any(abs(t - b[0]) < 25 for b in bad): bad.append((t, txt, d, c))
    return n, sorted(bad)


def main():
    ids = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else []
    rows = at.d1("SELECT id, title, body, json_extract(meta, '$.timing') t, json_extract(meta, '$.ok') ok FROM resources WHERE ministry_id = 'worship' "
                 "AND json_extract(meta, '$.timing') IS NOT NULL" + (f" AND id IN ({','.join(map(str, ids))})" if ids else ''))
    tot = clean = 0; out = []
    for r in sorted(rows, key=lambda x: x['id']):
        T = json.loads(r['t'] or '{}'); SL = S.song_lines(r['body'] or '')
        for key, tm in T.items():
            if not isinstance(tm, dict) or tm.get('src') != 'analyzer' or not tm.get('ln') or key == 'mt': continue
            n, bad = check(tm, SL)
            if not n: print(f'{r["id"]} «{r["title"]}» [{key}]: повторів рядків немає — звірити нічим'); continue
            tot += 1; clean += not bad
            print(f'{r["id"]} «{r["title"]}» [{key}]: звірено проміжків {n} · ' + ('✓ рядки стоять однаково в усіх проходах' if not bad else f'підозрілих {len(bad)}'), flush=True)
            for t, txt, d, c in bad: print(f'     {mmss(t)} «{txt[:40]}» — на {abs(d):.1f} с {"пізніше" if d > 0 else "раніше"}, ніж в інших проходах ({c})')
            out.append((r['id'], key, [[round(t, 2), round(d, 1)] for t, txt, d, c in bad], n, bool(r['ok'])))
    print(f'\nпісень звірено: {tot} · без підозрілих рядків: {clean}')
    if '--apply' in sys.argv:
        best = {}
        for sid, key, bad, n, ok in out:
            if sid not in best or len(bad) > len(best[sid][0]): best[sid] = (bad, n)
        for sid, (bad, n) in best.items():
            g = json.dumps({'n': n, 'bad': bad}, ensure_ascii=False).replace("'", "''")
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.az.grid', json('{g}')) WHERE id = {int(sid)} AND json_extract(meta, '$.az') IS NOT NULL")
        print(f'записано: {len(best)}')


if __name__ == '__main__':
    main()
