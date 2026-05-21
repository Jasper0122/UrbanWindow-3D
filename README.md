# UrbanWindow 3D — Research Package

This package contains the full pipeline used to capture 3D street-level building
views and run semantic segmentation, as described in our study. It is organized
into two components: the screenshot pipeline and the segmentation model.

## Package Structure

```
UrbanWindow 3D/
├── README.md                  ← this file
├── UrbanWindow_Code/          ← 3D screenshot pipeline
│   ├── README.md              ← detailed setup & usage
│   ├── app_CN_no_batch_screenshot.py
│   ├── batch_supervisor.py
│   ├── clear_localstorage.py
│   ├── clear_localstorage_part.py
│   └── Stable/                ← stable release snapshot
└── DeepLabv3+/                ← semantic segmentation
    ├── best_model.pth         ← trained model checkpoint
    ├── batch_inference_seg.py ← inference script
    ├── label_colors.json      ← class color mapping
    ├── add_lon_lat_to_seg.py
    └── merge_seg_jsonl.py
```

---

## Component 1: UrbanWindow 3D Screenshot Pipeline

Renders 3D building views from GeoJSON footprints and captures screenshots via
headless Chromium + CesiumJS (Google Photorealistic 3D Tiles) automated through
Playwright.

See `UrbanWindow_Code/README.md` for full setup and usage instructions.

**Quick start:**
```bash
cd UrbanWindow_Code
python -m venv .venv && .\.venv\Scripts\Activate.ps1  # Windows
pip install flask playwright && python -m playwright install chromium
python batch_supervisor.py <city>_Building_folder
```

---

## Component 2: DeepLabv3+ Semantic Segmentation

Runs pixel-wise semantic segmentation on the captured screenshots.

### Model details
| Item | Value |
|---|---|
| Architecture | DeepLabV3 + ResNet-50 backbone |
| Input resolution | 900 × 900 px |
| Number of classes | 7 |
| Checkpoint | `best_model.pth` |

### Class mapping (`label_colors.json`)

| Class | Color | Hex |
|---|---|---|
| Building | Yellow | `#ffff00` |
| Sky | Blue | `#0000ff` |
| Vegetation | Light Green | `#00ff00` |
| Road | Medium Grey | `#aaaaaa` |
| Waterbody | Deep Purple | `#601986` |
| Vehicle | Light Pink | `#fda7ce` |
| Terrain | Red | `#ff0000` |

### Run inference
```bash
cd DeepLabv3+
pip install torch torchvision pillow tqdm
python batch_inference_seg.py --input_dir ./screenshots --output_dir ./screenshots_seg
```

Output per image: a colorized segmentation map + per-class pixel ratios written
to `seg_ratios.jsonl`.

---

## Data

### Building Footprint Dataset
GeoJSON building polygons (ODbL license) are sourced from:

> **GBA.ODbLPolygon** — https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon/tree/main

Download the city files you need, split them into `part_*` subfolders, and
feed them into the pipeline.

---

## Recommended Workflow for a New City

1. Download building GeoJSON from the dataset above and split into `part_*` subfolders.
2. Run `UrbanWindow_Code/batch_supervisor.py` to capture screenshots (900×900).
3. Run `DeepLabv3+/batch_inference_seg.py` on the screenshot output folder.
4. Use `add_lon_lat_to_seg.py` to attach coordinates, then
   `merge_seg_jsonl.py` to consolidate results.
