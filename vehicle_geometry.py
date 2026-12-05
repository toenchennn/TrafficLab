"""Rigid bodies and articulated joints shared by drawing, hit testing and traffic movement."""

from functools import lru_cache
from math import atan2, degrees

from PySide6.QtCore import QRectF
from PySide6.QtGui import QTransform

from settings import VehicleKind


PIXELS_PER_METRE = 10


def joint_from_rear(kind, length):
    """Hinge position in drawing pixels measured from the back bumper."""
    if kind is VehicleKind.ARTICULATED_BUS:
        return length * 45 // 100 + 4
    if kind is VehicleKind.ARTICULATED_LORRY:
        return length - 50  # Five metres from the tractor's front bumper to its fifth wheel.


def body_rect(kind):
    """Drawing bounds in pixels, relative to the centre of the front bumper."""
    length = round(kind.length_m * PIXELS_PER_METRE)
    width = round(kind.width_m * PIXELS_PER_METRE)
    return QRectF(-length, -(width // 2), length, width)


@lru_cache(maxsize=None)
def body_sections(kind):
    """Sprite rectangles from front to rear, sharing the hinge on articulated vehicles."""
    bounds = body_rect(kind)
    pivot = joint_from_rear(kind, int(bounds.width()))
    if pivot is None:
        return (bounds,)
    front, rear = QRectF(bounds), QRectF(bounds)
    front.setLeft(bounds.left() + pivot)
    rear.setRight(front.left())
    return front, rear


def placed_sections(kind, front, point_at, origin, pixels_per_metre):
    """Place each sprite section on its axles. All distances on the route are in metres."""
    sections = body_sections(kind)
    scale = pixels_per_metre / PIXELS_PER_METRE
    if len(sections) == 1:
        length = kind.length_m
        # Support the rigid body inside its bumpers. This shares the swing
        # of a bus on a bend between the middle and its overhanging ends.
        a = point_at(front - 0.15 * length)
        b = point_at(front - 0.85 * length)
        anchor = origin + (a + b) / 2
        pivot_x = sections[0].center().x()
        axes = (a - b,)
    else:
        pivot_x = sections[0].left()
        hinge_m = front + pivot_x / PIXELS_PER_METRE
        hinge = point_at(hinge_m)
        anchor = origin + hinge
        # Each section steers from the common hinge towards a point near
        # its far axle. The two bodies keep their actual lengths on curves.
        forward = 0.83 * sections[0].width() / PIXELS_PER_METRE
        back = 0.83 * sections[1].width() / PIXELS_PER_METRE
        axes = (point_at(hinge_m + forward) - hinge,
                hinge - point_at(hinge_m - back))
    for bounds, axis in zip(sections, axes):
        angle = degrees(atan2(axis.y(), axis.x()))
        transform = (QTransform().translate(anchor.x(), anchor.y()).rotate(angle)
                     .scale(scale, scale).translate(-pivot_x, 0))
        yield bounds, transform

