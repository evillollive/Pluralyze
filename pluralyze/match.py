"""Stage 2: place every camera clip on the reference clock.
The reference is the audio recorder. If a day has no recorder files, it is one camera (reference_camera,
default the first camera) and every other camera syncs to it. Any number of cameras.
Usage: python3 match.py <cache_dir>  -> placements.json
Steps: (1) full search of each camera clip against the reference audio, per recording session;
(2) per-camera clock offsets followed in file-number order (handles mid-day clock jumps);
(3) local +/-3 s waveform search around each clip's predicted spot;
(4) camera-to-camera matching for clips shot while the recorder wasn't rolling;
(5) fine refine at 8 kHz (GCC-PHAT, several windows) + drift check at the start and end of long takes;
(6) Picture correction: some cameras' own audio lags their picture (DJI MP4: 42.6 ms); set per camera in av_offset_seconds."""
import sys, os, re, json, numpy as np
from config import CFG, CAMS
import media
FR = 100.0; SR = 8000

def z(x):
    s = x.std(); return (x - x.mean())/s if s > 0 else x*0
def xcorr(a, b):
    n = 1 << int(np.ceil(np.log2(len(a)+len(b))))
    return np.fft.irfft(np.fft.rfft(b, n)*np.conj(np.fft.rfft(a, n)), n)[:len(b)]
def phat(a, b):
    n = 1 << int(np.ceil(np.log2(len(a)+len(b))))
    g = np.fft.rfft(b, n)*np.conj(np.fft.rfft(a, n)); return np.fft.irfft(g/(np.abs(g)+1e-9), n)
def num(r): return media.file_number(r['path'])
def order_key(clips):
    """Sort key for one camera's clips in recording order: card folder (folders ordered by their earliest
    clock), then clip number, then clock. Clip numbers restart on some cameras when the card changes."""
    first = {}
    for r in clips:
        d = os.path.dirname(r['path']); first[d] = min(first.get(d, r['clock']), r['clock'])
    rank = {d: i for i, d in enumerate(sorted(first, key=lambda d: (first[d], d)))}
    return lambda r: (rank[os.path.dirname(r['path'])], num(r), r['clock'], os.path.basename(r['path']))
def peakstats(cc, k, excl):
    m = np.ones_like(cc, bool); m[max(0,k-excl):k+excl] = False
    if not m.any(): return 0.0, 0.0
    return float(cc[k]/(cc[m].std()+1e-9)), float(cc[k]/(cc[m].max()+1e-9))

def build_track(refs, t0, t1):
    tr = np.zeros(int((t1-t0)*FR)+1, np.float32)
    for r in refs:
        i = int(round((r['start']-t0)*FR)); f = z(r['_f']); n = max(0, min(len(f), len(tr)-i))
        if i >= 0 and n: tr[i:i+n] = f[:n]
    return tr

def local_search(f, track, t0, centre, w=300):
    c = int(round((centre - t0)*FR)); lo = max(0, c-w); seg = track[lo:c+w+len(f)]
    if len(seg) < len(f)+10 or not seg.any(): return None
    cc = xcorr(f, seg)/len(f); cc = cc[:len(seg)-len(f)+1]
    k = int(np.argmax(cc)); sc, rt = peakstats(cc, k, 30)
    return (lo+k)/FR + t0, sc, rt

def fine_votes(r, refs, W=8.0, ML=int(0.04*SR), positions=None):
    a = r['_a'].astype(np.float32); votes = []
    for zr in refs:
        za = zr['_a'].astype(np.float32); zc = zr['start']
        ov0 = max(r['start'], zc); ov1 = min(r['start']+r['duration'], zc+zr['duration'])
        if ov1 - ov0 < 3: continue
        if positions == 'ends': starts = [ov0, max(ov0, ov1-W)]
        else:
            nwin = max(1, min(6, int((ov1-ov0)//W)))
            starts = [ov0 + j*(ov1-ov0-min(W,ov1-ov0))/max(1,nwin-1) for j in range(nwin)] if nwin > 1 else [ov0]
        for w0 in starts:
            L = min(W, ov1-w0); ca = a[int((w0-r['start'])*SR):int((w0-r['start']+L)*SR)]
            zs = int((w0-zc)*SR) - ML
            if zs < 0 or len(ca) < SR: continue
            zb = za[zs:zs+len(ca)+2*ML]
            if len(zb) < len(ca)+2*ML or np.abs(ca).max() < 1e-4: continue
            cc = phat(ca, zb)[:2*ML+1]; k = int(np.argmax(cc))
            votes.append(((k-ML)/SR, float(cc[k]), w0))
    return votes

def rescue(r, zooms):
    """Raw-audio GCC-PHAT within +/-3 s for a clock-placed clip sitting over a reference recording."""
    if r['method'] != 'clock' or r['duration'] < 3: return
    for zr in zooms:
        o0 = max(r['start'], zr['start']); o1 = min(r['start']+r['duration'], zr['start']+zr['duration'])
        if o1 - o0 < 0.5*r['duration']: continue
        a = r['_a'].astype(np.float32); za = zr['_a'].astype(np.float32)
        L = min(10, o1-o0-1); seg0 = o0 - r['start']; ca = a[int(seg0*SR):int((seg0+L)*SR)]
        zs = max(0, int((o0-zr['start']-3.0)*SR)); zb = za[zs:zs+len(ca)+6*SR]
        if len(ca) < SR or len(zb) < len(ca)+SR: return
        cc = phat(ca, zb)[:len(zb)-len(ca)+1]; k = int(np.argmax(cc))
        m = np.ones_like(cc, bool); m[max(0,k-80):k+80] = False
        rt = float(cc[k]/(cc[m].max()+1e-9)) if m.any() else 0
        if cc[k] > 0.06 and rt > 2.5:
            r['start'] += (zs+k)/SR - (o0-zr['start']); r['method'] = 'waveform'; r['rescued'] = round(float(cc[k]),3)
        return

def main(cache):
    inv = json.load(open(os.path.join(cache, 'inventory.json')))
    broken = [r for r in inv if 'error' in r]
    inv = [r for r in inv if 'error' not in r]
    for r in inv:
        d = np.load(r['cache']); r['_f'] = d['feat']; r['_a'] = d['audio']
    zooms = sorted([r for r in inv if r['kind']=='Z'], key=lambda r: r['clock'])
    ref_kind = 'Z'
    if not zooms:   # no recorder: sync every camera to one reference camera
        present = [k for k in CAMS if any(r['kind']==k for r in inv)]
        want = CFG.get('reference_camera')
        ref_kind = want if want in present else (present[0] if present else 'Z')
        zooms = sorted([r for r in inv if r['kind']==ref_kind], key=lambda r: r['clock'])
    cams = [r for r in inv if r['kind'] != 'Z' and r['kind'] != ref_kind]
    sync_cams = [k for k in CAMS if k != ref_kind]
    for r in zooms: r['start'] = r['clock']; r['method'] = 'reference'
    # recording sessions: reference files closer than 1 h belong together
    sessions = []
    for r in zooms:
        if sessions and r['clock'] - (sessions[-1][-1]['clock']+sessions[-1][-1]['duration']) < 3600: sessions[-1].append(r)
        else: sessions.append([r])
    tracks = []
    for ss in sessions:
        t0 = ss[0]['clock'] - 600; t1 = max(r['clock']+r['duration'] for r in ss) + 600
        tracks.append((t0, build_track(ss, t0, t1)))
    # (1) full search
    for r in cams:
        f = z(r['_f'])
        if len(f) < 300 or not tracks: continue
        best = None
        for t0, tr in tracks:
            if len(tr) < len(f): continue
            cc = xcorr(f, tr)/len(f); k = int(np.argmax(cc)); sc, rt = peakstats(cc, k, 100)
            if best is None or sc > best[1]: best = (t0 + k/FR, sc, rt)
        if best:
            r['coarse'], r['conf'], r['ratio'] = best; r['offset'] = r['coarse'] - r['clock']
    # (2) piecewise offsets per camera along file-number order
    summary = {}
    for cam in sync_cams:
        clips = [r for r in cams if r['kind']==cam]; clips.sort(key=order_key(clips))
        anchors = [i for i,r in enumerate(clips) if r.get('conf',0) > 8 and r.get('ratio',0) > 1.4]
        segs = []
        for i in anchors:
            o = clips[i]['offset']
            if segs and abs(segs[-1]['offset'] - o) < 3: segs[-1]['idx'].append(i); segs[-1]['offs'].append(o)
            else: segs.append(dict(offset=o, idx=[i], offs=[o]))
        segs = [dict(sg, offset=float(np.median(sg['offs']))) for sg in segs if len(sg['idx']) >= 2]
        for i, r in enumerate(clips):
            prev = [sg for sg in segs if min(sg['idx']) <= i]; nxt = [sg for sg in segs if max(sg['idx']) >= i]
            cand = ([prev[-1]['offset']] if prev else []) + ([nxt[0]['offset']] if nxt else [])
            r['pred_choices'] = cand if not (len(cand)==2 and abs(cand[0]-cand[1])<3) else cand[:1]
            # a confident match of its own also counts (record-run timecode, or a clock that is off on every clip)
            if r.get('conf',0) > 8 and r.get('ratio',0) > 1.4 and all(abs(r['offset']-c) >= 3 for c in r['pred_choices']):
                r['pred_choices'] = r['pred_choices'] + [r['offset']]
        summary[cam] = dict(n=len(clips), segments=[dict(offset=round(sg['offset'],2), files=[num(clips[min(sg['idx'])]), num(clips[max(sg['idx'])])], n=len(sg['idx'])) for sg in segs])
    # (3) local search against the reference
    for r in cams:
        choices = r.get('pred_choices', [])
        if not choices: r['start'] = None; r['method'] = 'unplaced'; continue
        f = z(r['_f']); best = None
        if len(f) >= 300:
            for po in choices:
                for t0, tr in tracks:
                    res = local_search(f, tr, t0, r['clock'] + po)
                    if res and (best is None or res[1] > best[1]): best = res + (po,)
        if best and best[1] > 6 and best[2] > 1.25:
            r['start'], r['local_conf'], r['local_ratio'] = best[0], best[1], best[2]; r['method'] = 'waveform'
        else:
            r['start'] = r['clock'] + choices[0]; r['method'] = 'clock'
            if best: r['local_conf'], r['local_ratio'] = best[1], best[2]
    # (3b) rescue clock-placed clips over a reference recording
    for r in cams: rescue(r, zooms)
    # (4) camera-to-camera for clock-placed clips (anchor = other camera's waveform/camera-synced clip)
    for _ in range(2):
        anchors = [r for r in cams if r['method'] in ('waveform', 'camera')] + (zooms if ref_kind != 'Z' else [])
        for r in [r for r in cams if r['method'] == 'clock' and len(r['_f']) >= 300]:
            other = [a for a in anchors if a['kind'] != r['kind'] and min(a['start']+a['duration'], r['start']+r['duration']+3) - max(a['start'], r['start']-3) > 3]
            if not other: continue
            t0 = min(a['start'] for a in other) - 10; t1 = max(a['start']+a['duration'] for a in other) + 10
            tr = build_track(other, t0, t1); res = local_search(z(r['_f']), tr, t0, r['start'])
            if res and res[1] > 6 and res[2] > 1.25:
                r['start'] = res[0]; r['method'] = 'camera'; r['cam_conf'] = res[1]; r['cam_ref'] = [os.path.basename(a['path']) for a in other]
    # (5) fine refine + drift
    for r in cams:
        if r['method'] not in ('waveform', 'camera'): continue
        refs = zooms if r['method'] == 'waveform' else [a for a in cams + (zooms if ref_kind != 'Z' else []) if a['kind'] != r['kind'] and a['method'] in ('waveform','camera','reference')]
        good = [v for v in fine_votes(r, refs) if v[1] > 0.06]
        if good:
            sh = np.array([v[0] for v in good]); wt = np.array([v[1] for v in good])
            o = np.argsort(sh); cw = np.cumsum(wt[o]); med = float(sh[o][np.searchsorted(cw, cw[-1]/2)])
            agree = int((np.abs(sh-med) < 0.005).sum())
            if agree >= 2 or (len(good) == 1 and wt.max() > 0.12): r['start'] += med; r['fine_shift'] = med
            else: r['fine_rejected'] = med
        if r['duration'] > 120 and r['method'] == 'waveform':
            ends = [v for v in fine_votes(r, refs, positions='ends') if v[1] > 0.06]
            if len(ends) >= 2:
                ends.sort(key=lambda v: v[2]); span = ends[-1][2] - ends[0][2]
                if span > 60:
                    r['drift_ms'] = round((ends[-1][0] - ends[0][0])*1000, 1)
    # (5b) order check: within a camera folder, file numbers only go up with time. Keep the most confident
    # set of placements that respects that order (weighted longest chain); anything else is re-placed by the
    # clock offset of its nearest kept neighbour and flagged.
    for cam in sync_cams:
        cl = [r for r in cams if r['kind']==cam and r.get('start') is not None]; cl.sort(key=order_key(cl))
        n = len(cl)
        if not n: continue
        wt = [ (r.get('local_conf') or r.get('cam_conf') or 10) if r['method'] in ('waveform','camera') else 1.0 for r in cl ]
        best = [0.0]*n; prev = [-1]*n
        for j in range(n):
            best[j] = wt[j]
            for i in range(j):
                if cl[j]['start'] >= cl[i]['start'] + cl[i]['duration'] - 0.5 and best[i] + wt[j] > best[j]:
                    best[j] = best[i] + wt[j]; prev[j] = i
        j = max(range(n), key=lambda k: best[k]); keep = set()
        while j >= 0: keep.add(j); j = prev[j]
        kept = sorted(keep)
        for i, r in enumerate(cl):
            if i in keep: continue
            left = max([k for k in kept if k < i], default=None); right = min([k for k in kept if k > i], default=None)
            ref = cl[left] if left is not None else cl[right]
            r['order_fixed_from'] = r['method']; r['method'] = 'clock'
            r['start'] = r['clock'] + (ref['start'] - ref['clock']); r['note'] = 'placement broke file order; re-placed by neighbour clock offset'
            rescue(r, zooms)
            if r['method'] == 'waveform':
                nb = [cl[k] for k in (left, right) if k is not None]
                if any(min(x['start']+x['duration'], r['start']+r['duration']) - max(x['start'], r['start']) > 0.5 for x in nb):
                    r['start'] = r['clock'] + (ref['start'] - ref['clock']); r['method'] = 'clock'; r.pop('rescued', None)
    # (6) picture start
    for r in cams + (zooms if ref_kind != 'Z' else []):
        av = float(CFG['av_offset_seconds'].get(r['kind'], 0.0))
        if r.get('start') is not None: r['start'] += av; r['av_correction'] = av
    for r in inv: r.pop('_f', None); r.pop('_a', None)
    items = cams + zooms
    for b in broken: b['method'] = 'unreadable'; b['start'] = None
    json.dump(dict(summary=summary, sessions=len(sessions), reference=ref_kind, items=items + broken), open(os.path.join(cache,'placements.json'),'w'), indent=1)
    import collections
    print(json.dumps(summary))
    print('sessions', len(sessions), collections.Counter((r['kind'], r.get('method')) for r in items + broken))
    dr = [(os.path.basename(r['path']), r['drift_ms']) for r in cams if abs(r.get('drift_ms',0)) > 33]
    print('drift > 1 frame over a take:', dr)

if __name__ == '__main__': main(sys.argv[1])
