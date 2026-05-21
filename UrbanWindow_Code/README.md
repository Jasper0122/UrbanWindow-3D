# UrbanWindow 3D — Building Screenshot Pipeline

## Overview
Automated pipeline to render 3D building views from GeoJSON, generate multiple
viewpoints per building, and capture screenshot images using a CesiumJS web app
served via Flask, driven by a headless Chromium browser through Playwright.

Designed for city-scale processing: handles large GeoJSON collections split into
parts (`part_01`, `part_02`, …), auto-recovers from browser crashes, and
checkpoints progress so long runs can be safely resumed.

## Tech Stack
- **3D rendering**: CesiumJS (Google Photorealistic 3D Tiles)
- **Browser automation**: Playwright + headless Chromium
- **Web server**: Flask
- **Input**: GeoJSON building footprints organized in `part_*` subfolders

## Setup

### 1) Create and activate a virtual environment
```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate
```

### 2) Install dependencies
```bash
pip install flask playwright
python -m playwright install chromium
```

### 3) Run the web app (manual / debug)
```bash
python app_CN_no_batch_screenshot.py
```
Open `http://127.0.0.1:5000` in your browser to verify rendering.

### 4) Run the supervisor (single part)
```bash
python batch_supervisor.py <city>_Building_folder/part_07
```

### 5) Run the supervisor (all parts, recommended)
```bash
python batch_supervisor.py <city>_Building_folder
```
The supervisor will:
- Iterate through all `part_*` subfolders in order
- Skip parts already marked as done (`_DONE.txt`)
- Auto-recover from crashes or OOM errors

## Output

### Screenshot folders
One output folder per part:
```
screenshots_01/
screenshots_02/
...
```

### File naming
```
<building_id>_<viewpoint_id>.jpg
```

### Completion markers
A `_DONE.txt` file is written to each part’s screenshot folder when it
finishes. The supervisor skips any part that already has this marker.

### Progress persistence
Progress is checkpointed in the browser’s localStorage and a JSON backup file
(`.batch_progress_backup.json`) to allow safe recovery after crashes.

## Adapting to a New City
1. Prepare building GeoJSON files, split into `part_*` subfolders.
2. Point the supervisor at the new city folder.
3. Screenshots and segmentation ratios are fully portable across cities.
