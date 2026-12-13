# QCT NZ Elevation & Imagery Importer

**A QGIS plugin that streams LINZ nz-elevation LiDAR DEM/DSM tiles straight into your project — no downloads.**

Part of the **[QCivilTools (QCT)](https://github.com/QCivilTools)** suite of civil engineering and geospatial tools for QGIS.

Repository: **[QCivilTools/QCT-NZ-Elevation-Imagery-Importer](https://github.com/QCivilTools/QCT-NZ-Elevation-Imagery-Importer)**

Elevation rasters are read directly from the LINZ open-data S3 bucket over HTTPS via GDAL `/vsicurl/`, so you only ever transfer the pixels you actually look at. The **entire LINZ nz-elevation catalog is bundled — 218 datasets** covering every region and survey year, DEM and DSM variants, nationwide hillshades, and the 8m contour-interpolated DEM. Everything is kept in **NZTM2000 (EPSG:2193)** so layers always land in the right place.

---

## Installation

**From the QGIS Plugin Repository (recommended)**
1. In QGIS: `Plugins → Manage and Install Plugins…`
2. Search for **"QCT NZ Elevation & Imagery Importer"**
3. Click **Install Plugin**

**From ZIP**
1. Download the latest release ZIP
2. In QGIS: `Plugins → Manage and Install Plugins… → Install from ZIP`

The plugin registers under the shared **QCivilTools** menu and adds a toolbar button.

## Requirements

- QGIS **3.16+** (tested on 3.44; Qt6-compatible)
- Internet access to `nz-elevation.s3-ap-southeast-2.amazonaws.com` (anonymous public bucket — no API key or account needed)
- No Python dependencies beyond what ships with QGIS (GDAL, PyQt)

---

## Quick start

1. Open **QCivilTools → NZ Elevation & Imagery Importer**. The window is non-modal — the QGIS map stays fully usable while it's open.
2. Pick a dataset in the table (the nationwide **New Zealand LiDAR 1m DEM** heads the list). With 218 datasets, the **Filter** box is your friend: try `northland dem`, `hillshade igor`, or `wellington 2025`.
3. Click **Load Index** — tile footprints appear and the map zooms to them.
4. Load rasters any of three ways:

| Method | How it works |
|---|---|
| **Click on Map to Load** | Click tile boundaries one at a time; after each tile a popup asks whether to continue or finish |
| **Load Tiles by Name** | Comma-separated tile IDs (`AS21, AS22`), or type `ALL` for every tile in the dataset |
| **Export Raster** | Crop an area to a GeoTIFF instead of loading whole tiles (see below) |

### Export raster (crop)

Define the crop area four ways — **Draw Polygon** (left-click vertices, double-click/right-click to finish), **Draw Crop Box** (click-drag-release), **Crop to Layer Extent** (any layer's bounding box), or **Crop to Polygon Layer** (exact cutline from a polygon layer; selected features if any, otherwise all merged).

The plugin finds the intersecting tiles automatically, mosaics them (GDAL VRT restricted to the crop bounds), and crops (GDAL Warp) to a GeoTIFF you choose. **Only the tiles and pixel blocks covering the crop area are ever read** — the tiles are cloud-optimized GeoTIFFs, so a small crop inside a large tile transfers only a few HTTP range requests. No reprojection or resampling: output stays pixel-aligned in EPSG:2193.

### Managing datasets

- **Add**: paste any LINZ nz-elevation STAC `collection.json` URL into **Add Dataset** and click Fetch — it's saved into the database immediately. Browse available collections at [linz/elevation](https://github.com/linz/elevation).
- **Remove**: available for datasets you added yourself (the 218 defaults are protected). Removed datasets can always be re-added from their collection URL.

### Good to know

- **One dataset at a time**: loading an index automatically unloads any other dataset's index layer.
- **Lazy tile lists**: catalog datasets ship lightweight (tile count shows `?`); their tile list is fetched from their `collection.json` on first use and saved permanently.
- **Index autosave**: footprints fetched remotely are saved to a local GeoPackage, so the next Load Index is instant.
- **Three tabs and a Help panel**: Import (everything above), Log (every action, result, warning and error with the time; Clear, Copy, Save) and About (lists the QCivilTools tools and installs or updates them from GitHub, always asking first). The Help panel on the right explains the selected tab and can be hidden with its tick box.
- **Progress bar** with percent for every long-running action.
- **Closing the window** asks whether to keep or remove the layers it added, then clears all inputs so it starts from its defaults next time.

---

## Datasets included

All 218 collections from the [LINZ nz-elevation catalog](https://github.com/linz/elevation), including:

- Regional LiDAR 1m DEM + DSM surveys for Auckland, Bay of Plenty, Canterbury, Gisborne, Hawke's Bay, Manawatū-Whanganui, Marlborough, Nelson, Northland, Otago, Southland, Taranaki, Tasman, Waikato, Wellington, and the West Coast — across all survey years (2008–2026)
- The nationwide **New Zealand LiDAR 1m DEM** and **DSM** composites
- Nationwide **hillshades** (standard and Igor, full-resolution and 1m)
- The **8m contour-interpolated DEM** and its hillshades

## Screenshots

<!-- TODO: add screenshots
![Dataset window](docs/screenshot-window.png)
![Click to load](docs/screenshot-click-load.png)
-->

---

## FAQ

**Does it download whole datasets?**
No. Rasters stream over HTTPS via GDAL `/vsicurl/` — QGIS requests only the pixel blocks and overview levels it needs to render your current view or crop.

**Why is everything forced to EPSG:2193?**
All LINZ nz-elevation data is published in NZTM2000. The plugin defaults the project CRS to 2193 and keeps every layer it adds in 2193, so indexes, rasters, and exports always align without on-the-fly reprojection surprises.

**A dataset shows `?` tiles — is it broken?**
No — that just means its tile list hasn't been fetched yet. It's retrieved automatically the first time you use the dataset.

**Can I use this offline?**
The tile indexes bundled/autosaved locally work offline, but loading or exporting raster data requires internet access to the LINZ bucket.

## Data source & attribution

Elevation data © Toitū Te Whenua **Land Information New Zealand** (LINZ), sourced from the [nz-elevation open data registry](https://github.com/linz/elevation), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This plugin is an independent tool and is **not affiliated with or endorsed by LINZ**.

## Contributing

Bug reports and feature requests are welcome via the [issue tracker](https://github.com/QCivilTools/QCT-NZ-Elevation-Imagery-Importer/issues). If you hit a problem, please include your QGIS version and the contents of the Log tab (Save log to file).

## Changelog

- **1.1.1** — Fix: two QCivilTools menus in the menu bar when another QCT plugin had created the menu without the shared object name; the shared menu is now also found by its title and reused. New window layout: Import, Log and About tabs, with a Help panel on the right (show/hide tick box) that follows the selected tab. The Log tab records every action, warning and error with the time (Clear, Copy, Save). The About tab lists the QCivilTools tools and installs or updates them from GitHub, always asking first. The window has minimize, maximize and close buttons. Closing asks whether to keep or remove the layers added, then clears all inputs. New standard QCT logo icon.
- **1.1.0** — QGIS 4.x (Qt6) support: `qgisMaximumVersion=4.99.0`, so one build runs on QGIS 3.16 to 4.x. The dataset window is now resizable (drag to resize, minimize/maximize), opens sized to fit your screen, and its left column scrolls, so no button is cut off on a small screen; the dataset table and status log grow with the window. The progress bar now also animates during Add Dataset from STAC and Click on Map to Load. License changed to GPL-3.0-or-later.
- **1.0.0** — Initial release. Four dataset catalogs in one non-modal window: NZ Elevation (218 datasets), NZ Coastal (84), NZ Imagery, and User (paste any LINZ `collection.json` URL).

## License

GNU General Public License v3 or later (GPL-3.0-or-later) — see [LICENSE](LICENSE).

## Author

**Dat Vu** — datmast@gmail.com — [github.com/QCivilTools](https://github.com/QCivilTools)
