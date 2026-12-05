"""Editable TrafficLab settings. Restart the simulator after changing a value."""

from enum import Enum


# Timing in milliseconds. One tick advances both the vehicles and the signal.
TICK_MS = 20
RED_MS = 8000
RED_AMBER_MS = 1000
GREEN_MS = 4000
AMBER_MS = 3000
JUNCTION_CLEARANCE_MS = 1000  # all red between crossing traffic streams
BUILDER_CARS = 4

# Road layout and initial vehicle placement, in metres.
SECTION_LENGTH_M = 32.0  # side of a road-builder grid cell
ROAD_LENGTH_M = 76.0
STOP_LINE_M = 50.0
INITIAL_GAP_M = 10.0
INITIAL_REAR_M = 2.4
RANDOM_SEED = 7

# Driver spacing and vehicle performance.
STANDSTILL_GAP_M = 2.0
TIME_HEADWAY_S = 1.3


class VehicleKind(Enum):
    """Length, width (m), pull-away range, braking (m/s²) and cruise speed (m/s)."""

    CAR = 4.8, 1.9, (1.8, 2.4), 5.0, 12.0
    MOTORCYCLE = 2.2, 0.9, (2.8, 4.0), 5.5, 13.5
    VAN = 5.8, 2.1, (1.4, 2.0), 4.8, 12.5
    BUS = 12.0, 2.5, (1.0, 1.3), 3.7, 11.5
    ARTICULATED_BUS = 17.9, 2.5, (0.8, 1.1), 3.5, 11.0
    RIGID_LORRY = 8.0, 2.5, (1.1, 1.5), 4.3, 11.5
    ARTICULATED_LORRY = 16.5, 2.55, (0.7, 1.1), 4.0, 11.0
    TIPPER = 8.3, 2.5, (0.8, 1.2), 4.1, 10.5

    def __init__(self, length_m, width_m, acceleration_range, braking_mps2, cruise_mps):
        self.length_m = length_m
        self.width_m = width_m
        self.acceleration_range = acceleration_range
        self.braking_mps2 = braking_mps2
        self.cruise_mps = cruise_mps


# Listed in driving order. The part of the loop outside the window holds the rest
# of the fleet while the vehicles on screen negotiate the signal.
DEFAULT_FLEET = (
    VehicleKind.CAR, VehicleKind.BUS, VehicleKind.MOTORCYCLE,
    VehicleKind.ARTICULATED_LORRY, VehicleKind.CAR, VehicleKind.ARTICULATED_BUS,
    VehicleKind.VAN, VehicleKind.TIPPER, VehicleKind.RIGID_LORRY,
)
