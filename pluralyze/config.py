"""Shared settings for every Pluralyze step, read from a JSON file.

The file is found via the PLURALYZE_CONFIG environment variable (run.py sets it),
or ./pluralyze.json in the current folder. See examples/pluralyze.example.json."""
import json, os, glob

DEFAULTS = {
    "media_root": ".",                     # folder that holds the day folders, on the machine running Pluralyze
    "volume_root": None,                   # same folder as the EDIT machine sees it, written into XML paths (defaults to media_root)
    "day_folders": ["*"],                  # glob patterns, relative to media_root, one entry per shoot day / card dump
    "cameras": {"A": "Camera A", "B": "Camera B"},   # camera id -> subfolder name inside each day folder; as many as you like
    "audio_folders": ["Audio"],            # recorder subfolders inside each day folder (first match wins for duplicate file names); [] if none
    "av_offset_seconds": {},               # per camera: how far the camera's own audio lags its picture (e.g. DJI MP4: 0.0426)
    "clip_names": {},                      # per camera id (and "Z" for the recorder): short name used in clip labels. Default "Cam <id>" / "Audio"
    "clock_source": {},                    # per camera id (or "Z"): auto | filename | creation_time | timecode | bwf | file_date. Default auto
    "reference_camera": None,              # used only when a day has no recorder files: the camera the others sync to (default: first camera)
    "cache_dir": "~/.cache/pluralyze",
    "output_dir": "_PLURALYZE",            # relative to media_root unless absolute
}

def _load():
    path = os.environ.get("PLURALYZE_CONFIG", "pluralyze.json")
    cfg = dict(DEFAULTS)
    if os.path.exists(path):
        with open(path) as f:
            cfg.update(json.load(f))
    cfg["media_root"] = os.path.abspath(os.path.expanduser(cfg["media_root"]))
    cfg["volume_root"] = (cfg["volume_root"] or cfg["media_root"]).rstrip("/")
    cfg["cache_dir"] = os.path.abspath(os.path.expanduser(cfg["cache_dir"]))
    out = os.path.expanduser(cfg["output_dir"])
    cfg["output_dir"] = out if os.path.isabs(out) else os.path.join(cfg["media_root"], out)
    cams = cfg["cameras"]
    if isinstance(cams, list):                       # ["Camera A", "Camera B", ...] -> ids A, B, ...
        cams = {chr(ord("A") + i) if i < 25 else f"C{i + 1}": sub for i, sub in enumerate(cams)}
    cfg["cameras"] = {str(k): v for k, v in cams.items()}
    if "Z" in cfg["cameras"]:
        raise SystemExit('Camera id "Z" is reserved for the audio recorder. Rename that camera in "cameras".')
    if not cfg["cameras"]:
        raise SystemExit('No cameras set. Add at least one under "cameras".')
    names = {k: f"Cam {k}" for k in cfg["cameras"]}; names["Z"] = "Audio"
    names.update(cfg.get("clip_names") or {}); cfg["clip_names"] = names
    if isinstance(cfg["audio_folders"], str): cfg["audio_folders"] = [cfg["audio_folders"]]
    return cfg

CFG = _load()

CAMS = list(CFG["cameras"])          # camera ids, in the order given (track order in the timelines)

def source_name(kind):
    """Human name for a camera id or the recorder: the camera's folder name, or "Recorder"."""
    return "Recorder" if kind == "Z" else CFG["cameras"].get(kind, f"Camera {kind}")

def is_camera(r):
    return r["kind"] != "Z"

def day_folders():
    """Day folders in shooting order (sorted by name), relative to media_root."""
    seen, out = set(), []
    for pat in CFG["day_folders"]:
        for p in sorted(glob.glob(os.path.join(CFG["media_root"], glob.escape(pat) if not any(c in pat for c in "*?") else pat))):
            rel = os.path.relpath(p, CFG["media_root"])
            if os.path.isdir(p) and rel not in seen and not rel.startswith(os.path.basename(CFG["output_dir"])):
                seen.add(rel); out.append(rel)
    return out

def cache_for(day):
    import re
    return os.path.join(CFG["cache_dir"], re.sub(r"[^A-Za-z0-9_]", "_", day))
