# Слова в такт (meta.timing.<джерело>.wa) для вже розмічених пісень — з наявного розпізнавання запису (svc-<id>/audit.json → words.json),
#   python wordmarks.py [--ids 1,2] [--redo] [--apply]
import json, os, re, sys, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402
import run  # noqa: E402

APPLY = '--apply' in sys.argv
REDO = '--redo' in sys.argv   # і там, де wa вже є
IDS = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else []


def log(*a): print(*a, flush=True)


def mt_shift(mt, tg):
    """Зсув годинника 'mt' відносно треків: медіана різниць часу тих самих рядків (частина, рядок); розкид > 0,3 с — не віримо."""
    a = {}
    for t, si, li in tg.get('ln') or []: a.setdefault((si, li), t)
    d = [t - a[(si, li)] for t, si, li in (mt.get('ln') or []) if (si, li) in a]
    if len(d) < 3: return None
    med = statistics.median(d)
    return med if statistics.median([abs(x - med) for x in d]) <= 0.3 else None


def one(sid):
    d = os.path.join(at.WORK, f'svc-{sid}')
    ac = os.path.join(d, 'audit.json')
    if not os.path.exists(ac): return 'немає розпізнаного запису (service.py ще не обробляв)'
    a = json.load(open(ac))
    rd = os.path.join(d, a['rd'])
    if not os.path.exists(os.path.join(rd, 'words.json')): return 'немає words.json'
    row = at.d1(f"SELECT body, json_extract(meta, '$.timing') t FROM resources WHERE id = {int(sid)}")
    if not row or not (row[0]['body'] or '').strip(): return 'немає тексту'
    body, tm = row[0]['body'], json.loads(row[0]['t'] or '{}') or {}
    t, rep = run.assemble(rd, body)
    off, dur = float(a['off']), float(a['dur'])
    wa = [[round(x[0] + off, 2), *x[1:]] for x in t.get('wa') or [] if 0 <= x[0] + off <= dur + 1]
    if len(wa) < 8: return f'слів у такт лише {len(wa)} — не записуємо'
    prints = [x[1] for x in t['s']]
    put = {}
    tgs = [k for k in tm if re.fullmatch(r'tg\d+', k) and [x[1] for x in tm[k].get('s') or []] == prints]
    for k in tgs: put[k] = wa
    if 'mt' in tm and [x[1] for x in tm['mt'].get('s') or []] == prints and tgs:
        sh = mt_shift(tm['mt'], tm[tgs[0]])
        if sh is not None: put['mt'] = [[max(0, round(x[0] + sh, 2)), *x[1:]] for x in wa]
        else: log('   mt: зсуву відносно треків не видно — пропускаю')
    put = {k: v for k, v in put.items() if REDO or not tm[k].get('wa')}
    if not put: return 'частини розмітки не збігаються з текстом чи wa вже є'
    log(f'   слів у такт {len(wa)} (зіставлено {rep["matched"]} з {rep["words"]}) → {", ".join(put)}')
    if APPLY:
        for k, v in put.items():
            q = json.dumps(v).replace("'", "''")
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.timing.{k}.wa', json('{q}')) WHERE id = {int(sid)} AND json_extract(meta, '$.timing.{k}') IS NOT NULL")
    return None


def main():
    ids = IDS or sorted(int(n[4:]) for n in os.listdir(at.WORK) if re.fullmatch(r'svc-\d+', n))
    log(f'пісень: {len(ids)}')
    ok = 0
    for sid in ids:
        log(f'{sid}')
        try: why = one(sid)
        except Exception as ex: why = f'помилка: {str(ex)[:200]}'
        log(f'   {"✓ записано" if not why and APPLY else "✓ знайдено" if not why else "— " + why}')
        ok += not why
    log(f'готово: {ok} з {len(ids)}{"" if APPLY else " · нічого не записано (--apply)"}')


if __name__ == '__main__':
    main()
