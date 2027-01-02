# Ймовірності акордів кадрами (BTC — Bi-directional Transformer for Chord recognition, Park et al., ISMIR 2019, MIT; код — btc/).
# python btcchords.py <wav> <out.npz>: lp [25 × кадрів] — log-ймовірності (24 мажор/мінор + N), t — початок кадру (с), крок 0,093 с.
# Ваги btc_model.pt (12 МБ) — у GRACE_MODELS/btc; немає — тягнемо архів репозиторію з github.com (raw.githubusercontent буває недоступний).
import os, sys, io, zipfile, urllib.request
import numpy as np, librosa, torch
from btc.btc_model import BTC_model

HERE = os.path.dirname(os.path.abspath(__file__))
MD = os.path.join(os.environ.get('GRACE_MODELS', os.path.join(HERE, 'models')), 'btc')
W = os.path.join(MD, 'btc_model.pt')
WV = os.path.join(MD, 'btc_model_large_voca.pt')   # 170 акордів: септакорди, sus, dim, aug…
CFG = dict(feature_size=144, timestep=108, num_chords=25, input_dropout=0.2, layer_dropout=0.2, attention_dropout=0.2, relu_dropout=0.2,
           num_layers=8, num_heads=4, hidden_size=128, total_key_depth=128, total_value_depth=128, filter_size=128, loss='ce', probs_out=False)
SR, HOP, INST = 22050, 2048, 10.0
STEP = INST / CFG['timestep']     # 0,0926 с — так навчено (10 с на 108 кадрів)
# Порядок класів BTC: C, Cm, C#, C#m … B, Bm, N
NAMES = [n + q for n in ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'] for q in ('', 'm')] + ['']


def old_format(path):
    """Файл ваг старого формату (до PyTorch 1.6). Нові версії torch.load у безпечному режимі його не беруть, тож читаємо самі:
    той самий обмежений розпакувальник (лише тензори, числа й дозволені типи — код із файлу не виконується), далі сирі дані тензорів."""
    from torch import _weights_only_unpickler as wu
    st = {}

    def storage(pid):
        kind, cls, key, _, size, view = pid
        if kind not in ('storage', b'storage') or view is not None: raise ValueError('невідомий запис у файлі ваг')
        dt = cls.dtype
        if key not in st: st[key] = torch.storage.TypedStorage(wrap_storage=torch.UntypedStorage(size * torch._utils._element_size(dt)), dtype=dt, _internal=True)
        return st[key]
    with open(path, 'rb') as f:
        if wu.load(f) != torch.serialization.MAGIC_NUMBER or wu.load(f) != torch.serialization.PROTOCOL_VERSION: raise ValueError('не файл ваг')
        wu.load(f)   # відомості про машину, де зберігали
        u = wu.Unpickler(f, encoding='utf-8'); u.persistent_load = storage
        out = u.load()
        for key in wu.load(f):
            t = st[key]; n = int.from_bytes(f.read(8), 'little'); w = torch._utils._element_size(t.dtype)
            if n * w != t._untyped_storage.nbytes(): raise ValueError('розмір даних не збігся')
            if n: t._untyped_storage.copy_(torch.frombuffer(bytearray(f.read(n * w)), dtype=torch.uint8).untyped_storage())
    return out


def weights(voca=False):
    if not os.path.exists(W) or not os.path.exists(WV):
        os.makedirs(MD, exist_ok=True)
        z = urllib.request.urlopen('https://github.com/jayg996/BTC-ISMIR19/archive/refs/heads/master.zip', timeout=600).read()
        with zipfile.ZipFile(io.BytesIO(z)) as f:
            open(W, 'wb').write(f.read('BTC-ISMIR19-master/test/btc_model.pt'))
            open(WV, 'wb').write(f.read('BTC-ISMIR19-master/test/btc_model_large_voca.pt'))
    # Лише тензори й числа numpy — без виконання коду з файлу (weights_only)
    g = [(np._core.multiarray.scalar, 'numpy.core.multiarray.scalar'), np.dtype, type(np.dtype('float64'))]
    with torch.serialization.safe_globals(g):
        p = WV if voca else W
        return torch.load(p, map_location='cpu', weights_only=True) if zipfile.is_zipfile(p) else old_format(p)


def features(path):
    y, _ = librosa.load(path, sr=SR, mono=True)
    n = int(SR * INST); parts = []
    for a in range(0, len(y), n):   # як у BTC: CQT кусками по 10 с
        seg = y[a:a + n]
        if len(seg) < HOP: break
        parts.append(librosa.cqt(seg, sr=SR, n_bins=144, bins_per_octave=24, hop_length=HOP))
    return np.log(np.abs(np.concatenate(parts, 1)) + 1e-6), len(y) / SR


# Велика модель: клас = корінь × 14 якостей + 168 X + 169 N; зводимо до мажор / мінор (сумою ймовірностей)
QUAL_MINOR = [1, 0, 1, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 0]   # min maj dim aug min6 maj6 min7 minmaj7 maj7 7 dim7 hdim7 sus2 sus4


def to_majmin(lp):
    p = np.exp(lp); out = np.zeros((25, p.shape[1]))
    for r in range(12):
        for q in range(14): out[2 * r + QUAL_MINOR[q]] += p[r * 14 + q]
    out[24] = p[168] + p[169]
    return np.log(out + 1e-9)


def probs(path, voca=False, f=None, full=False):
    ck = weights(voca)
    m = BTC_model(config={**CFG, 'num_chords': 170 if voca else 25}); m.load_state_dict(ck['model']); m.eval()
    if f is None: f, _ = features(path)
    x = ((f.T - ck['mean']) / ck['std']).astype(np.float32)
    T = CFG['timestep']; pad = (-len(x)) % T
    x = np.pad(x, ((0, pad), (0, 0)))
    out = []
    with torch.no_grad():
        for i in range(0, len(x), T):
            h, _ = m.self_attn_layers(torch.from_numpy(x[None, i:i + T]))
            out.append(torch.log_softmax(m.output_layer.output_projection(h), -1)[0].numpy())
    lp = np.concatenate(out)[:len(f.T)].T
    if voca and not full: lp = to_majmin(lp)
    return lp, np.arange(lp.shape[1]) * STEP


if __name__ == '__main__':
    lp, t = probs(sys.argv[1])
    np.savez(sys.argv[2], lp=lp, t=t)
    best = lp.argmax(0)
    print('кадрів', lp.shape[1], 'без акорду', round(float((best == 24).mean()), 3))
