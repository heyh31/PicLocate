# PicLocate

[简体中文](README-build-zh.md) | English · [Project overview](README.md)

[PicLocate](https://github.com/heyh31/PicLocate) estimates where you took each photo by matching its capture time to a GPX or CSV track. Review the matches, adjust a pin on the map, then write the GPS coordinates to your photos.

**Viewing and matching photos leave your files unchanged.** PicLocate updates a photo at its original path only after you confirm that you want to write or remove its location. By default, it saves a backup before the first change.

On macOS and Windows, you can review tracks, adjust coordinates and edit location tags offline. Only **Street Map** needs an internet connection to load OpenStreetMap tiles.

**To switch to English**, click the gear in the upper-right corner. In **通用** (General), set **语言** (Language) to **English**.

## Match photos to a track

1. Click **Choose Photos** and **Choose Tracks**. You can select multiple photos and mix timestamped GPX and CSV files. The folder button next to **Tracks** loads all GPX and CSV files directly in that folder, skipping subfolders. On macOS, you can also drag photos and tracks into the window together.
2. Under **Camera Time**, set **Time zone** to the time zone the camera used. If its clock was 30 seconds slow, enter `30` in **Clock offset**. If it was 30 seconds fast, enter `-30`.
3. Click **Match Photos** or press `⌘ Enter` on macOS or `Ctrl+Enter` on Windows. Click a row or press ↑ or ↓ to compare each photo with its capture time, coordinates and track. You can also preview unmatched photos.
4. Review the location in **Offline** mode or switch to **Street Map** to check landmarks. Drag the pin or click the map to adjust the location. **Reset** restores the automatic match for that photo.
5. Check the photos you want to update and click **Write Selected**. Review the filenames, coordinates and backup option, then click **Write**. **Write All** includes every eligible match, even photos hidden by the current filter. Both commands skip unmatched photos and photos you have already updated or cleared in this matching session.

Changing files or matching rules clears the results and manual adjustments. Running **Match Photos** again also resets them. If a file changes or gets replaced after matching, match it again before writing.

## Desktop settings

On macOS and Windows, click the gear in the upper-right corner. You can also choose **PicLocate → Settings…** or press `⌘,` on macOS, or press `Ctrl+,` on Windows. The **User Guide** tab covers matching, previews and location edits. **About** shows the app and ExifTool versions and links to the [GitHub project](https://github.com/heyh31/PicLocate).

| General setting | Default | What it changes |
| --- | --- | --- |
| Language | 简体中文 (Simplified Chinese) | Switch to English immediately. You can keep working with the current matches. |
| Default map | Offline | **Street map (online)** automatically loads OpenStreetMap tiles for photos with coordinates. The buttons on the map change only the current view. |
| Coordinate format | Decimal degrees | **Degrees, minutes, seconds** changes the display only. Manual adjustments and the precision of saved coordinates stay the same. |
| Back up originals before the first change | On | Sets the initial checkbox state when writing or removing locations. You can override it for each operation. |

PicLocate saves these four settings automatically. The settings file contains no photos, coordinates or file paths.

- macOS — `~/Library/Application Support/PicLocate/preferences.json`
- Windows — `%LOCALAPPDATA%\PicLocate\preferences.json`

## Remove a location from one photo

1. Choose photos and click **View Locations**. You can do this without a track. If you already have matching results, click the row for the photo you want to edit.
2. Check the preview, then click **Remove GPS…** in the upper-right corner. **Only the previewed photo changes**, even when several rows are checked.
3. Review the filename, location and backup option, then click **Remove**. PicLocate removes the photo from the pending writes for this session. Run **Match Photos** again to give it a new location.

On Linux, click **清除单张照片位置…** (remove location from one photo), choose a file and check its path in the confirmation dialog.

PicLocate removes EXIF GPS data and common coordinate, capture location and place name tags in embedded XMP, IPTC and QuickTime metadata. Removing tags cannot restore GPS values that were previously overwritten. Captions, keywords, manufacturer-specific fields, external XMP files, other copies and backups may still contain location information. Check the file you intend to share.

## CSV tracks

Use a comma-separated UTF-8 file. Column order and header capitalization do not matter. PicLocate ignores extra columns.

| Column | Required | Meaning |
| --- | --- | --- |
| `timestamp` | Yes | Unix time in seconds, fractional seconds or milliseconds. PicLocate converts it directly to UTC without applying the camera time zone. |
| `longitude`, `latitude` | Yes | Longitude and latitude in decimal degrees, used as supplied. |
| `altitude` | No | Elevation in meters. Blank or invalid values count as unknown. |
| `deleted` | No | Any nonzero value marks a deleted point, which PicLocate skips. |

Each CSV file is a separate track. PicLocate sorts the points by time and never interpolates across files. If you exported the same track as both GPX and CSV, choose just one copy.

## Photo and RAW previews

On macOS and Windows, click the photo or press **Space** to open a larger view. Use ← and → to browse. Click the photo to zoom in, drag to pan and click again to fit the image to the window. Press **Esc** or **Space** to close the viewer.

PicLocate uses the system image decoder for ordinary photos. For RAW files such as DNG, CR2, CR3, NEF, ARW, RAF and RW2, it prefers the camera’s embedded preview and respects EXIF orientation. macOS can also use its system RAW decoder for supported formats. Windows relies on a readable embedded JPEG for RAW previews. Preview quality depends on camera settings and system support. You can still review tracks and matches if a preview is unavailable.

PicLocate generates previews locally on demand and caches up to six recent small previews. The longest side is limited to 1,120 pixels beside the map and 3,000 pixels in the larger viewer. No preview files are saved in your photo folder.

## Install and run

### Packaged apps

On macOS, open the DMG and drag **PicLocate** to **Applications**. On Windows, run `PicLocate.exe`. The packages include Python, ExifTool and time zone data. macOS uses the system WebKit and `/usr/bin/perl`. Windows requires the Microsoft Edge WebView2 Runtime. See [Building the desktop apps](#build-the-desktop-apps) for packaging commands and test build limitations.

### Run from source

You need **Python 3.10 or later**, [ExifTool](https://exiftool.org/) and time zone data. Conda is optional.

| Platform | Preparation |
| --- | --- |
| macOS | macOS 12.3 or later is recommended. Install the Xcode Command Line Tools with `xcode-select --install`. With Homebrew, install ExifTool using `brew install exiftool`. |
| Windows | Install the WebView2 Runtime. Extract ExifTool, rename `exiftool(-k).exe` to `exiftool.exe`, keep the `exiftool_files` folder beside it and add the containing directory to `PATH`. |
| Debian / Ubuntu | The Linux interface uses Tk. Run `sudo apt install python3-venv python3-tk libimage-exiftool-perl tzdata`. |

Run these commands from the project root. On Windows, use `py -3 -m venv .venv` for the first command and `.\.venv\Scripts\Activate.ps1` in PowerShell for the second.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m geolocate --check
python -m geolocate
```

Once installed, you can launch the app with `piclocate`. If your environment already has the dependencies, you can also run `python app.py` from the project root.

- On Windows, installation automatically adds `tzdata` and `pywebview`.
- On macOS, the first launch from source compiles the Swift window component and caches it in `~/Library/Caches/org.piclocate.desktop/`. The DMG includes the compiled component.
- On Linux, run `python -m tkinter` to check whether the current interpreter has Tk support.
- If ExifTool is outside `PATH`, set `LOCATE_EXIFTOOL` to its executable path. Source builds also recognize a local `vendor/Image-ExifTool-*/exiftool` or, on Windows, `vendor/**/exiftool*.exe`. The repository does not include those files.

## How matching works

1. **Capture time.** PicLocate tries `DateTimeOriginal`, then `CreateDate`, then `ModifyDate`. An explicit UTC offset in the photo takes precedence. Otherwise, PicLocate uses the camera time zone, which defaults to `Asia/Shanghai`. It corrects the clock offset before converting the time to UTC. If a daylight saving transition repeats or skips a local time and the photo lacks an explicit offset, PicLocate skips that photo.
2. **Track points.** PicLocate reads GPX `trkpt` elements. It treats timestamps without a time zone as UTC and skips points with missing times or invalid coordinates. Each file and track segment is matched independently.
3. **Exact matches and interpolation.** A matching timestamp gives the recorded position directly. Otherwise, PicLocate interpolates linearly by time between two points in the same segment. **Max. time gap** defaults to **10 minutes**. If several pairs of points span the capture time, PicLocate uses the pair with the shortest time gap. Across the ±180° meridian, it takes the shorter route. If only one endpoint has an altitude, it uses that value.
4. **Nearest point.** If interpolation is unavailable, PicLocate uses the point closest in time, up to **2 minutes** away by default. Set **Nearest point** to `0` to disable this fallback. Photos outside the tolerance remain unmatched and are skipped when writing.

For example, if the adjacent points were recorded at 10:00 and 10:02 and the corrected photo time is 10:01, the estimate is the midpoint. The confidence rating reflects the time interval. The actual route may have curved between those points.

## Backups and recovery

PicLocate edits a temporary copy in the same directory as the original. Writing GPS updates latitude, longitude, altitude, UTC date and time, and the WGS-84 map datum. If the track has no altitude, PicLocate removes any previous GPS altitude.

Before replacing the original, PicLocate reads back the coordinates or checks that the targeted location tags are gone. It compares the file type, available image dimensions, orientation and capture times, as well as the image data hash when ExifTool supports it. If verification fails, the original stays in place. After verification, PicLocate makes the requested backup, checks that the original has not changed and atomically replaces it at the same path. A batch runs one photo at a time.

**If you turn off backups, you may be unable to undo the change.** On macOS and Windows, the confirmation dialog starts with your **General** backup preference. Clearing the checkbox changes the button to **Write Without Backup** or **Remove Without Backup** for that operation only. On Linux, use the backup checkbox in the main window.

With backups off, PicLocate stops before replacing the original if ExifTool cannot provide a SHA-256 image data hash for the format. This hash covers only image content that ExifTool recognizes. It cannot verify all auxiliary data or protect against disk failure.

- With backups enabled, PicLocate creates `photo.jpg.locate-backup` beside `photo.jpg` before replacing it, provided the backup does not already exist. Later edits never overwrite or delete that backup. Allow enough disk space for both the working copy and the backup. Other hard links to the original file retain its previous contents.
- **To restore a photo**, quit PicLocate, move the current photo elsewhere, copy the backup and remove the `.locate-backup` suffix from the copy.
- Format support depends on ExifTool. Test on a copy first when using an unfamiliar format or RAW files from a new camera.

## Maps and privacy

The macOS and Windows apps bundle [Leaflet](geolocate/web/leaflet/LICENSE) and the interface assets. The default offline map plots track points from 15 minutes before to 15 minutes after the photo time on a latitude and longitude grid. Moving a pin updates the preview. Writing the new coordinates requires confirmation.

**Street Map** requests [OpenStreetMap](https://www.openstreetmap.org/copyright) tiles for the visible area. PicLocate ships without offline street data and does not prefetch tiles in bulk. When you use Street Map, the tile service can see your IP address and the area you are viewing. Switching photos may request tiles for another area. Photos, EXIF metadata and track files are processed locally. See the [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/).

On Linux, **地图校准（联网）** (adjust on the map online) opens a temporary local page in your browser. It loads Leaflet from `unpkg.com` and requests OpenStreetMap tiles. Click **应用到 PicLocate** (apply to PicLocate) to send the coordinates back to the app. Skip this step to stay fully offline.

## Build the desktop apps

Build on the target operating system with a clean virtual environment. Run the commands from the project root. The [build guide](BUILDING.md) lists the tools, checks and distribution steps for each platform.

**macOS** — Install the Xcode Command Line Tools and extract the [ExifTool Perl distribution](https://exiftool.org/). Replace the example path with the extracted directory.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[build]'
scripts/build_macos.sh vendor/Image-ExifTool-13.55
```

The script creates `dist/PicLocate-macOS-<architecture>.dmg`. The target architecture matches the Python interpreter used to build the app. This local test build uses an ad hoc signature and has no Developer ID signature or Apple notarization.

**Windows** — Use 64-bit Python, PowerShell and the WebView2 Runtime. Extract the [Windows ExifTool distribution](https://exiftool.org/) and pass the directory containing the executable and `exiftool_files`.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install '.[build]'
.\scripts\build_windows.ps1 -ExifToolDir 'C:\tools\exiftool'
```

The script creates `dist\PicLocate.exe` without code signing. The Windows startup check verifies the resources, time zone data, ExifTool and the pywebview import. Open the app on the target system to test WebView2 interactions.

## License

PicLocate uses the [GNU General Public License, version 3 (GPLv3)](LICENSE). When distributing a DMG or EXE, provide the complete corresponding source code and build scripts for that version on the same download page.

Third-party components retain their own licenses. The built-in map uses [Leaflet under the BSD 2-Clause license](geolocate/web/leaflet/LICENSE). The packaged apps include [ExifTool](https://exiftool.org/), developed by Phil Harvey. Its location database uses data derived from [GeoNames](https://www.geonames.org/export/).

## Development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
LOCATE_RUN_GUI_TESTS=1 python -m unittest discover -s tests -v
```

Tests use temporary, generated data. Tests that read and write real files with ExifTool are skipped if ExifTool is unavailable. Set `LOCATE_RUN_GUI_TESTS=1` to include Tk window tests. On macOS, `python -m geolocate --check` loads the local page in a hidden window and checks the map controls and communication with Python.

### Project layout

All paths below are relative to `geolocate/`.

| Files | Responsibilities |
| --- | --- |
| `tracks.py`, `gpx.py`, `matching.py` | Stream CSV and GPX files, index track segments and match timestamps |
| `exif.py`, `preview.py` | Run ExifTool, parse metadata, extract embedded JPEGs and verify edits |
| `models.py`, `workflow.py` | Define the data models and handle batch analysis and writing |
| `desktop.py`, `preferences.py`, `web/` | Manage desktop sessions, settings, photo lists, the built-in map and location adjustments |
| `macos.py`, `native/Locate.swift` | Handle the macOS window, drag and drop, file selection and WebKit messages |
| `webview_host.py` | Connect the Windows desktop app to WebView2 |
| `ui/`, `map_editor.py`, `map.html` | Provide the Linux Tk interface and browser map sessions |

### Preview matches in Python

You can preview matches in a script without opening a window or changing any photos. `load_track_files(paths)` accepts GPX and CSV files together. The original `load_gpx_files(paths)` API remains available.

```python
from geolocate import ExifTool, MatchSettings, analyze_files

rows, index = analyze_files(
    ["photo.jpg"], ["track.csv"], MatchSettings(timezone_name="Asia/Shanghai"), ExifTool()
)
for row in rows:
    print(row.metadata.path.name, row.status)
    if row.match:
        print(row.match.latitude, row.match.longitude)
```
