"""Top-down vehicle drawings and the rigid body sections used on curves."""

from PySide6.QtGui import QColor, QPainter

from vehicle_geometry import PIXELS_PER_METRE, body_rect, joint_from_rear
from vehicles import Vehicle, VehicleKind


GLASS = QColor("#334e60")
CHASSIS = QColor("#252e35")


def _body(painter, x, y, length, width, colour, radius):
    painter.setBrush(colour)
    painter.drawRoundedRect(x, y, length, width, radius, radius)


def _bus(painter, length, width, articulated):
    body = QColor("#59bfae")
    sections = [(0, length)]
    if articulated:
        joint = joint_from_rear(VehicleKind.ARTICULATED_BUS, length) - 4
        # The narrower, ribbed bellows connect two passenger compartments.
        painter.fillRect(joint, 2, 9, width - 4, CHASSIS)
        for x in range(joint + 1, joint + 9, 3):
            painter.fillRect(x, 3, 1, width - 6, QColor("#a7b3b0"))
        sections = [(0, joint), (joint + 9, length - joint - 9)]

    for start, size in sections:
        _body(painter, start, 0, size, width, body, 4)
        for x in range(start + 5, start + size - 13, 12):
            for y in (1, width - 4):
                painter.fillRect(x, y, 10, 3, GLASS)
        _body(painter, start + size // 3, width // 2 - 4, 17, 8, QColor("#b3e4d7"), 2)
    _body(painter, length - 8, 3, 5, width - 6, GLASS, 2)


def _lorry(painter, length, width, kind):
    semi = kind is VehicleKind.ARTICULATED_LORRY
    tipper = kind is VehicleKind.TIPPER
    cab_x = length - 19
    # The tractor's exposed coupling separates it visually from its semi-trailer.
    body_length = joint_from_rear(kind, length) - 2 if semi else cab_x - 2
    painter.fillRect(body_length - 1, width // 2 - 5, cab_x - body_length + 3, 10, CHASSIS)
    if semi:
        # Rear axle and fairings on the tractor ahead of the coupling.
        painter.fillRect(body_length + 3, 2, 8, width - 4, CHASSIS)
        _body(painter, cab_x - 13, 3, 15, width - 6, QColor("#5e8697"), 2)
    cargo = QColor("#e6bc7e") if tipper else QColor("#c1cbd2")
    _body(painter, 0, 0, body_length, width, cargo, 2)
    if tipper:
        _body(painter, 3, 3, body_length - 6, width - 6, QColor("#79664e"), 2)
    else:
        for x in range(7, body_length - 4, 9):
            painter.fillRect(x, 3, 1, width - 6, QColor("#a5b3bc"))

    cab = QColor("#e09953") if tipper else QColor("#719cd1")
    _body(painter, cab_x, 1, 19, width - 2, cab, 4)
    _body(painter, length - 7, 4, 4, width - 8, GLASS, 1)


def draw_vehicle(painter: QPainter, vehicle: Vehicle, lane_y: int, *, front_x=None, car_colour="#ffc354"):
    """Draw from the rear towards the front, centred on the selected lane."""
    kind = vehicle.kind
    bounds = body_rect(kind)
    length, width = int(bounds.width()), int(bounds.height())
    painter.save()
    if front_x is None:
        front_x = round(vehicle.front_m * PIXELS_PER_METRE)
    painter.translate(front_x + bounds.left(), lane_y + bounds.top())

    if kind in (VehicleKind.BUS, VehicleKind.ARTICULATED_BUS):
        _bus(painter, length, width, kind is VehicleKind.ARTICULATED_BUS)
    elif kind in (VehicleKind.RIGID_LORRY, VehicleKind.ARTICULATED_LORRY, VehicleKind.TIPPER):
        _lorry(painter, length, width, kind)
    elif kind is VehicleKind.MOTORCYCLE:
        _body(painter, 0, 3, length, 4, CHASSIS, 2)
        _body(painter, 4, 1, length - 9, width - 2, QColor("#e67c76"), 3)
        painter.fillRect(length - 7, 0, 2, width, CHASSIS)
        painter.setBrush(QColor("#f5f1de"))
        painter.drawEllipse(9, 2, 5, 5)
    elif kind is VehicleKind.VAN:
        _body(painter, 0, 0, length, width, QColor("#e4e6dc"), 4)
        _body(painter, length - 14, 2, 7, width - 4, GLASS, 2)
        painter.fillRect(4, width // 2, 12, 1, QColor("#aab5b4"))
    else:
        _body(painter, 0, 0, length, width, QColor(car_colour), 7)
        _body(painter, 8, 3, 6, width - 6, GLASS, 2)
        _body(painter, length - 16, 3, 8, width - 6, GLASS, 2)
    painter.restore()
