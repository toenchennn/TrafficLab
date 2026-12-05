"""Crossing order, signal precedence and route choices in the live builder."""

from dataclasses import replace
from itertools import combinations
import unittest

from junction_priority import Passage, conflict, must_yield
from road_layout import RoadType, Section, Side, Sign, decode_layout, starter_layout
from route_preview import TestDrive
from traffic_light import Phase, approach_phase


CROSS = Section(RoadType.CROSSROADS)
SIGNED = replace(CROSS, signs=(Sign.PRIORITY, Sign.GIVE_WAY, Sign.PRIORITY, Sign.STOP))


def simultaneous(section, left_hand=False, ring=False):
    """Put two cars one metre from their competing waiting lines."""
    sim = TestDrive({(0, 0): section}, (0, 0), left_hand=left_hand, random_turns=False)
    by_entry = {d.legs[0].entry: d for d in sim.drivers}
    if ring:
        circulating = by_entry[Side.WEST]
        circulating.gates.popleft()  # This car has already entered the roundabout.
        sim.drivers = [circulating, by_entry[circulating.gates[0].merge]]
    else:
        sim.drivers = [by_entry[Side.NORTH], by_entry[Side.WEST]]
    for driver in sim.drivers:
        driver.car.front_m = driver.gates[0].line_m - 1
        driver.car.speed_mps = 2
        driver.car.acceleration_mps2 = 2
    return sim


def admissions(sim):
    pending = {d: d.gates[0] for d in sim.drivers}
    order, stopped = [], set()
    for _ in range(2000):
        sim.advance()
        for driver, gate in list(pending.items()):
            if driver.car.speed_mps == 0 and abs(driver.car.front_m - gate.line_m) < 1e-7:
                stopped.add(gate.entry)
            if driver.car.front_m > gate.line_m:
                order.append(gate.entry)
                del pending[driver]
        if not pending:
            break
    return order, stopped


class JunctionTrafficTests(unittest.TestCase):
    def test_right_priority_in_both_driving_modes_then_sign_override(self):
        for left_hand in (False, True):
            with self.subTest(left_hand=left_hand):
                sim = simultaneous(CROSS, left_hand)
                self.assertEqual(admissions(sim)[0], [Side.WEST, Side.NORTH])
                sim = simultaneous(SIGNED, left_hand)
                order, stopped = admissions(sim)
                self.assertEqual(order, [Side.NORTH, Side.WEST])
                self.assertIn(Side.WEST, stopped)

    def test_green_overrides_stop_sign_and_crossing_priority_sign(self):
        sim = simultaneous(replace(SIGNED, lights=True))
        sim.elapsed_ms = Phase.RED_AMBER.duration_ms  # East–west green.
        order, stopped = admissions(sim)
        self.assertEqual(order, [Side.WEST, Side.NORTH])
        self.assertNotIn(Side.WEST, stopped)
        self.assertIn(Side.NORTH, stopped)

    def test_solo_stop_and_give_way(self):
        for sign in (Sign.STOP, Sign.GIVE_WAY):
            section = replace(CROSS, signs=(sign, Sign.NONE, Sign.NONE, Sign.NONE))
            sim = TestDrive({(0, 0): section}, (0, 0), count=1)
            order, stopped = admissions(sim)
            self.assertEqual(order, [Side.NORTH])
            self.assertEqual(Side.NORTH in stopped, sign is Sign.STOP)

    def test_roundabout_merge_rules(self):
        ring = Section(RoadType.ROUNDABOUT)
        for left_hand in (False, True):
            for signed in (False, True):
                with self.subTest(left_hand=left_hand, signed=signed):
                    section = replace(ring, signs=(Sign.ROUNDABOUT,) * 4) if signed else ring
                    sim = simultaneous(section, left_hand, ring=True)
                    circulating, entering = sim.drivers
                    order, _ = admissions(sim)
                    winner = circulating if left_hand or signed else entering
                    self.assertEqual(len(order), 2)
                    self.assertIs(order[0], winner.legs[0].entry)

    def test_turn_across_oncoming_traffic(self):
        for left_hand in (False, True):
            turn = Side.NORTH.turned(-1 if left_hand else 1)
            a = Passage((0, 0), Side.NORTH, turn, 0, 10)
            b = Passage((0, 0), Side.SOUTH, Side.NORTH, 0, 10)
            for section in (CROSS, SIGNED, replace(SIGNED, lights=True)):
                self.assertTrue(must_yield(a, b, section, left_hand))
                self.assertFalse(must_yield(b, a, section, left_hand))

    def test_four_way_wait_clears_and_conflicting_cars_never_hold_the_junction(self):
        sim = TestDrive({(0, 0): CROSS}, (0, 0), random_turns=False)
        for d in sim.drivers:
            d.car.acceleration_mps2 = 2
        for _ in range(1600):
            sim.advance()
            held = [g for d in sim.drivers if not d.finished for g in d.held]
            for a, b in combinations(held, 2):
                self.assertFalse(conflict(a, b, CROSS, False))
            if sim.finished:
                break
        self.assertTrue(sim.finished)

    def test_signal_clearance_and_late_amber(self):
        section = replace(CROSS, lights=True)
        for t in range(0, 40000, 20):
            a = approach_phase(t, section, Side.NORTH)
            b = approach_phase(t, section, Side.EAST)
            self.assertIn(Phase.RED, (a, b))
        sim = simultaneous(section)
        car = sim.drivers[1]
        sim.drivers = [car]
        sim.elapsed_ms = Phase.RED_AMBER.duration_ms + Phase.GREEN.duration_ms + Phase.AMBER.duration_ms - 20
        car.car.front_m = car.gates[0].line_m - 0.3
        car.car.speed_mps = 6
        for _ in range(5):
            sim.advance()
        self.assertTrue(car.held)
        self.assertIs(approach_phase(sim.elapsed_ms, section, Side.WEST), Phase.RED)

    def test_adjacent_turns_leave_room_for_the_rear_bumpers(self):
        sim = TestDrive({(0, 0): CROSS}, (0, 0), seed=7)
        for _ in range(400):
            sim.advance()
            bodies = [d.footprint() for d in sim.visible_drivers()]
            for a, b in combinations(bodies, 2):
                self.assertFalse(a.intersects(b))

    def test_random_choices_repeat_with_seed_and_change_between_visits(self):
        roads = starter_layout()
        del roads[3, 0]
        roads[2, 0] = Section(RoadType.STRAIGHT, 1)

        def choices():
            sim = TestDrive(roads, (-2, -1), count=1, seed=3)
            driver, = sim.drivers
            history = []
            for _ in range(8000):
                old = driver.legs[0]
                sim.advance()
                leg = driver.legs[0]
                if leg is not old and len(roads[leg.cell].sides) > 2:
                    history.append((leg.cell, leg.entry, leg.exit))
            return history

        history = choices()
        self.assertEqual(history, choices())
        self.assertGreater(len(set(history)), len({(cell, side) for cell, side, _ in history}))

    def test_old_layouts_and_invalid_signed_layouts(self):
        old = '{"version":1,"sections":[{"x":0,"y":0,"type":"CROSSROADS","turns":0}]}'
        self.assertEqual(decode_layout(old), {(0, 0): CROSS})
        invalid = old.replace('"turns":0', '"turns":0,"signs":{"NORTH":"PRIORITY","WEST":"PRIORITY"}')
        with self.assertRaisesRegex(ValueError, "Crossing approaches"):
            decode_layout(invalid)
        with self.assertRaisesRegex(ValueError, "every entrance"):
            Section(RoadType.ROUNDABOUT, signs=(Sign.ROUNDABOUT, Sign.NONE, Sign.NONE, Sign.NONE))


if __name__ == "__main__":
    unittest.main()
