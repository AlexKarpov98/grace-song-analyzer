"""Український слух для слів: модель, навчена на українській мові, чує спів певніше за багатомовну (falign.py) — для часу слів і відсотка почутого.
Немає моделі чи бібліотеки — повертаємо None, і слова міряє falign. cached(rd) — імовірності літер вокалу раз на запис (rd/uk.npz)."""
import os, re

NAME = 'Yehor/wav2vec2-xls-r-300m-uk-with-small-lm'
SR, STEP, PAD = 16000, 20, 2
HOP = 320 / SR   # крок моделі, с: сталий. Не ділимо час на кількість кроків — крайові кроки губляться, і слова пливуть на 0,06 с за хвилину
# латинські слова співають українськими звуками
LAT = {'gloria': 'глорія', 'in': 'ін', 'excelsis': 'екшельсіс', 'deo': 'део', 'hallelujah': 'алилуя', 'amen': 'амінь'}
_M = {}


def model():
    if not _M:
        from transformers import Wav2Vec2ForCTC, Wav2Vec2CTCTokenizer
        tok = Wav2Vec2CTCTokenizer.from_pretrained(NAME)
        _M.update(net=Wav2Vec2ForCTC.from_pretrained(NAME).eval(), voc=tok.get_vocab(), blank=tok.pad_token_id)
    return _M


def letters(word, voc):
    """Слово → номери літер словника моделі; розділові знаки й невідоме — геть."""
    w = re.sub("[’ʼ`‘]", "'", str(word).lower())
    w = LAT.get(re.sub(r"\W", '', w), w)
    return [voc[c] for c in w if c in voc and (c.isalpha() or c == "'")]


def cached(rd):
    """→ (імовірності [крок, літера], секунд на крок, словник, порожній знак) або None."""
    import numpy as np, torch, json
    f, wav = os.path.join(rd, 'uk.npz'), os.path.join(rd, 'vocals.wav')
    if os.path.exists(f):
        z = np.load(f); return torch.from_numpy(z['e'].astype('float32')), HOP if abs(float(z['dt']) - HOP) < 1e-4 else float(z['dt']), json.loads(str(z['voc'])), int(z['blank'])
    if not os.path.exists(wav): return None
    import soundfile as sf, librosa
    M = model(); y, sr = sf.read(wav, always_2d=True)
    y = librosa.resample(y.mean(axis=1).astype('float32'), orig_sr=sr, target_sr=SR)
    out, n = [], round(STEP / HOP)
    with torch.inference_mode():
        for a in range(0, len(y) // SR, STEP):
            s = max(0, a - PAD); x = y[s * SR:(a + STEP + PAD) * SR]
            if len(x) < SR // 2: break
            x = (x - x.mean()) / (x.std() + 1e-6)
            lp = torch.log_softmax(M['net'](torch.from_numpy(x).unsqueeze(0)).logits, -1)[0].cpu(); k = round((a - s) / HOP)
            out.append(lp[k:k + n])
    if not out: return None
    E, dt = torch.cat(out), HOP
    np.savez_compressed(f, e=E.numpy().astype('float16'), dt=dt, voc=json.dumps(M['voc']), blank=M['blank'])
    return E, dt, M['voc'], M['blank']


def align(words, a, b, em):
    """Слова у порядку співу в межах [a, b) запису → [{'p': певність, 't': початок}…]; слово без літер — None; не вміщаються — None."""
    import torch, torchaudio.functional as F
    E, dt, voc, blank = em; ids, own = [], []
    for k, w in enumerate(words):
        n = letters(w, voc)
        if not n: continue
        if ids and '|' in voc: ids.append(voc['|']); own.append(-1)
        ids += n; own += [k] * len(n)
    i0 = max(0, int(a / dt)); x = E[i0:max(0, int(b / dt))].unsqueeze(0)
    if not ids or x.shape[1] < len(ids) * 1.3: return None
    al, sc = F.forced_align(x, torch.tensor([ids]), blank=blank); got = {}
    for s, k in zip(F.merge_tokens(al[0], sc[0].exp(), blank=blank), own): got.setdefault(k, []).append(s)
    return [{'p': float(sum(s.score for s in got[k]) / len(got[k])), 't': (i0 + got[k][0].start) * dt} if got.get(k) else None for k in range(len(words))]


def chars(words, a, b, em):
    """Те саме, що align, але з часом кожної літери: [[(№ літери в слові, секунда)…], певність] на слово; слово без літер — None; не вміщаються — None."""
    import torch, torchaudio.functional as F
    E, dt, voc, blank = em; ids, own = [], []
    for k, w in enumerate(words):
        low = re.sub("[’ʼ`‘]", "'", str(w).lower()); alt = LAT.get(re.sub(r"\W", '', low)); n = [(i, voc[c]) for i, c in enumerate(alt or low) if c in voc and (c.isalpha() or c == "'")]
        if not n: continue
        if ids and '|' in voc: ids.append(voc['|']); own.append(None)
        ids += [x for _, x in n]; own += [(k, i * len(low) / len(alt) if alt else i) for i, _ in n]
    i0 = max(0, int(a / dt)); x = E[i0:max(0, int(b / dt))].unsqueeze(0)
    if not ids or x.shape[1] < len(ids) * 1.3: return None
    al, sc = F.forced_align(x, torch.tensor([ids]), blank=blank); got = {}
    for s, k in zip(F.merge_tokens(al[0], sc[0].exp(), blank=blank), own):
        if k: got.setdefault(k[0], []).append((k[1], (i0 + s.start) * dt, float(s.score)))
    return [[[x[:2] for x in got[k]], sum(x[2] for x in got[k]) / len(got[k])] if got.get(k) else None for k in range(len(words))]


def sing(lines, part, em, pen=5., after=None):
    """Який рядок тексту звучить у кожну мить — без жодної розмітки. lines — [[слово…]…] у порядку тексту, part — частина кожного рядка.
    Далі за рядком найохочіше йде наступний, після частини — наступна чи вона сама ще раз; інший порядок можливий, але має бути певно чутним.
    Чого в тексті немає (вигуки, інші слова, музика), — між рядками; pen — ціна такої літери; after — рядок, який щойно співали. → [(рядок, [(слово, початок, певність, кінець)…])…]"""
    import numpy as np
    E, dt, voc, bl = em; E = np.asarray(E, np.float32); tok, own, first, last, K = [], [], [], [], []
    for l, ws in enumerate(lines):
        ids = []
        for k, w in enumerate(ws):
            n = letters(w, voc)
            if n: ids += ([(voc['|'], -1)] if ids and '|' in voc else []) + [(x, k) for x in n]
        if not ids: continue
        K.append(l); first.append(len(tok))
        for q, (x, k) in enumerate(ids):
            if q: tok.append(bl); own.append(-1)
            tok.append(x); own.append(k)
        last.append(len(tok) - 1)
    if not K or len(E) < 2: return []
    f, z, tok, N, L = np.array(first), np.array(last), np.array(tok), len(tok), len(K); P = [part[l] for l in K]; top = [i == 0 or P[i - 1] != P[i] for i in range(L)]; end = top[1:] + [True]
    C = np.full((L + 1, L), 5.)                                          # ціна переходу з рядка на рядок; останній ряд — початок запису
    for a in range(L):
        for b in range(L):
            if b == a + 1: C[a, b] = 0 if P[a] == P[b] else .3
            elif top[b]: C[a, b] = (.3 if P[a] == P[b] else 1.5) if end[a] else 3.5
            elif a == b: C[a, b] = 3.5
    C[L] = C[K.index(after)] if after in K else np.where(top, 0, 4); isf = np.zeros(N, bool); isf[f] = True
    two = np.array([tok[i] != bl and not isf[i] and i >= 2 and tok[i] != tok[i - 2] for i in range(N)])
    g = np.maximum(E.max(1) - pen * (1 - np.exp(E[:, bl])), E[:, bl]); V = np.full(N, -1e9); G = np.full(L + 1, -1e9); G[L] = 0; R = np.arange(L)
    B = np.zeros((len(E), N), np.int8); out = np.zeros((len(E), L), bool); fro = np.zeros((len(E), L), np.int16)
    for t in range(len(E)):
        ex = V[z]; src = np.append(np.maximum(ex, G[:L]), G[L]); M = src[:, None] - C; fro[t] = j = M.argmax(0)
        a = V.copy(); b = np.full(N, -1e9); b[1:] = V[:-1]; b[isf] = M[j, R]; c = np.full(N, -1e9); c[2:] = V[:-2]; c[~two] = -1e9
        m = b > a; a[m] = b[m]; B[t][m] = 1; m = c > a; a[m] = c[m]; B[t][m] = 2; V = a + E[t, tok]; out[t] = ex > G[:L]; G = src + g[t]
    i = int(np.argmax(np.append(G, V[z]))); rest = i <= L; cur = i if rest else int(z[i - L - 1]); run, res = [], []
    for t in range(len(E) - 1, -1, -1):
        if rest:
            if cur < L and out[t, cur]: rest = False; cur = int(z[cur])
            continue
        run.append((t, cur)); q = B[t, cur]
        if q == 1 and isf[cur]:
            l = int(np.searchsorted(f, cur)); res.append((K[l], run[::-1])); run = []; s = int(fro[t, l]); rest = s == L or not out[t, s]; cur = s if rest else int(z[s])
        else: cur -= int(q)
    said = []
    for l, r in res[::-1]:
        w = {}
        for t, s in r:
            if own[s] >= 0: w.setdefault(own[s], []).append((t, float(np.exp(E[t, tok[s]]))))
        said.append((l, [(k, v[0][0] * dt, sum(x[1] for x in v) / len(v), (v[-1][0] + 1) * dt) for k, v in sorted(w.items())]))
    return said
