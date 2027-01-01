""""""
import json, re, sys

SR = 16000
UK = {'а': 'a', 'б': 'b', 'в': 'v', 'г': 'h', 'ґ': 'g', 'д': 'd', 'е': 'e', 'є': 'ye', 'ж': 'zh', 'з': 'z', 'и': 'y', 'і': 'i', 'ї': 'yi', 'й': 'y',
      'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch',
      'ш': 'sh', 'щ': 'shch', 'ь': '', 'ю': 'yu', 'я': 'ya', 'ы': 'y', 'э': 'e', 'ё': 'yo', 'ъ': ''}


def roman(word):
    w = re.sub(r"[’'ʼ`]", '', str(word).lower())
    return re.sub(r'[^a-z]', '', ''.join(UK.get(ch, ch) for ch in w))


_M = {}


def model():
    if not _M:
        import torch
        from torchaudio.pipelines import MMS_FA
        m = MMS_FA.get_model(with_star=True).to('cpu').eval()   # не завантажилась — _M лишається порожнім, наступний виклик пробує знову
        _M.update(dev='cpu', d=MMS_FA.get_dict(star='*'), m=m)
    return _M


def emissions(wav, a=0.0, b=None):
    """Імовірності звуків кроком ~20 мс для відрізка [a, b) файлу; шматками по 30 с з перекриттям 2 с."""
    import torch, soundfile as sf, numpy as np, librosa
    M = model()
    info = sf.info(wav); b = min(b or info.duration, info.duration)
    y, sr = sf.read(wav, start=int(a * info.samplerate), stop=int(b * info.samplerate), always_2d=True)
    y = librosa.resample(y.mean(axis=1).astype('float32'), orig_sr=sr, target_sr=SR)
    y = y / (float(np.max(np.abs(y))) or 1.0)
    out, step, ov = [], 30 * SR, 2 * SR
    with torch.inference_mode():
        for i in range(0, len(y), step):
            seg = y[max(0, i - ov):min(len(y), i + step + ov)]
            em, _ = M['m'](torch.from_numpy(seg).unsqueeze(0).to(M['dev']))
            em = torch.log_softmax(em[0], dim=-1).cpu()
            ratio = em.shape[0] / len(seg)
            lo = int(round((i - max(0, i - ov)) * ratio)); hi = lo + int(round(min(step, len(y) - i) * ratio))
            out.append(em[lo:hi])
    em = torch.cat(out)
    return em, (b - a) / em.shape[0]


def cached(rd):
    """Імовірності звуків вокалу запису — раз на запис (rd/em.npz): далі вокал не потрібен, зіставлення — секунди."""
    import numpy as np, torch, os
    f = os.path.join(rd, 'em.npz')
    if os.path.exists(f):
        z = np.load(f); return torch.from_numpy(z['e'].astype('float32')), float(z['dt'])
    wav = os.path.join(rd, 'vocals.wav')
    if not os.path.exists(wav): return None
    E, dt = emissions(wav)
    np.savez_compressed(f, e=E.numpy().astype('float16'), dt=dt)
    return E, dt


def align(wav, lines, a=0.0, b=None, em=None):
    """Рядки (у порядку співу) → час кожного слова. Рядок без жодної літери — пропускаємо (None)."""
    import torch, torchaudio.functional as F
    M = model(); D = M['d']
    if em is None: em = emissions(wav, a, b)
    else:
        E0, dt0 = em; i0 = int(a / dt0); i1 = int(b / dt0) if b else E0.shape[0]; em = (E0[i0:i1], dt0); a = i0 * dt0
    E, dt = em
    toks, spans, words = [D['*']], [], []
    for li, line in enumerate(lines):
        for w in str(line).split():
            r = roman(w)
            if not r: continue
            spans.append((li, len(toks), len(toks) + len(r), w)); toks += [D[c] for c in r]
        toks.append(D['*'])
    if not spans or len(toks) >= E.shape[0]: return [None] * len(lines)
    al, sc = F.forced_align(E.unsqueeze(0), torch.tensor([toks], dtype=torch.int32), blank=0)
    al, sc = al[0].tolist(), sc[0].exp().tolist()
    # кадри кожного токена: послідовність al — токени з повторами й порожніми (0); відновлюємо, який токен за рахунком на кадрі
    pos, k, prev = [], -1, None
    for f, t in enumerate(al):
        if t != 0 and t != prev: k += 1
        if t != 0 and t == prev and k + 1 < len(toks) and toks[k] == toks[k + 1] and False: pass
        pos.append(k if t != 0 else -1); prev = t
    first, last, ps = {}, {}, {}
    for f, k in enumerate(pos):
        if k < 0: continue
        first.setdefault(k, f); last[k] = f; ps.setdefault(k, []).append(sc[f])
    res = [None] * len(lines)
    for li, i0, i1, w in spans:
        fs = [first[k] for k in range(i0, i1) if k in first]
        if not fs: continue
        p = [sum(ps[k]) / len(ps[k]) for k in range(i0, i1) if k in ps]
        item = [round(a + min(fs) * dt, 2), round(a + (max(last[k] for k in range(i0, i1) if k in last) + 1) * dt, 2), round(sum(p) / len(p), 3), w]
        if res[li] is None: res[li] = {'t': item[0], 'e': item[1], 'p': 0, 'w': []}
        res[li]['w'].append(item); res[li]['e'] = item[1]
    for r in res:
        if r: r['p'] = round(sum(x[2] * len(roman(x[3])) for x in r['w']) / max(1, sum(len(roman(x[3])) for x in r['w'])), 3)
    return res


if __name__ == '__main__':
    out = align(sys.argv[1], json.load(open(sys.argv[2])))
    json.dump(out, open(sys.argv[3], 'w') if len(sys.argv) > 3 else sys.stdout, ensure_ascii=False)
