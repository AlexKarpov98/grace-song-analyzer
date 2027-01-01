""""""
import json, os, re, subprocess, sys, tempfile

import numpy as np
import librosa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aligntracks as at  # noqa: E402

CLICK = re.compile(r'click|клік', re.I)
BEAT = [re.compile(r'^drums?\b(?!.*(crash|hh|kick|ride|snare|toms))', re.I), re.compile(r'^(synth )?bass\b', re.I), re.compile(r'perc', re.I)]
SR, H = 11025, 128


def onsets(path):
    y, sr = librosa.load(path, sr=22050, mono=True)
    return librosa.onset.onset_detect(y=y, sr=sr, units='time')


def hits(oc, od, s):
    """Частка ударів кліку (зсунутих на s), біля яких (±30 мс) є атака барабанів."""
    x = oc + s; j = np.clip(np.searchsorted(od, x), 1, len(od) - 1)
    return float(np.mean(np.minimum(np.abs(od[j] - x), np.abs(od[j - 1] - x)) < 0.03))


def check(oc, od, want):
    """"""
    beat = float(np.median(np.diff(oc))) if len(oc) > 2 else 0.5
    now = hits(oc, od, want)
    S = np.arange(-beat / 2, beat / 2, 0.005); F = [hits(oc, od, want + x) for x in S]; k = int(np.argmax(F))
    S2 = np.arange(-8, 8, 0.01); F2 = [hits(oc, od, want + x) for x in S2]; k2 = int(np.argmax(F2))
    return now, (F[k], float(S[k])), (F2[k2], float(S2[k2]))


def get(fid, d):
    p = os.path.join(d, fid + '.mp3')
    if not os.path.exists(p): subprocess.run(['rclone', 'backend', 'copyid', 'grace:', fid, p], capture_output=True)
    return p if os.path.exists(p) else None


def main():
    ids = [int(x) for x in sys.argv[sys.argv.index('--ids') + 1].split(',')] if '--ids' in sys.argv else []
    rows = at.d1("SELECT a.id, a.song_id, r.title, a.file_name, a.file_id, a.duration, a.delay_ms FROM tg_audio a JOIN resources r ON r.id = a.song_id "
                 "WHERE a.channel = '-drive' AND a.file_id IS NOT NULL" + (f" AND a.song_id IN ({','.join(map(str, ids))})" if ids else ''))
    songs = {}
    for r in rows: songs.setdefault(r['song_id'], []).append(r)
    bad = []
    for sid, rs in sorted(songs.items()):
        clicks = [r for r in rs if CLICK.search(r['file_name'])]
        for c in clicks:
            ref = None
            for rx in BEAT:
                cand = [r for r in rs if rx.search(r['file_name']) and not CLICK.search(r['file_name'])]
                if cand: ref = min(cand, key=lambda r: abs((r['duration'] or 0) - (c['duration'] or 0))); break
            if not ref: continue
            with tempfile.TemporaryDirectory() as d:
                pc, pr = get(c['file_id'], d), get(ref['file_id'], d)
                if not pc or not pr: print(f'{sid} «{rs[0]["title"]}»: не завантажилось'); continue
                want = ((c['delay_ms'] or 0) - (ref['delay_ms'] or 0)) / 1000
                oc, od = onsets(pc), onsets(pr)
            if len(oc) < 20 or len(od) < 20: continue
            now, (fb, sb), (ff, sf) = check(oc, od, want)
            # або в межах пів долі є помітно кращий збіг — клік зсунутий на десятки мс
            far = ff >= 0.3 and ff >= 2 * max(now, fb) and abs(sf) > 0.5
            near = fb >= 0.3 and fb >= now + 0.2 and abs(sb) >= 0.03
            mark = 'РОЗХОДИТЬСЯ' if far else 'ЗСУВ ' + f'{sb * 1000:+.0f} мс' if near else 'OK'
            off = sf if far else sb if near else 0.0
            print(f'{sid} «{rs[0]["title"]}»: {c["file_name"]} vs {ref["file_name"]} — удари кліку на барабанах {now:.0%}'
                  f'{f" (краще {fb:.0%} при {sb * 1000:+.0f} мс; у ±8 с — {ff:.0%} при {sf:+.2f} с)" if mark != "OK" else ""} {mark}', flush=True)
            if mark != 'OK':
                bad.append((sid, rs[0]['title'], c, ref, off, max(fb, ff)))
                if '--fix' in sys.argv and far:
                    ms = int(round((c['delay_ms'] or 0) + off * 1000))
                    at.d1(f"UPDATE tg_audio SET delay_ms = {ms} WHERE id = {int(c['id'])}")
                    print(f'   → клік: зсув {ms} мс', flush=True)
    print(f'\nрозходиться: {len(bad)}')
    for sid, t, c, ref, off, corr in bad: print(f'  {sid} «{t}» {c["file_name"]}: клік зсунути на {off:+.3f} с (збіг {corr:.0%})')


if __name__ == '__main__':
    main()
