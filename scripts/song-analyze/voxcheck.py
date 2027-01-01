""""""
import json, os, shutil, subprocess, sys, tempfile

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402
import run  # noqa: E402
from run import log  # noqa: E402

WORK = os.path.join(os.environ.get('GRACE_WORK', os.path.expanduser('~/.grace-analyzer/work')), 'align')
mmss = lambda t: f'{int(t // 60)}:{t % 60:04.1f}'


def segments(wav):
    """Відрізки, де співають (с): гучність вокалу в межах 22 дБ від гучних місць; дірки до 0,25 с — той самий відрізок."""
    y, sr = sf.read(wav, always_2d=True); y = y.mean(axis=1)
    h = int(sr * 0.02); n = len(y) // h
    db = 20 * np.log10(np.sqrt((y[:n * h].reshape(n, h) ** 2).mean(axis=1)) + 1e-6)
    on = db > np.percentile(db, 90) - 22
    segs, a = [], None
    for i in range(n):
        if on[i] and a is None: a = i
        if a is not None and (not on[i] or i == n - 1):
            if segs and a * 0.02 - segs[-1][1] < 0.25: segs[-1][1] = i * 0.02
            else: segs.append([a * 0.02, i * 0.02])
            a = None
    return [[round(a, 2), round(b, 2)] for a, b in segs if b - a >= 0.15]


def vox(sid, d, a):
    vj = os.path.join(d, 'vox.json')
    if os.path.exists(vj): return json.load(open(vj))
    rd = os.path.join(d, a['rd'])
    if os.path.exists(os.path.join(rd, 'vocals.wav')): segs = segments(os.path.join(rd, 'vocals.wav'))
    elif a['rd'] == 'rself': return None
    else:
        rec = at.d1(f"SELECT file_id FROM tg_audio WHERE id = {int(a['rd'][1:])}")
        if not rec or not rec[0]['file_id']: return None
        with tempfile.TemporaryDirectory(dir=d) as tmp:
            mp3, wav = os.path.join(tmp, 'rec.mp3'), os.path.join(tmp, 'source.wav')
            at.rcl(['backend', 'copyid', 'grace:', rec[0]['file_id'], mp3])
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', mp3, '-ac', '2', '-ar', '44100', wav], check=True)
            run.step('sep.py', wav, tmp)
            segs = segments(os.path.join(tmp, 'vocals.wav'))
    json.dump({'segs': segs}, open(vj, 'w'))
    return {'segs': segs}


def check(tm, segs, off):
    """→ [(час рядка, частина, рядок, вердикт ok|silent|shift|joined, зсув)]"""
    S = np.array(segs) + off   # у часі треку
    starts = S[:, 0]
    marks = sorted(x[0] for x in tm['m'] if x[1] >= 0)
    kar = sorted(x[0] for x in tm.get('l') or [])
    ln = sorted(tm['ln'])
    sung = []
    for t, si, li in ln:
        if any(abs(t - a) < 0.05 for a in marks):   # перший рядок проходу стоїть разом з міткою частини — спів пізніше: перше слово караоке
            s = next((k for k in kar if t - 0.3 <= k <= t + 4), t + 1.5)
        else: s = t + 0.5
        sung.append(s)
    claimed = set()
    res = []
    for j, s in enumerate(sung):
        k = int(np.argmin(np.abs(starts - s)))
        if abs(starts[k] - s) <= 0.6: claimed.add(k); res.append([ln[j], 'ok', float(starts[k] - s)])
        else: res.append([ln[j], None, 0.0])
    for j, s in enumerate(sung):
        if res[j][1]: continue
        active = bool(np.any((S[:, 0] < s + 0.6) & (S[:, 1] > s - 0.1)))
        lo = sung[j - 1] + 0.6 if j else 0
        hi = sung[j + 1] - 0.6 if j + 1 < len(sung) else s + 6
        free = [k for k in range(len(starts)) if k not in claimed and max(lo, s - 4) < starts[k] < min(hi, s + 4)]
        if not active:
            near = min(free, key=lambda k: abs(starts[k] - s)) if free else None
            res[j][1:] = ['silent', float(starts[near] - s) if near is not None else 0.0]
        elif free:
            # посеред співу, а поруч вільний початок фрази; найближчий після — частіше правда (рядок почуто зарано з підспівки чи відлуння)
            near = min(free, key=lambda k: abs(starts[k] - s))
            res[j][1:] = ['shift', float(starts[near] - s)] if abs(starts[near] - s) >= 1.0 else ['ok', float(starts[near] - s)]
        else: res[j][1] = 'joined'
    return res


def main():
    ids = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else \
        sorted(int(x[4:]) for x in os.listdir(WORK) if x.startswith('svc-') and os.path.exists(os.path.join(WORK, x, 'audit.json')))
    rows = {r['id']: r for r in at.d1("SELECT id, title, json_extract(meta, '$.timing') t FROM resources WHERE id IN (" + ','.join(map(str, ids)) + ")")}
    tot = {'ok': 0, 'silent': 0, 'shift': 0, 'joined': 0}; done = 0
    for sid in ids:
        r = rows.get(sid); d = os.path.join(WORK, f'svc-{sid}')
        if not r or not os.path.exists(os.path.join(d, 'audit.json')): continue
        a = json.load(open(os.path.join(d, 'audit.json')))
        T = json.loads(r['t'] or '{}')
        key = next((k for k, v in T.items() if k != 'mt' and isinstance(v, dict) and v.get('ln') and v.get('src') == 'analyzer'), None)
        log(f'{sid} «{r["title"]}»')
        if not key: log('    розмітки рядків аналізатора немає'); continue
        try: v = vox(sid, d, a)
        except Exception as e: log(f'    не вдалось: {str(e)[:120]}'); continue
        if not v or len(v['segs']) < 5: log('    вокалу немає'); continue
        res = check(T[key], v['segs'], a['off'])
        c = {k: sum(1 for x in res if x[1] == k) for k in tot}
        for k in tot: tot[k] += c[k]
        done += 1
        dev = [abs(x[2]) for x in res if x[1] == 'ok']
        log(f'    рядків {len(res)}: ✓ {c["ok"]} (точність ±{(sorted(dev)[len(dev) // 2] if dev else 0):.2f} с) · ✗ тиша {c["silent"]} · ? зсув {c["shift"]} · разом з попереднім {c["joined"]}')
        for (t, si, li), kind, sh in res:
            if kind == 'silent': log(f'       ✗ {mmss(t)} {si}.{li} — тут не співають' + (f'; фраза починається на {abs(sh):.1f} с {"пізніше" if sh > 0 else "раніше"}' if sh else ''))
            if kind == 'shift': log(f'       ? {mmss(t)} {si}.{li} — можливо, на {abs(sh):.1f} с {"пізніше" if sh > 0 else "раніше"}')
        if '--apply' in sys.argv:
            g = json.dumps({'n': len(res), 'ok': c['ok'], 'join': c['joined'], 'bad': [[x[0][0], x[1][0], round(x[2], 1)] for x in res if x[1] in ('silent', 'shift')]})
            at.d1(f"UPDATE resources SET meta = json_set(meta, '$.az.vox', json('{g}')) WHERE id = {int(sid)} AND json_extract(meta, '$.az') IS NOT NULL")
    n = sum(tot.values()) or 1
    log(f'пісень {done} · рядків {n}: підтверджено голосом {tot["ok"]} ({tot["ok"] / n:.0%}) · тиша {tot["silent"]} ({tot["silent"] / n:.1%}) · можливий зсув {tot["shift"]} ({tot["shift"] / n:.1%}) · не перевірити {tot["joined"]} ({tot["joined"] / n:.0%})')


if __name__ == '__main__':
    main()
