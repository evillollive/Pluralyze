"""What counts as a camera or recorder file, and when each one started recording.

Works from ffprobe metadata and file names, so it covers any camera or recorder ffmpeg can read:
DJI, Sony, Canon, Panasonic, Blackmagic, GoPro, iPhone and Android phones, and BWF recorders
(Zoom, Tascam, Sound Devices) or plain audio files.

A start time only needs to be consistent within one camera or recorder. Pluralyze finds the real
offset between devices by sound, so cameras set to different time zones or wrong clocks are fine."""
import os, re, datetime as dt

# Camera files ffmpeg can read. (.braw and .r3d need their makers' software: transcode or export proxies first.)
VIDEO_EXTS = {'.mp4', '.mov', '.mxf', '.mts', '.m2ts', '.avi', '.mkv', '.m4v', '.3gp', '.insv'}
# Recorder files.
AUDIO_EXTS = {'.wav', '.bwf', '.w64', '.rf64', '.flac', '.aif', '.aiff', '.caf', '.mp3', '.m4a', '.aac', '.ogg', '.opus'}
CLOCK_SOURCES = ('auto', 'filename', 'creation_time', 'timecode', 'bwf', 'file_date')


def is_video(name):
    return not name.startswith('.') and os.path.splitext(name)[1].lower() in VIDEO_EXTS


def is_audio(name):
    return not name.startswith('.') and os.path.splitext(name)[1].lower() in AUDIO_EXTS


def sibling(path, ext):
    """Same file name with another extension, in either case (DJI writes .LRF and .WAV next to each .MP4)."""
    base = os.path.splitext(path)[0]
    for e in (ext.upper(), ext.lower()):
        if os.path.exists(base + e): return base + e
    return None


def file_number(path):
    """The camera's running clip number from the file name: DJI_..._0012_D -> 12, C0012 -> 12,
    MVI_0012 -> 12, A001_..._C012 -> 12. Within one card these only go up with time. 0 if none."""
    stem = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r'_(\d{4})_D$', stem)                      # DJI
    if m: return int(m.group(1))
    m = re.match(r'^G[HXLOP](\d{2})(\d{4})$', stem, re.I)   # GoPro: GX01 0012 = chapter 1 of video 12
    if m: return int(m.group(2)) * 100 + int(m.group(1))
    if re.search(r'(19|20)\d{6}[_-]?\d{6}', stem): return 0   # named by date and time: the clock gives the order
    runs = re.findall(r'\d+', stem)
    return int(runs[-1]) if runs else 0


def _tags(info):
    """Every tag in the file (format first, then streams), keys lower-cased."""
    out = {}
    for s in [info.get('format', {})] + list(info.get('streams', [])):
        for k, v in (s.get('tags') or {}).items():
            out.setdefault(k.lower(), v)
    return out


def _iso(v):
    """ISO date-time (creation_time, modification_date, Apple creationdate) -> timestamp, or None."""
    if not v or not re.match(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}', v): return None
    v = v.strip().replace(' ', 'T', 1)
    v = re.sub(r'Z$', '+00:00', v)
    v = re.sub(r'([+-]\d{2})(\d{2})$', r'\1:\2', v)        # +0100 -> +01:00
    v = re.sub(r'(\.\d{6})\d+', r'\1', v)                  # Python takes at most 6 decimals
    try:
        d = dt.datetime.fromisoformat(v)
    except ValueError:
        return None
    if d.year < 2000: return None                          # unset clock (1904 / 1970 epochs)
    return d.timestamp()


def _midnight(ts):
    d = dt.datetime.fromtimestamp(ts)
    return dt.datetime(d.year, d.month, d.day).timestamp()


def from_filename(path):
    m = re.search(r'((?:19|20)\d{6})[_-]?(\d{6})', os.path.basename(path))
    if not m: return None
    try:
        return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S').timestamp()
    except ValueError:
        return None


def from_creation_time(info):
    t = _tags(info)
    for k in ('com.apple.quicktime.creationdate', 'creation_time', 'modification_date', 'date'):
        ts = _iso(t.get(k))
        if ts is not None: return ts
    return None


def from_timecode(info, path):
    """Embedded start timecode (Sony, Canon, Blackmagic, Panasonic, ...). Timecode has no date, so the
    file's date is used for the day. Assumes time-of-day timecode; record-run timecode still works,
    because clips whose clock disagrees are placed by their own sound match."""
    tc = _tags(info).get('timecode')
    m = re.match(r'^(\d{1,2})[:;.](\d{2})[:;.](\d{2})[:;.](\d{2})$', (tc or '').strip())
    if not m: return None
    hh, mm, ss, ff = map(int, m.groups())
    fps = 30.0
    for s in info.get('streams', []):
        if s.get('codec_type') == 'video' and s.get('r_frame_rate', '0/0') != '0/0':
            a, b = s['r_frame_rate'].split('/'); fps = int(a) / int(b) if int(b) else fps; break
    day = None
    t = _tags(info)
    for k in ('creation_time', 'modification_date', 'date'):
        ts = _iso(t.get(k))
        if ts is not None: day = _midnight(ts); break
    if day is None: day = _midnight(os.path.getmtime(path)) if os.path.exists(path) else 0
    return day + hh * 3600 + mm * 60 + ss + ff / max(1.0, round(fps))


def from_bwf(info, path):
    """Broadcast WAV: time_reference is the start, in samples since midnight, at the file's sample rate."""
    t = _tags(info)
    if 'time_reference' not in t: return None
    try: samples = int(t['time_reference'])
    except ValueError: return None
    sr = 48000
    for s in info.get('streams', []):
        if s.get('codec_type') == 'audio' and s.get('sample_rate'):
            sr = int(s['sample_rate']); break
    day = None
    for k in ('date', 'origination_date'):
        v = (t.get(k) or '').strip().replace(':', '-').replace('/', '-')
        try: day = dt.datetime.strptime(v[:10], '%Y-%m-%d').timestamp(); break
        except ValueError: pass
    if day is None: day = _midnight(os.path.getmtime(path)) if os.path.exists(path) else 0
    return day + samples / float(sr)


def from_file_date(info, path):
    """Last resort: file modified time minus duration (most devices close the file when recording stops).
    Only right if the files were copied in a way that keeps their dates."""
    if not os.path.exists(path): return None
    dur = float(info.get('format', {}).get('duration') or 0)
    return os.path.getmtime(path) - dur


def clock_start(info, path, camera=True, source='auto'):
    """(start timestamp, which source it came from). Never None: falls back to the file date."""
    finders = {
        'filename': lambda: from_filename(path),
        'creation_time': lambda: from_creation_time(info),
        'timecode': lambda: from_timecode(info, path),
        'bwf': lambda: from_bwf(info, path),
        'file_date': lambda: from_file_date(info, path),
    }
    if source not in CLOCK_SOURCES: raise ValueError(f'unknown clock_source {source!r}; use one of {CLOCK_SOURCES}')
    if source != 'auto':
        order = [source]
    elif camera:
        order = ['filename', 'creation_time', 'timecode']
    else:
        order = ['bwf', 'creation_time', 'filename']
    for name in order + ['file_date']:
        ts = finders[name]()
        if ts is not None: return ts, name
    return 0.0, 'none'
