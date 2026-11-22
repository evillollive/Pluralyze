"""Stage 3: write a stacked FCP7 XML (Premiere) + CSV report for one day folder.
Usage: python3 dayxml.py <cache_dir> <day_name> <out_dir>
Tracks: V1 Camera A, V2 Camera B (extra V tracks only if a camera overlaps itself),
A1 Zoom, A2 Camera A audio, A3/A4 Camera B audio (per channel count). Gaps over 5 s between setups are collapsed."""
import sys, os, json, csv, math, urllib.parse, datetime as dt
from config import CFG
from xml.sax.saxutils import escape
FPS = 30000/1001; TB = 30; NTSC = 'TRUE'; GAP = 5.0
cache, day, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
root = CFG['volume_root']
P = json.load(open(os.path.join(cache, 'placements.json')))
LAB = json.load(open(os.path.join(cache, 'labels.json'))) if os.path.exists(os.path.join(cache, 'labels.json')) else {}
CAMNAME = {k: v.replace(' ', '') for k, v in CFG['clip_names'].items()}
def label(r):
    l = LAB.get(os.path.basename(r['path']))
    if not l: return None
    return f"{l['scene']}_T{l['take']}_{CAMNAME[r['kind']]}" + ('?' if l.get('unsure') else '')
def clipname(r):
    return label(r) or os.path.basename(r['path'])
items = [r for r in P['items'] if r.get('start') is not None and r.get('duration', 0) > 0.05]
skipped = [r for r in P['items'] if r not in items]
# collapse dead time: cluster by overlap
items.sort(key=lambda r: r['start'])
clusters = []; cur_end = None
for r in items:
    if clusters and r['start'] <= cur_end + GAP: clusters[-1].append(r); cur_end = max(cur_end, r['start']+r['duration'])
    else: clusters.append([r]); cur_end = r['start']+r['duration']
t = 0.0
for c in clusters:
    c0 = min(r['start'] for r in c)
    for r in c: r['tl'] = t + (r['start'] - c0)
    t = max(r['tl']+r['duration'] for r in c) + GAP
fr = lambda s: int(round(s*FPS))
def url(p):
    rel = os.path.relpath(p, CFG['media_root']) if p.startswith('/') else p
    return 'file://localhost' + urllib.parse.quote(root + '/' + rel)
# assign tracks; bump to an extra track if a source overlaps itself
def lanes(kind):
    ls = []
    for r in sorted([r for r in items if r['kind']==kind], key=lambda r: r['tl']):
        s, e = fr(r['tl']), fr(r['tl']) + max(1, int(r['duration']*FPS))
        r['f0'], r['f1'] = s, e
        for i, end in enumerate(ls):
            if s >= end: ls[i] = e; r['lane'] = i; break
        else: ls.append(e); r['lane'] = len(ls)-1
    return len(ls)
nA, nB, nZ = lanes('A'), lanes('B'), lanes('Z')
ch = lambda r: max(1, int(r.get('channels') or 1))
fid = {}
def file_el(r):
    p = r['path']
    if p in fid: return f'<file id="{fid[p]}"/>'
    fid[p] = f'file-{len(fid)+1}'
    name = escape(os.path.basename(p)); n = int(r['duration']*FPS)
    vid = '' if not r['path'].upper().endswith('.MP4') else f'<video><samplecharacteristics><rate><timebase>{TB}</timebase><ntsc>{NTSC}</ntsc></rate><width>{r.get("width",3840)}</width><height>{r.get("height",2160)}</height></samplecharacteristics></video>'
    num_, den_ = (r.get('fps') or '30000/1001').split('/'); frate = int(num_)/int(den_)
    ftb = int(round(frate)); fnt = 'TRUE' if abs(frate - round(frate)) > 0.001 else 'FALSE'
    if not p.upper().endswith('.MP4'): ftb, fnt = TB, NTSC
    n = int(r['duration']*(frate if p.upper().endswith('.MP4') else FPS))
    return (f'<file id="{fid[p]}"><name>{name}</name><pathurl>{escape(url(p))}</pathurl>'
            f'<rate><timebase>{ftb}</timebase><ntsc>{fnt}</ntsc></rate><duration>{n}</duration>'
            f'<media>{vid}<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>{ch(r)}</channelcount></audio></media></file>')
cid = [0]
def clip(r, mediatype, srctrack=None, links=()):
    cid[0] += 1; i = f'clipitem-{cid[0]}'
    n = r['f1'] - r['f0']
    st = f'<sourcetrack><mediatype>audio</mediatype><trackindex>{srctrack}</trackindex></sourcetrack>' if mediatype=='audio' else ''
    lk = ''.join(f'<link><linkclipref>{l}</linkclipref></link>' for l in links)
    return i, (f'<clipitem id="{i}"><name>{escape(clipname(r))}</name><enabled>TRUE</enabled><duration>{n}</duration>'
               f'<rate><timebase>{TB}</timebase><ntsc>{NTSC}</ntsc></rate><start>{r["f0"]}</start><end>{r["f1"]}</end><in>0</in><out>{n}</out>'
               f'{file_el(r)}{st}{lk}</clipitem>')
# pre-assign ids so links can reference each other
vtracks = {('A',l):[] for l in range(max(nA,1 if any(r['kind']=='A' for r in items) else 0))}; vtracks.update({('B',l):[] for l in range(nB)})
atracks = {}
order_a = [('Z',l,c) for l in range(nZ) for c in range(1, max([ch(r) for r in items if r['kind']=='Z'] or [1])+1)] + [('A',l,c) for l in range(nA) for c in range(1, max([ch(r) for r in items if r['kind']=='A'] or [1])+1)] \
          + [('B',l,c) for l in range(nB) for c in range(1, max([ch(r) for r in items if r['kind']=='B'] or [1])+1)]
for k in order_a: atracks[k] = []
for r in items:
    if r['kind']=='Z':
        for c in range(1, ch(r)+1):
            atracks.setdefault(('Z', r['lane'], c), [])
            _, x = clip(r, 'audio', c); atracks[('Z', r['lane'], c)].append(x)
        continue
    base = cid[0]; ids = [f'clipitem-{base+1+j}' for j in range(1+ch(r))]
    _, v = clip(r, 'video', links=ids); vtracks[(r['kind'], r['lane'])].append(v)
    wav = r['path'][:-4] + '.WAV'
    ra = dict(r, path=wav) if os.path.exists(wav) and os.path.getsize(wav) > 1000 else r
    for c in range(1, ch(r)+1):
        _, a = clip(ra, 'audio', c, links=ids); atracks[(r['kind'], r['lane'], c)].append(a)
total = max(r['f1'] for r in items)
if not vtracks: vtracks[('A',0)] = []
vxml = ''.join(f'<track>{"".join(v)}</track>' for k, v in sorted(vtracks.items()))
axml = ''.join(f'<track>{"".join(v)}</track>' for k, v in atracks.items())
name = f'{day} SYNC'
xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><sequence id="sequence-1">'
       f'<name>{escape(name)}</name><duration>{total}</duration><rate><timebase>{TB}</timebase><ntsc>{NTSC}</ntsc></rate>'
       f'<media><video><format><samplecharacteristics><rate><timebase>{TB}</timebase><ntsc>{NTSC}</ntsc></rate><width>3840</width><height>2160</height>'
       f'<pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>{vxml}</video>'
       f'<audio><numOutputChannels>2</numOutputChannels>{axml}</audio></media>'
       f'<timecode><rate><timebase>{TB}</timebase><ntsc>{NTSC}</ntsc></rate><frame>0</frame><displayformat>NDF</displayformat></timecode></sequence></xmeml>\n')
os.makedirs(outdir, exist_ok=True)
xp = os.path.join(outdir, f'{day}_SYNC.xml'); open(xp, 'w').write(xml)
tc = lambda f: '%02d:%02d:%02d:%02d' % (f//(TB*3600), f//(TB*60)%60, f//TB%60, f%TB)
with open(os.path.join(outdir, f'{day}_SYNC_report.csv'), 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['timeline_tc','source','track','file','duration_s','sync_method','clock_time','notes'])
    for r in sorted(items, key=lambda r: (r['f0'], r['kind'])):
        trk = {'A':'V1','B':'V2','Z':'A1'}[r['kind']] if r['lane']==0 else f'{r["kind"]} extra lane {r["lane"]+1}'
        note = []
        if r.get('order_fixed_from'): note.append('CHECK: waveform match conflicted with file order; placed by clock, about +/-1 s')
        if r.get('method')=='camera': note.append('synced to the other camera (Zoom not rolling)')
        if abs(r.get('drift_ms',0)) > 33: note.append(f'CHECK END OF TAKE: measured {r["drift_ms"]} ms drift start-to-end')
        if r.get('fps') and r['fps'] != '30000/1001': note.append(f'frame rate {r["fps"]} (not 29.97)')
        if r.get('rotation'): note.append(f'ROTATED {r["rotation"]} deg in camera metadata - check orientation')
        if r.get('method')=='clock': note.append('no Zoom audio match (Zoom not rolling?) - placed by camera clock, about +/-1 s')
        if r.get('fine_rejected') is not None: note.append('coarse sync only (about +/-10 ms)')
        if r.get('lane',0) > 0: note.append('overlaps another clip from the same source')
        w.writerow([tc(r['f0']), {'A':'Camera A','B':'Camera B','Z':'Zoom'}[r['kind']], trk, os.path.basename(r['path']), round(r['duration'],2),
                    r.get('method'), dt.datetime.fromtimestamp(r['clock']).strftime('%m-%d %H:%M:%S') if r.get('clock') else '', '; '.join(note)])
    for r in skipped:
        extra = '; '.join(f'{k[8:]} sibling {v}' for k, v in r.items() if k.startswith('sibling_'))
        w.writerow(['', {'A':'Camera A','B':'Camera B','Z':'Zoom'}[r['kind']], '', os.path.basename(r['path']), r.get('duration'), 'NOT PLACED', '', ('unreadable file' + ('; ' + extra if extra else ''))])
if LAB:
    import re
    def skey(r):
        l = LAB.get(os.path.basename(r['path']), {}); m = re.match(r'(\d+)(.*)', l.get('scene','') or '')
        return (0 if l else 1, int(m.group(1)) if m else 9999, m.group(2) if m else '', int(l.get('take') or 0) if str(l.get('take','')).isdigit() else 0, r['kind'], r['f0'])
    with open(os.path.join(outdir, f'{day}_shot_log.csv'), 'w', newline='') as fh:
        import collections
        seen = collections.Counter((LAB[os.path.basename(r['path'])]['scene'], LAB[os.path.basename(r['path'])]['take'], r['kind']) for r in items if os.path.basename(r['path']) in LAB)
        w = csv.writer(fh); w.writerow(['scene','take','source','clip_name','file','timeline_tc','duration_s','sync','label_from','unsure','duplicate_label'])
        for r in sorted(items, key=skey):
            l = LAB.get(os.path.basename(r['path']), {})
            w.writerow([l.get('scene',''), l.get('take',''), {'A':'Camera A','B':'Camera B','Z':'Zoom'}[r['kind']], clipname(r), os.path.basename(r['path']),
                        tc(r['f0']), round(r['duration'],2), r.get('method'), l.get('source',''), 'yes' if l.get('unsure') else '',
                        'CHECK: same label on another clip from this source' if l and seen[(l['scene'], l['take'], r['kind'])] > 1 else ''])
print('wrote', xp, 'clusters', len(clusters), 'timeline', tc(total), 'lanes A/B/Z', nA, nB, nZ, 'skipped', len(skipped))
