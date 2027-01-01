""""""
import sys, os, glob, json, re, subprocess, numpy as np, librosa
D, lst = sys.argv[1], sys.argv[2]; sr = 22050; H = 256
SKIP = re.compile(r'click|клік|guide|cue|count|vocal|вокал|bgv|choir|lead|auto|playback|full', re.I)
PART = re.compile(r'playback\s*\((?=\s*(?:bass|бас|other|piano|keys|guitar|synth|strings|drums?)\b)', re.I)
rows = [l.split(' ', 2) for l in open(lst).read().strip().split('\n')]
os.makedirs(D + '/st', exist_ok=True)
mixd = None
for fid, dl, name in rows:
    if SKIP.search(PART.sub('(', name)): continue
    p = f'{D}/st/{fid}.mp3'
    # у хмарі (song-service.yml) треки вже лежать у теці пісні під своїми назвами (cloud.py fetch); на Mac — з Диска за id
    loc = os.path.join(os.environ.get('CHORDFIT_TRACKS', ''), os.path.basename(name.strip())) if os.environ.get('CHORDFIT_TRACKS') else ''
    if loc and os.path.exists(loc): p = loc
    else:
        for _ in range(3):   # Диск часом не віддає файл з першого разу (нічна робота 24.12: 2 пісні з 6 рахувались без треку)
            if os.path.exists(p) and os.path.getsize(p) > 0: break
            subprocess.run(['rclone', 'backend', 'copyid', 'grace:', fid, p], capture_output=True, timeout=900)
    if not os.path.exists(p): sys.exit(f'трек не завантажився: {name}')   # без нього звук інший — краще не рахувати зовсім
    y = librosa.load(p, sr=sr, mono=True)[0]
    s = int(round(int(dl) / 1000 * sr))   # час міксера = час файлу + delay
    y = y[-s:] if s < 0 else np.pad(y, (s, 0))
    mixd = y if mixd is None else (np.pad(mixd, (0, max(0, len(y) - len(mixd)))) + np.pad(y, (0, max(0, len(mixd) - len(y)))))
mix = mixd
C = librosa.feature.chroma_cqt(y=mix, sr=sr, hop_length=H)
on = librosa.onset.onset_strength(y=mix, sr=sr, hop_length=H)
N = ['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B']
T = []
for r in range(12):
    for q, iv in (('', (0, 4, 7)), ('m', (0, 3, 7))):
        v = np.zeros(12); v[[(r + i) % 12 for i in iv]] = 1; T.append((N[r] + q, v / np.linalg.norm(v)))
step = int(0.1 * sr / H); out = []
for k in range(0, C.shape[1] - step, step):
    c = C[:, k:k + step].mean(1); c /= np.linalg.norm(c) + 1e-9
    out.append((k * H / sr, max(T, key=lambda x: x[1] @ c)[0]))
segs = []; i = 0
while i < len(out):
    j = i
    while j < len(out) and out[j][1] == out[i][1]: j += 1
    if j - i >= 4 and (not segs or segs[-1][1] != out[i][1]):
        t = out[i][0]; a, b = int((t - 0.35) * sr / H), int((t + 0.35) * sr / H)
        p = max(0, a) + int(np.argmax(on[max(0, a):b])) if b > a else int(t * sr / H)
        segs.append([round(p * H / sr, 2), out[i][1]])
    i = j
json.dump(segs, open(D + '/segs.json', 'w')); print(len(segs), 'змін')
