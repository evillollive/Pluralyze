"""End-to-end test on a synthetic shoot with known answers.

Builds one "day" with two cameras (DJI-style file names, clocks set wrong on purpose)
and a recorder (BWF WAVs with time_reference), where every camera clip is a slice of the
recorder's sound at a known moment. Runs Pluralyze and checks each clip lands within
one frame of where it really belongs. Needs ffmpeg, numpy, scipy.

    python3 tests/test_synthetic.py
"""
import os, sys, json, shutil, subprocess, tempfile
import numpy as np

SR = 48000
FRAME = 1001 / 30000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_wav(path, x, time_ref=None, date='2026-01-01'):
    raw = path + '.raw'
    (np.clip(x, -1, 1) * 32000).astype('<i2').tofile(raw)
    meta = []
    if time_ref is not None:
        meta = ['-write_bext', '1', '-metadata', f'time_reference={time_ref}', '-metadata', f'date={date}']
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 's16le', '-ar', str(SR), '-ac', '1', '-i', raw,
                    *meta, '-c:a', 'pcm_s16le', path], check=True)
    os.remove(raw)


def write_mp4(path, x):
    wav = path + '.tmp.wav'
    write_wav(wav, x)
    dur = len(x) / SR
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=640x360:rate=30000/1001:duration={dur:.3f}',
                    '-i', wav, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', path], check=True)
    os.remove(wav)


def sound(seconds, rng):
    """Speech-like noise: bursts of filtered noise with pauses, plus a sharp clap every few seconds."""
    n = int(seconds * SR)
    env = np.repeat(rng.random(int(seconds * 8)) > 0.45, SR // 8)[:n].astype(float)
    x = rng.standard_normal(n) * np.convolve(env, np.ones(800) / 800, 'same') * 0.3
    for t in np.arange(1.0, seconds, 3.7):
        i = int(t * SR); x[i:i + 200] += rng.standard_normal(200) * 0.9
    return x


def main():
    rng = np.random.default_rng(7)
    work = tempfile.mkdtemp(prefix='pluralyze_test_')
    day = os.path.join(work, 'media', 'Day1')
    for sub in ('Camera A', 'Camera B', 'Audio'):
        os.makedirs(os.path.join(day, sub))
    # Two recorder takes on the recorder clock (seconds since midnight).
    takes = [(10 * 3600 + 0, 70.0), (10 * 3600 + 120, 70.0)]
    truth = {}
    rec = []
    for k, (t0, dur) in enumerate(takes):
        x = sound(dur, rng)
        rec.append((t0, x))
        write_wav(os.path.join(day, 'Audio', f'ZOOM{k + 1:04d}_Tr1.WAV'), x, time_ref=int(t0 * SR))
    # Camera clocks are wrong by different amounts (A: +5 min 13 s, B: -2 min 7.4 s).
    clock_err = {'A': 313.0, 'B': -127.4}
    starts = {'A': [4.0, 6.5], 'B': [9.25, 3.1]}
    for cam, sub in (('A', 'Camera A'), ('B', 'Camera B')):
        for k, (t0, x) in enumerate(rec):
            s = starts[cam][k]; length = 45.0
            clip = x[int(s * SR):int((s + length) * SR)] * (0.6 if cam == 'A' else 0.8)
            clip = clip + rng.standard_normal(len(clip)) * 0.01          # each camera hears its own room noise
            cam_clock = t0 + s + clock_err[cam]
            hh, mm, ss = int(cam_clock // 3600), int(cam_clock % 3600 // 60), int(cam_clock % 60)
            name = f'DJI_20260101{hh:02d}{mm:02d}{ss:02d}_{k + 1:04d}_D.MP4'
            write_mp4(os.path.join(day, sub, name), clip)
            truth[name] = t0 + s                                         # true start on the recorder clock
    cfg = {"media_root": os.path.join(work, 'media'), "day_folders": ["Day*"],
           "cameras": {"A": "Camera A", "B": "Camera B"}, "audio_folders": ["Audio"],
           "av_offset_seconds": {}, "cache_dir": os.path.join(work, 'cache')}
    cfg_path = os.path.join(work, 'pluralyze.json')
    json.dump(cfg, open(cfg_path, 'w'))
    subprocess.run([sys.executable, os.path.join(ROOT, 'pluralyze', 'run.py'), cfg_path], check=True)

    P = json.load(open(os.path.join(work, 'cache', 'Day1', 'placements.json')))
    import datetime as dt
    midnight = dt.datetime(2026, 1, 1).timestamp()
    bad = 0
    for r in P['items']:
        name = os.path.basename(r['path'])
        if name not in truth: continue
        err = (r['start'] - midnight) - truth[name]
        ok = abs(err) <= FRAME
        bad += not ok
        print(f"{name}: {r['method']:9s} error {err * 1000:+7.1f} ms  {'OK' if ok else 'FAIL'}")
    out = os.path.join(work, 'media', '_PLURALYZE')
    for f in ('Day1/Day1_SYNC.xml', 'media_PROJECT_Premiere.xml', 'media_PROJECT_FilmCraft.xml'):
        print(f, 'written' if os.path.exists(os.path.join(out, f)) else 'MISSING'); bad += not os.path.exists(os.path.join(out, f))
    shutil.rmtree(work, ignore_errors=True)
    print('PASS' if bad == 0 else f'FAIL ({bad} problems)')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
