"""Pluralyze: sync every day folder, then build the organised project.

Usage:
    python3 pluralyze/run.py path/to/pluralyze.json           # sync all days + per-day XMLs + project XMLs
    python3 pluralyze/run.py path/to/pluralyze.json --day D1  # one day folder only
Steps per day: extract (features) -> match (placements) -> dayxml (Premiere XML + report).
Then project.py writes <output_dir>/<name>_PROJECT_Premiere.xml and _FilmCraft.xml.
Slate reading (slates.py / labels.py) is a separate, optional step: see README."""
import os, sys, subprocess, argparse

HERE = os.path.dirname(os.path.abspath(__file__))

def step(name, *args):
    cmd = [sys.executable, os.path.join(HERE, name), *args]
    print('  ->', name, flush=True)
    r = subprocess.run(cmd)
    if r.returncode: raise SystemExit(f'{name} failed for {args}')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('config'); ap.add_argument('--day', action='append', help='only this day folder (repeatable)')
    ap.add_argument('--no-project', action='store_true', help='skip the organised project XMLs')
    a = ap.parse_args()
    os.environ['PLURALYZE_CONFIG'] = os.path.abspath(a.config)
    sys.path.insert(0, HERE)
    from config import CFG, day_folders, cache_for
    os.chdir(CFG['media_root'])
    days = a.day or day_folders()
    if not days: raise SystemExit(f"No day folders matched {CFG['day_folders']} in {CFG['media_root']}")
    os.makedirs(CFG['output_dir'], exist_ok=True)
    for d in days:
        print(f'== {d}', flush=True)
        c = cache_for(d); os.makedirs(c, exist_ok=True)
        step('extract.py', d, c)
        step('match.py', c)
        step('dayxml.py', c, d, os.path.join(CFG['output_dir'], d))
    if not a.no_project:
        name = os.path.basename(CFG['media_root'].rstrip('/')) or 'Pluralyze'
        env = dict(os.environ, ONLY=','.join(days))
        for variant, fc in (('Premiere', ''), ('FilmCraft', '1')):
            out = os.path.join(CFG['output_dir'], f'{name}_PROJECT_{variant}.xml')
            print(f'== project ({variant})', flush=True)
            r = subprocess.run([sys.executable, os.path.join(HERE, 'project.py'), out], env=dict(env, FC=fc) if fc else env)
            if r.returncode: raise SystemExit('project.py failed')
    print('Done. Outputs in', CFG['output_dir'])

if __name__ == '__main__':
    main()
