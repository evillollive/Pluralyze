"""Build ONE organised project XML (FCP7 xmeml) for Premiere / FilmCraft from every day's placements + labels.
Bins:
  01 Scenes/Sc NN-X/      master clips 'Sc 33-A Tk 2 Cam A' + one synced take sequence 'Sc 33-A Tk 2 SYNC'
  02 B-roll & Unslated/<day>/<camera>   (camera filenames)
  03 Day Sequences/       the stacked day timelines
  04 Source by Day/<day>/<camera>|<camera> WAV|<recorder>   (everything, raw archive)
Any number of cameras; bins and tracks follow the order set in "cameras".
Usage: python3 project.py <out.xml>   (FC=1 for the FilmCraft variant)"""
import sys, os, json, re, urllib.parse, collections
from xml.sax.saxutils import escape
FPS = 30000/1001; TB = 30; NTSC = 'TRUE'; GAP = 5.0
from config import CFG, CAMS, day_folders, cache_for, source_name
import media
VOL = CFG['volume_root']; MNT = CFG['media_root']
DAYS = day_folders()
if os.environ.get('ONLY'): DAYS = os.environ['ONLY'].split(',')
CAM = dict(CFG['clip_names'])
PROJECT_NAME = os.path.basename(MNT.rstrip('/')) or 'Pluralyze'
def kinds_in(items):
    """Camera ids in config order, plus any found in the cache that are no longer configured."""
    extra = sorted({r['kind'] for r in items if r['kind'] != 'Z' and r['kind'] not in CAMS})
    for k in extra: CAM.setdefault(k, f'Cam {k}')
    return CAMS + extra
def has_video(r): return r['kind'] != 'Z' and media.is_video(os.path.basename(r['path']))
fr = lambda s: int(round(s*FPS))
def url(p): return 'file://localhost' + urllib.parse.quote(VOL + '/' + os.path.relpath(p, MNT) if p.startswith('/') else VOL + '/' + p)
def cache(day): return cache_for(day)
def ch(r): return max(1, int(r.get('channels') or 1))
def rate(tb=TB, nt=NTSC): return f'<rate><timebase>{tb}</timebase><ntsc>{nt}</ntsc></rate>'

FC = bool(os.environ.get('FC')); FNAME = {}
FID = {}; CID = [0]
def nid(p): CID[0] += 1; return f'{p}-{CID[0]}'
FDEF = {}
def file_el(path, r, video):
    if path in FID: return f'<file id="{FID[path]}"/>'
    FID[path] = f'file-{len(FID)+1}'
    FDEF[FID[path]] = (path, r, video)
    return f'<file id="{FID[path]}"/>'
def file_def(path, r, video):
    if video:
        a, b = (r.get('fps') or '30000/1001').split('/'); f = int(a)/int(b); n = int(r['duration']*f)
        tb, nt = int(round(f)), ('TRUE' if abs(f-round(f)) > 0.001 else 'FALSE')
        vid = f'<video><samplecharacteristics>{rate(tb, nt)}<width>{r.get("width",3840)}</width><height>{r.get("height",2160)}</height></samplecharacteristics></video>'
    else:
        tb, nt, n, vid = TB, NTSC, int(r['duration']*FPS), ''
    return (f'<file id="{FID[path]}"><name>{escape(FNAME.get(path, os.path.basename(path)) if FC else os.path.basename(path))}</name><pathurl>{escape(url(path))}</pathurl>{rate(tb, nt)}<duration>{n}</duration>'
            f'<media>{vid}<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>{ch(r)}</channelcount></audio></media></file>')

def label(r, LAB):
    l = LAB.get(os.path.basename(r['path']))
    if not l: return None
    return f"Sc {l['scene']} Tk {l['take']} {CAM[r['kind']]}" + (' (?)' if l.get('unsure') else '')
def wav_of(r):
    w = media.sibling(r['path'], '.WAV')
    return dict(r, path=w) if w and os.path.getsize(w) > 1000 else None

def master_clip(r, name, kind):
    """kind: 'mp4' (video+its audio), 'wav' (audio only)"""
    if r['path'] not in FID and name: FNAME[r['path']] = name
    n = max(1, int(r['duration']*FPS)); cid = nid('masterclip'); out = [f'<clip id="{cid}"><name>{escape(name)}</name><duration>{n}</duration>{rate()}<media>']
    if kind == 'mp4':
        out.append(f'<video><track><clipitem id="{nid("ci")}"><name>{escape(name)}</name><duration>{n}</duration>{rate()}<start>0</start><end>{n}</end><in>0</in><out>{n}</out>{file_el(r["path"], r, True)}</clipitem></track></video>')
    out.append('<audio>')
    for c in range(1, ch(r)+1):
        out.append(f'<track><clipitem id="{nid("ci")}"><name>{escape(name)}</name><duration>{n}</duration>{rate()}<start>0</start><end>{n}</end><in>0</in><out>{n}</out>'
                   f'{file_el(r["path"], r, kind=="mp4")}<sourcetrack><mediatype>audio</mediatype><trackindex>{c}</trackindex></sourcetrack></clipitem></track>')
    out.append('</audio></media></clip>')
    return ''.join(out)

def sequence(name, items, LAB):
    """items: dicts with kind, path, duration, tl (seconds from sequence start)."""
    for r in items: r['f0'] = fr(r['tl']); r['f1'] = r['f0'] + max(1, int(r['duration']*FPS))
    lanes = {}
    cams = kinds_in(items)
    for kind in cams + ['Z']:
        ends = []
        for r in sorted([r for r in items if r['kind']==kind], key=lambda r: r['f0']):
            for i, e in enumerate(ends):
                if r['f0'] >= e: ends[i] = r['f1']; r['lane'] = i; break
            else: ends.append(r['f1']); r['lane'] = len(ends)-1
        lanes[kind] = len(ends)
    V = collections.OrderedDict(); A = collections.OrderedDict()
    for k in cams:
        for l in range(lanes[k]): V[(k,l)] = []
    for l in range(lanes['Z']):
        for c in range(1, max([ch(r) for r in items if r['kind']=='Z'] or [1])+1): A[('Z',l,c)] = []
    for k in cams:
        for l in range(lanes[k]):
            for c in range(1, max([ch(r) for r in items if r['kind']==k] or [1])+1): A[(k,l,c)] = []
    def ci(r, path, rr, video, src=None, links=()):
        i = nid('ci'); n = r['f1']-r['f0']; nm = label(r, LAB) or os.path.basename(r['path'])
        st = f'<sourcetrack><mediatype>audio</mediatype><trackindex>{src}</trackindex></sourcetrack>' if src else ''
        lk = ''.join(f'<link><linkclipref>{x}</linkclipref></link>' for x in links)
        return i, f'<clipitem id="{i}"><name>{escape(nm)}</name><enabled>TRUE</enabled><duration>{n}</duration>{rate()}<start>{r["f0"]}</start><end>{r["f1"]}</end><in>0</in><out>{n}</out>{file_el(path, rr, video)}{st}{lk}</clipitem>'
    for r in sorted(items, key=lambda r: r['f0']):
        if r['kind'] == 'Z':
            for c in range(1, ch(r)+1): A.setdefault(('Z', r['lane'], c), []).append(ci(r, r['path'], r, False, c)[1])
            continue
        base = CID[0]; ids = [f'ci-{base+1+j}' for j in range(1+ch(r))]
        V[(r['kind'], r['lane'])].append(ci(r, r['path'], r, True, None, ids)[1])
        w = wav_of(r) or r
        for c in range(1, ch(r)+1): A.setdefault((r['kind'], r['lane'], c), []).append(ci(r, w['path'], w, has_video(w), c, ids)[1])
    total = max(r['f1'] for r in items)
    vx = ''.join(f'<track>{"".join(v)}</track>' for v in V.values()) or '<track></track>'
    ax = ''.join(f'<track>{"".join(v)}</track>' for v in A.values())
    return (f'<sequence id="{nid("sequence")}"><name>{escape(name)}</name><duration>{total}</duration>{rate()}<media><video><format><samplecharacteristics>{rate()}'
            f'<width>3840</width><height>2160</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>{vx}</video>'
            f'<audio><numOutputChannels>2</numOutputChannels>{ax}</audio></media><timecode>{rate()}<frame>0</frame><displayformat>NDF</displayformat></timecode></sequence>')

def bin_(name, children): return f'<bin><name>{escape(name)}</name><children>{"".join(children)}</children></bin>'
def scene_bin_name(scene):
    m = re.match(r'^(\d+)(.*)$', scene); return f'Sc {int(m.group(1)):02d}{m.group(2)}' if m else f'Sc {scene}'

src_bins, broll_bins, day_seqs = [], [], []
scenes = collections.defaultdict(list); take_names = collections.Counter(); stats = collections.Counter()
for day in DAYS:
    c = cache(day)
    P = json.load(open(os.path.join(c, 'placements.json')))
    LAB = json.load(open(os.path.join(c, 'labels.json'))) if os.path.exists(os.path.join(c, 'labels.json')) else {}
    items = [r for r in P['items'] if r.get('start') is not None and r.get('duration', 0) > 0.05]
    # 04 source by day (defines every file first)
    sub = []
    for kind in kinds_in(items):
        nm = source_name(kind)
        cl = sorted([r for r in items if r['kind']==kind], key=lambda r: os.path.basename(r['path']))
        if cl:
            sub.append(bin_(nm, [master_clip(r, label(r, LAB) or os.path.basename(r['path']), 'mp4') for r in cl]))
            wv = [w for w in (wav_of(r) for r in cl) if w]
            if wv: sub.append(bin_(nm + ' WAV', [master_clip(w, os.path.basename(w['path']), 'wav') for w in wv]))
    zl = sorted([r for r in items if r['kind']=='Z'], key=lambda r: os.path.basename(r['path']))
    if zl: sub.append(bin_(CAM['Z'], [master_clip(r, label(r, LAB) or os.path.basename(r['path']), 'wav') for r in zl]))
    src_bins.append(bin_(day, sub))
    # 02 b-roll & unslated
    sub = []
    for kind in kinds_in(items):
        nm = source_name(kind)
        cl = sorted([r for r in items if r['kind']==kind and os.path.basename(r['path']) not in LAB], key=lambda r: os.path.basename(r['path']))
        stats['unslated'] += len(cl)
        if cl: sub.append(bin_(nm, [master_clip(r, os.path.basename(r['path']), 'mp4') for r in cl]))
    if sub: broll_bins.append(bin_(day, sub))
    # 03 day sequence (same gap-collapsing as the per-day XMLs)
    its = sorted([dict(r) for r in items], key=lambda r: r['start']); cl, end = [], None
    for r in its:
        if cl and r['start'] <= end + GAP: cl[-1].append(r); end = max(end, r['start']+r['duration'])
        else: cl.append([r]); end = r['start']+r['duration']
    t = 0.0
    for g in cl:
        g0 = min(r['start'] for r in g)
        for r in g: r['tl'] = t + r['start'] - g0
        t = max(r['tl']+r['duration'] for r in g) + GAP
    day_seqs.append(sequence(f'{day} SYNC', its, LAB))
    # 01 scenes: master clips + take sequences
    lab = [r for r in items if os.path.basename(r['path']) in LAB]
    bykey = collections.defaultdict(list)
    for r in lab:
        l = LAB[os.path.basename(r['path'])]; bykey[(l['scene'], l['take'])].append(r)
    for (scene, take), rs in bykey.items():
        rs.sort(key=lambda r: r['start']); groups, end = [], None
        for r in rs:
            if groups and r['start'] <= end + 1: groups[-1].append(r); end = max(end, r['start']+r['duration'])
            else: groups.append([r]); end = r['start']+r['duration']
        for g in groups:
            if not any(r['kind'] != 'Z' for r in g): continue
            unsure = any(LAB[os.path.basename(r['path'])].get('unsure') for r in g)
            nm = f'Sc {scene} Tk {take} SYNC' + (' (?)' if unsure else ''); take_names[nm] += 1
            if take_names[nm] > 1: nm += f' #{take_names[nm]}'
            g0 = min(r['start'] for r in g); gi = [dict(r, tl=r['start']-g0) for r in g]
            scenes[scene].append(sequence(nm, gi, LAB)); stats['takes'] += 1
            for r in sorted(g, key=lambda r: r['kind']):
                kind = 'mp4' if has_video(r) else 'wav'
                scenes[scene].append(master_clip(r, label(r, LAB), kind)); stats['scene_clips'] += 1
    print(day, 'done', flush=True)

def skey(s):
    m = re.match(r'^(\d+)(.*)$', s); return (int(m.group(1)), m.group(2)) if m else (9999, s)
scene_bins = [bin_(scene_bin_name(s), scenes[s]) for s in sorted(scenes, key=skey)]
xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><project><name>{escape(PROJECT_NAME)}</name><children>'
       + bin_('01 Scenes', scene_bins) + bin_('02 B-roll & Unslated', broll_bins) + bin_('04 Source by Day', src_bins)
       + bin_('03 Day Sequences', day_seqs) + '</children></project></xmeml>\n')
done = set()
def _sub(m):
    i = m.group(1)
    if i in done: return m.group(0)
    done.add(i); return file_def(*FDEF[i])
xml = re.sub(r'<file id="(file-\d+)"/>', _sub, xml)
open(sys.argv[1], 'w').write(xml)
print('scenes', len(scenes), dict(stats), 'files', len(FID), 'MB', round(len(xml)/1e6, 1))
