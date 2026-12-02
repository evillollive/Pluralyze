"""Independent check: wherever two different cameras overlap on the timeline, correlate their own audio
directly (no recorder involved). If the recorder-based placements are right, the residual error should be ~0.
Usage: verify.py <cache_dir>"""
import sys, os, json, numpy as np
SR=8000
def phat(a,b):
    n=1<<int(np.ceil(np.log2(len(a)+len(b)))); g=np.fft.rfft(b,n)*np.conj(np.fft.rfft(a,n)); return np.fft.irfft(g/(np.abs(g)+1e-9),n)
P=json.load(open(os.path.join(sys.argv[1],'placements.json')))
C=[r for r in P['items'] if r['kind']!='Z' and r.get('start') is not None]
short=lambda r: r['kind']+':'+os.path.splitext(os.path.basename(r['path']))[0][-12:]
rows=[]
for i,a in enumerate(C):
  for b in C[i+1:]:
    if a['kind']==b['kind']: continue
    o0=max(a['start'],b['start']); o1=min(a['start']+a['duration'],b['start']+b['duration'])
    if o1-o0<5: continue
    L=min(o1-o0,20); xa=np.load(a['cache'])['audio'].astype(np.float32); xb=np.load(b['cache'])['audio'].astype(np.float32)
    sa=xa[int((o0-a['start'])*SR):int((o0-a['start']+L)*SR)]
    bs=int((o0-b['start']-1.0)*SR); pre=min(bs,0); sb=xb[max(0,bs):max(0,bs)+len(sa)+2*SR]
    if len(sb)<len(sa)+SR: continue
    cc=phat(sa,sb)[:2*SR+1]; k=int(np.argmax(cc)); resid=(max(0,bs)+k)/SR-(o0-b['start'])
    rows.append((short(a),a['method'],short(b),b['method'],round(resid*1000,1),round(float(cc[k]),3)))
for r in rows: print(r)
ok=[r for r in rows if r[5]>0.05]
res=np.array([r[4] for r in ok]); print('pairs',len(rows),'strong',len(ok))
if len(res): print('residual ms: median',np.median(res),'max abs',np.abs(res).max(),'within 1 frame (33ms):',int((np.abs(res)<33.4).sum()))
