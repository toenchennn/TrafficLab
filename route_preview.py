"""Live road-builder traffic. Each driver plans only a short distance ahead."""

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
from math import atan2, ceil, cos, degrees, inf, radians, sin
from random import Random

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

from junction_priority import MERGE_CLEARANCE_M, Passage, admit, ring_approach_m, waiting_ring_entries
from road_drawing import TILE, lane_geometry, road_surface, stop_line_px
from road_layout import RoadType, Side, Sign, connects
from settings import BUILDER_CARS, RANDOM_SEED, SECTION_LENGTH_M, STANDSTILL_GAP_M, TICK_MS, VehicleKind
from traffic_light import approach_phase
from vehicle_drawing import draw_vehicle
from vehicle_geometry import placed_sections
from vehicles import Vehicle


SCALE = TILE / SECTION_LENGTH_M
CAR_COLOURS = ("#ffc354", "#76c6e8", "#db98c9", "#a9cf87")


@dataclass
class Leg:
    cell: tuple
    entry: Side
    exit: Side
    path: QPainterPath
    start: float
    end: float


@lru_cache(maxsize=256)
def _samples(kind, entry, exit_side, left_hand):
    """Lane positions and tangents for finding a leader on a partly shared path."""
    path, _ = lane_geometry(kind, entry, exit_side, left_hand)
    length = path.length()
    count = ceil(length / SCALE)
    result = []
    for i in range(count + 1):
        distance = length * i / count
        t = path.percentAtLength(distance)
        p = path.pointAtPercent(t)
        angle = radians(-path.angleAtPercent(t))
        result.append((distance, p.x(), p.y(), cos(angle), sin(angle)))
    return result


class Driver:
    def __init__(self, number, roads, cell, entry, random_turns, left_hand, seed, kind=VehicleKind.CAR):
        self.number = number
        self.roads = roads
        self.left_hand = left_hand
        self.random_turns = random_turns
        self.rng = Random(seed + number)
        self.current_acceleration_mps2 = 0.0
        self.car = Vehicle(kind, 0.0, self.rng.uniform(*kind.acceleration_range))
        self.legs = deque()
        self.history = deque()  # Traversed legs still beneath the vehicle.
        self.gates = deque()
        self.held = []
        self.end_m = inf
        self.wait_since = None
        self.stop_served = False
        self._append_leg(cell, entry, 0.0)
        self.prepare()

    @property
    def finished(self):
        return self.car.front_m >= self.end_m

    def _append_leg(self, cell, entry, start):
        section = self.roads[cell]
        turns = (2, 1, 3) if self.left_hand else (2, 3, 1)
        sides = [entry.turned(n) for n in turns if entry.turned(n) in section.sides]
        choices = [s for s in sides if connects(self.roads, cell, s)] or sides
        exit_side = self.rng.choice(choices) if self.random_turns else choices[0]
        path, merges = lane_geometry(section.kind, entry, exit_side, self.left_hand)
        end = start + path.length() / SCALE
        self.legs.append(Leg(cell, entry, exit_side, path, start, end))
        line = stop_line_px(section.kind) / SCALE
        if merges:
            for arm, px in merges:
                join = start + px / SCALE
                # The approach has already begun to merge before the lanes
                # share a tangent. Hold circulating cars upstream of that arm.
                stop = start + line if arm == entry else join - ring_approach_m(self.car.kind)
                self.gates.append(Passage(cell, entry, exit_side, stop, join + MERGE_CLEARANCE_M, arm, self.car.kind))
        elif len(section.sides) > 2 or section.lights:
            self.gates.append(Passage(cell, entry, exit_side, start + line, end - line, vehicle_kind=self.car.kind))
        if not connects(self.roads, cell, exit_side):
            self.end_m = end

    def prepare(self):
        car = self.car
        while len(self.legs) > 1 and car.front_m >= self.legs[0].end:
            self.history.append(self.legs.popleft())
        while self.history and self.history[0].end < car.front_m - car.kind.length_m:
            self.history.popleft()
        horizon = max(SECTION_LENGTH_M, car.speed_mps**2 / (2 * car.kind.braking_mps2)
                      + 2 * car.speed_mps + car.kind.length_m)
        while self.end_m == inf and self.legs[-1].end < car.front_m + horizon:
            last = self.legs[-1]
            self._append_leg(last.exit.neighbour(last.cell), last.exit.turned(2), last.end)
        self.held = [g for g in self.held if car.front_m - car.kind.length_m < g.clear_m]

    def _point_on_route(self, odometer):
        """Locate either bumper relative to the current tile, including across a seam."""
        current = self.legs[0]
        if odometer < current.start:
            leg = next((old for old in reversed(self.history) if odometer >= old.start), None)
            if leg is None:  # The rear is still on the straight approach to the starting tile.
                leg = self.history[0] if self.history else current
                edge = leg.path.pointAtPercent(0) + QPointF(*leg.entry.step) * ((leg.start - odometer) * SCALE)
                return edge + QPointF((leg.cell[0] - current.cell[0]) * TILE, (leg.cell[1] - current.cell[1]) * TILE)
        else:
            leg = next((leg for leg in self.legs if odometer <= leg.end), self.legs[-1])
        distance = min(leg.path.length(), max(0.0, odometer - leg.start) * SCALE)
        point = leg.path.pointAtPercent(leg.path.percentAtLength(distance))
        return point + QPointF((leg.cell[0] - current.cell[0]) * TILE, (leg.cell[1] - current.cell[1]) * TILE)

    def pose(self, travel=0.0):
        """Position and lane heading of the front bumper for finding a leader."""
        front_m = self.car.front_m + travel
        front = self._point_on_route(front_m)
        axis = front - self._point_on_route(front_m - 0.05)
        return front, degrees(atan2(axis.y(), axis.x()))

    def placed_sections(self, travel=0.0):
        cell = self.legs[0].cell
        origin = QPointF(cell[0] * TILE, cell[1] * TILE)
        return placed_sections(self.car.kind, self.car.front_m + travel, self._point_on_route, origin, SCALE)

    def footprint(self, travel=0.0):
        parts = (transform.map(QPolygonF(bounds)) for bounds, transform in self.placed_sections(travel))
        body = next(parts)
        for part in parts:
            body = body.united(part)
        return body

    def leader(self, drivers, poses):
        """Measure bumper distance along the planned lanes, including across tile edges."""
        gap, leader = inf, self.car
        for other in drivers:
            if other is self or other.finished:
                continue
            current = other.legs[0]
            for leg in self.legs:
                if leg.cell != current.cell:
                    continue
                if leg.entry == current.entry and leg.exit == current.exit:
                    at = other.car.front_m - current.start
                else:
                    point, angle = poses[other]
                    dx, dy = cos(radians(angle)), sin(radians(angle))
                    kind = self.roads[leg.cell].kind
                    closest = (1.25 * SCALE)**2
                    at = None
                    for dist, x, y, tx, ty in _samples(kind, leg.entry, leg.exit, self.left_hand):
                        xdiff, ydiff = point.x() - x, point.y() - y
                        square = xdiff**2 + ydiff**2
                        if square < closest and dx * tx + dy * ty > 0.85:
                            at = (dist + xdiff * tx + ydiff * ty) / SCALE
                            closest = square
                    if at is None:
                        continue
                ahead = leg.start + at - self.car.front_m
                if ahead > 0 and ahead - other.car.kind.length_m < gap:
                    gap, leader = ahead - other.car.kind.length_m, other.car
        return gap, leader

    def ready(self, gate, gap, clock):
        section = self.roads[gate.cell]
        if section.lights and not gate.circulating:
            phase = approach_phase(clock, section, gate.entry)
            return not self.car.must_stop_at_signal(phase, gap)
        if not gate.circulating and section.signs[gate.entry] is Sign.STOP:
            if gap < 1e-7 and self.car.speed_mps == 0:
                self.stop_served = True
            return self.stop_served
        return True

    def move(self, travel, speed):
        self.car.front_m += travel
        self.current_acceleration_mps2 = (speed - self.car.speed_mps) / (TICK_MS / 1000)
        self.car.speed_mps = speed
        if self.gates and self.car.front_m > self.gates[0].line_m:
            self.held.append(self.gates.popleft())
            self.car.proceed_on_amber = None
            self.wait_since = None
            self.stop_served = False
        self.prepare()


def _starts(roads, start):
    """Start near the selected road and bring traffic to the nearest junction."""
    sides = roads[start].sides
    first = next((s for s in sides if not connects(roads, start, s)), sides[0])
    yield start, first
    visited = {start}
    cells = deque([start])
    while cells:
        cell = cells.popleft()
        section = roads[cell]
        if len(section.sides) > 2:
            for side in section.sides:
                if (cell, side) != (start, first):
                    yield cell, side
        for side in section.sides:
            neighbour = side.neighbour(cell)
            if neighbour not in visited and connects(roads, cell, side):
                visited.add(neighbour)
                cells.append(neighbour)
    if len(sides) == 2:
        yield start, next(s for s in sides if s != first)


class TestDrive:
    def __init__(self, roads, start, *, left_hand=False, random_turns=True, count=BUILDER_CARS,
                 seed=RANDOM_SEED):
        self.roads = roads
        self.left_hand = left_hand
        self.seed = seed
        self.random_turns = random_turns
        self.spawn_rng = Random(seed)
        self.elapsed_ms = 0
        self.last_arrivals = set()
        self.drivers = []
        for number, (cell, entry) in enumerate(islice(_starts(roads, start), max(0, count))):
            self.drivers.append(Driver(number, roads, cell, entry, random_turns, left_hand, seed))

        self.next_number = len(self.drivers)

    def visible_drivers(self):
        return [d for d in self.drivers if not d.finished or d in self.last_arrivals]

    def vehicle_at(self, world):
        for driver in reversed(self.visible_drivers()):
            if driver.footprint().containsPoint(world, Qt.FillRule.OddEvenFill):
                return driver
        return None

    def add_vehicle(self):
        """Search ordinary lanes in random order, committing only a clear placement."""
        lanes = [(cell, entry) for cell, section in self.roads.items()
                 if section.kind in (RoadType.STRAIGHT, RoadType.BEND) for entry in section.sides]
        kinds = list(VehicleKind)
        self.spawn_rng.shuffle(lanes)
        self.spawn_rng.shuffle(kinds)
        visible = self.visible_drivers()
        occupied = [driver.footprint() for driver in visible]
        active = [d for d in visible if not d.finished]
        poses = {d: d.pose() for d in active}

        for cell, entry in lanes:
            section = self.roads[cell]
            for kind in kinds:
                candidate = Driver(self.next_number, self.roads, cell, entry, self.random_turns,
                                   self.left_hand, self.seed, kind)
                leg = candidate.legs[0]
                # Sample the usable length in half-metre increments. Both bumpers
                # must fit, including where a long body cuts across the inside of a bend.
                positions = list(range(ceil(2 * kind.length_m),
                                       int(2 * (leg.end - STANDSTILL_GAP_M)) + 1))
                self.spawn_rng.shuffle(positions)
                for half_metres in positions:
                    front = half_metres / 2
                    if section.lights and front - kind.length_m <= stop_line_px(section.kind) / SCALE < front:
                        continue
                    candidate.car.front_m = front
                    candidate.prepare()
                    body = candidate.footprint()
                    local = QPainterPath()
                    local.addPolygon(body.translated(-cell[0] * TILE, -cell[1] * TILE))
                    if not road_surface(section).contains(local) or any(body.intersects(p) for p in occupied):
                        continue
                    gap, _ = candidate.leader(active, poses)
                    if gap < STANDSTILL_GAP_M:
                        continue
                    if not self._followers_can_stop(candidate, active):
                        continue
                    # A light already behind both bumpers applies on the next visit.
                    while candidate.gates and candidate.gates[0].line_m < front:
                        candidate.held.append(candidate.gates.popleft())
                    self.drivers[:] = visible
                    self.drivers.append(candidate)
                    self.next_number += 1
                    return candidate
        return None

    @staticmethod
    def _followers_can_stop(candidate, active):
        pose = {candidate: candidate.pose()}
        for driver in active:
            gap, _ = driver.leader([candidate], pose)
            car = driver.car
            stopping = car.speed_mps**2 / (2 * car.kind.braking_mps2)
            if gap < STANDSTILL_GAP_M + stopping + car.speed_mps * TICK_MS / 1000:
                return False
        return True

    def remove_vehicle(self, driver):
        self.drivers.remove(driver)
        self.last_arrivals.discard(driver)

    @property
    def finished(self):
        return all(driver.finished for driver in self.drivers)

    @staticmethod
    def _check_clearance(drivers, moves):
        """Keep body overhang on tight curves clear after lane-based speed planning."""
        if len(drivers) < 2:
            return
        current = [d.footprint() for d in drivers]
        future = [d.footprint(travel) if travel else body
                  for d, (travel, _), body in zip(drivers, moves, current)]
        # Holding one driver can change the space available to a follower.
        # Each retry cancels at least one move, so the loop is bounded.
        changed = True
        while changed:
            changed = False
            for i in range(len(future)):
                for j in range(i):
                    if not (moves[i][0] or moves[j][0]) or not future[i].intersects(future[j]):
                        continue
                    if moves[i][0] and not current[i].intersects(future[j]):
                        hold = (i,)
                    elif moves[j][0] and not current[j].intersects(future[i]):
                        hold = (j,)
                    else:
                        hold = (i, j)
                    for index in hold:
                        future[index] = current[index]
                        moves[index] = (0.0, 0.0)
                    changed = True

    def advance(self):
        # Decide admissions from one snapshot so iteration order cannot grant priority.
        active = [d for d in self.drivers if not d.finished]
        poses = {d: d.pose() for d in active}
        leaders = {d: d.leader(active, poses) for d in active}
        stops = {d: d.end_m - d.car.front_m for d in active}
        groups, occupied = defaultdict(list), defaultdict(list)
        for driver in active:
            for held in driver.held:
                occupied[held.cell, held.merge].append(held)
            if not driver.gates:
                continue
            gate = driver.gates[0]
            gap = max(0.0, gate.line_m - driver.car.front_m)
            ready = driver.ready(gate, gap, self.elapsed_ms)
            speed = driver.car.speed_mps
            horizon = max(3.0, 2 * speed + speed**2 / (2 * driver.car.kind.braking_mps2))
            if not ready:
                stops[driver] = min(stops[driver], gap)
            elif gap <= horizon:
                if driver.wait_since is None:
                    driver.wait_since = self.elapsed_ms
                leader_gap, leader = leaders[driver]
                # Leave the junction clear when a stationary queue fills the exit.
                space_needed = gate.clear_m - driver.car.front_m + driver.car.kind.length_m + STANDSTILL_GAP_M
                if leader_gap < space_needed and leader.speed_mps < 0.1:
                    stops[driver] = min(stops[driver], gap)
                else:
                    groups[gate.cell, gate.merge].append(driver)
        for driver in waiting_ring_entries(groups, active):
            gate = driver.gates[0]
            groups[gate.cell, gate.merge].remove(driver)
            stops[driver] = min(stops[driver], max(0.0, gate.line_m - driver.car.front_m))
        for key, candidates in groups.items():
            granted = admit(candidates, occupied[key], self.roads[key[0]], self.left_hand)
            for driver in candidates:
                if driver not in granted:
                    stops[driver] = min(stops[driver], max(0.0, driver.gates[0].line_m - driver.car.front_m))

        moves = [d.car.plan_motion(TICK_MS / 1000, stops[d], *leaders[d]) for d in active]
        self._check_clearance(active, moves)
        self.last_arrivals.clear()
        for driver, motion in zip(active, moves):
            driver.move(*motion)
            if driver.finished:
                self.last_arrivals.add(driver)
        self.elapsed_ms += TICK_MS

    def draw(self, painter, selected=None):
        for driver in self.visible_drivers():
            leg = driver.legs[0]
            painter.save()
            painter.translate(QPointF(leg.cell[0] * TILE, leg.cell[1] * TILE))
            colour = CAR_COLOURS[driver.number % len(CAR_COLOURS)]
            painter.strokePath(leg.path, QPen(QColor(colour), 1.2))
            painter.restore()
            for bounds, transform in driver.placed_sections():
                painter.save()
                painter.setTransform(transform, True)
                painter.setClipRect(bounds, Qt.ClipOperation.IntersectClip)
                painter.setPen(Qt.PenStyle.NoPen)
                draw_vehicle(painter, driver.car, 0, front_x=0, car_colour=colour)
                painter.restore()
        if selected is not None:
            pen = QPen(QColor("#00765c"), 2)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(selected.footprint())
