"""Regression cases for queues of buses and lorries on tight road layouts."""

from itertools import combinations
import unittest

from PySide6.QtCore import QLineF, QPointF
from PySide6.QtGui import QPolygonF

from road_layout import RoadType, Section, Side
from route_preview import Driver, TestDrive
from settings import VehicleKind


class LongVehicleTests(unittest.TestCase):
    def assert_traffic_clears(self, drive, ticks=3600):
        """Check each painted body throughout the manoeuvre and require every exit."""
        for _ in range(ticks):
            drive.advance()
            vehicles = [
                [transform.map(QPolygonF(rect)) for rect, transform in d.placed_sections()]
                for d in drive.visible_drivers()
            ]
            for first, second in combinations(vehicles, 2):
                self.assertFalse(any(a.intersects(b) for a in first for b in second))
            if drive.finished:
                return
        waiting = [(d.car.kind.name, d.legs[0].cell) for d in drive.drivers if not d.finished]
        self.fail(f"Traffic failed to clear: {waiting}")

    def test_articulated_front_and_rear_remain_joined_and_selectable(self):
        roads = {(0, 0): Section(RoadType.BEND)}
        for kind in (VehicleKind.ARTICULATED_BUS, VehicleKind.ARTICULATED_LORRY):
            with self.subTest(kind=kind):
                drive = TestDrive(roads, (0, 0), count=0)
                driver = Driver(0, roads, (0, 0), Side.NORTH, False, False, 7, kind)
                driver.car.front_m = 20
                drive.drivers.append(driver)
                (front, cab), (rear, trailer) = driver.placed_sections()
                hinge = QPointF(front.left(), 0)
                self.assertLess(QLineF(cab.map(hinge), trailer.map(hinge)).length(), 1e-8)
                self.assertGreater(abs(cab.m11() - trailer.m11()), 0.01)
                for rect, transform in ((front, cab), (rear, trailer)):
                    self.assertIs(drive.vehicle_at(transform.map(rect.center())), driver)

    def test_opposing_lorry_and_bus_queues_clear_a_bend_and_a_signal(self):
        for left_hand in (False, True):
            for signals in (False, True):
                with self.subTest(left_hand=left_hand, signals=signals):
                    straight = RoadType.STRAIGHT
                    roads = {(0, 0): Section(RoadType.BEND), (0, -1): Section(straight, 1, signals),
                             (0, -2): Section(straight, 1), (1, 0): Section(straight), (2, 0): Section(straight)}
                    drive = TestDrive(roads, (0, 0), count=0, left_hand=left_hand)
                    for side, cell in ((Side.NORTH, (0, -2)), (Side.EAST, (2, 0))):
                        for front, kind in ((24, VehicleKind.ARTICULATED_LORRY), (2, VehicleKind.ARTICULATED_BUS)):
                            driver = Driver(len(drive.drivers), roads, cell, side, False, left_hand, 3, kind)
                            driver.car.front_m = front
                            driver.prepare()
                            drive.drivers.append(driver)
                    self.assert_traffic_clears(drive)

    def test_conflicting_turns_and_short_roundabout_queues_drain(self):
        fleet = (VehicleKind.ARTICULATED_LORRY, VehicleKind.ARTICULATED_BUS,
                 VehicleKind.BUS, VehicleKind.ARTICULATED_BUS)
        rigid = (VehicleKind.TIPPER, VehicleKind.RIGID_LORRY, VehicleKind.VAN, VehicleKind.TIPPER)
        for junction, kinds, seed in ((RoadType.CROSSROADS, fleet, 1), (RoadType.T_JUNCTION, fleet, 3),
                                      (RoadType.ROUNDABOUT, fleet, 0), (RoadType.ROUNDABOUT, rigid, 2)):
            for left_hand in (False, True):
                with self.subTest(junction=junction, left_hand=left_hand, seed=seed):
                    roads = {(0, 0): Section(junction)}
                    sides = roads[0, 0].sides
                    for side in sides:
                        vertical = side in (Side.NORTH, Side.SOUTH)
                        roads[side.neighbour((0, 0))] = Section(RoadType.STRAIGHT, int(vertical))
                    drive = TestDrive(roads, (0, 0), count=0, left_hand=left_hand)
                    for number, (side, kind) in enumerate(zip(sides, kinds)):
                        drive.drivers.append(Driver(number, roads, side.neighbour((0, 0)), side,
                                                    True, left_hand, seed, kind))
                    self.assert_traffic_clears(drive)


if __name__ == "__main__":
    unittest.main()
