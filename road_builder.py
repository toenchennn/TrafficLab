"""Road palette, layout commands and local map files for the TrafficLab editor."""

from pathlib import Path

from PySide6.QtCore import QIODevice, QMimeData, QSaveFile, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QToolBar, QVBoxLayout, QWidget,
)

from road_controls import SignDialog
from road_canvas import GROUND, ROAD_MIME, RoadCanvas
from road_drawing import TILE, draw_section
from road_layout import RoadType, Section, decode_layout, encode_layout


class RoadPalette(QListWidget):
    """Provide copy-only road templates for Qt’s native drag-and-drop system."""

    dragFinished = Signal()

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Road sections")
        self.setDragEnabled(True)
        self.setIconSize(QSize(46, 46))
        self.setSpacing(2)
        self.setFixedWidth(174)
        for kind in RoadType:
            image = QPixmap(TILE, TILE)
            image.fill(GROUND)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw_section(painter, Section(kind))
            painter.end()
            item = QListWidgetItem(QIcon(image), kind.label, self)
            item.setSizeHint(QSize(155, 54))
            item.setData(Qt.ItemDataRole.UserRole, kind.name)

    def mimeTypes(self):
        return [ROAD_MIME]

    def mimeData(self, items):
        data = QMimeData()
        if items:
            name = items[0].data(Qt.ItemDataRole.UserRole)
            data.setData(ROAD_MIME, name.encode("ascii"))
        return data

    def supportedDropActions(self):
        return Qt.DropAction.CopyAction

    def startDrag(self, actions):
        super().startDrag(actions)
        self.dragFinished.emit()


class RoadBuilder(QWidget):
    def __init__(self):
        super().__init__()
        self.canvas = RoadCanvas()
        self.path = None
        self.dirty = False
        self.palette = RoadPalette()
        self.palette.itemClicked.connect(self._choose_brush)
        self.palette.dragFinished.connect(self.canvas.finish_palette_drag)

        bar = QToolBar()
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        for label, slot, shortcut in (
            ("New", self.new_layout, "Ctrl+N"), ("Open…", self.open_layout, "Ctrl+O"),
            ("Save…", self.save_layout, "Ctrl+S"),
        ):
            action = bar.addAction(label)
            action.triggered.connect(slot)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.addAction(action)
        bar.addSeparator()
        self.rotate = bar.addAction("Rotate ↻")
        self.remove = bar.addAction("Remove")
        for action, slot, shortcut in (
            (self.rotate, self.canvas.rotate_selected, "R"),
            (self.remove, self.canvas.remove_selected, "Delete"),
        ):
            action.triggered.connect(slot)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.addAction(action)
        bar.addSeparator()
        bar.addAction("Centre view").triggered.connect(self.canvas.centre_view)
        self.zoom_out = bar.addAction("Zoom out")
        self.zoom_out.triggered.connect(lambda: self.canvas.zoom_by(1 / 1.25))
        self.zoom_label = QLabel("100%")
        bar.addWidget(self.zoom_label)
        self.zoom_in = bar.addAction("Zoom in")
        self.zoom_in.triggered.connect(lambda: self.canvas.zoom_by(1.25))
        self.canvas.zoomChanged.connect(self._zoom_changed)
        bar.addSeparator()
        self.lights = bar.addAction("Traffic lights")
        self.lights.setCheckable(True)
        self.lights.setToolTip("Fit or remove traffic lights on the selected road")
        self.lights.triggered.connect(lambda on: self.canvas.set_controls(lights=on))
        self.signs = bar.addAction("Priority signs…")
        self.signs.triggered.connect(self.edit_signs)
        self.preview = bar.addAction("Test drive")
        self.preview.setCheckable(True)
        self.preview.setToolTip("Run traffic on the connected roads around the selected section")
        self.preview.triggered.connect(self.canvas.set_drive)
        self.canvas.drivingChanged.connect(self._show_drive_state)

        heading = QLabel("Road sections")
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        hint = QLabel("Drag a section, or select it and click an empty cell. Right-click or press Esc to cancel.")
        hint.setWordWrap(True)
        hint.setFixedWidth(170)
        rail = QVBoxLayout()
        rail.addWidget(heading)
        rail.addWidget(self.palette)
        rail.addWidget(hint)
        self.traffic_side = QComboBox()
        self.traffic_side.setAccessibleName("Builder driving side")
        self.traffic_side.setToolTip("Unsigned junctions use priority from the right in both driving modes.")
        self.traffic_side.addItems(["Right-hand traffic", "Left-hand traffic"])
        self.routing = QComboBox()
        self.routing.setAccessibleName("Junction route choice")
        self.routing.addItems(["Random connected exit", "Prefer straight ahead"])
        rail.addWidget(self.traffic_side)
        rail.addWidget(self.routing)
        self.traffic_side.currentIndexChanged.connect(self._drive_options)
        self.routing.currentIndexChanged.connect(self._drive_options)
        content = QHBoxLayout()
        content.addLayout(rail)
        content.addWidget(self.canvas, 1)
        vehicle_bar = QHBoxLayout()
        self.add_vehicle = QPushButton("Add vehicle")
        self.add_vehicle.setToolTip("Start a vehicle at a random clear position on a straight or bend")
        self.add_vehicle.clicked.connect(self._add_vehicle)
        self.inspector = QLabel()
        self.inspector.setAccessibleName("Vehicle details")
        self.remove_vehicle = QPushButton("Remove vehicle")
        self.remove_vehicle.clicked.connect(self.canvas.remove_vehicle)
        vehicle_bar.addWidget(self.add_vehicle)
        vehicle_bar.addWidget(self.inspector, 1)
        vehicle_bar.addWidget(self.remove_vehicle)
        self.status = QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(bar)
        layout.addLayout(content, 1)
        layout.addLayout(vehicle_bar)
        layout.addWidget(self.status)
        self.canvas.selectionChanged.connect(self._update_controls)
        self.canvas.changed.connect(self._mark_dirty)
        self.canvas.telemetryChanged.connect(self._update_inspector)
        self._update_controls()

    def _add_vehicle(self):
        if not self.canvas.add_vehicle():
            self.status.setText("No clear spawn position. Add a straight or bend, or wait for traffic to move.")

    def _update_inspector(self):
        driver = self.canvas.selected_driver
        if driver is None:
            self.inspector.setText("Click a vehicle to inspect it.")
            return
        car = driver.car
        name = car.kind.name.replace("_", " ").capitalize()
        acceleration = 0.0 if driver.finished else driver.current_acceleration_mps2
        self.inspector.setText(
            f"{name} #{driver.number + 1}   ·   Speed {car.speed_mps * 3.6:.1f} km/h   ·   "
            f"Acceleration {acceleration:+.2f} m/s²   ·   Length {car.kind.length_m:g} m"
        )

    def _zoom_changed(self, zoom):
        self.zoom_label.setText(f"{zoom:.0%}")
        self.zoom_in.setEnabled(zoom < 4)
        self.zoom_out.setEnabled(zoom > 0.25)

    def _drive_options(self):
        self.canvas.left_hand = self.traffic_side.currentIndex() == 1
        self.canvas.random_turns = self.routing.currentIndex() == 0
        self.canvas.set_drive(self.canvas.drive is not None)

    def edit_signs(self):
        if self.canvas.selected is None:
            return
        dialog = SignDialog(self.canvas.roads[self.canvas.selected], self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.canvas.set_controls(signs=dialog.draft.signs)

    def _choose_brush(self, item):
        kind = RoadType[item.data(Qt.ItemDataRole.UserRole)]
        self.canvas.brush = None if self.canvas.brush is kind else kind
        self.canvas.select(None)
        self.canvas.setFocus()

    def _mark_dirty(self):
        self.dirty = True
        self._update_controls()

    def _show_drive_state(self, active):
        self.preview.setChecked(active)
        self.preview.setText("End test drive" if active else "Test drive")

    def _update_controls(self):
        selected = self.canvas.selected
        if self.canvas.brush is None:
            self.palette.clearSelection()
        self.add_vehicle.setEnabled(bool(self.canvas.roads))
        self.remove_vehicle.setEnabled(self.canvas.selected_driver is not None)
        self._update_inspector()
        self.rotate.setEnabled(selected is not None)
        self.remove.setEnabled(selected is not None or self.canvas.selected_driver is not None)
        self.preview.setEnabled(bool(self.canvas.roads))
        section = self.canvas.roads.get(selected)
        self.lights.setEnabled(section is not None)
        self.lights.setChecked(bool(section and section.lights))
        self.signs.setEnabled(bool(section and len(section.sides) > 2))
        name = self.path.name if self.path else "Untitled layout"
        if self.dirty:
            name += " *"
        count = len(self.canvas.roads)
        detail = f"{count} section" if count == 1 else f"{count} sections"
        if selected is not None:
            detail = f"{self.canvas.roads[selected].kind.label} at {selected}"
        self.status.setText(f"{name}    ·    {detail}    |    Drag empty ground to pan, or middle-drag anywhere.")

    def may_replace(self):
        if not self.dirty:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "Road layout", "Save changes to this layout?",
                                      buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        return answer == buttons.Discard or (answer == buttons.Save and self.save_layout())

    def _replace(self, roads, path):
        self.dirty = False
        self.path = path
        self.palette.clearSelection()
        self.canvas.replace_layout(roads)

    def new_layout(self):
        if self.may_replace():
            self._replace({}, None)

    def open_layout(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Open road layout", "", "Road layouts (*.json)")
        if not filename or not self.may_replace():
            return
        path = Path(filename)
        try:
            roads = decode_layout(path.read_bytes())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Open road layout", str(error))
            return
        self._replace(roads, path)

    def save_layout(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save road layout", str(self.path or "roads.json"), "Road layouts (*.json)"
        )
        if not filename:
            return False
        # Commit the whole layout in one go, including when overwriting a file.
        data = encode_layout(self.canvas.roads).encode("utf-8")
        output = QSaveFile(filename)
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
            QMessageBox.warning(self, "Save road layout", output.errorString())
            return False
        self.path = Path(filename)
        self.dirty = False
        self._update_controls()
        return True
