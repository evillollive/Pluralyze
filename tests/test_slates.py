"""The slate tools on a two-camera shoot with clear claps, with and without a recorder.

slatecheck.py must pick the clap frame using each camera's own frame rate (25 fps here, not 29.97),
and both tools must work when there is no recorder (they then listen to the reference camera).
Needs ffmpeg and numpy."""
import os, re, sys, glob, shutil, subprocess, tempfile, unittest
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synth import SR, ROOT, sound, write_audio, write_video, hms, run

CLAP = 2.0          # seconds into the take
TAKE = (10 * 3600, 20.0)


def take_sound(rng):
    x = sound(TAKE[1], rng) * 0.05                      # quiet room tone
    x[:int(CLAP * SR)] *= 0.2
    i = int(CLAP * SR); x[i:i + 400] += rng.standard_normal(400) * 0.95   # the slate
    return x


class SlateTools(unittest.TestCase):
    def build(self, with_recorder):
        work = tempfile.mkdtemp(prefix='pluralyze_slates_'); self.addCleanup(shutil.rmtree, work, True)
        day = os.path.join(work, 'media', 'Day1'); rng = np.random.default_rng(4)
        x = take_sound(rng); t0 = TAKE[0]
        if with_recorder:
            os.makedirs(os.path.join(day, 'Sound')); write_audio(os.path.join(day, 'Sound', 'T001.WAV'), x, time_ref=t0)
        os.makedirs(os.path.join(day, 'Camera A')); os.makedirs(os.path.join(day, 'Camera B'))
        a = x[int(0.3 * SR):int(18.3 * SR)] * 0.8 + rng.standard_normal(int(18 * SR)) * 0.002
        write_video(os.path.join(day, 'Camera A', f'DJI_20260101{hms(t0 + 0.3 + 77)}_0001_D.MP4'), a)
        b = x[int(0.5 * SR):int(18.5 * SR)] * 0.8 + rng.standard_normal(int(18 * SR)) * 0.002
        write_video(os.path.join(day, 'Camera B', 'C0001.MXF'), b, rate='25', meta=['-timecode', '09:00:00:00'])
        run(work, {"media_root": os.path.join(work, 'media'), "cameras": {"A": "Camera A", "B": "Camera B"},
                   "audio_folders": ["Sound"] if with_recorder else []})
        return work

    def tool(self, work, script, *args):
        env = dict(os.environ, PLURALYZE_CONFIG=os.path.join(work, 'pluralyze.json'))
        return subprocess.run([sys.executable, os.path.join(ROOT, 'pluralyze', script), os.path.join(work, 'cache', 'Day1'), *args],
                              cwd=os.path.join(work, 'media'), env=env, check=True, capture_output=True, text=True).stdout

    def check(self, with_recorder):
        work = self.build(with_recorder)
        self.tool(work, 'slatecheck.py', os.path.join(work, 'sc'), '4')
        strips = {os.path.basename(p) for p in glob.glob(os.path.join(work, 'sc', '*.jpg'))}
        b = [s for s in strips if '_B_' in s]
        self.assertEqual(len(b), 1, strips)
        frame = int(re.search(r'_f(\d+)\.jpg$', b[0]).group(1))
        self.assertLessEqual(abs(frame - round((CLAP - 0.5) * 25)), 1, b[0])      # 25 fps clip
        if with_recorder:
            a = [s for s in strips if '_A_' in s]; self.assertEqual(len(a), 1, strips)
            self.assertLessEqual(abs(int(re.search(r'_f(\d+)\.jpg$', a[0]).group(1)) - round((CLAP - 0.3) * 30000 / 1001)), 1)
        out = self.tool(work, 'slates.py', os.path.join(work, 'sl'))
        self.assertTrue(glob.glob(os.path.join(work, 'sl', 'sheet_*.jpg')), out)

    def test_with_recorder(self):
        self.check(True)

    def test_without_recorder(self):
        self.check(False)


if __name__ == '__main__':
    unittest.main()
