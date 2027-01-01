# Розпізнавання акордів: ознаки (хрома доріжок у долях) і декодування (шаблони + бас + тональність + Вітербі)
import json,numpy as np,librosa,soundfile as sf,os
NOTES=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B']
def feats(d):
    cache=f'{d}/feats.npz'
    if os.path.exists(cache): z=np.load(cache); return {k:z[k] for k in z.files}
    beats=np.array(json.load(open(f'{d}/beats.json'))['beats'])
    out={}
    for p,lo,oc in [('bass','C1',3),('guitar','C2',5),('piano','C2',5),('other','C2',5)]:
        y,sr=sf.read(f'{d}/{p}.wav',dtype='float32'); y=librosa.resample(y.mean(1),orig_sr=sr,target_sr=22050)
        c=librosa.feature.chroma_cqt(y=y,sr=22050,hop_length=1024,n_octaves=oc,fmin=librosa.note_to_hz(lo))
        e=librosa.feature.rms(y=y,hop_length=1024)[0]; n=min(c.shape[1],len(e)); c,e=c[:,:n],e[:n]   # rms буває на кадр коротший за хрому
        t=librosa.frames_to_time(np.arange(c.shape[1]),sr=22050,hop_length=1024)
        edges=np.concatenate([[0],beats,[t[-1]]])
        C=[];E=[]
        for a,b in zip(edges[:-1],edges[1:]):
            m=(t>=a)&(t<b)
            C.append((c[:,m]*e[m]).sum(1) if m.any() else np.zeros(12)); E.append(e[m].mean() if m.any() else 0)
        out[p]=np.array(C).T; out[p+'_e']=np.array(E)
    out['edges']=np.concatenate([[0],beats])
    np.savez(cache,**out); return out
def templates():
    names=[];T=[]
    for r in range(12):
        for q,iv in [('',[0,4,7]),('m',[0,3,7])]:
            v=np.zeros(12); v[[(r+i)%12 for i in iv]]=1
            names.append(NOTES[r]+q); T.append(v/np.linalg.norm(v))
    return names,np.array(T)
def key_of(C):
    maj=np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88]);mn=np.array([6.33,2.68,3.52,5.38,2.6,3.53,2.54,4.75,3.98,2.69,3.34,3.17])
    tot=C.sum(1)
    return max([(np.corrcoef(np.roll(maj,k),tot)[0,1],NOTES[k]) for k in range(12)]+[(np.corrcoef(np.roll(mn,k),tot)[0,1],NOTES[k]+'m') for k in range(12)])[1]
def decode(F,wb=1.0,wo=0.5,stay=0.8,kp=0.06,sharp=6.0,bass5=0.3):
    names,T=templates()
    H=F['guitar']+F['piano']+wo*F['other']+0.3*F['bass']
    Hn=H/(np.linalg.norm(H,axis=0)+1e-9)
    B=F['bass']; Bn=B/(B.sum(0)+1e-9)
    key=key_of(H)
    kr=NOTES.index(key.rstrip('m'))
    if key.endswith('m'): kr=(kr+3)%12
    dia={NOTES[kr],NOTES[(kr+2)%12]+'m',NOTES[(kr+4)%12]+'m',NOTES[(kr+5)%12],NOTES[(kr+7)%12],NOTES[(kr+9)%12]+'m'}
    prior=np.array([kp if n in dia else -kp for n in names])
    roots=np.array([NOTES.index(n.rstrip('m')) for n in names])
    bscore=np.array([Bn[r]+bass5*Bn[(r+7)%12] for r in roots])
    S=T@Hn + wb*bscore + prior[:,None]
    K=len(names);lp=np.log(np.full((K,K),(1-stay)/(K-1)));np.fill_diagonal(lp,np.log(stay))
    E=S*sharp
    dp=E[:,0].copy();bp=np.zeros(E.shape,int)
    for t in range(1,E.shape[1]):
        m=dp[:,None]+lp; bp[:,t]=m.argmax(0); dp=m.max(0)+E[:,t]
    path=[int(dp.argmax())]
    for t in range(E.shape[1]-1,0,-1): path.append(bp[path[-1],t])
    path=path[::-1]
    en=F['guitar_e']+F['piano_e']+F['other_e']+F['bass_e']
    seq=[]
    for i,p in enumerate(path):
        n=names[p] if en[i]>0.04*en.max() else ''
        if not seq or seq[-1][1]!=n: seq.append([round(float(F['edges'][i]),2),n])
    return key,seq


def grid(beats, sub, end):
    """"""
    g = []
    for a, b in zip(beats[:-1], beats[1:]):
        g += [a + (b - a) * i / sub for i in range(sub)]
    g.append(beats[-1])
    return np.array([0.0] + [x for x in g if x > 0] + [end])


def decode_btc(F, beats, btc, sub=4, wour=1.0, wb=2.0, stay=0.5, kp=0.25, nthr=0.5):
    """"""
    names, T = templates()
    lp, ft, step = btc
    end = float(ft[-1] + step)
    g = grid(beats, sub, end); K = len(g) - 1
    idx = np.searchsorted(g, ft + step / 2, side='right') - 1
    Sb = np.full((25, K), np.log(1 / 25))
    for k in range(K):
        m = idx == k
        if m.any(): Sb[:, k] = lp[:, m].mean(1)
    H = F['guitar'] + F['piano'] + 0.5 * F['other'] + 0.3 * F['bass']
    Hn = H / (np.linalg.norm(H, axis=0) + 1e-9)
    Bn = F['bass'] / (F['bass'].sum(0) + 1e-9)
    roots = np.array([NOTES.index(n.rstrip('m')) for n in names])
    ours = wour * (T @ Hn) + wb * Bn[roots]
    bi = np.clip(np.searchsorted(F['edges'], g[:-1] + 1e-6, side='right') - 1, 0, ours.shape[1] - 1)
    S = Sb[:24] + ours[:, bi]
    # Тональність за часом акордів: I ii iii IV V vi трохи ймовірніші (C#m у B мажорі, а не C#)
    pr = np.exp(Sb[:24]).sum(1); best = None
    for r in range(12):
        dia = [2 * r, 2 * ((r + 2) % 12) + 1, 2 * ((r + 4) % 12) + 1, 2 * ((r + 5) % 12), 2 * ((r + 7) % 12), 2 * ((r + 9) % 12) + 1]
        if best is None or pr[dia].sum() > best[0]: best = (pr[dia].sum(), dia)
    prior = np.full(24, -kp); prior[best[1]] = kp
    S = S + prior[:, None]
    lpT = np.log(np.full((24, 24), (1 - stay) / 23)); np.fill_diagonal(lpT, np.log(stay))
    dp = S[:, 0].copy(); bp = np.zeros(S.shape, int)
    for t in range(1, K):
        mm = dp[:, None] + lpT; bp[:, t] = mm.argmax(0); dp = mm.max(0) + S[:, t]
    path = [int(dp.argmax())]
    for t in range(K - 1, 0, -1): path.append(bp[path[-1], t])
    path = path[::-1]
    none = np.exp(Sb[24])
    seq = []
    for k, p in enumerate(path):
        n = '' if none[k] > nthr else names[p]
        if not seq or seq[-1][1] != n: seq.append([round(float(g[k]), 2), n])
    return seq
