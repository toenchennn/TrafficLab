"""Shared top-down geometry for the road palette, world and test drive."""

from functools import lru_cache
from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPainterPathStroker, QPen

from road_layout import RoadType, Side


TILE = 96
HALF = TILE / 2
CENTRE = QPointF(HALF, HALF)
ROAD_WIDTH = 24
RING_RADIUS = 24
RING_ENTRY_ANGLE = 24  # Degrees of the approach and exit transitions.
ASPHALT = QColor("#384951")
KERB = QColor("#aebbb0")
PAINT = QColor("#f2eedd")


def direction(side):
    return QPointF(*side.step)


def edge(side):
    return CENTRE + direction(side) * HALF


def _curve(start, end, inward, outward):
    """A quarter-circle Bézier with tangents matching both adjoining roads."""
    radius = max(abs(end.x() - start.x()), abs(end.y() - start.y()))
    path = QPainterPath(start)
    handle = radius * 0.552285
    path.cubicTo(start + inward * handle, end - outward * handle, end)
    return path


def lane_path(section, entry, exit_side, left_hand=False):
    return lane_geometry(section.kind, entry, exit_side, left_hand)[0]


@lru_cache(maxsize=256)
def lane_geometry(kind, entry, exit_side, left_hand):
    """Lane centreline and distances to each roundabout merge along it (pixels)."""
    inward, outward = -direction(entry), direction(exit_side)
    sense = -1 if left_hand else 1
    offset = sense * ROAD_WIDTH / 4
    start = edge(entry) + QPointF(-inward.y(), inward.x()) * offset
    end = edge(exit_side) + QPointF(-outward.y(), outward.x()) * offset
    path = QPainterPath(start)
    merges = []
    if kind is RoadType.ROUNDABOUT:
        angle = 90 - 90 * entry + sense * RING_ENTRY_ANGLE

        def ring_point(degrees):
            a = radians(degrees)
            return CENTRE + QPointF(cos(a), -sin(a)) * RING_RADIUS

        def tangent(degrees):
            a = radians(degrees)
            return QPointF(-sin(a), -cos(a)) * sense

        join = ring_point(angle)
        path.cubicTo(start + inward * 14, join - tangent(angle) * 8, join)
        merges.append((entry, path.length()))
        circle = QRectF(HALF - RING_RADIUS, HALF - RING_RADIUS, 2 * RING_RADIUS, 2 * RING_RADIUS)
        side = entry.turned(-sense)
        while side != exit_side:
            path.arcTo(circle, angle, sense * 90)
            angle += sense * 90
            merges.append((side, path.length()))
            side = side.turned(-sense)
        sweep = sense * (90 - 2 * RING_ENTRY_ANGLE)
        path.arcTo(circle, angle, sweep)
        angle += sweep
        path.cubicTo(ring_point(angle) + tangent(angle) * 8, end - outward * 14, end)
    elif exit_side == entry.turned(2):
        path.lineTo(end)
    elif kind is RoadType.BEND:
        path = _curve(start, end, inward, outward)
    else:
        # Turn within the paved junction after the straight approach.
        corner = QPointF(end.x(), start.y()) if inward.x() else QPointF(start.x(), end.y())
        path.lineTo(corner - inward * 9)
        path.quadTo(corner, corner + outward * 9)
        path.lineTo(end)
    return path, tuple(merges)


def stop_line_px(kind):
    # Keep waiting fronts outside the swept path of a turning bus or trailer.
    if kind is RoadType.ROUNDABOUT:
        return 4.5
    if kind in (RoadType.T_JUNCTION, RoadType.CROSSROADS):
        return 9.0
    return 22.0


def _surface(lines, width):
    stroke = QPainterPathStroker()
    stroke.setWidth(width)
    stroke.setCapStyle(Qt.PenCapStyle.FlatCap)
    return stroke.createStroke(lines).simplified()


@lru_cache(maxsize=32)
def _tile_paths(section):
    """Build the surface and paint markings once per shape and quarter-turn."""
    sides = section.sides
    roads, markings = QPainterPath(), QPainterPath()
    if section.kind is RoadType.BEND:
        a, b = sides
        roads = _curve(edge(a), edge(b), -direction(a), direction(b))
        markings = roads
    elif section.kind is RoadType.STRAIGHT:
        roads.moveTo(edge(sides[0]))
        roads.lineTo(edge(sides[1]))
        markings = roads
    else:
        ring = section.kind is RoadType.ROUNDABOUT
        for side in sides:
            roads.moveTo(edge(side))
            roads.lineTo(CENTRE + direction(side) * (RING_RADIUS if ring else 0))
            markings.moveTo(edge(side))
            markings.lineTo(CENTRE + direction(side) * (34 if ring else 17))
    paved = _surface(roads, ROAD_WIDTH)
    if section.kind is RoadType.ROUNDABOUT:
        circle = QPainterPath()
        circle.addEllipse(CENTRE, RING_RADIUS, RING_RADIUS)
        paved = paved.united(_surface(circle, 15))
    return paved, markings


def road_surface(section):
    return _tile_paths(section)[0]


def draw_section(painter, section):
    """Paint a tile at the origin. All openings meet at edge midpoints."""
    paved, markings = _tile_paths(section)
    painter.save()
    painter.setClipRect(QRectF(0, 0, TILE, TILE), Qt.ClipOperation.IntersectClip)
    painter.setBrush(ASPHALT)
    painter.setPen(QPen(KERB, 2))
    painter.drawPath(paved)
    # Cover the kerb across the mouth so neighbouring tiles meet seamlessly.
    for side in section.sides:
        point = edge(side)
        cross = QPointF(-direction(side).y(), direction(side).x()) * (ROAD_WIDTH / 2 - 1)
        painter.setPen(QPen(ASPHALT, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(point - cross, point + cross)
    lane_pen = QPen(PAINT, 1.5)
    lane_pen.setDashPattern([5, 5])
    painter.strokePath(markings, lane_pen)
    painter.restore()
