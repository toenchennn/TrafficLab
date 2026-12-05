"""Urban vehicle profiles and the motion of an individual driver."""

from __future__ import annotations

from dataclasses import dataclass
from math import inf, sqrt

from settings import STANDSTILL_GAP_M, TIME_HEADWAY_S, VehicleKind
from traffic_light import Phase


@dataclass
class Vehicle:
    """Track a front bumper and a driver's free-road acceleration across laps."""

    kind: VehicleKind
    front_m: float
    acceleration_mps2: float
    speed_mps: float = 0.0
    # None means the driver has yet to decide whether to stop on this amber.
    proceed_on_amber: bool | None = None

    def must_stop_at_signal(self, phase: Phase, signal_gap: float) -> bool:
        if phase is Phase.GREEN:
            self.proceed_on_amber = None
            return False
        if phase is Phase.AMBER and self.proceed_on_amber is None:
            braking_distance = self.speed_mps**2 / (2 * self.kind.braking_mps2)
            self.proceed_on_amber = braking_distance > signal_gap + 1e-9
        elif phase in (Phase.RED, Phase.RED_AMBER) and self.speed_mps == 0:
            # A queue can bring a committed driver to rest before the line.
            self.proceed_on_amber = None
        return not self.proceed_on_amber

    def _following_acceleration(self, gap: float, leader_speed: float) -> float:
        """Intelligent Driver Model. The desired gap grows when closing on a leader."""
        speed = self.speed_mps
        closing_speed = speed - leader_speed
        braking_scale = 2 * sqrt(self.acceleration_mps2 * self.kind.braking_mps2)
        approach = speed * closing_speed / braking_scale
        desired_gap = STANDSTILL_GAP_M + max(0.0, speed * TIME_HEADWAY_S + approach)
        free_road = 1 - (speed / self.kind.cruise_mps)**4
        interaction = (desired_gap / max(STANDSTILL_GAP_M, gap))**2
        return self.acceleration_mps2 * (free_road - interaction)

    def plan_step(self, dt: float, phase: Phase, signal_gap: float,
                  leader_gap: float, leader: Vehicle) -> tuple[float, float]:
        """Return travel in metres and the new speed, using start-of-tick positions."""
        signal_room = signal_gap if self.must_stop_at_signal(phase, signal_gap) else inf
        return self.plan_motion(dt, signal_room, leader_gap, leader)

    def plan_motion(self, dt, stop_room, leader_gap, leader):
        """Apply the nearest mandatory stop and the car-following constraint together."""
        acceleration = self._following_acceleration(leader_gap, leader.speed_mps)
        speed = self.speed_mps
        next_speed = max(0.0, min(self.kind.cruise_mps, speed + acceleration * dt))
        free_travel = (speed + next_speed) * dt / 2

        bumper_room = max(0.0, leader_gap - STANDSTILL_GAP_M)
        # Also plan for the leader braking to rest. A stationary queue then
        # gets the same gradual final approach as an unobstructed stop line.
        leader_braking_distance = leader.speed_mps**2 / (2 * leader.kind.braking_mps2)
        stop_at = min(stop_room, bumper_room + leader_braking_distance)
        braking_distance = next_speed**2 / (2 * self.kind.braking_mps2)
        if speed > 0 and 0 < stop_at <= free_travel + braking_distance:
            # From v² = 2ad, this braking rate uses the remaining distance.
            deceleration = speed**2 / (2 * stop_at)
            next_speed = min(next_speed, max(0.0, speed - deceleration * dt))
        # A driver nearly at rest settles within 5 cm of the intended gap.
        if leader.speed_mps == 0 and bumper_room < 0.05 and speed <= self.kind.braking_mps2 * dt:
            next_speed = 0.0

        # Even a driver committed on amber must leave space behind the queue.
        travel = (speed + next_speed) * dt / 2
        room = min(stop_room, bumper_room)
        if travel >= room:
            return room, 0.0
        return travel, next_speed
