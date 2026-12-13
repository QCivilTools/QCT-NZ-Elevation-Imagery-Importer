"""
dialog.py

"QCT NZ Elevation & Imagery Importer" window.

This window is NON-MODAL (shown with .show(), not a blocking exec), so the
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

  5. Progress bar - percent-complete for every action above.

The window has three tabs: Import (everything above), Log (every action,
result, warning and error, time-stamped) and About (QCivilTools list with
install / update). A Help panel on the right explains the selected tab and
can be hidden with its tick box.

Closing the window (X, Close, or Esc) asks whether to keep or remove the
layers this window added, then clears all inputs, so the window starts from
its defaults the next time it is opened.
"""
import os
from datetime import datetime

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QTableWidget,
    QTableWidgetItem, QHeaderView, QPushButton, QAbstractItemView,
    QLineEdit, QTextEdit, QGroupBox, QMessageBox, QProgressBar, QFileDialog,
    QApplication, QComboBox, QTextBrowser, QScrollArea, QWidget, QFrame,
    QTabWidget, QSplitter, QCheckBox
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

HELP_IMPORT = """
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
<p>When you close this window it asks whether to <b>keep or remove</b>
the layers it added to your project (your own layers are never
touched). It then clears everything you entered, so the next time you
open it, it starts from its defaults. Datasets you added to the User
catalog are kept.</p>

<hr>
<p>Data: <a href="https://data.linz.govt.nz">LINZ</a> open data
(CC BY 4.0). Version __VERSION__.</p>
"""

HELP_LOG = """
<h3>Log</h3>
<p>Everything this tool does is written here with the time and a level:
<b>INFO</b> for steps and results, <b>WARNING</b> for things that need
your attention, and <b>ERROR</b> when something failed (with the reason).
Messages shown in pop-up boxes and in the progress bar are logged too.</p>
<ul>
<li><b>Clear log</b> empties the list.</li>
<li><b>Copy</b> puts the whole log on the clipboard.</li>
<li><b>Save log to file</b> writes it to a text file &mdash; attach it
when you report a problem.</li>
</ul>
<p>The log is cleared when you close the window.</p>
"""

HELP_ABOUT = """
<h3>About</h3>
<p>Shows the current <b>QCivilTools</b> tools with the version you have
installed and the newest version available, and lets you install or
update them from inside this window.</p>
<ul>
<li><b>Check for updates</b> reads the newest versions from GitHub (done
automatically the first time you open this tab).</li>
<li><b>Install / Update</b> asks first, then downloads the tool from
QCivilTools on GitHub, checks it and swaps it in. The copy it replaces
is kept in the <code>qct_plugin_backups</code> folder next to your QGIS
plugins folder.</li>
<li><b>Update all</b> updates every tool that has a newer version.</li>
<li><b>Include test versions</b> also offers newer versions that are
still being tested. Your choice is remembered for all QCivilTools
tools.</li>
</ul>
<p>Updating this tool takes effect after restarting QGIS. Nothing is
installed without your confirmation.</p>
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
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        # Closing deletes the window, so opening it again builds a fresh one
        # that starts from the defaults (see closeEvent).
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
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
        self._log("QCT NZ Elevation & Imagery Importer " + self._plugin_version()
                  + " opened.")
        self._populate_table()
        self._ensure_default_crs()
        self._refresh_crop_layer_combo()

    def reject(self):
        """Esc closes through closeEvent, so the keep/remove question is asked."""
        self.close()

    def showEvent(self, event):
        # Refresh the layer list each time the window is (re)shown, so layers
        # added to the project since last time appear without a manual refresh.
        self._refresh_crop_layer_combo()
        super().showEvent(event)

    # ------------------------------------------------------------------
    def _build_ui(self):
        outer = QVBoxLayout(self)

        # Tabs on the left (Import, Log, About), Help panel on the right.
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        self.tabs = QTabWidget()

        # Import tab: all controls, inside a scroll area so every button
        # stays reachable at any window size.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_container = QWidget()
        layout = QVBoxLayout(left_container)
        scroll.setWidget(left_container)
        self.tabs.addTab(scroll, "Import")
        self.tabs.addTab(self._build_log_tab(), "Log")
        self.about_tab = self._build_about_tab()
        self.tabs.addTab(self.about_tab, "About")

        splitter.addWidget(self.tabs)
        self.help_panel = self._build_help_panel()
        splitter.addWidget(self.help_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([700, 320])

        # Bottom row: last message and the Help panel tick box.
        bottom = QHBoxLayout()
        self.status_label = QLabel("Ready.")
        bottom.addWidget(self.status_label, 1)
        self.help_toggle = QCheckBox("Help panel")
        self.help_toggle.setChecked(True)
        self.help_toggle.setToolTip("Show or hide the help on the right")
        self.help_toggle.toggled.connect(self.help_panel.setVisible)
        bottom.addWidget(self.help_toggle)
        outer.addLayout(bottom)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._on_tab_changed(0)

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

        layout.addStretch(1)

        self._update_button_state()

    # ------------------------------------------------------------------
    # Log tab
    # ------------------------------------------------------------------
    def _build_log_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addWidget(QLabel(
            "Everything this tool does, with the time. Newest at the bottom."))
        row.addStretch(1)
        btn_clear = QPushButton("Clear log")
        btn_clear.setAutoDefault(False)
        btn_clear.clicked.connect(lambda _c=False: self.log_text.clear())
        row.addWidget(btn_clear)
        btn_copy = QPushButton("Copy")
        btn_copy.setAutoDefault(False)
        btn_copy.clicked.connect(self._copy_log)
        row.addWidget(btn_copy)
        btn_save = QPushButton("Save log to file...")
        btn_save.setAutoDefault(False)
        btn_save.clicked.connect(self._save_log_to_file)
        row.addWidget(btn_save)
        v.addLayout(row)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.log_text.setStyleSheet("font-family: monospace; font-size: 11px;")
        v.addWidget(self.log_text)
        return w

    def _log(self, message, level=None):
        """Write one time-stamped line to the Log tab and the status line."""
        message = str(message)
        if level is None:
            head = message.lstrip().upper()
            if head.startswith("ERROR"):
                level = "ERROR"
            elif head.startswith("WARNING"):
                level = "WARNING"
            else:
                level = "INFO"
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"{stamp} [{level}] {message}")
        label = getattr(self, "status_label", None)
        if label is not None and not message.startswith("  "):
            label.setText(message.splitlines()[0][:200] if message else "")

    def _box(self, kind, title, text):
        """Show a message box and log the same text."""
        level = {"critical": "ERROR", "warning": "WARNING"}.get(kind, "INFO")
        self._log(f"{title}: {text}", level=level)
        getattr(QMessageBox, kind)(self, title, text)

    def _copy_log(self, _checked=False):
        QApplication.clipboard().setText(self.log_text.toPlainText())
        self.status_label.setText("Log copied to the clipboard.")

    def _save_log_to_file(self, _checked=False):
        path, _filter = QFileDialog.getSaveFileName(
            self, "Save log", "", "Text files (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.log_text.toPlainText())
        except OSError as e:
            self._box("critical", "Save log", f"Could not save the log: {e}")
            return
        self._log(f"Log saved to {path}")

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
        panel = QGroupBox("Help")
        panel_layout = QVBoxLayout(panel)
        self.help_browser = QTextBrowser()
        self.help_browser.setOpenExternalLinks(True)
        panel_layout.addWidget(self.help_browser)
        return panel

    def _on_tab_changed(self, index):
        """Show the help for the selected tab; check for updates the first
        time the About tab is opened."""
        pages = {0: HELP_IMPORT, 1: HELP_LOG, 2: HELP_ABOUT}
        # Plain literal + .replace() rather than an f-string: security
        # scanners flag interpolated strings containing the word "Select"
        # as SQL-like string building, which this is not.
        self.help_browser.setHtml(
            pages.get(index, HELP_IMPORT).replace(
                "__VERSION__", self._plugin_version()))
        if (self.tabs.widget(index) is self.about_tab
                and not self._suite_checked):
            self._suite_check()

    def _reset_progress(self, text="Idle", value=0):
        if text != "Idle":
            self._log(text)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(value)
        self.progress_bar.setFormat(text)
        QApplication.processEvents()

    def _busy_progress(self, text):
        """Indeterminate (animated) bar for a single network step whose
        length can't be known in advance (one request, no per-item count)."""
        self._log(text)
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
        self._log(f"{label}: {total} item(s)")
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
            self._box("critical", "Catalog fetch failed",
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
            self._box("warning", "QCT NZ Elevation", "Select a dataset first.")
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
            self._box("critical", "Fetch failed", f"Could not fetch tile list: {e}")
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
                self._box("critical", "Load failed", str(e))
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
                self._box("critical", "Fetch failed", str(e))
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
            self._box("information", "QCT NZ Elevation", "Run 'Load Index' for this dataset first."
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
            self._box("warning", "No tiles specified",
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
            self._box("critical", "Load failed", str(e))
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
            self._box("information", "QCT NZ Elevation", "Run 'Load Index' for this dataset first."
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
                self._box("critical", "Export failed", f"Could not reproject crop shape: {e}")
                return

        self._log(f"Finding tiles intersecting the {source_desc} for '{title}' ...")
        tile_ids, tiff_urls = core.find_intersecting_tiles(index_layer, search_geom)
        if not tile_ids:
            self._box("warning", "No tiles found", "No tiles intersect the crop area.")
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
                self._box("critical", "Export failed",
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
            self._box("warning", "No layer", "Pick a layer from the dropdown first "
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
            self._box("warning", "Empty layer", "The selected layer has an empty extent.")
            return

        try:
            geom = self._layer_geom_to_project_crs(QgsGeometry.fromRect(extent), layer)
        except Exception as e:
            self._box("critical", "Export failed", f"Could not reproject layer extent: {e}")
            return

        self._export_with_geometry(geom, "box", f"extent of layer '{layer.name()}'")

    def _on_crop_to_polygon_layer_clicked(self):
        layer = self._current_crop_layer()
        if layer is None:
            return

        if not isinstance(layer, QgsVectorLayer) or not self._is_polygon_layer(layer):
            self._box("warning", "Not a polygon layer",
                "The selected layer is not a polygon vector layer. Use "
                "'Crop to Layer Extent' for non-polygon layers instead."
            )
            return

        # Selected features take priority; otherwise use every feature.
        features = list(layer.selectedFeatures()) or list(layer.getFeatures())
        geoms = [f.geometry() for f in features
                 if f.hasGeometry() and not f.geometry().isEmpty()]
        if not geoms:
            self._box("warning", "Empty layer", "The selected layer has no polygon features.")
            return

        merged = QgsGeometry.unaryUnion(geoms)
        if merged is None or merged.isEmpty():
            self._box("warning", "Invalid geometry",
                                 "Could not merge the layer's polygons into a crop shape.")
            return

        try:
            geom = self._layer_geom_to_project_crs(merged, layer)
        except Exception as e:
            self._box("critical", "Export failed", f"Could not reproject layer polygons: {e}")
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
            self._box("critical", "Export failed", str(e))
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
            self._box("warning", "No URL", "Paste a collection.json URL first.")
            return

        user_catalog = self._get_user_catalog()

        self._log(f"Fetching {url} ...")
        self._busy_progress("Fetching collection...")
        try:
            key, tile_count = core.import_stac_collection(user_catalog, url)
        except Exception as e:
            self._reset_progress("Failed", 0)
            self._box("critical", "Import failed", str(e))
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
            self._box("information", "Remove Dataset",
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
            self._box("critical", "Remove failed", str(e))
            self._log(f"ERROR: {e}")
            return

        self._log(f"Removed dataset '{title}' from the database.")
        self._populate_table()

    # ------------------------------------------------------------ About tab

    def _build_about_tab(self):
        """About: a short introduction to QCivilTools and the current list
        of QCivilTools tools, each with its installed and newest version and
        an Install / Update button."""
        import html as _html
        from qgis.PyQt.QtWidgets import (
            QAbstractItemView,
            QCheckBox,
            QHeaderView,
        )

        from . import qct_suite

        self._suite = qct_suite
        self._suite_rows = []
        self._suite_busy = False
        self._suite_checked = False
        own = qct_suite.read_installed(qct_suite.OWN_FOLDER) or {}
        author = _html.escape(own.get("author", ""))
        email = _html.escape(own.get("email", ""))
        tool_name = _html.escape(own.get("name", "QCT NZ Elevation & Imagery Importer"))

        w = QWidget()
        v = QVBoxLayout(w)

        intro = QLabel(
            f"<b>QCivilTools (QCT)</b> is a free, open-source suite of QGIS "
            f"plugins for civil and hydraulic engineering design: roads, "
            f"surfaces, drainage and flood modelling, survey data and CAD "
            f"exchange. Each tool adds itself to the <b>QCivilTools</b> menu."
            f"<br>Made by <b>{author}</b>, based on everyday civil design "
            f"work. Contact: <a href='mailto:{email}'>{email}</a> &middot; "
            f"Source code and issues: <a href='https://github.com/"
            f"QCivilTools'>github.com/QCivilTools</a><br>"
            f"This tool: <b>{tool_name}</b> "
            f"{_html.escape(self._plugin_version())}. Licence: "
            f"GPL-3.0-or-later."
        )
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(intro)

        columns = ["Tool", "What it does", "Installed", "Latest", "Status", ""]
        self.suite_table = QTableWidget(0, len(columns))
        self.suite_table.setHorizontalHeaderLabels(columns)
        self.suite_table.verticalHeader().hide()
        self.suite_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.suite_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.suite_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.suite_table.horizontalHeader()
        for column in range(len(columns)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.suite_table.itemSelectionChanged.connect(self._suite_show_notes)

        self.suite_notes = QTextBrowser()
        self.suite_notes.setMaximumHeight(110)
        self.suite_notes.setPlaceholderText(
            "Select a tool to see what changed in its newest version.")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.suite_table)
        splitter.addWidget(self.suite_notes)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        v.addWidget(splitter, 1)

        bar = QHBoxLayout()
        self.btn_suite_check = QPushButton("Check for updates")
        self.btn_suite_check.setAutoDefault(False)
        self.btn_suite_check.clicked.connect(
            lambda _checked=False: self._suite_check())
        bar.addWidget(self.btn_suite_check)
        self.btn_suite_update_all = QPushButton("Update all")
        self.btn_suite_update_all.setAutoDefault(False)
        self.btn_suite_update_all.setEnabled(False)
        self.btn_suite_update_all.clicked.connect(
            lambda _checked=False: self._suite_update_all())
        bar.addWidget(self.btn_suite_update_all)
        self.chk_suite_tests = QCheckBox("Include test versions")
        self.chk_suite_tests.setToolTip(
            "Also offer test versions: newer, but still being checked. "
            "Your choice is remembered for all QCivilTools tools.")
        self.chk_suite_tests.setChecked(qct_suite.include_tests())
        self.chk_suite_tests.toggled.connect(qct_suite.set_include_tests)
        self.chk_suite_tests.toggled.connect(self._suite_compare_all)
        bar.addWidget(self.chk_suite_tests)
        bar.addStretch(1)
        self.lbl_suite_status = QLabel(
            "Click Check for updates to see the newest versions.")
        bar.addWidget(self.lbl_suite_status)
        v.addLayout(bar)

        note = QLabel(
            "Install and Update download the tool from its QCivilTools page "
            "on GitHub, check it, and swap it in; the copy it replaces is "
            "kept in the qct_plugin_backups folder next to your QGIS plugins "
            "folder. Updating this tool (or the Plugin Manager) takes effect "
            "after restarting QGIS.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        v.addWidget(note)
        return w

    def _suite_set_busy(self, busy, text=""):
        self._suite_busy = busy
        self.btn_suite_check.setEnabled(not busy)
        self.btn_suite_update_all.setEnabled(
            not busy and any(r["action"] == "Update"
                             for r in self._suite_rows))
        self.suite_table.setEnabled(not busy)
        if text:
            self.lbl_suite_status.setText(text)
        if busy:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        else:
            QApplication.restoreOverrideCursor()
        QApplication.processEvents()

    def _suite_check(self):
        if self._suite_busy:
            return
        suite = self._suite
        self._suite_checked = True
        self._suite_set_busy(True, "Reading the QCivilTools list...")
        try:
            entries, warning = suite.suite_list()
            if warning:
                self._log(f"Could not read the current QCivilTools list from "
                          f"GitHub ({warning}); showing the list that came "
                          f"with this tool.", level="WARNING")
            feed = {}
            try:
                feed = suite.load_feed()
            except suite.SuiteError as e:
                self._log(f"Could not read the QCivilTools versions list: {e} "
                          f"Versions may be out of date.", level="WARNING")
            rows = []
            for k, entry in enumerate(entries, 1):
                self.lbl_suite_status.setText(
                    f"Checking {entry['name']} ({k}/{len(entries)})...")
                QApplication.processEvents()
                rows.append(suite.check_plugin(entry, feed))
            self._suite_rows = rows
            self._suite_compare_all()
            updates = sum(r["action"] == "Update" for r in rows)
            for name, folder, by in suite.find_duplicates(rows):
                what = ("is also installed" if name == by
                        else f"is replaced by {by} but is still installed")
                self._log(f"{name} {what} in the folder '{folder}'. "
                          f"Uninstall that copy in Plugins > Manage and "
                          f"Install Plugins.", level="WARNING")
            status = (f"{len(rows)} tools, {updates} update(s) available."
                      if rows else "No tools found.")
        finally:
            self._suite_set_busy(False)
        self.lbl_suite_status.setText(status)

    def _suite_compare_all(self, *_args):
        include_tests = self.chk_suite_tests.isChecked()
        for row in self._suite_rows:
            self._suite.compare(row, include_tests=include_tests)
        self._suite_fill_table()

    def _suite_fill_table(self):
        suite = self._suite
        table = self.suite_table
        selected = table.currentRow()
        table.setRowCount(0)
        table.setRowCount(len(self._suite_rows))
        for index, row in enumerate(self._suite_rows):
            latest = suite.version_text(row["latest"])
            if latest and row["build"]["test"]:
                latest += " (test)"
            values = [row["name"], row["entry"].get("purpose", ""),
                      suite.version_text(row["installed"]) or "-",
                      latest or "-", row["status"]]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if row["action"] == "Update":
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                table.setItem(index, column, item)
            if row["action"]:
                button = QPushButton(row["action"])
                button.setAutoDefault(False)
                button.clicked.connect(
                    lambda _checked=False, r=row: self._suite_install([r]))
                table.setCellWidget(index, 5, button)
        table.resizeRowsToContents()
        if 0 <= selected < len(self._suite_rows):
            table.selectRow(selected)
        self.btn_suite_update_all.setEnabled(
            not self._suite_busy
            and any(r["action"] == "Update" for r in self._suite_rows))
        self._suite_show_notes()

    def _suite_show_notes(self):
        index = self.suite_table.currentRow()
        if not 0 <= index < len(self._suite_rows):
            self.suite_notes.clear()
            return
        row = self._suite_rows[index]
        link = (f"https://github.com/{row['entry']['owner']}/"
                f"{row['entry']['repo']}")
        text = row["notes"] or "No change notes."
        self.suite_notes.setPlainText(f"{row['name']} - {link}\n\n{text}")

    def _suite_update_all(self):
        # This tool and the Plugin Manager go last: they need a restart.
        rows = [r for r in self._suite_rows if r["action"] == "Update"]
        self._suite_install(sorted(
            rows, key=lambda r: self._suite.needs_restart(r["folder"])))

    def _suite_install(self, rows):
        if self._suite_busy or not rows:
            return
        suite = self._suite
        lines = []
        for r in rows:
            verb = "Install" if r["installed"] is None else r["action"]
            test = " (test version)" if r["build"]["test"] else ""
            lines.append(f"{verb} {r['name']} "
                         f"{suite.version_text(r['latest'])}{test}")
            if r["installed"] and r["entry"].get("update_note"):
                lines.append(f"    {r['entry']['update_note']}")
            if suite.needs_restart(r["folder"]):
                lines.append("    Takes effect after restarting QGIS.")
        answer = QMessageBox.question(
            self, "QCivilTools", "\n".join(lines) + "\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._suite_set_busy(True)
        try:
            for r in rows:
                self.lbl_suite_status.setText(f"Installing {r['name']}...")
                QApplication.processEvents()
                try:
                    message = suite.install(r)
                    self._log(f"{r['name']}: {message}", level="INFO")
                except suite.SuiteError as e:
                    self._log(f"{r['name']}: {e}", level="ERROR")
        finally:
            self._suite_set_busy(False)
        self._suite_compare_all()
        self.lbl_suite_status.setText("Done - see the Log tab for details.")

    # ------------------------------------------------------------------
    # Closing: offer to unload everything this window added
    # ------------------------------------------------------------------
    def closeEvent(self, event):
        if getattr(self, "_suite_busy", False):
            QMessageBox.information(
                self, "QCT NZ Elevation",
                "An install or update is running. Wait for it to finish, "
                "then close the window.")
            event.ignore()
            return

        if self.map_tool is not None and self.iface is not None:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
            self.map_tool = None

        # 1. Layers and groups this window added: keep or remove.
        project = QgsProject.instance()
        added = [lid for lid in self.session_layer_ids
                 if project.mapLayer(lid) is not None]
        if added:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("QCT NZ Elevation")
            box.setText(
                f"This window added {len(added)} layer(s) to your project.\n"
                "Keep them or remove them?")
            keep_btn = box.addButton(
                "Keep layers", QMessageBox.ButtonRole.AcceptRole)
            remove_btn = box.addButton(
                "Remove layers", QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(keep_btn)
            box.exec()
            if box.clickedButton() is remove_btn:
                self._unload_session_layers()
                self._log(f"Removed {len(added)} layer(s) added by this window.")
            else:
                self._log(f"Kept {len(added)} layer(s) in the project.")

        # 2. Clear the inputs so the next opening starts from the defaults.
        self._clear_inputs()
        event.accept()

    def _clear_inputs(self):
        """Back to the default state (the window is also deleted on close)."""
        self.filter_edit.clear()
        self.tile_names_edit.clear()
        self.import_url_edit.clear()
        self.table.clearSelection()
        self.catalog_combo.setCurrentIndex(0)
        self.crop_layer_combo.setCurrentIndex(-1)
        self.tile_layers.clear()
        self.session_layer_ids.clear()
        self.session_group_names.clear()
        self._reset_progress("Idle", 0)
        self.log_text.clear()
        self.tabs.setCurrentIndex(0)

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
