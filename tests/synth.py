"""Helpers for building synthetic shoots with known answers. Needs ffmpeg and numpy."""
import os, sys, json, subprocess
import numpy as np

SR = 48000
FRAME = 1001 / 30000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sound(seconds, rng):
    """Speech-like noise: bursts of filtered noise with pauses, plus a sharp clap every few seconds."""
    n = int(seconds * SR)
    env = np.repeat(rng.random(int(seconds * 8)) > 0.45, SR // 8)[:n].astype(float)
    x = rng.standard_normal(n) * np.convolve(env, np.ones(800) / 800, 'same') * 0.3
    for t in np.arange(1.0, seconds, 3.7):
        i = int(t * SR); x[i:i + 200] += rng.standard_normal(200) * 0.9
    return x


def _raw(path, x, sr=SR):
    raw = path + '.raw'
    xs = x if sr == SR else np.interp(np.arange(int(len(x) * sr / SR)) * SR / sr, np.arange(len(x)), x)
    (np.clip(xs, -1, 1) * 32000).astype('<i2').tofile(raw)
    return raw


def write_audio(path, x, sr=SR, time_ref=None, date='2026-01-01', meta=()):
    """A recorder file. time_ref (seconds since midnight) writes a BWF time_reference at sample rate sr."""
    raw = _raw(path, x, sr)
    args = list(meta)
    if time_ref is not None:
        args += ['-write_bext', '1', '-metadata', f'time_reference={int(round(time_ref * sr))}', '-metadata', f'date={date}']
    codec = ['-c:a', 'pcm_s16le'] if path.lower().endswith(('.wav', '.bwf')) else []
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 's16le', '-ar', str(sr), '-ac', '1', '-i', raw,
                    *args, *codec, path], check=True)
    os.remove(raw)


def write_video(path, x, size='640x360', rate='30000/1001', meta=(), fmt=None):
    """A camera file with picture and x as its sound. Container from the extension (.mp4, .mov, .mxf, ...)."""
    wav = path + '.tmp.wav'
    write_audio(wav, x)
    dur = len(x) / SR
    ext = os.path.splitext(path)[1].lower()
    if ext == '.mxf':
        codecs = ['-c:v', 'mpeg2video', '-c:a', 'pcm_s16le', '-f', 'mxf']
    else:
        codecs = ['-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac']
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size={size}:rate={rate}:duration={dur:.3f}',
                    '-i', wav, *codecs, *meta, '-shortest', path], check=True)
    os.remove(wav)


def hms(t):
    return f'{int(t // 3600):02d}{int(t % 3600 // 60):02d}{int(t % 60):02d}'


def run(work, cfg):
    """Write the config, run Pluralyze, return {file name: placement} for the first day."""
    cfg = dict({"day_folders": ["Day*"], "cache_dir": os.path.join(work, 'cache'), "av_offset_seconds": {}}, **cfg)
    cfg_path = os.path.join(work, 'pluralyze.json')
    with open(cfg_path, 'w') as f: json.dump(cfg, f)
    subprocess.run([sys.executable, os.path.join(ROOT, 'pluralyze', 'run.py'), cfg_path], check=True,
                   stdout=subprocess.DEVNULL if not os.environ.get('VERBOSE') else None)
    day = sorted(d for d in os.listdir(os.path.join(work, 'cache')))[0]
    with open(os.path.join(work, 'cache', day, 'placements.json')) as f: P = json.load(f)
    return {os.path.basename(r['path']): r for r in P['items']}, P
