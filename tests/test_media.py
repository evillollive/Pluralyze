"""Unit tests: file types, start times from every kind of metadata, clip numbers, and settings."""
import os, sys, json, subprocess, tempfile, unittest, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(os.path.dirname(HERE), 'pluralyze')
sys.path.insert(0, PKG)
import media

LOCAL = lambda *a: dt.datetime(*a).timestamp()
UTC = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()


class FileTypes(unittest.TestCase):
    def test_camera_files(self):
        for f in ('DJI_0001.MP4', 'C0001.MXF', 'MVI_0001.MOV', 'IMG_0001.mov', '00001.MTS', 'clip.m2ts', 'GX010001.MP4', 'a.mkv'):
            self.assertTrue(media.is_video(f), f)
        for f in ('._C0001.MP4', 'C0001.XML', 'DJI_0001.LRF', 'DJI_0001.WAV', 'notes.txt', 'A001.braw'):
            self.assertFalse(media.is_video(f), f)

    def test_recorder_files(self):
        for f in ('ZOOM0001.WAV', 'T001.bwf', 'take.flac', 'memo.m4a', 'a.aif', 'a.mp3'):
            self.assertTrue(media.is_audio(f), f)
        for f in ('._ZOOM0001.WAV', 'ZOOM0001.hprj', 'a.mp4'):
            self.assertFalse(media.is_audio(f), f)

    def test_sibling_any_case(self):
        d = tempfile.mkdtemp(); self.addCleanup(__import__('shutil').rmtree, d)
        open(os.path.join(d, 'DJI_0001.MP4'), 'w').close(); open(os.path.join(d, 'DJI_0001.wav'), 'w').close()
        self.assertEqual(media.sibling(os.path.join(d, 'DJI_0001.MP4'), '.WAV'), os.path.join(d, 'DJI_0001.wav'))
        self.assertIsNone(media.sibling(os.path.join(d, 'DJI_0001.MP4'), '.LRF'))


class ClipNumbers(unittest.TestCase):
    def test_numbers(self):
        cases = {'DJI_20260101100517_0012_D.MP4': 12, 'C0012.MP4': 12, 'MVI_0012.MOV': 12, 'A001_08201234_C012.mov': 12,
                 'IMG_0012.MOV': 12, 'GX010012.MP4': 1201, 'GX020012.MP4': 1202, 'VID_20260101_101010.mp4': 0, 'interview.mov': 0,
                 'PXL_20260101_101010123.mp4': 0}
        for name, want in cases.items():
            self.assertEqual(media.file_number('/x/' + name), want, name)


class StartTimes(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(media.from_filename('DJI_20260101100517_0001_D.MP4'), LOCAL(2026, 1, 1, 10, 5, 17))
        self.assertEqual(media.from_filename('VID_20260101_101010.mp4'), LOCAL(2026, 1, 1, 10, 10, 10))
        self.assertIsNone(media.from_filename('C0001.MP4'))
        self.assertIsNone(media.from_filename('X_20261399_999999.mp4'))   # not a real date

    def test_creation_time(self):
        ct = lambda v, where='format': media.from_creation_time({where: {'tags': {'creation_time': v}}} if where == 'format'
                                                                else {'streams': [{'tags': {'creation_time': v}}]})
        self.assertEqual(ct('2026-01-01T10:05:13.000000Z'), UTC(2026, 1, 1, 10, 5, 13))
        self.assertEqual(ct('2026-01-01T10:05:13.1234567Z'), UTC(2026, 1, 1, 10, 5, 13, 123456))
        self.assertEqual(ct('2026-01-01 10:05:13', 'stream'), LOCAL(2026, 1, 1, 10, 5, 13))
        self.assertIsNone(ct('1904-01-01T00:00:00Z'))                      # camera clock never set
        self.assertIsNone(ct('10:00:00'))                                  # a WAV's time-only field
        apple = {'format': {'tags': {'com.apple.quicktime.creationdate': '2026-01-01T10:05:13+0100',
                                     'creation_time': '2026-01-01T09:05:20.000000Z'}}}
        self.assertEqual(media.from_creation_time(apple), UTC(2026, 1, 1, 9, 5, 13))   # iPhone: the precise one wins
        mxf = {'format': {'tags': {'modification_date': '2026-01-01T10:05:13.000000Z'}}}
        self.assertEqual(media.from_creation_time(mxf), UTC(2026, 1, 1, 10, 5, 13))

    def test_timecode(self):
        info = {'format': {'tags': {'timecode': '10:05:13:12', 'creation_time': '2026-01-01T00:30:00'}},
                'streams': [{'codec_type': 'video', 'r_frame_rate': '25/1'}]}
        self.assertAlmostEqual(media.from_timecode(info, '/nope'), LOCAL(2026, 1, 1, 10, 5, 13) + 12 / 25)
        drop = {'streams': [{'codec_type': 'video', 'r_frame_rate': '30000/1001', 'tags': {'timecode': '10:05:13;15'}},
                            {'codec_type': 'data', 'tags': {'timecode': '10:05:13;15'}}],
                'format': {'tags': {'creation_time': '2026-01-01T00:30:00'}}}
        self.assertAlmostEqual(media.from_timecode(drop, '/nope'), LOCAL(2026, 1, 1, 10, 5, 13) + 0.5)
        self.assertIsNone(media.from_timecode({'format': {'tags': {}}}, '/nope'))

    def test_bwf_uses_the_files_sample_rate(self):
        for sr in (44100, 48000, 96000, 192000):
            info = {'format': {'tags': {'time_reference': str(int(36000.5 * sr)), 'date': '2026-01-01'}},
                    'streams': [{'codec_type': 'audio', 'sample_rate': str(sr)}]}
            self.assertAlmostEqual(media.from_bwf(info, '/nope'), LOCAL(2026, 1, 1, 10, 0, 0) + 0.5, places=4)
        self.assertIsNone(media.from_bwf({'format': {'tags': {}}}, '/nope'))

    def test_auto_order_and_fallback(self):
        d = tempfile.mkdtemp(); self.addCleanup(__import__('shutil').rmtree, d)
        p = os.path.join(d, 'clip0001.mp4'); open(p, 'w').close()
        end = LOCAL(2026, 1, 1, 10, 1, 0); os.utime(p, (end, end))
        bare = {'format': {'duration': '60.0', 'tags': {}}, 'streams': []}
        self.assertEqual(media.clock_start(bare, p), (LOCAL(2026, 1, 1, 10, 0, 0), 'file_date'))
        both = {'format': {'duration': '60', 'tags': {'creation_time': '2026-01-01T08:00:00Z', 'timecode': '01:00:00:00'}}, 'streams': []}
        self.assertEqual(media.clock_start(both, p)[1], 'creation_time')
        self.assertEqual(media.clock_start(both, p, source='timecode')[1], 'timecode')
        dji = os.path.join(d, 'DJI_20260101100517_0001_D.MP4'); open(dji, 'w').close()
        self.assertEqual(media.clock_start(both, dji), (LOCAL(2026, 1, 1, 10, 5, 17), 'filename'))
        wav = {'format': {'duration': '60', 'tags': {'time_reference': '0', 'date': '2026-01-01', 'creation_time': '2026-01-01T08:00:00Z'}},
               'streams': [{'codec_type': 'audio', 'sample_rate': '48000'}]}
        self.assertEqual(media.clock_start(wav, p, camera=False), (LOCAL(2026, 1, 1), 'bwf'))
        with self.assertRaises(ValueError):
            media.clock_start(bare, p, source='sundial')


class Settings(unittest.TestCase):
    def load(self, cfg):
        d = tempfile.mkdtemp(); self.addCleanup(__import__('shutil').rmtree, d)
        path = os.path.join(d, 'p.json')
        with open(path, 'w') as f: json.dump(cfg, f)
        code = 'import json, config; print(json.dumps([config.CAMS, config.CFG["clip_names"], config.source_name("C")]))'
        r = subprocess.run([sys.executable, '-c', code], cwd=PKG, env=dict(os.environ, PLURALYZE_CONFIG=path),
                           capture_output=True, text=True)
        return r

    def test_any_number_of_cameras(self):
        r = self.load({"cameras": {"A": "Cam A", "B": "Cam B", "C": "Sony FX3", "D": "iPhone"}})
        cams, names, cname = json.loads(r.stdout)
        self.assertEqual(cams, ['A', 'B', 'C', 'D'])
        self.assertEqual(names['D'], 'Cam D'); self.assertEqual(names['Z'], 'Audio'); self.assertEqual(cname, 'Sony FX3')

    def test_camera_list_shorthand(self):
        cams, _, cname = json.loads(self.load({"cameras": ["A cam", "B cam", "C cam"]}).stdout)
        self.assertEqual(cams, ['A', 'B', 'C']); self.assertEqual(cname, 'C cam')

    def test_z_is_reserved(self):
        r = self.load({"cameras": {"A": "Cam A", "Z": "Cam Z"}})
        self.assertNotEqual(r.returncode, 0); self.assertIn('reserved', r.stderr)


if __name__ == '__main__':
    unittest.main()
