"""
dialog.py

"QCT NZ Elevation & Imagery Importer" window.

This window is NON-MODAL (shown with .show(), never .exec_()), so the
QGIS map canvas stays fully usable while it's open -- you can load an
index, then click tiles on the map, with the window still visible.

Sections, top to bottom:

  1. Dataset Database - a table of every dataset registered in the
     library JSON (title, path, CRS, tile count, whether a local tile
     index is bundled), with three actions:
       - Load Index            -> shows tile footprints on the map. If
         the dataset had no local tile index yet, the fetched footprints
         are AUTOSAVED to a local GeoPackage and the library JSON is
         updated to point at it, so next time it's instant.
       - Click on Map to Load   -> only enabled once the index for the
         selected dataset has been loaded. Click tile boundaries on the
         map to load rasters one at a time; after each tile, a popup
         asks whether to continue or finish.

  2. Load Tiles by Name - type one or more comma-separated tile IDs, or
     type ALL to load every raster in the dataset.

  3. Export Raster from Polygon or Crop Box - draw a shape on the map
     (polygon or rectangle); matching tiles are found automatically,
     mosaicked, and cropped to that exact shape (polygon) or its bounds
     (crop box), then saved to a GeoTIFF you choose.

  4. Add Dataset from LINZ STAC collection.json - paste a collection
     URL and fetch it straight into the library (saved to disk).

  5. Progress bar + status log - feedback and percent-complete for
     every action above.

Closing the window (X, Cancel, or Esc) asks whether to unload every
layer this window added during the session.
"""
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QTableWidget,
    QTableWidgetItem, QHeaderView, QPushButton, QAbstractItemView,
    QLineEdit, QTextEdit, QGroupBox, QMessageBox, QProgressBar, QFileDialog,
    QApplication, QComboBox, QTextBrowser, QScrollArea, QWidget, QFrame
)
from qgis.PyQt.QtGui import QIcon
from qgis.core import (
    QgsProject, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsRasterLayer, QgsGeometry, QgsVectorLayer, QgsWkbTypes, QgsCsException
)

from . import core
from .maptool import TileClickMapTool, RectangleMapTool, PolygonMapTool

CLICKED_TILES_GROUP = "NZ Elevation - Clicked Tiles"
DEFAULT_CRS_AUTHID = "EPSG:2193"

HELP_HTML = """
<h3>QCT NZ Elevation & Imagery Importer</h3>
<p>Streams LINZ nz-elevation LiDAR DEM/DSM tiles straight into the
project via GDAL <code>/vsicurl/</code> &mdash; no download required.
All layers are kept in <b>NZTM2000 (EPSG:2193)</b>.</p>

<p>Three LINZ catalogs are available via the <b>Dataset catalog</b>
dropdown: <b>NZ Elevation</b> (218 datasets), <b>NZ Coastal</b>
(84 datasets, including the nationwide Coastal 1m DEM/DSM and
hillshades), and <b>NZ Imagery</b> (aerial and satellite photos --
its full dataset list is fetched from LINZ the first time you switch
to it, then saved). The elevation catalog covers 218 datasets
covering every region and survey year, DEM and DSM variants, hillshades,
and the 8m contour DEM. Use the <b>Filter</b> box to find one quickly
(e.g. <code>northland dem</code>, <code>hillshade</code>). A dataset's
tile list is fetched automatically the first time you use it, then
saved permanently &mdash; tile counts show <code>?</code> until then.</p>

<h4>Quick start</h4>
<ol>
<li>Select a dataset in the table.</li>
<li>Click <b>Load Index</b> &mdash; tile footprints appear and the map
zooms to them. The plugin works with <b>one dataset at a time</b>:
loading an index automatically unloads any other dataset's index.
(For datasets without a bundled index, footprints are fetched once and
autosaved locally for instant loading next time.)</li>
<li>Load rasters any of three ways:
<ul>
<li><b>Click on Map to Load</b> &mdash; click tile boundaries one at a
time; after each tile a popup asks whether to continue or finish.</li>
<li><b>Load Tiles by Name</b> &mdash; comma-separated tile IDs
(e.g. <code>AS21, AS22</code>), or type <code>ALL</code> for every
tile.</li>
<li><b>Export Raster</b> &mdash; crop to an area instead of loading
whole tiles (see below).</li>
</ul></li>
</ol>

<h4>Export raster (crop)</h4>
<p>Define the crop area four ways: <b>Draw Polygon</b> (left-click
vertices, double-click/right-click to finish), <b>Draw Crop Box</b>
(click-drag-release), <b>Crop to Layer Extent</b> (any layer's bounding
box), or <b>Crop to Polygon Layer</b> (exact cutline from a polygon
layer &mdash; selected features if any, otherwise all merged).
Only the tiles and pixel blocks covering the crop area are read, then
mosaicked and saved as a GeoTIFF you choose.</p>

<h4>Add / remove datasets</h4>
<p>Paste any LINZ STAC <code>collection.json</code> URL (from the
nz-elevation, nz-coastal, or nz-imagery buckets) into <b>Add Dataset</b>
and click Fetch &mdash; it's saved into the <b>User</b> catalog, which
keeps your own additions separate from the built-in catalogs. Browse
available collections at
<a href="https://github.com/linz/elevation">github.com/linz/elevation</a>.
Select one of your User datasets and click <b>Remove Dataset</b> to
delete it (with its local tile-index file); it can always be re-added
later from its collection URL. Built-in catalog datasets cannot be
removed.</p>

<h4>Closing</h4>
<p>Closing this window asks whether to unload every layer it added
during the session.</p>

<hr>
<p><b>About</b><br>
Version __VERSION__<br>
Part of the <b>QCivilTools (QCT)</b> suite<br>
Author: Dat Vu<br>
<a href="https://github.com/QCivilTools">github.com/QCivilTools</a> &middot; datmast@gmail.com<br>
Data: <a href="https://data.linz.govt.nz">LINZ</a> nz-elevation open data
(CC BY 4.0)<br>
License: GNU GPL v2 or later</p>
"""


class NZElevationDatabaseDialog(QDialog):

    def __init__(self, library, plugin_dir, iface=None, parent=None):
        super().__init__(parent)
        self.full_library = library
        self.catalog_key = core.list_catalog_keys(library)[0]
        self.library = core.get_catalog(library, self.catalog_key)
        self.plugin_dir = plugin_dir
        self.library_path = core.default_library_path(plugin_dir)
        self.iface = iface

        # dataset_key -> loaded tile-index layer. Also doubles as the
        # "has this dataset's index been loaded yet?" check that gates
        # the "Click on Map to Load" button.
        self.tile_layers = {}
        self.map_tool = None

        # Layers / groups this window has added, for the unload-on-close prompt.
        self.session_layer_ids = set()
        self.session_group_names = set()

        icon_path = os.path.join(plugin_dir, "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.setWindowTitle("QCT NZ Elevation & Imagery Importer")

        # Resizable window with minimize/maximize, opened at a size that fits
        # the user's actual screen (a fixed size can push the bottom of the
        # window off a small laptop screen). The left column sits in a scroll
        # area (see _build_ui), so a small window never hides a button.
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setSizeGripEnabled(True)
        self.setMinimumSize(760, 520)

        default_w, default_h = 1040, 760
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            default_w = min(default_w, max(760, avail.width() - 60))
            default_h = min(default_h, max(520, avail.height() - 100))
        self.resize(default_w, default_h)

        self._build_ui()
        self._populate_table()
        self._ensure_default_crs()
        self._refresh_crop_layer_combo()

    def showEvent(self, event):
        # Refresh the layer list each time the window is (re)shown, so layers
        # added to the project since last time appear without a manual refresh.
        self._refresh_crop_layer_combo()
        super().showEvent(event)

    # ------------------------------------------------------------------
    def _build_ui(self):
        outer = QHBoxLayout(self)

        # Left column: all controls (the original form), inside a scroll
        # area so every button stays reachable at any window size.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_container = QWidget()
        layout = QVBoxLayout(left_container)
        scroll.setWidget(left_container)
        outer.addWidget(scroll, stretch=5)

        # Right column: Help / About panel
        outer.addWidget(self._build_help_panel(), stretch=3)

        header = QLabel("QCT NZ Elevation & Imagery Importer")
        header.setStyleSheet("font-size: 13pt; font-weight: bold;")
        layout.addWidget(header)

        subheader = QLabel(
            "Select a dataset below, then Load Index before Click on Map to Load. "
            "This window stays open, so the QGIS map remains usable."
        )
        subheader.setWordWrap(True)
        layout.addWidget(subheader)

        # --- Dataset table ------------------------------------------------
        db_group = QGroupBox("Dataset Database")
        db_layout = QVBoxLayout(db_group)

        catalog_row = QHBoxLayout()
        catalog_row.addWidget(QLabel("Dataset catalog:"))
        self.catalog_combo = QComboBox()
        for cat_key in core.list_catalog_keys(self.full_library):
            catalog = core.get_catalog(self.full_library, cat_key)
            self.catalog_combo.addItem(catalog.get("title", cat_key), cat_key)
        self.catalog_combo.currentIndexChanged.connect(self._on_catalog_changed)
        catalog_row.addWidget(self.catalog_combo, stretch=1)
        db_layout.addLayout(catalog_row)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Filter:"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("e.g. northland dem, hillshade, 2024 ...")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._apply_table_filter)
        filter_row.addWidget(self.filter_edit)
        db_layout.addLayout(filter_row)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(
            ["Dataset", "Path", "CRS", "Tiles", "Local Index"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_button_state)
        db_layout.addWidget(self.table)

        btn_row = QHBoxLayout()

        self.btn_load_index = QPushButton("Load Index")
        self.btn_load_index.setAutoDefault(False)
        self.btn_load_index.setDefault(False)
        self.btn_load_index.setToolTip(
            "Show tile footprints for the selected dataset on the map.\n"
            "If it has no local tile index yet, footprints are fetched\n"
            "from LINZ and autosaved locally for instant loading next time.\n"
            "Required before 'Click on Map to Load' is enabled."
        )
        self.btn_load_index.clicked.connect(self._on_load_index_clicked)

        self.btn_click = QPushButton("Click on Map to Load")
        self.btn_click.setAutoDefault(False)
        self.btn_click.setDefault(False)
        self.btn_click.setToolTip(
            "Click a tile boundary on the map to load just that raster.\n"
            "Disabled until 'Load Index' has been run for this dataset.\n"
            "Asks after each tile whether to continue or finish."
        )
        self.btn_click.clicked.connect(self._on_click_to_load_clicked)

        self.btn_remove = QPushButton("Remove Dataset")
        self.btn_remove.setAutoDefault(False)
        self.btn_remove.setDefault(False)
        self.btn_remove.clicked.connect(self._on_remove_dataset_clicked)

        self.btn_cancel = QPushButton("Close")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.setDefault(False)
        self.btn_cancel.clicked.connect(self.close)

        btn_row.addWidget(self.btn_load_index)
        btn_row.addWidget(self.btn_click)
        btn_row.addWidget(self.btn_remove)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_cancel)
        db_layout.addLayout(btn_row)

        layout.addWidget(db_group, stretch=3)

        # --- Load tiles by name (or ALL) -----------------------------------
        named_group = QGroupBox("Load Tiles by Name")
        named_form = QFormLayout(named_group)

        self.tile_names_edit = QLineEdit()
        self.tile_names_edit.setPlaceholderText("e.g. AS21, AS22, AT24  --  or type ALL for every tile")
        named_form.addRow("Tile name(s):", self.tile_names_edit)

        self.btn_load_named = QPushButton("Load Tiles")
        self.btn_load_named.setAutoDefault(False)
        self.btn_load_named.setDefault(False)
        self.btn_load_named.setToolTip(
            "Load the comma-separated tile IDs above, or type ALL to load every\n"
            "raster tile in the selected dataset."
        )
        self.btn_load_named.clicked.connect(self._on_load_named_clicked)
        named_form.addRow(self.btn_load_named)

        layout.addWidget(named_group)

        # --- Export raster from a drawn polygon or crop box -----------------
        export_group = QGroupBox("Export Raster from Polygon or Crop Box")
        export_layout = QVBoxLayout(export_group)

        export_info = QLabel(
            "Load the index for a dataset first, then draw a shape on the map. "
            "Matching tiles are found automatically, mosaicked, and cropped to "
            "that shape before being saved to a GeoTIFF."
        )
        export_info.setWordWrap(True)
        export_layout.addWidget(export_info)

        export_btn_row = QHBoxLayout()

        self.btn_draw_polygon = QPushButton("Draw Polygon")
        self.btn_draw_polygon.setAutoDefault(False)
        self.btn_draw_polygon.setDefault(False)
        self.btn_draw_polygon.setToolTip(
            "Left-click on the map to add vertices, double-click (or\n"
            "right-click) to finish. Crops the export exactly to this shape."
        )
        self.btn_draw_polygon.clicked.connect(self._on_draw_polygon_clicked)

        self.btn_draw_box = QPushButton("Draw Crop Box")
        self.btn_draw_box.setAutoDefault(False)
        self.btn_draw_box.setDefault(False)
        self.btn_draw_box.setToolTip(
            "Click-drag-release on the map to draw a rectangular crop box."
        )
        self.btn_draw_box.clicked.connect(self._on_draw_box_clicked)

        export_btn_row.addWidget(self.btn_draw_polygon)
        export_btn_row.addWidget(self.btn_draw_box)
        export_btn_row.addStretch()
        export_layout.addLayout(export_btn_row)

        # Layer-based cropping: use an existing project layer instead of drawing
        layer_row = QHBoxLayout()
        layer_row.addWidget(QLabel("Or use layer:"))

        self.crop_layer_combo = QComboBox()
        self.crop_layer_combo.setMinimumWidth(180)
        self.crop_layer_combo.setToolTip(
            "Pick any project layer to crop by. 'Crop to Layer Extent' works\n"
            "with any layer type; 'Crop to Polygon Layer' needs a polygon layer\n"
            "(selected features are used if any, otherwise all features)."
        )
        layer_row.addWidget(self.crop_layer_combo, stretch=1)

        self.btn_refresh_layers = QPushButton("\u21bb")
        self.btn_refresh_layers.setAutoDefault(False)
        self.btn_refresh_layers.setDefault(False)
        self.btn_refresh_layers.setFixedWidth(32)
        self.btn_refresh_layers.setToolTip("Refresh the layer list from the project.")
        self.btn_refresh_layers.clicked.connect(self._refresh_crop_layer_combo)
        layer_row.addWidget(self.btn_refresh_layers)

        export_layout.addLayout(layer_row)

        layer_btn_row = QHBoxLayout()

        self.btn_crop_extent = QPushButton("Crop to Layer Extent")
        self.btn_crop_extent.setAutoDefault(False)
        self.btn_crop_extent.setDefault(False)
        self.btn_crop_extent.setToolTip(
            "Crop the export to the selected layer's bounding-box extent.\n"
            "Works with any layer type (raster or vector)."
        )
        self.btn_crop_extent.clicked.connect(self._on_crop_to_layer_extent_clicked)

        self.btn_crop_polygon_layer = QPushButton("Crop to Polygon Layer")
        self.btn_crop_polygon_layer.setAutoDefault(False)
        self.btn_crop_polygon_layer.setDefault(False)
        self.btn_crop_polygon_layer.setToolTip(
            "Crop the export exactly to the polygon(s) in the selected layer.\n"
            "If any features are selected, only those are used; otherwise all\n"
            "features are merged and used as the cutline."
        )
        self.btn_crop_polygon_layer.clicked.connect(self._on_crop_to_polygon_layer_clicked)

        layer_btn_row.addWidget(self.btn_crop_extent)
        layer_btn_row.addWidget(self.btn_crop_polygon_layer)
        layer_btn_row.addStretch()
        export_layout.addLayout(layer_btn_row)

        layout.addWidget(export_group)

        # --- Add dataset from LINZ STAC collection.json --------------------
        import_group = QGroupBox("Add Dataset from LINZ STAC collection.json (saved to the User catalog)")
        import_form = QFormLayout(import_group)

        self.import_url_edit = QLineEdit()
        self.import_url_edit.setPlaceholderText(
            "https://nz-<elevation|coastal|imagery>.s3-ap-southeast-2.amazonaws.com/"
            ".../collection.json"
        )
        import_form.addRow("Collection URL:", self.import_url_edit)

        self.import_button = QPushButton("Fetch and Add to Database")
        self.import_button.setAutoDefault(False)
        self.import_button.setDefault(False)
        self.import_button.clicked.connect(self._on_import_clicked)
        import_form.addRow(self.import_button)

        layout.addWidget(import_group)

        # --- Progress bar ------------------------------------------------
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Idle")
        layout.addWidget(self.progress_bar)

        # --- Status log ------------------------------------------------
        layout.addWidget(QLabel("Status:"))
        self.status_text = QTextEdit()
        self.status_text.setReadOnly(True)
        self.status_text.setMinimumHeight(80)
        layout.addWidget(self.status_text, stretch=1)

        self._update_button_state()

    def _log(self, message):
        self.status_text.append(message)

    # ------------------------------------------------------------------
    # Help / About panel (right-hand side)
    # ------------------------------------------------------------------
    def _plugin_version(self):
        """Read version= from metadata.txt so the About box never drifts."""
        try:
            with open(os.path.join(self.plugin_dir, "metadata.txt"), encoding="utf-8") as f:
                for line in f:
                    if line.strip().startswith("version="):
                        return line.strip().split("=", 1)[1]
        except OSError:
            pass
        return "?"

    def _build_help_panel(self):
        panel = QGroupBox("Help / About")
        panel_layout = QVBoxLayout(panel)

        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        # Plain literal + .replace() rather than an f-string: security
        # scanners flag interpolated strings containing the word "Select"
        # as SQL-like string building, which this is not.
        browser.setHtml(HELP_HTML.replace("__VERSION__", self._plugin_version()))
        panel_layout.addWidget(browser)
        return panel

    def _reset_progress(self, text="Idle", value=0):
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(value)
        self.progress_bar.setFormat(text)
        QApplication.processEvents()

    def _busy_progress(self, text):
        """Indeterminate (animated) bar for a single network step whose
        length can't be known in advance (one request, no per-item count)."""
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFormat(text)
        QApplication.processEvents()

    def _make_tile_progress(self, total, label="Working"):
        """
        Returns a progress_callback(tile_id, ok, message) suitable for
        core.py's per-tile loops, wired up to update the progress bar
        (with percent) and pump the Qt event loop so it stays responsive
        and visibly animates during the loop.
        """
        total = max(total, 1)
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat(f"{label}: %p%")
        counter = {"n": 0}

        def progress(tile_id, ok, message):
            counter["n"] += 1
            self.progress_bar.setValue(counter["n"])
            status = "OK" if ok else "FAILED"
            self._log(f"  [{status}] {tile_id} - {message}")
            QApplication.processEvents()

        return progress

    def _ensure_default_crs(self):
        """NZ elevation data is published in NZTM2000 (EPSG:2193); default
        the project to that CRS so newly loaded layers display and zoom
        correctly without on-the-fly reprojection surprises."""
        project = QgsProject.instance()
        current = project.crs()
        if not current.isValid() or current.authid() != DEFAULT_CRS_AUTHID:
            project.setCrs(QgsCoordinateReferenceSystem(DEFAULT_CRS_AUTHID))
            self._log(f"Project CRS set to {DEFAULT_CRS_AUTHID} (NZTM2000).")

    # ------------------------------------------------------------------
    # Table population
    # ------------------------------------------------------------------
    def _populate_table(self, select_key=None):
        dataset_keys = core.list_dataset_keys(self.library)
        self.table.setRowCount(len(dataset_keys))

        row_to_select = 0
        for row, key in enumerate(dataset_keys):
            dataset = core.get_dataset(self.library, key)
            has_index = bool(dataset.get("tile_index"))

            tiles = dataset.get("tiles", [])
            values = [
                dataset.get("title", key),
                dataset.get("path", ""),
                dataset.get("crs", ""),
                str(len(tiles)) if tiles else "?",
                "Yes (fast)" if has_index else "No (remote fetch)",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.table.setItem(row, col, item)

            if select_key is not None and key == select_key:
                row_to_select = row

        if dataset_keys:
            self.table.selectRow(row_to_select)
        self._apply_table_filter()
        self._update_button_state()

    def _apply_table_filter(self):
        """Hide table rows not matching every space-separated filter word
        (matched against the title + path, case-insensitive)."""
        words = self.filter_edit.text().lower().split() if hasattr(self, "filter_edit") else []
        for row in range(self.table.rowCount()):
            title_item = self.table.item(row, 0)
            path_item = self.table.item(row, 1)
            haystack = f"{title_item.text()} {path_item.text()}".lower() if title_item and path_item else ""
            self.table.setRowHidden(row, bool(words) and not all(w in haystack for w in words))

    def _on_catalog_changed(self, index):
        cat_key = self.catalog_combo.itemData(index)
        if cat_key is None or cat_key == self.catalog_key:
            return
        self.catalog_key = cat_key
        self.library = core.get_catalog(self.full_library, cat_key)
        self._ensure_catalog_datasets()
        self._populate_table()
        self._log(f"Switched to the '{self.catalog_combo.currentText()}' catalog "
                   f"({len(core.list_dataset_keys(self.library))} datasets).")

    def _ensure_catalog_datasets(self):
        """Remote catalogs (NZ Imagery) ship empty; fetch their dataset list
        from <base_url>/catalog.json on first use, saved permanently."""
        if core.list_dataset_keys(self.library) or not self.library.get("remote_catalog"):
            return
        title = self.library.get("title", self.catalog_key)
        self._log(f"First use of the '{title}' catalog - fetching its dataset "
                   f"list from LINZ (one-time, may take a moment) ...")
        self._reset_progress("Fetching catalog...", 0)
        QApplication.processEvents()
        try:
            n = core.fetch_catalog_datasets(self.library, self.library_path,
                                             save_root=self.full_library)
        except Exception as e:
            QMessageBox.critical(self, "Catalog fetch failed",
                                  f"Could not fetch the {title} catalog: {e}")
            self._log(f"ERROR: {e}")
            self._reset_progress("Failed", 0)
            return
        self._reset_progress("Idle", 0)
        self._log(f"Registered {n} dataset(s) from the {title} catalog.")

    def _update_button_state(self):
        key = self._current_dataset_key()
        has_selection = key is not None
        index_loaded = has_selection and key in self.tile_layers

        self.btn_load_index.setEnabled(has_selection)
        self.btn_click.setEnabled(index_loaded)

        is_builtin = False
        if has_selection:
            is_builtin = bool(core.get_dataset(self.library, key).get("builtin"))
        self.btn_remove.setEnabled(has_selection and not is_builtin)
        self.btn_remove.setToolTip(
            "Default datasets cannot be removed."
            if is_builtin else
            "Remove the selected dataset from the database (asks first).\n"
            "Only datasets you added yourself can be removed."
        )

        if has_selection and not index_loaded:
            self.btn_click.setToolTip("Run 'Load Index' for this dataset first.")
        else:
            self.btn_click.setToolTip(
                "Click a tile boundary on the map to load just that raster."
            )

    def _current_dataset_key(self):
        selected = self.table.selectedItems()
        if not selected:
            return None
        return selected[0].data(Qt.ItemDataRole.UserRole)

    def _require_dataset(self):
        key = self._current_dataset_key()
        if key is None:
            QMessageBox.warning(self, "QCT NZ Elevation", "Select a dataset first.")
        return key

    def _ensure_tiles_fetched(self, key):
        """
        Catalog datasets start with an empty tile list; fetch it from the
        dataset's collection.json on first use (saved permanently).
        Returns True when tiles are available.
        """
        dataset = core.get_dataset(self.library, key)
        if dataset.get("tiles"):
            return True

        title = dataset.get("title", key)
        self._log(f"First use of '{title}' - fetching its tile list ...")
        self._reset_progress("Fetching tile list...", 0)
        QApplication.processEvents()
        try:
            n = core.ensure_dataset_tiles(self.library, self.library_path, key,
                                           save_root=self.full_library)
        except Exception as e:
            QMessageBox.critical(self, "Fetch failed", f"Could not fetch tile list: {e}")
            self._log(f"ERROR: {e}")
            self._reset_progress("Failed", 0)
            return False

        self._log(f"Registered {n} tile(s) for '{title}'.")
        self._reset_progress("Idle", 0)
        self._populate_table(select_key=key)
        return True

    # ------------------------------------------------------------------
    # Load Index (with autosave for datasets fetched remotely)
    # ------------------------------------------------------------------
    def _on_load_index_clicked(self):
        key = self._require_dataset()
        if key is None:
            return
        if not self._ensure_tiles_fetched(key):
            return

        dataset = core.get_dataset(self.library, key)
        title = dataset.get("title", key)
        self._log(f"Loading tile index for '{title}' ...")

        if dataset.get("tile_index"):
            index_path = core.get_tile_index_path(self.plugin_dir, dataset)
            try:
                layer = core.load_tile_index_layer(index_path, layer_name=f"{title} - tile index")
            except Exception as e:
                QMessageBox.critical(self, "Load failed", str(e))
                self._log(f"ERROR: {e}")
                return
        else:
            self._log(f"No local tile index for '{title}' - fetching footprints from "
                       f"LINZ (one request per tile, may take a moment) ...")

            progress = self._make_tile_progress(
                len(dataset.get("tiles", [])), label="Fetching footprints"
            )

            try:
                layer, failed = core.build_tile_index_layer(self.library, key, progress_callback=progress)
            except Exception as e:
                QMessageBox.critical(self, "Fetch failed", str(e))
                self._log(f"ERROR: {e}")
                self._reset_progress("Failed", 0)
                return

            if layer is None:
                self._log("No footprints could be fetched.")
                self._reset_progress("Failed", 0)
                return
            if failed:
                self._log(f"{len(failed)} tile footprint(s) failed to fetch.")

            try:
                rel_path = core.persist_tile_index(
                    self.library, self.library_path, self.plugin_dir, key, layer,
                    save_root=self.full_library
                )
                self._log(f"Autosaved local tile index to '{rel_path}' - instant load next time.")
                self._populate_table(select_key=key)
            except Exception as e:
                self._log(f"WARNING: could not autosave local tile index: {e}")

            self._reset_progress("Done", self.progress_bar.maximum())

        self.session_layer_ids.add(layer.id())
        self.tile_layers[key] = layer
        self._unload_other_indexes(key)

        self._zoom_to_layer(layer)
        self._log(f"Showing {layer.featureCount()} tile(s) for '{title}'.")
        self._update_button_state()

    def _unload_other_indexes(self, current_key):
        """
        Single-dataset working mode: only one tile index is active at a
        time, so loading one unloads every other dataset's index layer
        from the project (and from this window's cache, which also
        disables Click-on-Map/Export for those datasets).
        """
        project = QgsProject.instance()
        removed = []
        for other_key in [k for k in self.tile_layers if k != current_key]:
            other_layer = self.tile_layers.pop(other_key)
            self.session_layer_ids.discard(other_layer.id())
            if project.mapLayer(other_layer.id()) is not None:
                project.removeMapLayer(other_layer.id())
            removed.append(other_key)
        if removed:
            if self.iface is not None:
                self.iface.mapCanvas().refresh()
            self._log(f"Unloaded other tile index(es): {', '.join(removed)} "
                       f"(working with one dataset at a time).")

    def _zoom_to_layer(self, layer):
        """Zoom the map canvas in to a layer's extent, reprojecting it into
        the project's CRS first so the zoom lands in the right place even
        when the layer's CRS differs (e.g. remotely-fetched EPSG:4326
        footprints in an EPSG:2193 project)."""
        if self.iface is None:
            return

        canvas = self.iface.mapCanvas()
        project = QgsProject.instance()
        extent = layer.extent()

        layer_crs = layer.crs()
        canvas_crs = canvas.mapSettings().destinationCrs()
        if layer_crs.isValid() and layer_crs != canvas_crs:
            try:
                transform = QgsCoordinateTransform(layer_crs, canvas_crs, project)
                extent = transform.transformBoundingBox(extent)
            except QgsCsException:
                self._log("Note: could not reproject the zoom extent; "
                           "zooming to the layer extent as-is.")

        canvas.setExtent(extent)
        canvas.zoomByFactor(1.05)  # small margin so edge tiles aren't clipped
        canvas.refresh()

    # ------------------------------------------------------------------
    # Click on Map to Load (only enabled once the index is loaded)
    # ------------------------------------------------------------------
    def _on_click_to_load_clicked(self):
        key = self._current_dataset_key()
        layer = self.tile_layers.get(key)
        if layer is None:
            QMessageBox.information(
                self, "QCT NZ Elevation", "Run 'Load Index' for this dataset first."
            )
            return

        if self.iface is None:
            return

        canvas = self.iface.mapCanvas()
        self.map_tool = TileClickMapTool(canvas, layer, self._on_tile_clicked)
        canvas.setMapTool(self.map_tool)
        self._log("Click-to-load enabled - click a tile boundary on the map.")

    def _on_tile_clicked(self, feature):
        tile_id = feature["tile_id"]
        tiff_url = feature["tiff_url"]

        self._busy_progress(f"Loading tile {tile_id}...")
        layer = core.add_single_tile_raster(tiff_url, tile_id, group_name=CLICKED_TILES_GROUP)
        self._reset_progress("Done" if layer is not None else "Failed",
                             100 if layer is not None else 0)
        if layer is None:
            self._log(f"  [FAILED] Could not load raster for tile '{tile_id}'.")
        else:
            self.session_layer_ids.add(layer.id())
            self.session_group_names.add(CLICKED_TILES_GROUP)
            self._log(f"  [OK] Loaded raster tile '{tile_id}'.")
            if self.iface is not None:
                self.iface.mapCanvas().refresh()

        reply = QMessageBox.question(
            self, "QCT NZ Elevation",
            f"Tile '{tile_id}' processed. Continue clicking more tiles?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if reply == QMessageBox.StandardButton.No:
            self._finish_click_to_load()

    def _finish_click_to_load(self):
        if self.map_tool is not None and self.iface is not None:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
        self.map_tool = None
        self._log("Click-to-load finished.")

    # ------------------------------------------------------------------
    # Load Tiles by Name (typing ALL loads every tile in the dataset)
    # ------------------------------------------------------------------
    def _on_load_named_clicked(self):
        key = self._require_dataset()
        if key is None:
            return
        if not self._ensure_tiles_fetched(key):
            return

        raw = self.tile_names_edit.text().strip()
        if not raw:
            QMessageBox.warning(self, "No tiles specified",
                                 "Enter one or more comma-separated tile names, "
                                 "or type ALL to load every tile.")
            return

        dataset = core.get_dataset(self.library, key)
        title = dataset.get("title", key)

        if raw.upper() == "ALL":
            tiles = None  # core.resolve_tile_ids() returns every tile when tiles/count are None
            total = len(dataset.get("tiles", []))
            self._log(f"Loading all {total} tile(s) from '{title}' - this may take a moment ...")
        else:
            tiles = [t.strip() for t in raw.split(",") if t.strip()]
            total = len(tiles)
            self._log(f"Loading {total} named tile(s) from '{title}': {', '.join(tiles)} ...")

        progress = self._make_tile_progress(total, label="Loading tiles")

        try:
            added, failed = core.load_dataset_into_project(
                self.library, key, tiles=tiles, progress_callback=progress
            )
        except Exception as e:
            QMessageBox.critical(self, "Load failed", str(e))
            self._log(f"ERROR: {e}")
            self._reset_progress("Failed", 0)
            return

        for layer in added:
            self.session_layer_ids.add(layer.id())
        self.session_group_names.add(title)

        self._reset_progress("Done", self.progress_bar.maximum())
        self._log(f"Done. Loaded {len(added)} tile(s), {len(failed)} failed.")
        if failed:
            self._log(f"Failed tiles: {', '.join(failed)}")
        if self.iface is not None:
            self.iface.mapCanvas().refresh()

    # ------------------------------------------------------------------
    # Export Raster from a drawn Polygon or Crop Box
    # ------------------------------------------------------------------
    def _get_loaded_index(self):
        """Returns (dataset_key, tile_index_layer) for the current selection,
        or (None, None) with a message if its index hasn't been loaded yet."""
        key = self._current_dataset_key()
        layer = self.tile_layers.get(key) if key else None
        if layer is None:
            QMessageBox.information(
                self, "QCT NZ Elevation", "Run 'Load Index' for this dataset first."
            )
            return None, None
        return key, layer

    def _on_draw_polygon_clicked(self):
        key, _layer = self._get_loaded_index()
        if key is None:
            return
        if self.iface is None:
            return

        canvas = self.iface.mapCanvas()
        self.map_tool = PolygonMapTool(
            canvas, lambda geom: self._on_export_geometry_drawn(geom, "polygon")
        )
        canvas.setMapTool(self.map_tool)
        self._log("Draw a polygon on the map: left-click to add points, "
                   "double-click (or right-click) to finish.")

    def _on_draw_box_clicked(self):
        key, _layer = self._get_loaded_index()
        if key is None:
            return
        if self.iface is None:
            return

        canvas = self.iface.mapCanvas()
        self.map_tool = RectangleMapTool(
            canvas, lambda geom: self._on_export_geometry_drawn(geom, "box")
        )
        canvas.setMapTool(self.map_tool)
        self._log("Draw a crop box on the map: click, drag, and release.")

    def _on_export_geometry_drawn(self, geom, mode):
        if self.iface is not None and self.map_tool is not None:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
        self.map_tool = None
        self._export_with_geometry(geom, mode, f"drawn {mode}")

    def _export_with_geometry(self, geom, mode, source_desc):
        """
        Shared export path. `geom` must be in the PROJECT CRS.
        mode='polygon' crops exactly to the shape (cutline);
        mode='box' crops to its bounding box.
        """
        key, index_layer = self._get_loaded_index()
        if key is None:
            return

        dataset = core.get_dataset(self.library, key)
        title = dataset.get("title", key)

        # The geometry is in the project CRS, and the tile index may be in a
        # different CRS (e.g. a remotely-fetched EPSG:4326 footprint layer),
        # so reproject a copy to match it before the intersection test.
        project = QgsProject.instance()
        project_crs = project.crs()
        index_crs = index_layer.crs()
        search_geom = QgsGeometry(geom)
        if index_crs.isValid() and index_crs != project_crs:
            try:
                transform = QgsCoordinateTransform(project_crs, index_crs, project)
                search_geom.transform(transform)
            except Exception as e:
                QMessageBox.critical(self, "Export failed", f"Could not reproject crop shape: {e}")
                return

        self._log(f"Finding tiles intersecting the {source_desc} for '{title}' ...")
        tile_ids, tiff_urls = core.find_intersecting_tiles(index_layer, search_geom)
        if not tile_ids:
            QMessageBox.warning(self, "No tiles found", "No tiles intersect the crop area.")
            return
        self._log(f"Reading only {len(tile_ids)} covering tile(s): {', '.join(tile_ids)}")

        output_path, _ = QFileDialog.getSaveFileName(
            self, "Export Cropped Raster", f"{title}_export.tif", "GeoTIFF (*.tif)"
        )
        if not output_path:
            self._log("Export cancelled.")
            return
        if not output_path.lower().endswith(".tif"):
            output_path += ".tif"

        # Export in the DATASET's native CRS (EPSG:2193 for LINZ tiles): the
        # crop geometry is transformed to it so GDAL never reprojects the
        # raster and only reads the pixel window covering the crop location.
        dataset_crs_authid = dataset.get("crs", DEFAULT_CRS_AUTHID)
        export_geom = QgsGeometry(geom)
        dataset_crs = QgsCoordinateReferenceSystem(dataset_crs_authid)
        if dataset_crs.isValid() and dataset_crs != project_crs:
            try:
                transform = QgsCoordinateTransform(project_crs, dataset_crs, project)
                export_geom.transform(transform)
            except Exception as e:
                QMessageBox.critical(self, "Export failed",
                                      f"Could not reproject crop shape to {dataset_crs_authid}: {e}")
                return

        self._run_export(title, tiff_urls, export_geom, dataset_crs_authid, output_path, mode)

    # ------------------------------------------------------------------
    # Layer-based cropping: layer extent, or an existing polygon layer
    # ------------------------------------------------------------------
    def _refresh_crop_layer_combo(self):
        current_id = self.crop_layer_combo.currentData()
        self.crop_layer_combo.clear()

        for layer_id, layer in QgsProject.instance().mapLayers().items():
            self.crop_layer_combo.addItem(layer.name(), layer_id)

        if current_id is not None:
            idx = self.crop_layer_combo.findData(current_id)
            if idx >= 0:
                self.crop_layer_combo.setCurrentIndex(idx)

    def _current_crop_layer(self):
        layer_id = self.crop_layer_combo.currentData()
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
        if layer is None:
            QMessageBox.warning(
                self, "No layer", "Pick a layer from the dropdown first "
                "(use \u21bb to refresh the list)."
            )
        return layer

    @staticmethod
    def _is_polygon_layer(layer):
        """Geometry-type check that survives the QGIS 3.36+ enum moves
        (QgsWkbTypes.GeometryType -> Qgis.GeometryType): compare via the
        enum first, then fall back to the stable integer value (2)."""
        gtype = layer.geometryType()
        try:
            if gtype == QgsWkbTypes.GeometryType.PolygonGeometry:
                return True
        except TypeError:
            # incomparable enum types on this QGIS version -> int fallback below
            gtype = layer.geometryType()
        try:
            return int(gtype) == 2  # PolygonGeometry has value 2 in all versions
        except (TypeError, ValueError):
            return False

    def _layer_geom_to_project_crs(self, geom, layer):
        """Reproject a geometry from `layer`'s CRS into the project CRS."""
        project = QgsProject.instance()
        project_crs = project.crs()
        layer_crs = layer.crs()
        out = QgsGeometry(geom)
        if layer_crs.isValid() and layer_crs != project_crs:
            transform = QgsCoordinateTransform(layer_crs, project_crs, project)
            out.transform(transform)
        return out

    def _on_crop_to_layer_extent_clicked(self):
        layer = self._current_crop_layer()
        if layer is None:
            return

        extent = layer.extent()
        if extent.isEmpty():
            QMessageBox.warning(self, "Empty layer", "The selected layer has an empty extent.")
            return

        try:
            geom = self._layer_geom_to_project_crs(QgsGeometry.fromRect(extent), layer)
        except Exception as e:
            QMessageBox.critical(self, "Export failed", f"Could not reproject layer extent: {e}")
            return

        self._export_with_geometry(geom, "box", f"extent of layer '{layer.name()}'")

    def _on_crop_to_polygon_layer_clicked(self):
        layer = self._current_crop_layer()
        if layer is None:
            return

        if not isinstance(layer, QgsVectorLayer) or not self._is_polygon_layer(layer):
            QMessageBox.warning(
                self, "Not a polygon layer",
                "The selected layer is not a polygon vector layer. Use "
                "'Crop to Layer Extent' for non-polygon layers instead."
            )
            return

        # Selected features take priority; otherwise use every feature.
        features = list(layer.selectedFeatures()) or list(layer.getFeatures())
        geoms = [f.geometry() for f in features
                 if f.hasGeometry() and not f.geometry().isEmpty()]
        if not geoms:
            QMessageBox.warning(self, "Empty layer", "The selected layer has no polygon features.")
            return

        merged = QgsGeometry.unaryUnion(geoms)
        if merged is None or merged.isEmpty():
            QMessageBox.warning(self, "Invalid geometry",
                                 "Could not merge the layer's polygons into a crop shape.")
            return

        try:
            geom = self._layer_geom_to_project_crs(merged, layer)
        except Exception as e:
            QMessageBox.critical(self, "Export failed", f"Could not reproject layer polygons: {e}")
            return

        used = "selected polygon(s)" if layer.selectedFeatureCount() else "all polygons"
        self._export_with_geometry(geom, "polygon", f"{used} of layer '{layer.name()}'")

    def _run_export(self, title, tiff_urls, geom, crs_authid, output_path, mode):
        self._reset_progress(f"Building mosaic of {len(tiff_urls)} tile(s)...", 5)

        def gdal_progress(complete, message, data):
            self.progress_bar.setValue(10 + int(complete * 90))
            self.progress_bar.setFormat("Cropping: %p%")
            QApplication.processEvents()
            return 1  # continue

        try:
            core.export_cropped_raster(
                tiff_urls, geom, crs_authid, output_path,
                cutline=(mode == "polygon"), progress_callback=gdal_progress
            )
        except Exception as e:
            QMessageBox.critical(self, "Export failed", str(e))
            self._log(f"ERROR: {e}")
            self._reset_progress("Failed", 0)
            return

        self._reset_progress("Done", 100)
        self._log(f"Exported cropped raster to '{output_path}'.")

        reply = QMessageBox.question(
            self, "QCT NZ Elevation", "Add the exported raster to the project?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes
        )
        if reply == QMessageBox.StandardButton.Yes:
            layer_name = os.path.splitext(os.path.basename(output_path))[0]
            raster_layer = QgsRasterLayer(output_path, layer_name)
            if raster_layer.isValid():
                core.ensure_layer_crs(raster_layer)
                QgsProject.instance().addMapLayer(raster_layer)
                self.session_layer_ids.add(raster_layer.id())
                if self.iface is not None:
                    self.iface.mapCanvas().refresh()
            else:
                self._log("WARNING: exported file could not be loaded back as a layer.")

    # ------------------------------------------------------------------
    # Add Database: import a new dataset from a LINZ STAC collection.json
    # ------------------------------------------------------------------
    def _on_import_clicked(self):
        url = self.import_url_edit.text().strip()
        if not url:
            QMessageBox.warning(self, "No URL", "Paste a collection.json URL first.")
            return

        user_catalog = self._get_user_catalog()

        self._log(f"Fetching {url} ...")
        self._busy_progress("Fetching collection...")
        try:
            key, tile_count = core.import_stac_collection(user_catalog, url)
        except Exception as e:
            self._reset_progress("Failed", 0)
            QMessageBox.critical(self, "Import failed", str(e))
            self._log(f"ERROR: {e}")
            return
        self._reset_progress("Done", 100)

        try:
            core.save_library(self.library_path, self.full_library)
        except Exception as e:
            self._log(f"WARNING: dataset added in memory but could not save library file: {e}")

        self._log(f"Added dataset '{key}' with {tile_count} tiles to the User catalog.")
        self.import_url_edit.clear()

        # Jump to the User catalog and select the new dataset.
        idx = self.catalog_combo.findData("user")
        if idx >= 0 and self.catalog_combo.currentIndex() != idx:
            self.catalog_combo.setCurrentIndex(idx)  # triggers _on_catalog_changed
        self._populate_table(select_key=key)

    def _get_user_catalog(self):
        """User-added datasets all live in the 'User' catalog (created on
        demand for libraries saved before it existed)."""
        catalogs = self.full_library.setdefault("catalogs", {})
        if "user" not in catalogs:
            catalogs["user"] = {"title": "User",
                                 "base_url": "https://nz-elevation.s3-ap-southeast-2.amazonaws.com",
                                 "datasets": {}}
            if self.catalog_combo.findData("user") < 0:
                self.catalog_combo.addItem("User", "user")
        return catalogs["user"]

    # ------------------------------------------------------------------
    # Remove Dataset
    # ------------------------------------------------------------------
    def _on_remove_dataset_clicked(self):
        key = self._require_dataset()
        if key is None:
            return

        dataset = core.get_dataset(self.library, key)
        title = dataset.get("title", key)

        if dataset.get("builtin"):
            QMessageBox.information(
                self, "Remove Dataset",
                f"'{title}' is part of the default dataset list and cannot "
                f"be removed. Only datasets you added yourself can be removed."
            )
            return

        reply = QMessageBox.question(
            self, "Remove Dataset",
            f"Remove dataset '{title}' from the database?\n\n"
            f"This deletes its local tile-index file (if any) and cannot "
            f"be undone -- though it can be re-added later via its STAC "
            f"collection.json URL.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        # Unload its tile-index layer from the project if this window loaded it.
        layer = self.tile_layers.pop(key, None)
        if layer is not None:
            self.session_layer_ids.discard(layer.id())
            if QgsProject.instance().mapLayer(layer.id()) is not None:
                QgsProject.instance().removeMapLayer(layer.id())
            if self.iface is not None:
                self.iface.mapCanvas().refresh()

        try:
            core.remove_dataset(self.library, self.library_path, self.plugin_dir, key,
                                 save_root=self.full_library)
        except Exception as e:
            QMessageBox.critical(self, "Remove failed", str(e))
            self._log(f"ERROR: {e}")
            return

        self._log(f"Removed dataset '{title}' from the database.")
        self._populate_table()

    # ------------------------------------------------------------------
    # Closing: offer to unload everything this window added
    # ------------------------------------------------------------------
    def closeEvent(self, event):
        if self.map_tool is not None and self.iface is not None:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
            self.map_tool = None

        if self.session_layer_ids:
            reply = QMessageBox.question(
                self, "QCT NZ Elevation",
                "Unload all layers added by this window before closing?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._unload_session_layers()

        event.accept()

    def _unload_session_layers(self):
        project = QgsProject.instance()

        ids_to_remove = [lid for lid in self.session_layer_ids if project.mapLayer(lid) is not None]
        if ids_to_remove:
            project.removeMapLayers(ids_to_remove)

        root = project.layerTreeRoot()
        for group_name in self.session_group_names:
            group = root.findGroup(group_name)
            if group is not None and not group.findLayers():
                root.removeChildNode(group)

        self.session_layer_ids.clear()
        self.session_group_names.clear()
        self.tile_layers.clear()

        if self.iface is not None:
            self.iface.mapCanvas().refresh()
        self._update_button_state()
