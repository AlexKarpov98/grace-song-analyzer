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
