#!/usr/bin/env python3
""""""
import json, os, subprocess, sys
import numpy as np, librosa, soundfile as sf

SR = 44100
src, adir, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
NOTES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
NAME = {'Db': 'C#', 'D#': 'Eb', 'Gb': 'F#', 'G#': 'Ab', 'A#': 'Bb'}


def load(p):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def chord_pcs(name):
    """"""
    if not name: return None, None
    r = name[:2] if len(name) > 1 and name[1] in '#b' else name[:1]
    r = NAME.get(r, r)
    if r not in NOTES: return None, None
    root = NOTES.index(r); minor = name[len(r):].startswith('m') and not name[len(r):].startswith('maj')
    return {root, (root + (3 if minor else 4)) % 12, (root + 7) % 12}, root


y = load(src)
hop = 256
f0, voiced, _ = librosa.pyin(y, fmin=70, fmax=700, sr=SR, hop_length=hop, frame_length=2048)
midi = librosa.hz_to_midi(np.where(voiced, f0, np.nan))
t = librosa.frames_to_time(np.arange(len(midi)), sr=SR, hop_length=hop)
# Ноти: згладжена висота, округлена; однакова нота підряд ≥ 0,12 с
m = np.round(np.nan_to_num(np.convolve(np.nan_to_num(midi, nan=0), np.ones(5) / 5, 'same'), nan=0))
m[~voiced] = 0
notes, i = [], 0
while i < len(m):
    j = i
    while j + 1 < len(m) and m[j + 1] == m[i]: j += 1
    if m[i] > 0 and t[j] - t[i] >= 0.12: notes.append((float(t[i]), float(t[j]) + hop / SR, int(m[i])))
    i = j + 1
chords = json.load(open(os.path.join(adir, 'chords.json')))
cseq = chords['c']
key = chords.get('key', '')
at = lambda x: next((c for s, c in reversed(cseq) if s <= x + 0.05), '')
print('нот мелодії:', len(notes), '· тональність', key, flush=True)

parts = {'вище': [], 'нижче': [], 'бас': []}
prev = {'вище': None, 'нижче': None}
for a, b, n in notes:
    pcs, root = chord_pcs(at((a + b) / 2))
    if pcs is None: continue
    up = [n + k for k in range(2, 10) if (n + k) % 12 in pcs]
    dn = [n - k for k in range(2, 10) if (n - k) % 12 in pcs]
    # Плавно: з кількох варіантів — найближчий до попередньої ноти цього голосу
    pick = lambda opts, p: min(opts, key=lambda x: (abs(x - p) if p else 0) + 0.3 * abs(x - n)) if opts else None
    hu, hd = pick(up[:2], prev['вище']), pick(dn[:2], prev['нижче'])
    if hu: parts['вище'].append((a, b, hu)); prev['вище'] = hu
    if hd: parts['нижче'].append((a, b, hd)); prev['нижче'] = hd
    bass = 36 + root
    while bass > n - 12: bass -= 12
    parts['бас'].append((a, b, bass))


def synth(seq, n_samples):
    """Чистий звук: м'який тон (основний + 2 обертони), атака й затухання."""
    o = np.zeros(n_samples, np.float32)
    for a, b, k in seq:
        i0, i1 = int(a * SR), min(n_samples, int(b * SR))
        if i1 <= i0: continue
        tt = np.arange(i1 - i0) / SR; f = librosa.midi_to_hz(k)
        w = np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt) + 0.1 * np.sin(6 * np.pi * f * tt)
        env = np.minimum(1, tt / 0.03) * np.minimum(1, (tt[::-1]) / 0.08)
        o[i0:i1] += 0.18 * w * env
    return o


def voice(seq, base):
    """Голосом: кожен відрізок мелодії перебудовано на інтервал (rubberband, формант збережено), з перехресними переходами."""
    import pyrubberband as prb
    o = np.zeros(len(base), np.float32); fade = int(0.02 * SR)
    mel = {round(a, 3): n for a, b, n in notes}
    for a, b, k in seq:
        n = mel.get(round(a, 3))
        if n is None: continue
        i0, i1 = max(0, int(a * SR) - fade), min(len(base), int(b * SR) + fade)
        seg = base[i0:i1]
        if len(seg) < 4 * fade: continue
        sh = prb.pitch_shift(seg, SR, n_steps=k - n, rbargs={'--formant': ''})[:len(seg)]
        win = np.ones(len(sh)); win[:fade] = np.linspace(0, 1, fade); win[-fade:] = np.linspace(1, 0, fade)
        o[i0:i0 + len(sh)] += sh * win
    return o


files = {}
for name, seq in parts.items():
    s = synth(seq, len(y)); p = os.path.join(out, f'тоном — {name}.wav'); sf.write(p, s, SR); files[f'тоном — {name}'] = s
for name in ('вище', 'нижче'):
    v = voice(parts[name], y); p = os.path.join(out, f'голосом — {name}.wav'); sf.write(p, v, SR); files[f'голосом — {name}'] = v
    print('голос', name, 'готово', flush=True)
choir = y + 0.8 * files['голосом — вище'] + 0.8 * files['голосом — нижче'] + 0.5 * files['тоном — бас']
choir = choir / max(1e-6, float(np.abs(choir).max())) * 0.9
sf.write(os.path.join(out, 'хор разом.wav'), choir, SR)
for f in os.listdir(out):
    if f.endswith('.wav'):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(out, f), '-b:a', '192k', os.path.join(out, f[:-4] + '.mp3')], check=True)
        os.remove(os.path.join(out, f))
print('готово:', sorted(os.listdir(out)))
