""""""
import sys, os, json, re, subprocess
import numpy as np, librosa, soundfile as sf
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]   # btcchords.py
D = sys.argv[1]
SR = 22050
NOTES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
PC = {'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3, 'E': 4, 'Fb': 4, 'E#': 5, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8, 'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11, 'Cb': 11, 'H': 11}
NAMEX = re.compile(r'click|клік|guide|cue|count|metronome', re.I)
# готові зведення й голоси — не гармонія (Auto буває іншою версією; голос лише плутає акорди)
SKIPX = re.compile(r'\bauto\b|\bai\b|instrumental|playback|full ?mix|\bmix\b|vocal|вокал|bgv|choir|lead|vox|alto|tenor|sopran|harmonies|talkback|fx\b', re.I)
# назва каже певніше за звук: тихі барабани з тональним дзвоном здавались гармонією, синтезаторний бас — клавішами
DRUMX = re.compile(r'drum|\bperc|clap|\btoms?\b|shaker|tambour|cymb|snare|\bkick|барабан|ударн', re.I)
BASSX = re.compile(r'\bbass\b|\bbass ?\d|\bбас\b', re.I)

PART = re.compile(r'playback\s*\((?=\s*(?:bass|бас|other|piano|keys|guitar|synth|strings|drums?)\b)', re.I)


def parse(ch):
    """'F#m7/C#' → (корінь, мінор?, бас)"""
    m = re.match(r'^([A-H][#b]?)(.*?)(?:/([A-H][#b]?))?$', ch.strip())
    if not m or m.group(1) not in PC: return None
    q = m.group(2) or ''
    minor = bool(re.match(r'm(?!aj)', q)) or q.startswith('dim')
    r = PC[m.group(1)]
    return r, minor, PC.get(m.group(3), r) if m.group(3) else r


def cls(ch):
    p = parse(ch)
    return None if p is None else 2 * p[0] + (1 if p[1] else 0)


# ── доріжки
rows = [l.split(' ', 2) for l in open(f'{D}/list.txt').read().strip().split('\n') if l.strip()]
os.makedirs(f'{D}/st', exist_ok=True)
cache = f'{D}/feat.npz'   # лише ознаки (бас хромою, ролі доріжок): самі зведення не зберігаємо — місце на диску
need = not (os.path.exists(cache) and os.path.exists(f'{D}/beats.json') and os.path.exists(f'{D}/btc.npz'))
if not need and ('lc' not in np.load(cache).files or not os.path.exists(f'{D}/ear.npz')): need = True
if not need:
    zf = np.load(cache); roles = json.loads(str(zf['roles']))
else:
    tr = []
    for fid, dl, name in rows:
        if SKIPX.search(PART.sub('(', name)): continue   # вокал, Auto, мікс — не потрібні, не тягнемо
        p = f'{D}/st/{fid}.mp3'
        # у хмарі (song-service.yml) треки вже лежать у теці пісні під своїми назвами (cloud.py fetch); на Mac — з Диска за id
        loc = os.path.join(os.environ.get('CHORDFIT_TRACKS', ''), os.path.basename(name.strip())) if os.environ.get('CHORDFIT_TRACKS') else ''
        if loc and os.path.exists(loc): p = loc
        else:
            for _ in range(3):   # Диск часом не віддає файл з першого разу (нічна робота 24.12: 2 пісні з 6 рахувались без треку)
                if os.path.exists(p) and os.path.getsize(p) > 0: break
                subprocess.run(['rclone', 'backend', 'copyid', 'grace:', fid, p], capture_output=True, timeout=900)
        if not os.path.exists(p): sys.exit(f'трек не завантажився: {name}')   # без нього звук інший — краще не рахувати зовсім
        y = librosa.load(p, sr=SR, mono=True)[0]
        s = int(round(int(dl) / 1000 * SR))
        y = y[-s:] if s < 0 else np.pad(y, (s, 0))
        tr.append((name, y))
    if not tr: sys.exit('немає доріжок')
    n = max(len(y) for _, y in tr)
    harm, bass, drums = np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32)
    roles, hue, kept = [], {}, {}
    fq = np.fft.rfftfreq(2048, 2 / SR); on = (fq > 150) & (fq < 2000); CM = np.zeros((12, len(fq)), np.float32)
    CM[np.round(librosa.hz_to_midi(fq[on])).astype(int) % 12, np.where(on)[0]] = 1
    for name, y in tr:
        y = np.pad(y, (0, n - len(y)))
        if np.sqrt(np.mean(y ** 2)) < 1e-4: roles.append([name, 'тиша']); continue
        if SKIPX.search(PART.sub('(', name)): roles.append([name, 'пропуск']); continue
        S = np.abs(librosa.stft(y[::2], n_fft=2048, hop_length=2048))   # уся доріжка, 11 кГц
        e = S.sum(0); full_ = S; S = S[:, e > 0.1 * e.max()]                        # лише там, де грає
        if S.shape[1] < 10: roles.append([name, 'тиша']); continue
        H, P = librosa.decompose.hpss(S)
        perc = float((P ** 2).sum() / max(1e-9, (H ** 2).sum() + (P ** 2).sum()))
        cen = float(np.median(librosa.feature.spectral_centroid(S=S, sr=SR / 2)))
        if NAMEX.search(name) or DRUMX.search(name) or perc > 0.55 and not BASSX.search(name): role = 'удари'; drums += y
        elif BASSX.search(name) or cen < 350: role = 'бас'; bass += y; harm += 0.5 * y
        else: role = 'гармонія'; kept[name] = y; hue[name] = (CM @ full_) * (e > 0.05 * np.percentile(e, 95))
        roles.append([name, role, round(perc, 2), round(cen)])
    import ear
    odd = ear.strangers(hue, 4096 / SR)
    for name, y in kept.items():
        if name not in odd: harm += y
    for r in roles:
        if r[0] in odd: r[1] = 'чужа'; print(f'чужа доріжка: {r[0]} — зсув {odd[r[0]][0]:+.1f} с, тон {odd[r[0]][1]:+d}')
    kept = hue = None
    for f in os.listdir(f'{D}/st'): os.remove(f'{D}/st/{f}')   # лише копії з Диска; теку хмари не чіпаємо

# ── долі й такти
bj = f'{D}/beats.json'
if need:
    w = f'{D}/_beat.wav'; sf.write(w, (harm + drums + bass) / 3, SR)
    from beat_this.inference import File2Beats
    b, d = File2Beats(checkpoint_path='final0', device='cpu', dbn=False)(w)
    json.dump({'beats': [float(x) for x in b], 'downbeats': [float(x) for x in d]}, open(bj, 'w')); os.remove(w)
BT = json.load(open(bj)); beats = np.array(BT['beats']); downs = np.array(BT['downbeats'])

# ── акорди кадрами (BTC) і бас
lpj = f'{D}/btc.npz'
if need:
    w = f'{D}/_harm.wav'; sf.write(w, harm / max(1e-6, np.abs(harm).max()), SR)
    import btcchords
    f, _ = btcchords.features(w); full, t = btcchords.probs(w, voca=True, f=f, full=True); lp = btcchords.to_majmin(full)
    np.savez(lpj, lp=lp, t=t); os.remove(w)
    # для ear.py: усі 170 класів, ноти гармонії (від C3) й низу (C1…B3) з того самого спектра
    p = np.exp(f[:144]); hc, lo = np.zeros((12, p.shape[1]), np.float32), np.zeros((12, p.shape[1]), np.float32)
    for k in range(144):
        if k >= 48: hc[k // 2 % 12] += p[k]
        if k < 72: lo[k // 2 % 12] += p[k]
    np.savez_compressed(f'{D}/ear.npz', lp=full.astype(np.float16), step=btcchords.STEP, hc=hc.astype(np.float16), lo=lo.astype(np.float16))
z = np.load(lpj); lp, tl = z['lp'], z['t']
P = np.exp(lp)   # 25 × кадрів
if need:
    if np.abs(bass).max() > 1e-4:
        bc = librosa.feature.chroma_cqt(y=bass, sr=SR, hop_length=512, fmin=librosa.note_to_hz('C1'), n_octaves=3)
    else:
        bc = librosa.feature.chroma_cqt(y=harm, sr=SR, hop_length=512, fmin=librosa.note_to_hz('C1'), n_octaves=2)
    # нижні ноти всього, що грає (E1…F3), — для soundfit.mjs: де басу немає, зміну акорду видно з нової нижньої ноти гітари чи клавіш
    lq = np.abs(librosa.cqt(harm + 0.5 * bass, sr=SR, hop_length=512, fmin=librosa.note_to_hz('E1'), n_bins=26))
    lc = np.zeros((12, lq.shape[1]), np.float32)
    for i in range(26): lc[(4 + i) % 12] += lq[i]
    np.savez_compressed(cache, bc=bc.astype(np.float16), lc=lc.astype(np.float16), roles=json.dumps(roles, ensure_ascii=False))
    if np.abs(bass).max() > 1e-4:
        y = librosa.resample(bass, orig_sr=SR, target_sr=11025)
        f, _, _ = librosa.pyin(y, fmin=30, fmax=260, sr=11025, frame_length=1024, hop_length=128)
        e = librosa.feature.rms(y=y, frame_length=1024, hop_length=128)[0][:len(f)]; top = max(1e-6, float(np.percentile(e, 95)))
        ok = np.isfinite(f) & (e > 0.03 * top); X = np.zeros((12, len(f)), np.float32)
        X[(np.round(librosa.hz_to_midi(np.where(ok, f, 55.0))).astype(int) % 12)[ok], np.where(ok)[0]] = e[ok] / top
        np.savez_compressed(f'{D}/bassp.npz', x=X.astype(np.float16))
else: bc = zf['bc'].astype(np.float32); lc = zf['lc'].astype(np.float32)
# ноти басу кадрами по 23 мс для soundfit.mjs (час акорду — коли вступає його нота)
if os.path.exists(f'{D}/bassp.npz'):
    bx = np.load(f'{D}/bassp.npz')['x'].astype(np.float32); bx = bx[:, :bx.shape[1] // 2 * 2].reshape(12, -1, 2).sum(2)
    json.dump({'hop': 256 / 11025, 'pc': [int(k) if v > 0 else -1 for k, v in zip(bx.argmax(0), bx.max(0))]}, open(f'{D}/bassn.json', 'w'))
tb = librosa.frames_to_time(np.arange(bc.shape[1]), sr=SR, hop_length=512)

# одиниці часу: пів долі за справжнім темпом пісні; долі, знайдені вдвічі частіше (6/8, повільні балади), — уже й так півдолі
_PJ0 = json.load(open(f'{D}/passes.json')); _bpm = float(_PJ0.get('bpm') or 0)
_det = 60 / float(np.median(np.diff(beats)))
if _bpm and _det / _bpm > 1.6: half = beats.copy()
else: half = np.sort(np.concatenate([beats, (beats[:-1] + beats[1:]) / 2]))
edges = np.concatenate([half, [half[-1] + np.median(np.diff(half))]])


# яка нижня нота щойно вступила на кожній півдолі (0…1, найгучніша нова — 1) → low.json
def fresh():
    c = np.concatenate([np.zeros((12, 1)), np.cumsum(lc, 1)], 1); tl2 = np.arange(lc.shape[1]) * 512 / SR
    def avg(a, b):
        i, j = np.searchsorted(tl2, a), np.searchsorted(tl2, b); j = np.maximum(j, i + 1); j = np.minimum(j, lc.shape[1]); i = np.minimum(i, j - 1)
        return (c[:, j] - c[:, i]) / (j - i)
    up = np.maximum(0, avg(half + 0.03, half + 0.33) - avg(half - 0.36, half - 0.06))
    # нота, що б'є мало не на кожній долі (барабан, перкусія на своїй висоті), — не зміна акорду: віднімаємо її звичний рівень довкола
    on = np.array([np.min(np.abs(beats - x)) < 0.05 for x in half]); W = 16
    for i in range(12): up[i] = np.maximum(0, up[i] - np.array([np.median(up[i, max(0, q - W):q + W + 1][on[max(0, q - W):q + W + 1] == on[q]]) for q in range(up.shape[1])]) * 1.3)
    top = up.max(0)
    return up / np.maximum(1e-9, np.maximum(top, 0.5 * np.percentile(top, 75)))


FR = fresh()
json.dump({'t': [round(float(x), 2) for x in half], 'beat': [bool(np.min(np.abs(beats - x)) < 0.05) for x in half],
           'down': [bool(len(downs) and np.min(np.abs(downs - x)) < 0.08) for x in half], 'f': [[round(float(v), 2) for v in FR[:, i]] for i in range(len(half))]}, open(f'{D}/low.json', 'w'))


def unit_feats(a, b):
    m = (tl >= a) & (tl < b)
    p = P[:, m].mean(1) if m.any() else np.full(25, 1 / 25)
    mb = (tb >= a) & (tb < b)
    c = bc[:, mb].mean(1) if mb.any() else np.full(12, 1 / 12)
    c = c / max(1e-9, c.sum())
    return p, c


UF = [unit_feats(edges[i], edges[i + 1]) for i in range(len(half))]
UP = np.array([u[0] for u in UF]); UB = np.array([u[1] for u in UF])
WB = 0.6


def emis(ch):
    pr = parse(ch)
    if pr is None: return np.zeros(len(half))
    r, mi, bs = pr
    return np.log(UP[:, 2 * r + (1 if mi else 0)] + 1e-4) + WB * np.log(UB[:, bs] + 0.02)


ALL = [NOTES[r] + q for r in range(12) for q in ('', 'm')]
EA = np.array([emis(c) for c in ALL])   # кожен мажор/мінор (бас — корінь)


def align(toks, i0, i1, pre, post, R=1):
    """Вітербі: [pre] → toks[0..] (×R по колу — частина без слів) → [post]; кожен стан ≥ 1 півдолі; пропуск акорду тексту — штраф."""
    seq = ([pre] if pre else []) + toks * R + ([post] if post else [])
    toks = toks * R
    E = np.array([emis(c)[i0:i1] for c in seq]); S, T = E.shape
    off = 1 if pre else 0
    NEG = -1e9; dp = np.full((T, S), NEG); bk = np.zeros((T, S), int)
    dp[0, 0] = E[0, 0]
    if pre: dp[0, 1] = E[1, 0] - 0.5
    STAY, MOVE, SKIP = -0.02, -0.6, -3.0
    for t in range(1, T):
        for s in range(S):
            best, arg = dp[t - 1, s] + STAY, s
            if s >= 1 and dp[t - 1, s - 1] + MOVE > best: best, arg = dp[t - 1, s - 1] + MOVE, s - 1
            if s >= 2 and s - 1 >= off and s - 1 < off + len(toks) and dp[t - 1, s - 2] + SKIP > best: best, arg = dp[t - 1, s - 2] + SKIP, s - 2
            dp[t, s] = best + E[s, t]; bk[t, s] = arg
    end = S - 1 if post else S - 1
    # кінець: post (якщо є) або останній акорд
    if R > 1: s = int(np.argmax(dp[T - 1, off:])) + off          # по колу — закінчитись можна будь-де
    else: s = int(np.argmax(dp[T - 1, max(0, S - 2):])) + max(0, S - 2) if post else S - 1
    path = [s]
    for t in range(T - 1, 0, -1): s = bk[t, s]; path.append(s)
    path = path[::-1]
    return seq, E, path, off


def score_path(E, path):
    return sum(E[s, t] for t, s in enumerate(path))


BEAT = 2 * float(np.median(np.diff(half)))   # справжня доля
# тонко: кадри BTC (0,093 с) і басу (0,023 с) — точка зміни old → new біля грубої межі (від −1 долі до +½)
def refine(old, new, tc):
    po, pn = parse(old) if old else None, parse(new)
    if pn is None: return tc, 0.0
    a, b = tc - 1.0 * BEAT, tc + 0.5 * BEAT
    m = (tb >= a - 0.6) & (tb < b + 0.6); tt = tb[m]
    if len(tt) < 8: return tc, 0.0
    bn = bc[:, m] / np.maximum(1e-9, bc[:, m].sum(0))
    # BTC — на той самий крок інтерполяцією
    ci_n = 2 * pn[0] + (1 if pn[1] else 0)
    ln_ = np.interp(tt, tl, lp[ci_n])
    f = np.log(bn[pn[2]] + 0.02) * WB + ln_
    if po:
        ci_o = 2 * po[0] + (1 if po[1] else 0)
        f = f - (np.log(bn[po[2]] + 0.02) * WB + np.interp(tt, tl, lp[ci_o]))
    # найкраща точка τ: до неї — старий (f < 0), після — новий (f > 0)
    cs = np.concatenate([[0], np.cumsum(f)])
    best, bi = -1e18, 0
    for i in range(len(tt)):
        if not (a <= tt[i] <= b): continue
        v = (cs[-1] - cs[i]) - cs[i]
        if v > best: best, bi = v, i
    t = float(tt[bi])
    # на сітку восьмих (¼ долі), якщо близько
    q = np.concatenate([beats, (beats[:-1] + beats[1:]) / 2, beats[:-1] + np.diff(beats) / 4, beats[:-1] + 3 * np.diff(beats) / 4])
    j = np.argmin(np.abs(q - t))
    if abs(q[j] - t) < 0.06: t = float(q[j])
    return t, float(best)


PJ = json.load(open(f'{D}/passes.json')); passes = PJ['passes']
# тональність треків − тональність тексту (півтони): за звуком — зсув, за якого акорди тексту найчастіше звучать
_h = np.bincount(P[:24].argmax(0)[P[:24].max(0) > 0.3], minlength=24).astype(float)
_t = np.zeros(24)
for ps in passes:
    for c in ps['toks']:
        q = cls(c)
        if q is not None: _t[q] += 1
_sc = [sum(_h[(2 * ((c // 2 + k) % 12)) + c % 2] * _t[c] for c in range(24)) for k in range(12)]
SHIFT = int(np.argmax(_sc)); KEYFIT = float(max(_sc) / max(1e-9, sorted(_sc)[-2]))
def trs(ch):
    m = re.match(r'^([A-H][#b]?)(.*?)(?:/([A-H][#b]?))?$', ch.strip())
    if not m or m.group(1) not in PC or not SHIFT: return ch
    r = NOTES[(PC[m.group(1)] + SHIFT) % 12] + (m.group(2) or '')
    return r + ('/' + NOTES[(PC[m.group(3)] + SHIFT) % 12] if m.group(3) and m.group(3) in PC else '')
for ps in passes: ps['toks'] = [trs(c) for c in ps['toks']]
out = []
for k, ps in enumerate(passes):
    toks = ps['toks']
    if not toks or not all(parse(c) for c in toks): out.append({'k': k, 'skip': 'немає акордів'}); continue
    i0 = int(np.searchsorted(half, ps['t0'] - 1.2)); i1 = int(np.searchsorted(half, ps['t1'] + 0.6))
    if i1 - i0 < 4: out.append({'k': k, 'skip': 'закоротко'}); continue
    prev = passes[k - 1]['toks'][-1] if k and passes[k - 1]['toks'] else None
    nxt = passes[k + 1]['toks'][0] if k + 1 < len(passes) and passes[k + 1]['toks'] else None
    R = 1
    if ps.get('words') == 0 and len(toks):
        nb = (ps['t1'] - ps['t0']) / BEAT   # долей у проході; акорд тексту без слів — щонайменше 2 долі
        R = max(1, min(8, int(round(nb / max(1, 4 * len(toks)))) or 1))
        if ps['have']: R = max(R, int(np.ceil(len(ps['have']) / len(toks))))
    seq, E, path, off = align(toks, i0, i1, prev, nxt, R)
    base = score_path(E, path)
    n0 = len(toks); toks = toks * R
    ch = []
    for j in range(len(toks)):
        s = j + off
        idx = [t for t, x in enumerate(path) if x == s]
        if not idx: ch.append({'tok': j % n0, 't': None}); continue
        a = idx[0]
        # впевненість межі: наскільки гірше зсунути початок на півдолі раніше / пізніше
        dl = []
        for d in (-1, 1):
            q = list(path)
            if d < 0 and a - 1 >= 0 and q[a - 1] == s - 1: q[a - 1] = s
            elif d > 0 and a + 1 < len(q) and q[a + 1] == s: q[a] = s - 1 if s - 1 >= 0 else s
            else: continue
            dl.append(base - score_path(E, q))
        conf = float(min(dl)) if dl else 0.0
        seg = range(i0 + idx[0], i0 + idx[-1] + 1)
        # наскільки акорд тексту пояснює свою ділянку: середня частка серед усіх мажор/мінор
        own = float(np.mean([EA[:, u].argmax() == (cls(toks[j]) or 0) for u in seg]))
        old = seq[s - 1] if s >= 1 else None
        tf, gain = refine(old, toks[j], float(half[i0 + a]))
        ch.append({'tok': j % n0, 'occ': j // n0, 't': tf, 'tc': float(half[i0 + a]), 'gain': round(gain, 1), 'len': int(len(idx)), 'conf': round(conf, 3), 'own': round(own, 2),
                   'down': bool(np.min(np.abs(downs - half[i0 + a])) < 0.08) if len(downs) else False})
    # кандидати додати: ≥ 1 такту (8 півдолей), де інший акорд ясно кращий за акорд тексту
    adds = []
    u = 0; T = len(path)
    while u < T:
        s = path[u]
        if s < off or s >= off + len(toks): u += 1; continue
        mine = EA[cls(toks[s - off])] if cls(toks[s - off]) is not None else None
        best = EA[:, i0 + u].argmax()
        if best != cls(toks[s - off]):
            v = u
            while v < T and path[v] == s and EA[:, i0 + v].argmax() == best: v += 1
            if v - u >= 8:
                mg = float(np.mean(EA[best, i0 + u:i0 + v] - EA[cls(toks[s - off]), i0 + u:i0 + v]))
                adds.append({'after': int((s - off) % n0), 't': float(half[i0 + u]), 'len': int(v - u), 'ch': ALL[int(best)], 'margin': round(mg, 2)})
            u = max(v, u + 1)
        else: u += 1
    out.append({'k': k, 'run': ps['run'], 'p': ps['p'], 'chords': ch, 'adds': adds})
json.dump({'shift': SHIFT, 'keyfit': round(KEYFIT, 2), 'roles': roles, 'bpm': round(60 / BEAT, 1), 'passes': out}, open(f'{D}/align.json', 'w'), ensure_ascii=False)
print(os.path.basename(D), 'зсув', SHIFT, 'певність', round(KEYFIT, 2), 'проходів', len(out), 'ролі', ' '.join(r[1] for r in roles))
