"""A pannable road-building surface with grid-snapped drops and moves."""

from dataclasses import replace
from math import floor

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from road_drawing import TILE, draw_section
from road_layout import RoadType, Section, starter_layout
from route_preview import TestDrive
from road_controls import draw_controls
from settings import TICK_MS


ROAD_MIME = "application/x-trafficlab-road-section"
GROUND = QColor("#e6ecdf")
GRID = QColor("#ccd6c8")
ACCENT = QColor("#19745e")


class RoadCanvas(QWidget):
    changed = Signal()
    selectionChanged = Signal()
    drivingChanged = Signal(bool)
    zoomChanged = Signal(float)
    telemetryChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Road layout")
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.roads = starter_layout()
        self.selected = None
        self.selected_driver = None
        self.brush = None
        self.hover = None
        self.drop_kind = None
        self.drive = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.gesture = None
        self.dragged = False
        self.zoom = 1.0
        self.left_hand = False
        self.random_turns = True
        self.centre_view()

    def centre_view(self):
        if self.selected is not None:
            x, y = self.selected
        elif self.roads:
            xs, ys = zip(*self.roads)
            x, y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        else:
            x = y = 0
        self.centre = QPointF((x + 0.5) * TILE, (y + 0.5) * TILE)
        self.hover = None
        self.update()

    def origin(self):
        """Viewport position of the top-left corner of world cell (0, 0)."""
        return QPointF(self.width() / 2, self.height() / 2) - self.centre * self.zoom

    def cell_at(self, pos):
        world = (QPointF(pos) - self.origin()) / self.zoom
        return floor(world.x() / TILE), floor(world.y() / TILE)

    def zoom_by(self, factor, anchor=None):
        """Keep the world point beneath the mouse fixed during a wheel zoom."""
        anchor = QPointF(self.width() / 2, self.height() / 2) if anchor is None else anchor
        relative = anchor - QPointF(self.width() / 2, self.height() / 2)
        new_zoom = max(0.25, min(4.0, self.zoom * factor))
        self.centre = self.centre + relative / self.zoom - relative / new_zoom
        self.zoom = new_zoom
        self.hover = None
        self.zoomChanged.emit(new_zoom)
        self.update()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            steps = (event.angleDelta().y() or event.pixelDelta().y()) / 120
            self.zoom_by(1.25 ** max(-12, min(12, steps)), event.position())
            event.accept()
        else:
            event.ignore()

    def set_controls(self, **changes):
        if self.selected is not None:
            current = self.roads[self.selected]
            updated = replace(current, **changes)
            if updated != current:
                self.roads[self.selected] = updated
                self._edited(self.selected)

    def select(self, cell):
        self.selected_driver = None
        self.selected = cell
        self.selectionChanged.emit()
        self.update()

    def select_vehicle(self, driver):
        self.selected = self.brush = self.gesture = None
        self.selected_driver = driver
        self.selectionChanged.emit()
        self.update()

    def add_vehicle(self):
        if not self.roads:
            return False
        drive = self.drive
        if drive is None:
            drive = TestDrive(self.roads, min(self.roads), left_hand=self.left_hand,
                              random_turns=self.random_turns, count=0)
        driver = drive.add_vehicle()
        if driver is None:
            return False
        self.drive = drive
        self.drivingChanged.emit(True)
        self.select_vehicle(driver)
        centre = driver.footprint().boundingRect().center()
        if not self.rect().contains((self.origin() + centre * self.zoom).toPoint()):
            self.centre = centre
        self.timer.start(TICK_MS)
        return True

    def remove_vehicle(self):
        if self.selected_driver is not None:
            self.drive.remove_vehicle(self.selected_driver)
            self.select_vehicle(None)
            if self.drive.finished:
                self.timer.stop()

    def set_drive(self, enabled):
        self.selected_driver = None
        if enabled and self.roads:
            start = self.selected if self.selected is not None else min(self.roads)
            self.drive = TestDrive(self.roads, start, left_hand=self.left_hand, random_turns=self.random_turns)
            self.timer.start(TICK_MS)
        else:
            self.drive = None
            self.timer.stop()
        self.drivingChanged.emit(self.drive is not None)
        self.selectionChanged.emit()
        self.update()

    def _tick(self):
        self.drive.advance()
        if self.selected_driver is not None:
            if self.selected_driver.finished and self.selected_driver not in self.drive.last_arrivals:
                self.select_vehicle(None)
            else:
                self.telemetryChanged.emit()
        self.update()
        if self.drive.finished:
            self.timer.stop()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.drive and not self.drive.finished:
            self.timer.start(TICK_MS)

    def replace_layout(self, roads):
        self.set_drive(False)
        self.roads = roads
        self.brush = self.gesture = None
        self.select(None)
        self.centre_view()

    def _edited(self, cell):
        self.gesture = None
        self.unsetCursor()
        if self.drive is not None:
            self.set_drive(False)
        self.select(cell)
        self.changed.emit()

    def place(self, kind, cell):
        if cell in self.roads:
            return False
        self.brush = None
        self.roads[cell] = Section(kind)
        self._edited(cell)
        return True

    def rotate_selected(self):
        if self.selected is not None:
            self.roads[self.selected] = self.roads[self.selected].rotated()
            self._edited(self.selected)

    def remove_selected(self):
        if self.selected_driver is not None:
            self.remove_vehicle()
        elif self.selected is not None:
            del self.roads[self.selected]
            self._edited(None)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), GROUND)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.origin())
        painter.scale(self.zoom, self.zoom)
        left, top = self.cell_at(QPointF(0, 0))
        right, bottom = self.cell_at(QPointF(self.width(), self.height()))
        grid_pen = QPen(GRID, 1)
        grid_pen.setCosmetic(True)
        painter.setPen(grid_pen)
        for x in range(left, right + 1):
            painter.drawLine(QPointF(x * TILE, top * TILE), QPointF(x * TILE, (bottom + 1) * TILE))
        for y in range(top, bottom + 1):
            painter.drawLine(QPointF(left * TILE, y * TILE), QPointF((right + 1) * TILE, y * TILE))

        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                section = self.roads.get((x, y))
                if section is not None:
                    painter.save()
                    painter.translate(x*TILE, y*TILE)
                    draw_section(painter, section)
                    draw_controls(painter, section, self.drive.elapsed_ms if self.drive else 0, self.left_hand)
                    painter.restore()
        if self.drive is not None:
            self.drive.draw(painter, self.selected_driver)

        if self.selected is not None:
            self._outline(painter, self.selected, ACCENT)
        preview = None
        if self.drop_kind is not None:
            preview = Section(self.drop_kind)
        elif self.gesture == "move" and self.dragged:
            preview = self.roads.get(self.selected)
        elif self.brush and self.gesture is None and self.hover not in self.roads:
            preview = Section(self.brush)
        if self.hover is not None and preview is not None:
            empty = self.hover not in self.roads
            self._outline(painter, self.hover, ACCENT if empty else QColor("#b45140"))
            if empty:
                painter.translate(self.hover[0]*TILE, self.hover[1]*TILE)
                painter.setOpacity(0.55)
                draw_section(painter, preview)

    @staticmethod
    def _outline(painter, cell, colour):
        x, y = cell
        tint = QColor(colour)
        tint.setAlpha(28)
        painter.setBrush(tint)
        pen = QPen(colour, 2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRoundedRect(QRectF(x*TILE+2, y*TILE+2, TILE-4, TILE-4), 5, 5)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_tool()
            return
        left = event.button() == Qt.MouseButton.LeftButton
        if not left and event.button() != Qt.MouseButton.MiddleButton:
            return
        self.setFocus()
        if left and self.drive is not None:
            world = (event.position() - self.origin()) / self.zoom
            driver = self.drive.vehicle_at(world)
            if driver is not None:
                self.select_vehicle(driver)
                return
        self.start_pos = event.position()
        self.start_centre = self.centre
        self.dragged = False
        self.button = event.button()
        cell = self.cell_at(self.start_pos)
        if left and cell in self.roads:
            self.toggle_off = cell == self.selected and self.brush is None
            self.brush = None
            self.select(cell)
            self.gesture = "move"
        else:
            self.gesture = "pan"

    def _track(self, pos):
        delta = pos - self.start_pos
        if delta.manhattanLength() >= QApplication.startDragDistance():
            self.dragged = True
        if self.dragged:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self.gesture == "pan":
                self.centre = self.start_centre - delta / self.zoom

    def mouseMoveEvent(self, event):
        if self.gesture:
            self._track(event.position())
        self.hover = self.cell_at(event.position())
        self.update()

    def mouseReleaseEvent(self, event):
        if self.gesture is None or event.button() != self.button:
            return
        pos = event.position()
        self._track(pos)
        cell = self.cell_at(pos)
        inside = self.rect().contains(pos.toPoint())
        if self.gesture == "move" and self.dragged and inside and cell not in self.roads:
            self.roads[cell] = self.roads.pop(self.selected)
            self._edited(cell)
        elif self.gesture == "move" and not self.dragged and self.toggle_off:
            self.select(None)
        elif self.gesture == "pan" and not self.dragged and inside and self.button == Qt.MouseButton.LeftButton:
            if self.brush:
                self.place(self.brush, cell)
            else:
                self.select(None)
        self.gesture = None
        self.unsetCursor()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def cancel_tool(self):
        self.gesture = self.brush = self.drop_kind = self.hover = None
        self.unsetCursor()
        self.select(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_tool()
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        try:
            name = bytes(event.mimeData().data(ROAD_MIME)).decode("ascii")
            self.drop_kind = RoadType[name]
        except (KeyError, UnicodeDecodeError):
            event.ignore()
            return
        self.hover = self.cell_at(event.position())
        event.acceptProposedAction()
        self.update()

    def dragMoveEvent(self, event):
        self.hover = self.cell_at(event.position())
        if self.drop_kind and self.hover not in self.roads:
            event.acceptProposedAction()
        else:
            event.ignore()
        self.update()

    def dragLeaveEvent(self, event):
        self.drop_kind = self.hover = None
        self.update()

    def finish_palette_drag(self):
        """Release the palette tool even when a native drag is cancelled outside the canvas."""
        self.drop_kind = self.hover = self.brush = None
        self.selectionChanged.emit()
        self.update()

    def dropEvent(self, event):
        if self.drop_kind and self.place(self.drop_kind, self.cell_at(event.position())):
            self.setFocus()
            event.acceptProposedAction()
        else:
            event.ignore()
        self.drop_kind = self.hover = None
        self.update()
