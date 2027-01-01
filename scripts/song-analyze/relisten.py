#   • голос звучить, а слів понад 6 с немає, — слова, які почули (упевнено), додаємо;
#   • відокремлена групка слів (≤ 14 с, довкола ≥ 5 с без слів), якої без підказки не чути, — вигадка: прибираємо.
# python relisten.py <vocals.wav> [модель] [мова] — виправляє words.json поруч (початковий — words0.json). Раз на запис.
import sys, os, re, json, time, shutil
import numpy as np, soundfile as sf, librosa
from faster_whisper import WhisperModel
import voxcheck

src = sys.argv[1]; d = os.path.dirname(src); wj, w0 = os.path.join(d, 'words.json'), os.path.join(d, 'words0.json')
model = sys.argv[2] if len(sys.argv) > 2 else 'medium'
lang = sys.argv[3] if len(sys.argv) > 3 else 'uk'
if os.path.exists(w0): sys.exit(0)   # уже слухали
t00 = time.time()
segs = json.load(open(wj)); words = sorted(w for s in segs for w in s['w'])
y, sr = sf.read(src, always_2d=True); y = librosa.resample(y.mean(axis=1).astype('float32'), orig_sr=sr, target_sr=16000); dur = len(y) / 16000
vox = voxcheck.segments(src)
share = lambda a, b: sum(max(0.0, min(b, f) - max(a, e)) for e, f in vox) / max(0.1, b - a)
M = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=int(os.environ.get('GRACE_THREADS', '4')))


def hear(a, b):
    a, b = max(0.0, a), min(dur, b)
    seg = y[int(a * 16000):int(b * 16000)]; seg = seg / (float(np.max(np.abs(seg))) + 1e-9) * 0.9
    ss, _ = M.transcribe(seg, language=lang, word_timestamps=True, vad_filter=False, beam_size=5, condition_on_previous_text=False)
    out = []
    for s in ss:
        if re.search(r'дякую|підписуйтесь|thanks for watching|subscribe|субтитр', s.text, re.I): continue
        ws = [w for w in (s.words or []) if w.word.strip()]
        if ws and sum(w.probability for w in ws) / len(ws) >= 0.55: out += [[round(a + w.start, 2), round(a + w.end, 2), w.word.strip()] for w in ws]
    return out


key = lambda w: re.sub(r'[^а-яіїєґa-z]', '', w.lower())
# 1. Вигадані групки
groups = []
for w in words:
    if groups and w[0] - groups[-1][-1][1] < 5: groups[-1].append(w)
    else: groups.append([w])
drop = []
for i, g in enumerate(groups):
    if not 0 < i < len(groups) - 1 or g[-1][1] - g[0][0] > 14: continue
    got = {key(w[2])[:4] for w in hear(g[0][0] - 2, g[-1][1] + 2)}
    if sum(key(w[2])[:4] in got for w in g) < 0.3 * len(g):
        drop += g; print(f'вигадка {g[0][0]:.1f}–{g[-1][1]:.1f}: {" ".join(w[2] for w in g)}')
words = [w for w in words if w not in drop]
add = []
for rnd in (11, 13, 9):   # вікно, на якому розпізнавання мовчить, зсунуте на пару секунд часто чує все — до трьох кіл
    ws = sorted(words + add); n0 = len(add)
    for e0, s1 in zip([0.0] + [min(w[1], w[0] + 3) for w in ws], [w[0] for w in ws] + [dur]):
        if s1 - e0 < 6 or share(e0, s1) < 0.5: continue
        n = max(1, round((s1 - e0) / rnd)); st = (s1 - e0) / n
        for k in range(n):
            a, b = e0 + k * st, e0 + (k + 1) * st
            for w in hear(a - 1.5, b + 1.5):
                c = (w[0] + min(w[1], w[0] + 1)) / 2
                if a <= c < b and e0 - 0.1 <= w[0] < s1 - 0.1 and not any(abs(w[0] - x[0]) < 0.4 for x in add): add.append(w)
    if rnd != 11 and len(add) == n0: break
if add: print('почули ще: ' + ' '.join(f'{w[2]}@{w[0]:.1f}' for w in sorted(add)))
shutil.copy(wj, w0)
if add or drop:
    out = []
    for w in sorted(words + add):
        if out and w[0] - out[-1]['e'] < 1.5 and len(out[-1]['w']) < 14: out[-1]['w'].append(w); out[-1]['e'] = w[1]
        else: out.append({'t': w[0], 'e': w[1], 'w': [w]})
    for s in out: s['text'] = ' '.join(w[2] for w in s['w'])
    json.dump(out, open(wj, 'w'), ensure_ascii=False)
print(f'друге прослуховування: +{len(add)} −{len(drop)} слів, {time.time() - t00:.0f} с')
