"""
QCT NZ Elevation & Imagery Importer -- QCivilTools > NZ Elevation & Imagery Importer

Streams LINZ nz-elevation LiDAR DEM/DSM tiles straight into the current
QGIS project via GDAL /vsicurl/ -- no download required.

"NZ Elevation & Imagery Importer" opens a non-modal dataset window (see
dialog.py), so the QGIS map stays fully usable while it's open. All
loading logic (Load Index, Click on Map to Load, Load Tiles by Name/ALL,
Add Dataset from STAC) lives in that window.

Author: Dat Vu | https://github.com/datmast-cmd
"""
import os

from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtGui import QIcon

from . import core
from .dialog import NZElevationDatabaseDialog
from .qct_menu_helper import get_or_create_qct_menu, remove_action_from_qct_menu


class QCTNZElevationPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)

        self.action = None
        self.library = None
        self.dialog = None

    # ------------------------------------------------------------------
    # GUI setup / teardown
    # ------------------------------------------------------------------
    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self.action = QAction(icon, "NZ Elevation & Imagery Importer", self.iface.mainWindow())
        self.action.setToolTip("QCivilTools \u2013 NZ Elevation & Imagery Importer (LINZ DEM/DSM/aerial imagery)")
        self.action.triggered.connect(self.run)

        get_or_create_qct_menu(self.iface).addAction(self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

        self.iface.removeToolBarIcon(self.action)
        remove_action_from_qct_menu(self.iface, self.action)
        if self.action:
            self.action.deleteLater()

    # ------------------------------------------------------------------
    # Open (or re-focus) the database window
    # ------------------------------------------------------------------
    def run(self):
        if self.library is None:
            self.library = core.load_library(core.default_library_path(self.plugin_dir))

        if self.dialog is None:
            self.dialog = NZElevationDatabaseDialog(
                self.library, self.plugin_dir, iface=self.iface, parent=self.iface.mainWindow()
            )
            self.dialog.destroyed.connect(self._on_dialog_destroyed)

        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _on_dialog_destroyed(self):
        self.dialog = None
