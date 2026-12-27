import sys,numpy as np,json
from beat_this.inference import File2Beats
f=File2Beats(checkpoint_path="final0",device="cpu",dbn=False)
b,d=f(sys.argv[1])
print(len(b),len(d),'bpm',round(60/np.median(np.diff(b)),1))
json.dump({'beats':[float(x) for x in b],'downbeats':[float(x) for x in d]},open(sys.argv[2],'w'))
