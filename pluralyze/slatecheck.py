"""Slate check: find the loudest sharp transient (clap) in the reference audio (the recorder, or the reference
camera on a day with no recorder) near the start of each waveform-synced camera clip, then cut a 7-frame strip of that camera around the predicted clap frame
(middle frame = where the clap should land). Usage: slatecheck.py <cache> <outdir> [n]"""
import sys, os, json, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
SR=8000; FPS=30000/1001
cache, out = sys.argv[1], sys.argv[2]; N = int(sys.argv[3]) if len(sys.argv)>3 else 8
os.makedirs(out, exist_ok=True)
P=json.load(open(os.path.join(cache,'placements.json')))
Z=[r for r in P['items'] if r.get('method')=='reference']   # recorder files, or the reference camera's clips
cams=[r for r in P['items'] if r['kind'] != 'Z' and r.get('method')=='waveform']
rows=[]
for r in cams:
    for z in Z:
        o0=max(r['start'],z['start']); o1=min(r['start']+r['duration'],z['start']+z['duration'])
        if o1-o0<5: continue
        a=np.load(z['cache'])['audio'].astype(np.float32)
        s=int((o0-z['start'])*SR); e=int((min(o1, o0+20)-z['start'])*SR)
        seg=a[s:e]
        if len(seg)<SR: continue
        env=np.abs(seg); hop=80; n=len(env)//hop; fr=env[:n*hop].reshape(n,hop).max(1)
        rise=fr[2:]-np.maximum(fr[:-2],1)
        k=int(np.argmax(rise))+2; peak=fr[k]; floor=np.median(fr)+1
        rows.append(dict(cam=r, z=z, t=o0+ (k*hop + int(np.argmax(env[k*hop:(k+1)*hop])))/SR, sharp=float(peak/floor)))
        break
rows.sort(key=lambda x:-x['sharp'])
picked=rows[:N]
for i,x in enumerate(picked):
    r=x['cam']; tc=x['t']-r['start']
    a_, b_ = (r.get('fps') or '30000/1001').split('/'); fps = int(a_)/int(b_) if int(b_) else FPS   # the clip's own frame rate
    f=int(round(tc*fps))
    src=media.sibling(r['path'], '.LRF') or r['path']
    name=f"{i+1:02d}_{r['kind']}_{os.path.splitext(os.path.basename(r['path']))[0][-12:]}_f{f}.jpg"
    vf=f"select='between(n\\,{f-3}\\,{f+3})',scale=320:-1,drawtext=text='%{{eif\\:n+{f-3}\\:d}}':x=5:y=5:fontsize=20:fontcolor=yellow:box=1:boxcolor=black,tile=7x1"
    subprocess.run(['ffmpeg','-v','error','-y','-i',src,'-an','-vf',vf,'-frames:v','1','-vsync','0',os.path.join(out,name)])
    print(name, 'clap at cam t=%.3f s'%tc, 'sharpness %.0f'%x['sharp'], 'reference', os.path.basename(x['z']['path']))
