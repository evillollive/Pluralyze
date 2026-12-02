"""Slate sheets: for every placed camera clip, grab the frame ~0.5 s before the clap (or 1.5 s in if no clap
is found) from the LRF proxy, and tile them 3x4 with index numbers for reading scene/take.
Usage: slates.py <cache> <outdir>  -> sheet_XX.jpg + slate_index.json"""
import sys, os, json, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media
SR=8000; FPS=30000/1001
cache, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
P=json.load(open(os.path.join(cache,'placements.json')))
Z=[r for r in P['items'] if r.get('method')=='reference']   # recorder files, or the reference camera's clips
cams=sorted([r for r in P['items'] if r['kind'] != 'Z' and r.get('start') is not None], key=lambda r: (r['start'], r['kind']))
idx=[]
for i,r in enumerate(cams):
    t=None
    for zr in Z:
        o0=max(r['start'],zr['start']); o1=min(r['start']+r['duration'],zr['start']+zr['duration'])
        if o1-o0<3 or o0-r['start']>20: continue
        a=np.load(zr['cache'])['audio'].astype(np.float32); s=int((o0-zr['start'])*SR); e=int((min(o1,o0+20)-zr['start'])*SR)
        env=np.abs(a[s:e]); n=len(env)//80
        if n<10: continue
        fr=env[:n*80].reshape(n,80).max(1); rise=fr[2:]-np.maximum(fr[:-2],1); k=int(np.argmax(rise))+2
        if fr[k] > 8*(np.median(fr)+1): t=o0+k*0.01-r['start']
        break
    grab = max(0.0, t-0.5) if t is not None else min(1.5, r['duration']/2)
    src = media.sibling(r['path'], '.LRF') or r['path']
    jpg=os.path.join(out, f'_f{i:04d}.jpg')
    if t is None: idx.append(dict(n=i+1, file=os.path.basename(r['path']), cam=r['kind'], clap=False, grab=0)); continue
    subprocess.run(['ffmpeg','-v','error','-y','-ss',f'{grab:.3f}','-i',src,'-frames:v','1','-vf','scale=560:-2',jpg])
    idx.append(dict(n=i+1, file=os.path.basename(r['path']), cam=r['kind'], clap=os.path.exists(jpg), grab=round(grab,2)))
# one image per take: keep clips with a detected clap; if two overlapping clips both have one, keep the first
keep=[]
for x, r in zip(idx, cams):
    if not x['clap']: continue
    if keep and keep[-1][1]['start'] + keep[-1][1]['duration'] > r['start'] + 1: continue
    keep.append((x, r))
for k, (x, r) in enumerate(keep):
    x['sheet_no'] = k+1
    os.replace(os.path.join(out, f"_f{x['n']-1:04d}.jpg"), os.path.join(out, f'_k{k:04d}.jpg'))
    subprocess.run(['ffmpeg','-v','error','-y','-i',os.path.join(out, f'_k{k:04d}.jpg'),'-vf',f"drawbox=x=0:y=0:w=110:h=48:color=black:t=fill,drawtext=text='{k+1}':x=8:y=8:fontsize=34:fontcolor=yellow",os.path.join(out, f'k{k:04d}.jpg')])
json.dump(idx, open(os.path.join(out,'slate_index.json'),'w'), indent=1)
frames=[os.path.join(out,f'k{k:04d}.jpg') for k in range(len(keep))]
for s in range(0, len(frames), 12):
    chunk=[f for f in frames[s:s+12] if os.path.exists(f)]
    args=[]; [args.extend(['-i',f]) for f in chunk]
    lay='|'.join(f'{(j%3)}*560_{(j//3)}*316' for j in range(len(chunk)))  # placeholder, replaced below
    inputs=''.join(f'[{j}:v]scale=560:316:force_original_aspect_ratio=decrease,pad=560:316:(ow-iw)/2:(oh-ih)/2[v{j}];' for j in range(len(chunk)))
    layout='|'.join(f'{(j%3)*560}_{(j//3)*316}' for j in range(len(chunk)))
    fc=inputs+''.join(f'[v{j}]' for j in range(len(chunk)))+f'xstack=inputs={len(chunk)}:layout={layout}:fill=black'
    if len(chunk)==1: fc=inputs+'[v0]copy'
    subprocess.run(['ffmpeg','-v','error','-y']+args+['-filter_complex',fc,'-frames:v','1','-q:v','3',os.path.join(out,f'sheet_{s//12+1:02d}.jpg')])
print(len(cams),'clips,', len(frames),'takes with a clap,', (len(frames)+11)//12,'sheets')
