from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsProject, QgsCoordinateTransform, QgsFeatureRequest, QgsRectangle,
    QgsGeometry, QgsWkbTypes
)
from qgis.gui import QgsMapTool, QgsRubberBand


class TileClickMapTool(QgsMapTool):
    """
    Map tool that, on click, looks for a feature in `tile_layer` under the
    cursor and calls `on_tile_selected(feature)` if one is found.
    """

    def __init__(self, canvas, tile_layer, on_tile_selected):
        super().__init__(canvas)
        self.canvas = canvas
        self.tile_layer = tile_layer
        self.on_tile_selected = on_tile_selected

    def canvasReleaseEvent(self, event):
        if self.tile_layer is None:
            return

        map_point = self.toMapCoordinates(event.pos())

        canvas_crs = self.canvas.mapSettings().destinationCrs()
        layer_crs = self.tile_layer.crs()

        if canvas_crs != layer_crs:
            transform = QgsCoordinateTransform(canvas_crs, layer_crs, QgsProject.instance())
            try:
                layer_point = transform.transform(map_point)
            except Exception:
                return
        else:
            layer_point = map_point

        click_geom = QgsGeometry.fromPointXY(layer_point)

        # Small search rectangle around the click point, in layer units, so
        # we only scan features whose bounding box is nearby (fast, uses
        # the layer's spatial index) before doing an exact geometry test.
        tol = max(self.canvas.mapUnitsPerPixel() * 3, 0.001)
        rect = QgsRectangle(
            layer_point.x() - tol, layer_point.y() - tol,
            layer_point.x() + tol, layer_point.y() + tol
        )

        request = QgsFeatureRequest().setFilterRect(rect)
        for feature in self.tile_layer.getFeatures(request):
            if feature.geometry().intersects(click_geom):
                self.on_tile_selected(feature)
                return
        # No tile found under the click - silently ignore


class RectangleMapTool(QgsMapTool):
    """
    Click-drag-release to draw a rectangular crop box. Calls
    `on_geometry_drawn(QgsGeometry)` (a rectangle, in canvas/project CRS)
    once the drag is released.
    """

    def __init__(self, canvas, on_geometry_drawn):
        super().__init__(canvas)
        self.canvas = canvas
        self.on_geometry_drawn = on_geometry_drawn
        self.start_point = None

        self.rubber_band = QgsRubberBand(canvas, QgsWkbTypes.GeometryType.PolygonGeometry)
        self.rubber_band.setColor(QColor(255, 80, 0, 70))
        self.rubber_band.setStrokeColor(QColor(255, 80, 0, 200))
        self.rubber_band.setWidth(2)

    def canvasPressEvent(self, event):
        self.start_point = self.toMapCoordinates(event.pos())
        self.rubber_band.reset(QgsWkbTypes.GeometryType.PolygonGeometry)

    def canvasMoveEvent(self, event):
        if self.start_point is None:
            return
        self._update_rubber_band(self.start_point, self.toMapCoordinates(event.pos()))

    def canvasReleaseEvent(self, event):
        if self.start_point is None:
            return
        end_point = self.toMapCoordinates(event.pos())
        self._update_rubber_band(self.start_point, end_point)

        rect = QgsRectangle(self.start_point, end_point)
        self.start_point = None

        if rect.width() == 0 or rect.height() == 0:
            return  # a click with no drag - ignore

        self.on_geometry_drawn(QgsGeometry.fromRect(rect))

    def _update_rubber_band(self, p1, p2):
        rect = QgsRectangle(p1, p2)
        self.rubber_band.setToGeometry(QgsGeometry.fromRect(rect), None)

    def deactivate(self):
        self.rubber_band.reset(QgsWkbTypes.GeometryType.PolygonGeometry)
        super().deactivate()


class PolygonMapTool(QgsMapTool):
    """
    Left-click to add vertices, double-click or right-click to finish.
    Calls `on_geometry_drawn(QgsGeometry)` (a closed polygon, in
    canvas/project CRS) once finished with 3+ vertices.
    """

    def __init__(self, canvas, on_geometry_drawn):
        super().__init__(canvas)
        self.canvas = canvas
        self.on_geometry_drawn = on_geometry_drawn
        self.points = []

        self.rubber_band = QgsRubberBand(canvas, QgsWkbTypes.GeometryType.PolygonGeometry)
        self.rubber_band.setColor(QColor(255, 80, 0, 70))
        self.rubber_band.setStrokeColor(QColor(255, 80, 0, 200))
        self.rubber_band.setWidth(2)

    def canvasPressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._finish()
            return
        self.points.append(self.toMapCoordinates(event.pos()))
        self._update_rubber_band(self.points)

    def canvasMoveEvent(self, event):
        if not self.points:
            return
        preview = self.points + [self.toMapCoordinates(event.pos())]
        self._update_rubber_band(preview)

    def canvasDoubleClickEvent(self, event):
        self._finish()

    def _update_rubber_band(self, points):
        if len(points) >= 3:
            ring = points + [points[0]]
            self.rubber_band.setToGeometry(QgsGeometry.fromPolygonXY([ring]), None)
        elif len(points) >= 1:
            self.rubber_band.reset(QgsWkbTypes.GeometryType.LineGeometry)
            self.rubber_band.setToGeometry(QgsGeometry.fromPolylineXY(points), None)

    def _finish(self):
        points = self.points
        self.points = []
        self.rubber_band.reset(QgsWkbTypes.GeometryType.PolygonGeometry)

        if len(points) < 3:
            return  # not enough vertices for a polygon - ignore

        ring = points + [points[0]]
        self.on_geometry_drawn(QgsGeometry.fromPolygonXY([ring]))

    def deactivate(self):
        self.points = []
        self.rubber_band.reset(QgsWkbTypes.GeometryType.PolygonGeometry)
        super().deactivate()
