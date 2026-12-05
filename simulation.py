"""Mixed traffic on a single-lane loop with one signal and a visible 76 m stretch."""

from math import inf
from random import Random

from settings import (
    DEFAULT_FLEET, INITIAL_GAP_M, INITIAL_REAR_M, RANDOM_SEED, ROAD_LENGTH_M,
    STOP_LINE_M, TICK_MS,
)
from traffic_light import CYCLE_MS, Phase, phase_at
from vehicles import Vehicle


class Simulation:
    """Keep vehicles in lane order and advance them under the same signal clock."""

    def __init__(self, kinds=DEFAULT_FLEET, *, seed=RANDOM_SEED):
        rng = Random(seed)
        self.vehicles: list[Vehicle] = []
        self.cycle_ms = 0
        rear_m = INITIAL_REAR_M
        for kind in kinds:
            front_m = rear_m + kind.length_m
            acceleration = rng.uniform(*kind.acceleration_range)
            self.vehicles.append(Vehicle(kind, front_m, acceleration))
            rear_m = front_m + INITIAL_GAP_M

        # Leave room both for the queue and for a long trailer to clear the window.
        lengths = [vehicle.kind.length_m for vehicle in self.vehicles]
        self.loop_length_m = max(sum(lengths) + len(lengths) * INITIAL_GAP_M,
                                 ROAD_LENGTH_M + max(lengths, default=0.0))

    @property
    def phase(self) -> Phase:
        """Return the signal displayed at the current simulated time."""
        return phase_at(self.cycle_ms)

    def advance(self):
        """Plan every move before applying any, including at the join in the loop."""
        phase = self.phase
        moves = []
        for i, vehicle in enumerate(self.vehicles):
            leader = self.vehicles[(i + 1) % len(self.vehicles)]
            gap = inf
            if leader is not vehicle:
                front_to_front = (leader.front_m - vehicle.front_m) % self.loop_length_m
                gap = front_to_front - leader.kind.length_m
            signal_gap = (STOP_LINE_M - vehicle.front_m) % self.loop_length_m
            moves.append(vehicle.plan_step(TICK_MS / 1000, phase, signal_gap, gap, leader))

        for vehicle, (travel, speed) in zip(self.vehicles, moves):
            vehicle.speed_mps = speed
            vehicle.front_m += travel
            if vehicle.front_m >= self.loop_length_m:
                vehicle.front_m -= self.loop_length_m
                vehicle.proceed_on_amber = None
        self.cycle_ms = (self.cycle_ms + TICK_MS) % CYCLE_MS
