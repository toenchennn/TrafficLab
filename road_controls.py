"""Edit a junction's signs together and draw the controls on their incoming lanes."""

from dataclasses import replace
from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton, QVBoxLayout

from road_drawing import direction, lane_path, stop_line_px
from road_layout import RoadType, Sign
from traffic_light import approach_phase


class SignDialog(QDialog):
    def __init__(self, section, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Junction priority signs")
        self.section = section
        self.boxes = {}
        self.draft = section
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        for side in sorted(section.sides):
            box = QComboBox()
            for sign in Sign:
                if sign is not Sign.ROUNDABOUT or section.kind is RoadType.ROUNDABOUT:
                    box.addItem(sign.value, sign)
            box.setCurrentIndex(box.findData(section.signs[side]))
            form.addRow(f"From the {side.name.lower()}", box)
            self.boxes[side] = box
        if section.kind is RoadType.ROUNDABOUT:
            all_entries = QPushButton("Give way at all entries (205 + 215)")
            all_entries.clicked.connect(self._sign_roundabout)
            layout.addWidget(all_entries)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(buttons.Ok | buttons.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        for box in self.boxes.values():
            box.currentIndexChanged.connect(self.validate)
        self.validate()

    def _sign_roundabout(self):
        for box in self.boxes.values():
            box.setCurrentIndex(box.findData(Sign.ROUNDABOUT))

    def validate(self):
        signs = list(self.section.signs)
        for side, box in self.boxes.items():
            signs[side] = box.currentData()
        try:
            self.draft = replace(self.section, signs=tuple(signs))
            self.feedback.setText("")
        except ValueError as error:
            self.draft = None
            self.feedback.setText(str(error))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.draft is not None)


def _sign(painter, sign, left_hand):
    red = QColor("#bc352c")
    painter.setBrush(QColor("white"))
    painter.setPen(QPen(red, 2))
    triangle = QPolygonF([QPointF(-5, -4), QPointF(5, -4), QPointF(0, 5)])
    if sign in (Sign.GIVE_WAY, Sign.ROUNDABOUT):
        painter.drawPolygon(triangle)
        if sign is Sign.ROUNDABOUT:
            painter.setBrush(QColor("#2865a2"))
            painter.setPen(QPen(QColor("white"), 0.8))
            painter.drawEllipse(QPointF(0, 10), 4.5, 4.5)
            painter.drawText(QRectF(-5, 5, 10, 10), Qt.AlignmentFlag.AlignCenter, "↻" if left_hand else "↺")
    elif sign is Sign.STOP:
        painter.setBrush(red)
        painter.setPen(QPen(QColor("white"), 0.8))
        points = [radians(22.5 + 45 * i) for i in range(8)]
        painter.drawPolygon(QPolygonF([QPointF(6*cos(a), 6*sin(a)) for a in points]))
        painter.drawText(QRectF(-6, -4, 12, 8), Qt.AlignmentFlag.AlignCenter, "STOP")
    elif sign is Sign.PRIORITY:
        painter.drawPolygon(QPolygonF([QPointF(-6, 5), QPointF(6, 5), QPointF(0, -6)]))
        painter.setPen(QPen(QColor("#202c31"), 1.6))
        painter.drawLine(QPointF(0, 3), QPointF(0, -2))
        painter.drawLine(QPointF(-2.5, 0), QPointF(2.5, 0))


def draw_controls(painter, section, elapsed_ms, left_hand):
    """Use the same stop-line distance and signal clock as the drivers."""
    for side in section.sides:
        sign = section.signs[side]
        if not section.lights and sign is Sign.NONE:
            continue
        exit_side = next(s for s in section.sides if s != side)
        path = lane_path(section, side, exit_side, left_hand)
        fraction = path.percentAtLength(stop_line_px(section.kind))
        centre = path.pointAtPercent(fraction)
        angle = radians(-path.angleAtPercent(fraction))
        kerb = QPointF(-sin(angle), cos(angle)) * (-1 if left_hand else 1)
        painter.save()
        if section.lights or sign in (Sign.STOP, Sign.GIVE_WAY, Sign.ROUNDABOUT):
            pen = QPen(QColor("#fff6e3"), 1.8)
            if not section.lights and sign is not Sign.STOP:
                pen.setDashPattern([1.5, 1.5])
            painter.setPen(pen)
            painter.drawLine(centre - kerb * 5, centre + kerb * 5)
        painter.translate(centre + kerb * 13)
        if section.lights:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#192b31"))
            painter.drawRoundedRect(QRectF(-3.7, -9, 7.4, 18), 2.5, 2.5)
            active = approach_phase(elapsed_ms, section, side).lamps
            for row, (lamp, colour) in enumerate((("red", "#ff6559"), ("amber", "#ffc651"), ("green", "#55dfa0"))):
                painter.setBrush(QColor(colour if lamp in active else "#50606a"))
                painter.drawEllipse(QPointF(0, -5.3 + row * 5.3), 2.2, 2.2)
            painter.translate(kerb * 10)
        if sign is not Sign.NONE:
            font = QFont(painter.font())
            font.setPixelSize(4 if sign is Sign.STOP else 7)
            font.setBold(True)
            painter.setFont(font)
            _sign(painter, sign, left_hand)
        painter.restore()
