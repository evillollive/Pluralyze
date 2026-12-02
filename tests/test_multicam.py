"""End-to-end: four cameras of different makes in one shoot, with and without a recorder.

Camera A: DJI MP4, start time in the file name.
Camera B: Sony-style MXF (C0001.MXF), start time only in its embedded timecode.
Camera C: phone-style vertical MOV (IMG_0001.MOV), start time in creation_time, clock in another time zone.
Camera D: plain MP4 with no metadata at all, start time from the file date.
Recorder: BWF WAV at 96 kHz.

Every camera's clock is wrong by a different amount. Each clip must land within one frame of the truth.
Needs ffmpeg and numpy."""
import os, sys, csv, shutil, tempfile, unittest, datetime as dt
import xml.etree.ElementTree as ET
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth import SR, FRAME, sound, write_audio, write_video, hms, run

MIDNIGHT = dt.datetime(2026, 1, 1).timestamp()
TAKES = [(10 * 3600, 70.0), (10 * 3600 + 120, 70.0)]                      # recorder clock, seconds since midnight
CLOCK_ERR = {'A': 313.0, 'B': -127.4, 'C': -5 * 3600 + 41.3, 'D': 1000.6}  # how wrong each camera's clock is
STARTS = {'A': [4.0, 6.5], 'B': [9.25, 3.1], 'C': [1.5, 12.0], 'D': [7.7, 2.2]}
FOLDERS = {'A': 'Camera A', 'B': 'Sony FX3', 'C': 'iPhone', 'D': 'Cam D'}
LENGTH = 40.0


def read(path):
    with open(path) as f: return f.read()


def build_shoot(work, rng, cams, with_recorder=True):
    """Returns {file name: true start on the recorder clock (seconds since midnight)}."""
    day = os.path.join(work, 'media', 'Day1')
    rec = [(t0, sound(dur, rng)) for t0, dur in TAKES]
    if with_recorder:
        os.makedirs(os.path.join(day, 'Sound'))
        for k, (t0, x) in enumerate(rec):
            write_audio(os.path.join(day, 'Sound', f'T{k + 1:03d}.WAV'), x, sr=96000, time_ref=t0)
    truth = {}
    for cam in cams:
        folder = os.path.join(day, FOLDERS[cam], 'CARD1'); os.makedirs(folder)
        open(os.path.join(folder, 'notes.txt'), 'w').close()            # not media: must be ignored
        for k, (t0, x) in enumerate(rec):
            s = STARTS[cam][k]
            clip = x[int(s * SR):int((s + LENGTH) * SR)] * 0.7 + rng.standard_normal(int(LENGTH * SR)) * 0.01
            clock = t0 + s + CLOCK_ERR[cam]                                # what the camera thinks
            stamp = dt.datetime.fromtimestamp(MIDNIGHT + clock)
            if cam == 'A':
                name = f'DJI_20260101{hms(clock)}_{k + 1:04d}_D.MP4'
                write_video(os.path.join(folder, name), clip)
            elif cam == 'B':
                name = f'C{k + 1:04d}.MXF'
                tc = f'{stamp:%H:%M:%S}:{int((clock % 1) * 25):02d}'
                write_video(os.path.join(folder, name), clip, rate='25', meta=['-timecode', tc])
            elif cam == 'C':
                name = f'IMG_{k + 1:04d}.MOV'
                write_video(os.path.join(folder, name), clip, size='360x640',
                            meta=['-metadata', f'creation_time={stamp:%Y-%m-%dT%H:%M:%S}.{int((clock % 1) * 1e6):06d}'])
            else:
                name = f'clip{k + 1:04d}.mp4'
                p = os.path.join(folder, name); write_video(p, clip)
                os.utime(p, (MIDNIGHT + clock + LENGTH,) * 2)              # file closed when recording stopped
            truth[name] = t0 + s
    return truth


class MultiCamera(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix='pluralyze_multicam_')
        self.addCleanup(shutil.rmtree, self.work, True)

    def test_four_mixed_cameras_with_recorder(self):
        truth = build_shoot(self.work, np.random.default_rng(11), 'ABCD')
        placed, P = run(self.work, {"media_root": os.path.join(self.work, 'media'),
                                    "cameras": {k: FOLDERS[k] for k in 'ABCD'}, "audio_folders": ["Sound"]})
        self.assertEqual(P['reference'], 'Z')
        want_src = {'A': 'filename', 'B': 'timecode', 'C': 'creation_time', 'D': 'file_date'}
        for name, t in truth.items():
            r = placed[name]
            self.assertEqual(r['clock_source'], want_src[r['kind']], name)
            self.assertEqual(r['method'], 'waveform', name)
            self.assertLessEqual(abs((r['start'] - MIDNIGHT) - t), FRAME, f"{name} off by {(r['start'] - MIDNIGHT - t) * 1000:.1f} ms")
        recs = [r for r in P['items'] if r['kind'] == 'Z']
        self.assertEqual(len(recs), 2)
        for r in recs:   # 96 kHz BWF read at its own sample rate, not assumed 48 kHz
            self.assertAlmostEqual(r['clock'] - MIDNIGHT, TAKES[int(os.path.basename(r['path'])[1:4]) - 1][0], places=3)
        self.assertNotIn('notes.txt', placed)

        out = os.path.join(self.work, 'media', '_PLURALYZE')
        xml = read(os.path.join(out, 'Day1', 'Day1_SYNC.xml')); ET.fromstring(xml.split('\n', 2)[2])   # well-formed
        video = xml[xml.index('</format>'):xml.index('<audio><numOutputChannels>')]
        self.assertEqual(video.count('<track>'), 4)                       # one video track per camera
        rows = list(csv.DictReader(read(os.path.join(out, 'Day1', 'Day1_SYNC_report.csv')).splitlines()))
        self.assertEqual({r['source'] for r in rows}, {'Camera A', 'Sony FX3', 'iPhone', 'Cam D', 'Recorder'})
        self.assertEqual({r['track'] for r in rows}, {'V1', 'V2', 'V3', 'V4', 'A1'})
        proj = read(os.path.join(out, 'media_PROJECT_FilmCraft.xml')); ET.fromstring(proj.split('\n', 2)[2])
        self.assertIn('<project><name>media</name>', proj)
        for folder in FOLDERS.values():
            self.assertIn(f'<name>{folder}</name>', proj)

    def test_three_cameras_no_recorder(self):
        truth = build_shoot(self.work, np.random.default_rng(5), 'ABC', with_recorder=False)
        placed, P = run(self.work, {"media_root": os.path.join(self.work, 'media'),
                                    "cameras": {k: FOLDERS[k] for k in 'ABC'}, "audio_folders": []})
        self.assertEqual(P['reference'], 'A')
        for name in truth:
            self.assertEqual(placed[name]['method'], 'reference' if placed[name]['kind'] == 'A' else 'waveform', name)
        self.check_against_reference(truth, placed, 'A')
        self.assertTrue(os.path.exists(os.path.join(self.work, 'media', '_PLURALYZE', 'media_PROJECT_Premiere.xml')))

    def test_reference_camera_setting(self):
        truth = build_shoot(self.work, np.random.default_rng(3), 'AC', with_recorder=False)
        placed, P = run(self.work, {"media_root": os.path.join(self.work, 'media'), "reference_camera": "C",
                                    "cameras": {k: FOLDERS[k] for k in 'AC'}, "audio_folders": []})
        self.assertEqual(P['reference'], 'C')
        self.check_against_reference(truth, placed, 'C')

    def check_against_reference(self, truth, placed, ref):
        """With no recorder, each take is synced to the reference camera's clip of that take. (The reference
        clips themselves sit where its clock says, which may only be accurate to the second.)"""
        refs = {n: t for n, t in truth.items() if placed[n]['kind'] == ref}
        for name, t in truth.items():
            rn = min(refs, key=lambda n: abs(refs[n] - t))               # same take
            err = (placed[name]['start'] - placed[rn]['start']) - (t - refs[rn])
            self.assertLessEqual(abs(err), FRAME, f'{name} off by {err * 1000:.1f} ms')


if __name__ == '__main__':
    unittest.main()
