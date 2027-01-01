# Акорди й тональність. python chords.py <тека аналізу> (там source.wav, beats.json і доріжки)
# (85,8% часу на 6 піснях з розміткою Chordify; старий спосіб — 69%). Немає BTC чи GRACE_CHORDS=old — як раніше (хрома + бас + Вітербі в долях).
import sys, json, os, numpy as np
from chordlib import feats, decode, decode_btc, key_of
d = sys.argv[1]
F = feats(d)
key, seq = decode(F, wb=5, wo=0.5, stay=0.6, kp=0.06, bass5=0)
how = 'old'
if os.environ.get('GRACE_CHORDS') != 'old':
    try:
        import btcchords as bc
        f, _ = bc.features(os.path.join(d, 'source.wav'))
        a, t = bc.probs(None, f=f); b, _ = bc.probs(None, voca=True, f=f)
        n = min(a.shape[1], b.shape[1])
        lp = np.log((np.exp(a[:, :n]) + np.exp(b[:, :n])) / 2 + 1e-9)
        beats = np.array(json.load(open(os.path.join(d, 'beats.json')))['beats'])
        seq = decode_btc(F, beats, (lp, t[:n], bc.STEP)); how = 'btc'
    except Exception as e:
        print('BTC не вдалося:', str(e)[:200], '— старий спосіб')
print('key', key, 'changes', len(seq), how)
json.dump({'key': key, 'c': seq}, open(f'{d}/chords.json', 'w'))
