#!/usr/bin/env python3
""""""
import glob, json, os, re, sys
import numpy as np, librosa

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import aligntracks as at  # noqa: E402

LOGS = [os.path.expanduser('~/.grace-analyzer/align-pass1.log'), os.path.expanduser('~/.grace-analyzer/align.log')]
SR, HOP = 22050, 2048
EXTRA = re.compile(r'master|full ?mix|minus|playback|instrumental|stereo mix|reference', re.I)


def offsets():
    out = {'230': (3.69, 'Тебе прославлю')}
    for p in LOGS:
        for l in open(p, encoding='utf8', errors='replace'):
            m = re.match(r'^\S+ ✓ +(\d+) (.+?) +один зсув ([+-][\d.]+) с', l)
            if m: out[m.group(1)] = (float(m.group(3)), m.group(2).strip())
    return out


def chroma(path):
    y = at.load(path)
    y = librosa.resample(y, orig_sr=at.SR, target_sr=SR) if at.SR != SR else y
    c = librosa.feature.chroma_cqt(y=y, sr=SR, hop_length=HOP)
    return c


def main():
    offs = offsets()
    want = sys.argv[1:] or sorted(offs, key=int)
    rows = []
    for sid in want:
        if sid not in offs: continue
        off, name = offs[sid]
        d = os.path.join(at.WORK, sid)
        vids = glob.glob(os.path.join(d, 'video.*'))
        trs = [f for f in glob.glob(os.path.join(d, '*')) if not os.path.basename(f).startswith('video.') and f.lower().endswith(('.mp3', '.wav', '.m4a'))]
        if not vids or not trs: print(f'{sid:>4} {name[:30]:30} — немає звуку в кеші'); continue
        full = [f for f in trs if EXTRA.search(os.path.basename(f))]
        cs = [chroma(f) for f in (full[:1] or trs)]
        n = max(c.shape[1] for c in cs); ct = np.zeros((12, n))
        for c in cs: ct[:, :c.shape[1]] += c
        cv = chroma(vids[0])
        # Тональність: профіль (сума хроми) — найкращий циклічний зсув
        pt, pv = ct.sum(1), cv.sum(1)
        sc = [np.corrcoef(np.roll(pv, k), pt)[0, 1] for k in range(12)]
        k = int(np.argmax(sc)); key = k if k <= 6 else k - 12
        # той самий запис — правильне місце явно схожіше (вокал чи його відсутність у Playback профілю майже не міняють)
        fps = SR / HOP; w = int(12 * fps); good, wrong = [], []
        # Без загальної тональності пісні: лишається, чим ця частина відрізняється від решти (структура)
        cv = cv - cv.mean(1, keepdims=True); ct = ct - ct.mean(1, keepdims=True)
        cos = lambda a, b: float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        for frac in np.linspace(0.08, 0.92, 10):
            v0 = int(cv.shape[1] * frac) - w // 2; t0 = v0 + int(round(off * fps))
            if v0 < 0 or t0 < 0 or v0 + w > cv.shape[1] or t0 + w > ct.shape[1]: continue
            pv_ = cv[:, v0:v0 + w].mean(1); good.append(cos(pv_, ct[:, t0:t0 + w].mean(1)))
            for dz in (-20, -13, -6, 6, 13, 20):
                t1 = t0 + int(dz * fps)
                if 0 <= t1 and t1 + w <= ct.shape[1]: wrong.append(cos(pv_, ct[:, t1:t1 + w].mean(1)))
        g = np.array(good) if good else np.array([0.0]); wr = float(np.median(wrong)) if wrong else 1.0
        bad = int((g < wr).sum())
        vals = g
        verdict = 'інша тональність' if key != 0 and sc[k] > sc[0] + 0.05 else 'структура не збігається' if bad >= 3 or g.mean() - wr < 0.04 else 'ок'
        r_wrong = wr
        rows.append((sid, name, off, key, float(vals.mean()), wr, bad, verdict))
        print(f'{sid:>4} {name[:30]:30} зсув {off:+6.1f} · тон {key:+d} ({sc[k]:.2f} проти {sc[0]:.2f} без зсуву) · місця сер. {vals.mean():.2f} проти хибних {r_wrong:.2f}, гірше за хибні {bad}/{len(vals)} · {verdict}', flush=True)
    json.dump(rows, open(os.path.join(at.WORK, 'validate.json'), 'w'), ensure_ascii=False, indent=1)
    print('не ок:', ' '.join(r[0] for r in rows if r[-1] != 'ок'))


if __name__ == '__main__':
    main()
