"""Admission to intersecting lane paths and to individual roundabout merges."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from math import ceil, pi, radians

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF

from road_drawing import RING_ENTRY_ANGLE, RING_RADIUS, TILE, direction, lane_geometry, stop_line_px
from road_layout import RoadType, Side, Sign
from settings import SECTION_LENGTH_M, VehicleKind
from vehicle_geometry import placed_sections


MERGE_CLEARANCE_M = 1.5  # Rear bumper clearance beyond a roundabout merge.
RING_RADIUS_M = RING_RADIUS * SECTION_LENGTH_M / TILE


def ring_approach_m(kind):
    return RING_RADIUS_M * radians(RING_ENTRY_ANGLE) + kind.width_m


def _needs_whole_ring(driver):
    # At the next arm's waiting line the rear must have released the previous
    # merge. Otherwise entering from several arms can leave every driver blocked.
    kind = driver.car.kind
    space = pi * RING_RADIUS_M / 2 - ring_approach_m(kind) - MERGE_CLEARANCE_M
    return kind.length_m >= space


def waiting_ring_entries(groups, drivers):
    """Hold new entrants until a long vehicle can use the ring and clear its exit."""
    entries = defaultdict(list)
    for (cell, merge), candidates in groups.items():
        if merge is not None:
            for driver in candidates:
                if not driver.gates[0].circulating:
                    entries[cell].append(driver)
    if not entries:
        return

    occupants = defaultdict(set)
    entry_line = stop_line_px(RoadType.ROUNDABOUT) * SECTION_LENGTH_M / TILE
    for driver in drivers:
        for leg in (*driver.history, driver.legs[0]):
            if leg.cell in entries and driver.car.front_m > leg.start + entry_line:
                occupants[leg.cell].add(driver)

    for cell, candidates in entries.items():
        inside = occupants[cell]
        if any(_needs_whole_ring(d) for d in inside):
            yield from candidates
            continue
        large = {d for d in candidates if _needs_whole_ring(d)}
        if not large:
            continue
        # A long vehicle behind a shorter one must not block its own queue.
        first = {}
        for d in sorted(candidates, key=lambda d: d.gates[0].line_m - d.car.front_m):
            first.setdefault(d.gates[0].entry, d)
        oldest = min(first.values(), key=lambda d: (d.wait_since, d.number))
        if oldest in large:
            yield from (d for d in candidates if inside or d is not oldest)
        else:
            yield from large


@dataclass(frozen=True)
class Passage:
    cell: tuple
    entry: Side
    exit: Side
    line_m: float       # Odometer reading at the waiting line.
    clear_m: float      # Rear bumper must pass here to release the movement.
    merge: Side | None = None
    vehicle_kind: VehicleKind = VehicleKind.CAR

    @property
    def circulating(self):
        return self.merge is not None and self.merge != self.entry


@lru_cache(maxsize=256)
def _corridor(kind, entry, exit_side, left_hand, vehicle_kind):
    path, _ = lane_geometry(kind, entry, exit_side, left_hand)
    scale = TILE / SECTION_LENGTH_M
    stroke = QPainterPathStroker()
    stroke.setWidth((vehicle_kind.width_m + 0.5) * scale)
    corridor = stroke.createStroke(path)
    if exit_side == entry.turned(2):
        return corridor

    length = path.length() / scale

    def point_at(distance):
        if distance < 0:
            return path.pointAtPercent(0) - direction(entry) * (distance * scale)
        if distance > length:
            return path.pointAtPercent(1) + direction(exit_side) * ((distance - length) * scale)
        return path.pointAtPercent(path.percentAtLength(distance * scale))

    # Include the cab and rear overhang throughout the turn, up to the point
    # where the last axle has straightened in the exit lane.
    swept = QPainterPath()
    swept.setFillRule(Qt.FillRule.WindingFill)
    for step in range(ceil(2 * (length + vehicle_kind.length_m)) + 1):
        for bounds, transform in placed_sections(vehicle_kind, step / 2, point_at, QPointF(), scale):
            swept.addPolygon(transform.map(QPolygonF(bounds)))
    return corridor.united(swept.simplified())


def conflict(a, b, section, left_hand):
    if a.cell != b.cell or a.merge != b.merge:
        return False
    if a.merge is not None or a.entry == b.entry or a.exit == b.exit:
        return True
    return _corridor(section.kind, a.entry, a.exit, left_hand, a.vehicle_kind).intersects(
        _corridor(section.kind, b.entry, b.exit, left_hand, b.vehicle_kind))


def must_yield(a, b, section, left_hand):
    """Compare conflicting movements that have permission to approach the same point."""
    if a.entry == b.entry and a.circulating == b.circulating:
        return False
    if section.kind is RoadType.ROUNDABOUT:
        if a.circulating == b.circulating:
            return False
        sign = section.signs[a.merge]
        ring_first = sign in (Sign.GIVE_WAY, Sign.STOP, Sign.ROUNDABOUT)
        if sign is Sign.NONE:
            # At an unsigned merge the entering car is on the circulating
            # driver's right in anticlockwise traffic; clockwise this reverses.
            ring_first = left_hand
        if section.lights:
            ring_first = True  # Signals meter the entrances; clear the ring.
        return a.circulating != ring_first

    if not section.lights:
        minor = (Sign.GIVE_WAY, Sign.STOP)
        a_minor = section.signs[a.entry] in minor
        b_minor = section.signs[b.entry] in minor
        if a_minor != b_minor:
            return a_minor
        # Approaches are named from the junction looking outwards.
        if b.entry == a.entry.turned(-1):
            return True

    if b.entry == a.entry.turned(2):
        across = -1 if left_hand else 1
        return a.exit == a.entry.turned(across) and b.exit != b.entry.turned(across)
    return False


def admit(contenders, occupied, section, left_hand):
    """Choose compatible movements. Arrival order breaks ties and circular waits."""
    # Only the front car of each queue can negotiate. A follower's earlier
    # request or lower vehicle number must never keep its leader at the line.
    first_in_lane = {}
    for driver in contenders:
        gate = driver.gates[0]
        lane = gate.entry if gate.merge is None else gate.circulating
        distance = gate.line_m - driver.car.front_m
        if lane not in first_in_lane or distance < first_in_lane[lane][0]:
            first_in_lane[lane] = (distance, driver)
    waiting = [d for _, d in first_in_lane.values() if not any(
        conflict(d.gates[0], held, section, left_hand) for held in occupied)]
    admitted = set()
    while waiting:
        first = [d for d in waiting if not any(
            other is not d and conflict(d.gates[0], other.gates[0], section, left_hand)
            and must_yield(d.gates[0], other.gates[0], section, left_hand) for other in waiting)]
        winner = min(first or waiting, key=lambda d: (d.wait_since, d.number))
        admitted.add(winner)
        waiting = [d for d in waiting if not conflict(d.gates[0], winner.gates[0], section, left_hand)]
    return admitted
