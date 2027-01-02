# Слова вокалу з часом кожного слова (faster-whisper). python words.py <vocals.wav> [модель] [мова]
# Доріжка вокалу після розділення чиста, тож фрази нарізаємо самі за гучністю (≤ 25 с) і розпізнаємо кожну окремо:
import sys, json, time, os, re, subprocess
import numpy as np
from faster_whisper import WhisperModel

src = sys.argv[1]
model = sys.argv[2] if len(sys.argv) > 2 else 'small'
lang = sys.argv[3] if len(sys.argv) > 3 else None
SR = 16000
aud = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                                   capture_output=True).stdout, dtype=np.float32)

pf = os.environ.get('GRACE_PROMPT', '')
prompt = re.sub(r'\[[^\]]*\]|\|', ' ', open(pf).read()) if pf and os.path.exists(pf) else None
if prompt:
    prompt = ' '.join(prompt.split())[:600]


def phrases(a, hop=0.05, gap=0.7, pad=0.25, maxlen=25.0):
    """Ділянки з голосом: гучність вище порогу (від гучності самого вокалу), паузи коротші за gap — разом; довгі — різати в найтихшому місці."""
    h = int(hop * SR)
    rms = np.sqrt(np.convolve(a ** 2, np.ones(h) / h, mode='same')[::h] + 1e-12)
    thr = max(0.004, np.percentile(rms, 95) * 0.12)
    on = rms > thr
    regs, s = [], None
    for i, v in enumerate(on):
        if v and s is None: s = i
        if not v and s is not None: regs.append([s, i]); s = None
    if s is not None: regs.append([s, len(on)])
    merged = []
    for r in regs:
        if merged and (r[0] - merged[-1][1]) * hop < gap: merged[-1][1] = r[1]
        else: merged.append(r)
    out = []
    for a0, b0 in merged:
        t0, t1 = max(0, a0 * hop - pad), min(len(a) / SR, b0 * hop + pad)
        if t1 - t0 < 0.4: continue
        while t1 - t0 > maxlen:   # задовга фраза — різати в найтихшому місці між 12 і 25 с
            i0, i1 = int((t0 + 12) / hop), int((t0 + maxlen) / hop)
            cut = (i0 + int(np.argmin(rms[i0:i1]))) * hop
            out.append((t0, cut)); t0 = cut
        out.append((t0, t1))
    return out


m = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=int(os.environ.get('GRACE_THREADS', '4')))
t = time.time()
out, langs = [], []
for t0, t1 in phrases(aud):
    seg = aud[int(t0 * SR):int(t1 * SR)]
    segs, info = m.transcribe(seg, language=lang, word_timestamps=True, vad_filter=False, beam_size=5,
                              initial_prompt=prompt, condition_on_previous_text=False)
    langs.append(info.language)
    for s in segs:
        ws = [[round(t0 + w.start, 2), round(t0 + w.end, 2), w.word.strip()] for w in (s.words or []) if w.word.strip()]
        if not ws or re.search(r'дякуємо за|підписуйтесь|thanks for watching|subscribe', s.text, re.I): continue
        if sum(w.probability for w in s.words) / len(s.words) < 0.25: continue
        out.append({'t': ws[0][0], 'e': ws[-1][1], 'text': s.text.strip(), 'w': ws})
        print(f"{ws[0][0]:6.1f} {s.text.strip()}")
lang_out = max(set(langs), key=langs.count) if langs else ''
print('lang', lang_out, 'sec', round(time.time() - t))
json.dump(out, open(os.path.join(os.path.dirname(src), os.environ.get('GRACE_WORDS_OUT') or 'words.json'), 'w'), ensure_ascii=False)
