# Синтетичний запис з відомих акордів пісні: клавішні (акорд), бас (корінь), барабани — для перевірки розпізнавання акордів
import sys,json,numpy as np,soundfile as sf,os
c=json.load(open(sys.argv[1])); out=sys.argv[2]; bpm=float(sys.argv[3]); os.makedirs(out,exist_ok=True)
sr=44100; dur=c[-1][0]+4; n=int(dur*sr); keys=np.zeros(n); bass=np.zeros(n); drums=np.zeros(n)
NOTE={'C':0,'C#':1,'Db':1,'D':2,'D#':3,'Eb':3,'E':4,'F':5,'F#':6,'Gb':6,'G':7,'G#':8,'Ab':8,'A':9,'A#':10,'Bb':10,'B':11}
import re
def parse(ch):
    m=re.match(r'^([A-G][#b]?)(m(?!aj))?(.*?)(/([A-G][#b]?))?$',ch)
    r=NOTE[m.group(1)]; mi=bool(m.group(2)); ext=m.group(3) or ''
    iv=[0,3 if mi else 4,7]
    if 'sus4' in ext or ext=='sus': iv=[0,5,7]
    if 'sus2' in ext: iv=[0,2,7]
    if '7' in ext and 'maj' not in ext: iv.append(10)
    if 'maj7' in ext: iv.append(11)
    if 'add9' in ext or ext=='2': iv.append(14)
    b=NOTE[m.group(5)] if m.group(5) else r
    return r,iv,b
def tone(f,L,harm=4):
    t=np.arange(L)/sr; env=np.minimum(1,t*30)*np.exp(-t*0.6)
    return sum(np.sin(2*np.pi*f*k*t)/k**1.3 for k in range(1,harm+1))*env
for i,(t,ch) in enumerate(c):
    t1=c[i+1][0] if i+1<len(c) else dur
    if not ch: continue
    a,b=int(t*sr),int(t1*sr); L=b-a
    r,iv,bn=parse(ch)
    for x in iv: keys[a:b]+=0.12*tone(440*2**((r+x-9)/12+(-1 if r+x>=7 else 0)),L)
    bass[a:b]+=0.3*tone(55*2**(((bn-9)%12)/12),L,3)
beat=60/bpm
for k in range(int(dur/beat)):
    a=int(k*beat*sr); L=int(0.12*sr)
    if a+L>=n: break
    tt=np.arange(L)/sr
    if k%2==0: drums[a:a+L]+=0.5*np.sin(2*np.pi*60*tt*np.exp(-tt*20))*np.exp(-tt*25)
    else: drums[a:a+L]+=0.25*np.random.randn(L)*np.exp(-tt*30)
mix=keys+bass+drums; mix/=np.abs(mix).max()*1.1
sf.write(out+'/mix.wav',np.stack([mix,mix],1),sr)
