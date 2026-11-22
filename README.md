# Pluralyze (with a y)

Multi-camera audio sync for Premiere Pro and FilmCraft. Point it at a shoot with two cameras and a separate audio recorder. It lines everything up by sound, then writes an organized project you can import in one step: scene bins, a synced sequence for every take, and one stacked timeline per shoot day.

It was built to sync a 27-day narrative short: 2,570 camera clips and about 1,400 recorder files. Mismatched clocks, a camera clock that jumped 14 hours mid-day, and swapped cards were all handled. Spot checks on slates landed the clap on the right frame, or within one frame.

> **Status: early.** Pluralyze works and has synced a full 27-day shoot, but so far only with DJI cameras and BWF recorders (Zoom H6), two cameras at a time. Broader camera support is next. See [Roadmap](#roadmap).

## What you get

For each day folder:
- **`<day>_SYNC.xml`**: one stacked, non-multicam timeline. V1 is Camera A, V2 is Camera B, A1 is the recorder, then each camera's own audio. Dead time between setups is cut to 5-second gaps, and anything that overlaps keeps its real sync.
- **`<day>_SYNC_report.csv`**: every file, where it landed, how it was synced, and anything worth checking.

For the whole shoot:
- **`<name>_PROJECT_Premiere.xml`** and **`<name>_PROJECT_FilmCraft.xml`**, with these bins:
  - `01 Scenes`: one bin per scene and setup, holding the labelled clips (`Sc 33-A Tk 2 Cam A`) and a synced sequence per take (`Sc 33-A Tk 2 SYNC`). Needs slate labels: see [Slate labels](#slate-labels-optional).
  - `02 B-roll & Unslated`: camera clips with no slate, by day and camera.
  - `03 Day Sequences`: the stacked day timelines.
  - `04 Source by Day`: every file, by day and camera.

## How it syncs

1. **Rough placement from clocks.** It reads each camera clip's start time (DJI file names) and each recorder file's start time (BWF `time_reference`).
2. **Waveform match.** Each camera clip's sound is matched against the recorder's sound for that session to find the real offset between the camera's clock and the recorder's.
3. **Clock jumps.** It follows each camera's offset in segments along its file numbers, so a camera clock that jumps or gets reset mid-day doesn't break anything.
4. **Local search.** Each clip is searched within ±3 seconds of its predicted spot. Clips shot while the recorder wasn't rolling are synced to the other camera where possible. Otherwise they're placed by clock and flagged.
5. **File order.** Within a camera folder, file numbers only go up with time. Matches that break that order (usually a wrong take of a repeated scene) are rejected and flagged.
6. **Fine sync.** Several short windows per clip, at sample level, plus a drift check from the start to the end of long takes.
7. **Picture correction.** Some cameras' own audio lags their picture (DJI MP4 audio runs 42.6 ms behind). Set that per camera and Pluralyze shifts the picture to match.

## Requirements

- macOS or Linux
- Python 3.10+ with `numpy` and `scipy`
- `ffmpeg` and `ffprobe`

On a Mac with [Homebrew](https://brew.sh):

```
brew install ffmpeg python
pip3 install numpy scipy
```

## Quick start

1. **Download Pluralyze:**
   ```
   git clone https://github.com/evillollive/Pluralyze.git
   cd Pluralyze
   ```
2. **Copy `examples/pluralyze.example.json`** somewhere and edit it for your shoot:
   - `media_root`: the folder that holds your day folders.
   - `volume_root`: the same folder as your edit machine will see it. This is the path written into the XML. If you sync on one Mac and edit on another, keep the drive name the same.
   - `day_folders`: patterns for the day folders, e.g. `["Day*"]`.
   - `cameras`: camera id and subfolder name inside each day folder, e.g. `{"A": "Camera A", "B": "Camera B"}`.
   - `audio_folders`: recorder subfolder(s) inside each day folder.
   - `av_offset_seconds`: per camera, how far its own audio lags its picture. Use `0.0426` for DJI MP4s, `0` if unsure.
3. **Run it:**
   ```
   python3 pluralyze/run.py /path/to/pluralyze.json
   ```
   Add `--day Day03` to run a single day folder.
4. **Import:** outputs go to `_PLURALYZE/` inside `media_root`.
   - **Premiere:** File > Import, then choose `<name>_PROJECT_Premiere.xml`. Pick **Keep existing settings** if asked.
   - **FilmCraft:** File > Import, then choose `<name>_PROJECT_FilmCraft.xml`. Large projects take a minute or two to appear.

## Checking the sync

- **`slatecheck.py`** finds the clap on the recorder near the start of synced clips and cuts a 7-frame strip from the camera around the predicted clap frame. If the sticks close on the middle frame, the sync is right.
- **`verify.py`** compares overlapping Camera A and Camera B clips directly, with no recorder involved, as an independent check.
- **The report CSVs** flag clock-only placements, file-order conflicts, rotated clips, unusual frame rates, drift over one frame, and unreadable files.

## Slate labels (optional)

To name clips by scene and take (run these from inside `media_root`, with `PLURALYZE_CONFIG` set to your settings file):

1. Run `slates.py <cache_dir> <out_dir>`. It writes contact sheets with one numbered frame per slated take.
2. Read the slates into `slate_readings.csv`, with columns `sheet_no,file,camera,reading,scene,take,unsure`. This can be done by hand, or with an AI assistant that can read images.
3. Run `labels.py <cache_dir> <slate_readings.csv>`. Clips with no slate of their own take the label from the other camera or the recorder on the same take.
4. Run `run.py` again to rebuild the XMLs with names.

The last letter on a slate is treated as the setup letter: `23BA` becomes `Sc 23B-A`.

## Roadmap

- Any number of cameras, and more camera brands (embedded timecode; Sony, Canon, Blackmagic and iPhone metadata)
- Recorders without BWF timestamps
- Picture-to-audio offset measured automatically per camera
- Sequence frame rate taken from the footage (currently 29.97)
- A sample test shoot in the repo
- A simple Mac app

## Not affiliated

Pluralyze is an independent open source project. It isn't affiliated with or endorsed by Maxon, Red Giant, PluralEyes, Adobe, or ArtCraft/FilmCraft. Those names belong to their owners.

## License

Copyright (C) 2026 Alex Perrault. Licensed under the GNU Affero General Public License v3.0 or later. See [LICENSE](LICENSE).
