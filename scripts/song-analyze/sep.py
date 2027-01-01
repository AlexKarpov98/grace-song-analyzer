# Доріжки пісні: vocals, drums, bass, guitar, piano, other (44,1 кГц стерео WAV). python sep.py <source.wav> <тека>
#   htdemucs_6s (як було)                     вокал 7,2 / 5,5 · барабани 10,2 / 9,9 · бас 10,2 / 10,4 · гітара 0,8 / 1,6 · клавішні 0,0 / 0,1
#   BS-RoFormer + htdemucs_ft + 6s            вокал 8,6 / 6,9 · барабани 10,9 / 10,8 · бас 11,0 / 10,8 · гітара 0,4 / 1,6 · клавішні 0,0 / 0,2
#   BS-Roformer SW                            вокал 8,7 / 7,0 · барабани 12,0 / 12,4 · бас 12,5 / 13,3 · гітара 3,6 / 2,7 · клавішні 1,7 / 2,5
# Немає audio-separator (GitHub, GRACE_SEP=fast) — як раніше, одна модель htdemucs_6s.
import json, os, sys, time, shutil, fractions, importlib, subprocess, tempfile
import numpy as np, soundfile as sf

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
here = os.path.dirname(os.path.abspath(__file__))
md = os.environ.get('GRACE_MODELS', os.path.join(here, 'models'))
SR = 44100


def read(p):
    y, sr = sf.read(p, dtype='float32', always_2d=True)
    if sr != SR or y.shape[1] != 2:
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
        y = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()
    return y


def fit(y, n):
    return y[:n] if len(y) >= n else np.pad(y, ((0, n - len(y)), (0, 0)))


def write(name, y):
    sf.write(f'{out}/{name}.wav', y, SR, subtype='FLOAT')   # float — без обрізання піків (решта рахується відніманням)
    print(name, round(float(np.sqrt((y ** 2).mean())), 4))


def fast():
    import torch
    from safetensors.torch import load_file
    from demucs.apply import apply_model

    def load(d, name):
        j = json.load(open(f'{d}/{name}.json'))
        mod, cls = j['klass'].rsplit('.', 1)
        kw = json.loads(j['kwargs'])
        for k, v in kw.items():
            if isinstance(v, dict) and v.get('_type') == 'fraction': kw[k] = fractions.Fraction(v['numerator'], v['denominator'])
        m = getattr(importlib.import_module(mod), cls)(*json.loads(j['args']), **kw)
        m.load_state_dict(load_file(f'{d}/{name}.safetensors')); m.eval(); return m
    if not os.path.exists(f'{md}/6s/5c90dfd2.safetensors'):
        from huggingface_hub import hf_hub_download as dl
        for f in ['5c90dfd2.json', '5c90dfd2.safetensors']: dl('adefossez/HTDemucs-6s', f, local_dir=f'{md}/6s')
    m = load(f'{md}/6s', '5c90dfd2')
    x = torch.from_numpy(read(src).T.copy())
    ref = x.mean(0); x = (x - ref.mean()) / ref.std()
    torch.set_num_threads(4)
    with torch.no_grad(): y = apply_model(m, x[None], shifts=1, split=True, overlap=0.25, progress=False)[0]
    y = y * ref.std() + ref.mean()
    for s, w in zip(m.sources, y): write(s, w.T.numpy())


def best():
    from audio_separator.separator import Separator
    mdir = os.path.join(md, 'uvr'); os.makedirs(mdir, exist_ok=True)
    tmp = tempfile.mkdtemp(dir=out)
    mix = read(src); n = len(mix)
    sep = Separator(log_level=30, model_file_dir=mdir, output_dir=tmp, output_format='WAV', normalization_threshold=1.0, sample_rate=SR, use_soundfile=True)
    sep.load_model(model_filename='BS-Roformer-SW.ckpt')
    got = {}
    for f in sep.separate(src):
        stem = f.rsplit('(', 1)[-1].split(')')[0].lower() if '(' in f else ''
        got[stem] = fit(read(os.path.join(tmp, f)), n)
    rest = mix.copy()
    for k in ('vocals', 'drums', 'bass', 'guitar', 'piano'):
        write(k, got[k]); rest -= got[k]
    write('other', rest)
    shutil.rmtree(tmp, ignore_errors=True)


t0 = time.time()
mode = os.environ.get('GRACE_SEP', 'best')
try:
    if mode == 'fast': raise ImportError('GRACE_SEP=fast')
    import audio_separator  # noqa: F401
    best()
except ImportError as e:
    print('швидкий режим:', e)
    fast()
print('sec', round(time.time() - t0, 1))
