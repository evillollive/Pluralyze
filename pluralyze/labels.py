"""Turn slate readings into clip labels. Clips with no readable slate inherit the label of an
other-camera clip they overlap on the same take; recorder files take the label of the camera clips over them.
Usage: labels.py <cache> <slate_readings.csv>  -> <cache>/labels.json"""
import sys, os, csv, json
cache, rcsv = sys.argv[1], sys.argv[2]
P = json.load(open(os.path.join(cache, 'placements.json')))
items = [r for r in P['items'] if r.get('start') is not None]
import re
def fmt_scene(sc):
    # last letter on the slate is the setup letter: 23BA -> 23B-A, 33A -> 33-A, 26+30A -> 26+30-A
    m = re.match(r'^([0-9+]+[A-Z]?)([A-Z])$', sc or '')
    return f'{m.group(1)}-{m.group(2)}' if m else (sc or '?')
read = {}
for row in csv.DictReader(open(rcsv)):
    if row['take']: read[row['file']] = dict(scene=fmt_scene(row['scene']), take=row['take'], unsure=bool(row['unsure']), source='slate')
def ov(a, b):
    o = min(a['start']+a['duration'], b['start']+b['duration']) - max(a['start'], b['start'])
    return o / max(0.1, min(a['duration'], b['duration']))
labels = {}
cams = [r for r in items if r['kind'] != 'Z']
for r in cams:
    f = os.path.basename(r['path'])
    if f in read: labels[f] = read[f]
for r in cams:
    f = os.path.basename(r['path'])
    if f in labels: continue
    best = max(((ov(r, o), o) for o in cams if o['kind'] != r['kind'] and os.path.basename(o['path']) in read), key=lambda x: x[0], default=(0, None))
    if best[0] > 0.5:
        src = read[os.path.basename(best[1]['path'])]
        labels[f] = dict(src, source='from ' + os.path.basename(best[1]['path']))
for z in [r for r in items if r['kind'] == 'Z']:
    best = max(((ov(z, c), c) for c in cams if os.path.basename(c['path']) in labels), key=lambda x: x[0], default=(0, None))
    if best[0] > 0.5:
        labels[os.path.basename(z['path'])] = dict(labels[os.path.basename(best[1]['path'])], source='from ' + os.path.basename(best[1]['path']))
json.dump(labels, open(os.path.join(cache, 'labels.json'), 'w'), indent=1)
print(len(labels), 'labelled of', len(items), '(cams', sum(1 for r in cams if os.path.basename(r['path']) in labels), 'of', len(cams), ')')
