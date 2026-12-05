"""Start TrafficLab with its road builder and live signal demo."""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QComboBox, QTabWidget, QVBoxLayout, QWidget

from road_builder import RoadBuilder

from simulation import ROAD_LENGTH_M, STOP_LINE_M, TICK_MS, Simulation
from vehicle_drawing import PIXELS_PER_METRE, draw_vehicle


ROAD_WIDTH = round(ROAD_LENGTH_M * PIXELS_PER_METRE)
STOP_LINE_X = round(STOP_LINE_M * PIXELS_PER_METRE)
RED_LIGHT_COLOUR = QColor("#ff6659") # Red-light colour
AMBER_LIGHT_COLOUR = QColor("#ffbf42") # Amber-light colour
GREEN_LIGHT_COLOUR = QColor("#58df99") # Green-light colour


class TrafficWindow(QWidget):
    """Display the simulation and let the driver change the side of the road shown."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TrafficLab")
        self.setFixedSize(ROAD_WIDTH, 270)
        self.traffic_side = QComboBox(self)
        self.traffic_side.setAccessibleName("Driving side")
        self.traffic_side.addItems(["Right-hand traffic", "Left-hand traffic"])
        self.traffic_side.adjustSize()
        self.traffic_side.move(12, 12)
        self.traffic_side.currentIndexChanged.connect(lambda _: self.update())
        self.simulation = Simulation()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.timer.setInterval(TICK_MS)

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def advance(self):
        """Run one simulation tick and request a repaint with the new state."""
        self.simulation.advance()
        self.update()

    def paintEvent(self, event):
        """Draw the road, signal and vehicles on the visible stretch of the loop."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        painter.fillRect(self.rect(), QColor("#c9dbc3"))
        painter.translate(0, 20)
        # Switching sides changes the vertical layout. Travel is always left to right.
        left_hand = self.traffic_side.currentIndex() == 1
        lane_y = 89 if left_hand else 145
        signal_top = -12 if left_hand else 181
        painter.fillRect(0, 56, ROAD_WIDTH, 122, QColor("#37434b"))
        paint = QColor("#f5f1de")
        for y in (61, 171):
            painter.fillRect(0, y, ROAD_WIDTH, 2, paint)
        for x in range(12, ROAD_WIDTH, 58):
            painter.fillRect(x, 115, 30, 3, paint)
        painter.fillRect(STOP_LINE_X, 62 if left_hand else 118, 4, 54, paint)

        painter.setBrush(QColor("#263039"))
        painter.drawRoundedRect(STOP_LINE_X - 12, signal_top, 28, 65, 8, 8)
        unlit = QColor("#526069")
        active = self.simulation.phase.lamps
        lamps = (("red", RED_LIGHT_COLOUR), ("amber", AMBER_LIGHT_COLOUR),
                 ("green", GREEN_LIGHT_COLOUR))
        for row, (lamp, colour) in enumerate(lamps):
            painter.setBrush(colour if lamp in active else unlit)
            painter.drawEllipse(STOP_LINE_X - 6, signal_top + 5 + row * 20, 16, 16)

        for vehicle in self.simulation.vehicles:
            if vehicle.front_m - vehicle.kind.length_m < ROAD_LENGTH_M:
                draw_vehicle(painter, vehicle, lane_y)


class TrafficLabWindow(QTabWidget):
    """Keep the editor and signal demo available in the same application."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TrafficLab")
        self.resize(1040, 620)
        self.builder = RoadBuilder()
        self.addTab(self.builder, "Road builder")
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(TrafficWindow(), alignment=Qt.AlignmentFlag.AlignCenter)
        self.addTab(page, "Signal demo")

    def closeEvent(self, event):
        if self.builder.may_replace():
            super().closeEvent(event)
        else:
            event.ignore()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = TrafficLabWindow()
    window.show()
    sys.exit(app.exec())
