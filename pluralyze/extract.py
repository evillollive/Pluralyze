"""Stage 1: inventory a day folder and extract sync features.
Usage: python3 extract.py <day_folder> <cache_dir>   (run from media_root)"""
import sys, os, re, json, subprocess, datetime as dt
import numpy as np
from config import CFG
from concurrent.futures import ProcessPoolExecutor
SR = 8000; HOP = 80  # feature rate 100 Hz

def probe(path):
    out = subprocess.run(['ffprobe','-v','error','-print_format','json','-show_format','-show_streams',path],capture_output=True,text=True).stdout
    return json.loads(out)

def clock_start(kind, path, info):
    name = os.path.basename(path)
    if kind in ('A','B'):
        m = re.search(r'DJI_(\d{14})_', name)
        return dt.datetime.strptime(m.group(1), '%Y%m%d%H%M%S').timestamp() if m else None
    tags = {k.lower():v for k,v in info.get('format',{}).get('tags',{}).items()}
    if 'date' in tags and 'time_reference' in tags:
        d = dt.datetime.strptime(tags['date'], '%Y-%m-%d').timestamp()
        return d + int(tags['time_reference'])/48000.0
    return None

def decode(path):
    raw = subprocess.run(['ffmpeg','-v','error','-i',path,'-map','0:a:0','-ac','1','-ar',str(SR),'-f','s16le','-'],capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32)/32768.0

def feature(x):
    # onset-style envelope: band log-energy, positive differences summed, 100 Hz
    n = len(x)//HOP
    if n < 4: return np.zeros(1, np.float32)
    frames = x[:n*HOP].reshape(n, HOP)
    win = 256
    pad = np.concatenate([x, np.zeros(win)])
    idx = np.arange(n)[:,None]*HOP + np.arange(win)[None,:]
    spec = np.abs(np.fft.rfft(pad[idx]*np.hanning(win), axis=1))**2
    edges = [2,6,12,24,48,96,128]  # bins (31 Hz each)
    bands = np.stack([spec[:,a:b].sum(1) for a,b in zip(edges[:-1],edges[1:])],1)
    le = np.log(bands+1e-9)
    on = np.maximum(np.diff(le, axis=0, prepend=le[:1]), 0).sum(1)
    k=min(50,len(on)); on = on - np.convolve(on, np.ones(k)/k, mode='same')  # remove slow trend
    return on.astype(np.float32)

def work(item):
    try:
        return _work(item)
    except Exception as e:
        rec = {'kind':item[0],'path':item[1],'error':repr(e)}
        base = item[1][:-4]
        for ext in ('.LRF','.WAV'):
            sib = base+ext
            if os.path.exists(sib):
                try:
                    d = probe(sib)['format'].get('duration'); rec['sibling_'+ext[1:]] = 'readable, %.1f s' % float(d) if d else 'unreadable'
                except Exception: rec['sibling_'+ext[1:]] = 'unreadable'
        return rec

def _work(item):
    kind, path, cache = item
    key = re.sub(r'[^A-Za-z0-9]+','_', path)[-120:]
    fpath = os.path.join(cache, key+'.npz')
    info = probe(path)
    rec = {'kind':kind,'path':path,'duration':float(info['format']['duration']),
           'clock':clock_start(kind,path,info),'cache':fpath,
           'channels':max([s.get('channels',0) for s in info['streams'] if s['codec_type']=='audio'] or [0])}
    for s in info['streams']:
        if s['codec_type']=='video' and s.get('width',0)>1280:
            rot = 0
            for sd in s.get('side_data_list', []) or []:
                if 'rotation' in sd: rot = int(sd['rotation'])
            if 'rotate' in s.get('tags', {}): rot = -int(s['tags']['rotate']) if not rot else rot
            rec.update(width=s['width'],height=s['height'],fps=s['r_frame_rate'],rotation=rot)
    if not os.path.exists(fpath):
        x = decode(rec['audio_src'] if 'audio_src' in rec else path)
        tmp = fpath[:-4] + '.tmp.npz'; np.savez_compressed(tmp, feat=feature(x), audio=(x*32767).astype(np.int16)); os.replace(tmp, fpath)
    return rec

def main(day, cache):
    os.makedirs(cache, exist_ok=True)
    items = []
    for kind, sub in CFG['cameras'].items():
        for root,_,files in os.walk(os.path.join(day,sub)):
            for f in sorted(files):
                if f.upper().endswith('.MP4') and not f.startswith('.'):
                    items.append((kind, os.path.join(root,f), cache))  # camera audio = MP4's own track (WAV is a duplicate, offset 42.6 ms)
    zroots = [os.path.join(day, a) for a in CFG['audio_folders']]
    seen=set()
    for zr in zroots:
        for root,_,files in os.walk(zr):
            for f in sorted(files):
                if f.upper().endswith('.WAV') and not f.startswith('.') and f not in seen:
                    seen.add(f); items.append(('Z', os.path.join(root,f), cache))
    with ProcessPoolExecutor(4) as ex:
        recs = list(ex.map(work, items))
    for r in recs:
        if r['kind'] in 'AB' and 'error' not in r:
            r['video'] = r['path']
    json.dump(recs, open(os.path.join(cache,'inventory.json'),'w'), indent=1)
    print('done', len(recs))

if __name__=='__main__': main(sys.argv[1], sys.argv[2])
