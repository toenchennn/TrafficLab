"""Signal timing, individual driving behaviour and interactions in a mixed fleet."""

import unittest

from simulation import STOP_LINE_M, TICK_MS, Simulation
from traffic_light import CYCLE_MS, Phase, phase_at
from vehicles import STANDSTILL_GAP_M, VehicleKind


DT = TICK_MS / 1000
GREEN_START_MS = Phase.RED.duration_ms + Phase.RED_AMBER.duration_ms
AMBER_START_MS = CYCLE_MS - Phase.AMBER.duration_ms


class SimulationTests(unittest.TestCase):
    def test_phase_boundaries_and_wrap(self):
        elapsed_ms = 0
        for phase in (Phase.RED, Phase.RED_AMBER, Phase.GREEN, Phase.AMBER):
            self.assertIs(phase_at(elapsed_ms), phase)
            elapsed_ms += phase.duration_ms
            self.assertIs(phase_at(elapsed_ms - 1), phase)
        self.assertIs(phase_at(elapsed_ms), Phase.RED)

    def test_first_approach_stop_and_restart(self):
        sim = Simulation((VehicleKind.CAR,))
        car, = sim.vehicles
        braked = False
        for _ in range(GREEN_START_MS // TICK_MS):
            old_speed = car.speed_mps
            sim.advance()
            braked |= car.speed_mps < old_speed
            change = car.speed_mps - old_speed
            self.assertLessEqual(change, car.acceleration_mps2 * DT + 1e-8)
            self.assertGreaterEqual(change, -car.kind.braking_mps2 * DT - 1e-8)
            self.assertLessEqual(car.front_m, STOP_LINE_M)
        self.assertTrue(braked)
        self.assertEqual((car.front_m, car.speed_mps), (STOP_LINE_M, 0))
        sim.advance()
        self.assertGreater(car.front_m, STOP_LINE_M)
        self.assertAlmostEqual(car.speed_mps, car.acceleration_mps2 * DT)

    def test_amber_at_comfortable_stopping_distance(self):
        sim = Simulation((VehicleKind.CAR,))
        car, = sim.vehicles
        sim.cycle_ms = AMBER_START_MS
        car.speed_mps = car.kind.cruise_mps
        car.front_m = STOP_LINE_M - car.speed_mps**2 / (2 * car.kind.braking_mps2)
        for _ in range((Phase.AMBER.duration_ms + Phase.RED.duration_ms) // TICK_MS):
            sim.advance()
            self.assertLessEqual(car.front_m, STOP_LINE_M)
        self.assertEqual((car.front_m, car.speed_mps), (STOP_LINE_M, 0))

    def test_late_amber_commitment_expires_on_next_lap(self):
        sim = Simulation((VehicleKind.CAR,))
        car, = sim.vehicles
        sim.cycle_ms = CYCLE_MS - TICK_MS
        car.speed_mps = car.kind.cruise_mps
        car.front_m = STOP_LINE_M - 2
        for _ in range(1000 // TICK_MS):
            sim.advance()
            self.assertEqual(car.speed_mps, car.kind.cruise_mps)
        self.assertGreater(car.front_m, STOP_LINE_M)
        for _ in range((GREEN_START_MS - sim.cycle_ms) // TICK_MS):
            sim.advance()
        self.assertEqual((car.front_m, car.speed_mps), (STOP_LINE_M, 0))

    def test_individual_accelerations_and_free_road_performance(self):
        fleet = Simulation().vehicles
        self.assertEqual({v.kind for v in fleet}, set(VehicleKind))
        cars = [v for v in fleet if v.kind is VehicleKind.CAR]
        self.assertGreater(len({v.acceleration_mps2 for v in cars}), 1)

        speeds = {}
        for kind in VehicleKind:
            sim = Simulation((kind,))
            vehicle, = sim.vehicles
            low, high = kind.acceleration_range
            self.assertTrue(low <= vehicle.acceleration_mps2 <= high)
            sim.cycle_ms = GREEN_START_MS
            for _ in range(1000 // TICK_MS):
                sim.advance()
            speeds[kind] = vehicle.speed_mps
        self.assertGreater(speeds[VehicleKind.MOTORCYCLE], speeds[VehicleKind.CAR])
        self.assertGreater(speeds[VehicleKind.CAR], speeds[VehicleKind.BUS])
        self.assertGreater(speeds[VehicleKind.BUS], speeds[VehicleKind.ARTICULATED_BUS])
        self.assertGreater(speeds[VehicleKind.RIGID_LORRY], speeds[VehicleKind.ARTICULATED_LORRY])

    def test_vehicle_braking_changes_the_amber_decision(self):
        # Choose an approach between the two configured stopping distances.
        speed = 7
        kinds = (VehicleKind.MOTORCYCLE, VehicleKind.ARTICULATED_BUS)
        approach = sum(speed**2 / (2 * kind.braking_mps2) for kind in kinds) / 2
        for kind in kinds:
            with self.subTest(kind=kind):
                sim = Simulation((kind,))
                vehicle, = sim.vehicles
                sim.cycle_ms = AMBER_START_MS
                vehicle.front_m, vehicle.speed_mps = STOP_LINE_M - approach, speed
                for _ in range(5000 // TICK_MS):
                    sim.advance()
                if speed**2 / (2 * kind.braking_mps2) <= approach:
                    self.assertEqual((vehicle.front_m, vehicle.speed_mps), (STOP_LINE_M, 0))
                else:
                    self.assertGreater(vehicle.front_m, STOP_LINE_M)

    def test_motorcycle_queues_behind_articulated_bus_then_follows(self):
        sim = Simulation((VehicleKind.MOTORCYCLE, VehicleKind.ARTICULATED_BUS))
        bike, bus = sim.vehicles
        bike.front_m, bike.speed_mps = 5, 9
        bus.front_m = STOP_LINE_M
        for _ in range(GREEN_START_MS // TICK_MS):
            sim.advance()
            gap = bus.front_m - bus.kind.length_m - bike.front_m
            self.assertGreaterEqual(gap, STANDSTILL_GAP_M - 1e-8)
        self.assertEqual(bus.front_m, STOP_LINE_M)
        self.assertEqual(bike.speed_mps, 0)
        self.assertLessEqual(gap, STANDSTILL_GAP_M + 0.05)
        for _ in range(2000 // TICK_MS):
            sim.advance()
        self.assertGreater(bus.front_m, STOP_LINE_M)
        self.assertGreater(bike.speed_mps, 0)

    def test_mixed_fleet_keeps_clearance_and_completes_laps(self):
        sim = Simulation()
        distance = [0.0] * len(sim.vehicles)
        for _ in range(240_000 // TICK_MS):
            previous = [(v.front_m, v.speed_mps) for v in sim.vehicles]
            sim.advance()
            for i, vehicle in enumerate(sim.vehicles):
                leader = sim.vehicles[(i + 1) % len(sim.vehicles)]
                spacing = (leader.front_m - vehicle.front_m) % sim.loop_length_m
                self.assertGreaterEqual(spacing - leader.kind.length_m, STANDSTILL_GAP_M - 1e-8)
                old_front, old_speed = previous[i]
                step = (vehicle.front_m - old_front) % sim.loop_length_m
                self.assertLessEqual(step, vehicle.kind.cruise_mps * DT + 1e-8)
                self.assertLessEqual(old_speed - vehicle.speed_mps, vehicle.kind.braking_mps2 * DT + 1e-8)
                distance[i] += step
        self.assertGreater(min(distance), sim.loop_length_m)


if __name__ == "__main__":
    unittest.main()
