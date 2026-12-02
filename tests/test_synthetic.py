"""End-to-end test on a synthetic shoot with known answers: the original two-camera DJI + BWF case.

Builds one "day" with two cameras (DJI-style file names, clocks set wrong on purpose)
and a recorder (BWF WAVs with time_reference), where every camera clip is a slice of the
recorder's sound at a known moment. Runs Pluralyze and checks each clip lands within
one frame of where it really belongs. Needs ffmpeg and numpy.

    python3 -m unittest discover -s tests
"""
import os, sys, shutil, tempfile, unittest, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth import SR, FRAME, sound, write_audio, write_video, hms, run


class TwoCameraDJI(unittest.TestCase):
    def test_two_dji_cameras_and_bwf_recorder(self):
        rng = np.random.default_rng(7)
        work = tempfile.mkdtemp(prefix='pluralyze_test_')
        self.addCleanup(shutil.rmtree, work, True)
        day = os.path.join(work, 'media', 'Day1')
        for sub in ('Camera A', 'Camera B', 'Audio'):
            os.makedirs(os.path.join(day, sub))
        takes = [(10 * 3600 + 0, 70.0), (10 * 3600 + 120, 70.0)]   # recorder clock, seconds since midnight
        truth, rec = {}, []
        for k, (t0, dur) in enumerate(takes):
            x = sound(dur, rng); rec.append((t0, x))
            write_audio(os.path.join(day, 'Audio', f'ZOOM{k + 1:04d}_Tr1.WAV'), x, time_ref=t0)
        clock_err = {'A': 313.0, 'B': -127.4}                       # camera clocks wrong by different amounts
        starts = {'A': [4.0, 6.5], 'B': [9.25, 3.1]}
        for cam, sub in (('A', 'Camera A'), ('B', 'Camera B')):
            for k, (t0, x) in enumerate(rec):
                s = starts[cam][k]
                clip = x[int(s * SR):int((s + 45.0) * SR)] * (0.6 if cam == 'A' else 0.8)
                clip = clip + rng.standard_normal(len(clip)) * 0.01  # each camera hears its own room noise
                name = f'DJI_20260101{hms(t0 + s + clock_err[cam])}_{k + 1:04d}_D.MP4'
                write_video(os.path.join(day, sub, name), clip)
                truth[name] = t0 + s
        placed, _ = run(work, {"media_root": os.path.join(work, 'media'),
                               "cameras": {"A": "Camera A", "B": "Camera B"}, "audio_folders": ["Audio"]})
        midnight = dt.datetime(2026, 1, 1).timestamp()
        for name, want in truth.items():
            r = placed[name]
            self.assertEqual(r['method'], 'waveform', name)
            self.assertLessEqual(abs((r['start'] - midnight) - want), FRAME, name)
        out = os.path.join(work, 'media', '_PLURALYZE')
        for f in ('Day1/Day1_SYNC.xml', 'Day1/Day1_SYNC_report.csv', 'media_PROJECT_Premiere.xml', 'media_PROJECT_FilmCraft.xml'):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)


if __name__ == '__main__':
    unittest.main()
