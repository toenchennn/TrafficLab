"""Signal phases in the order they appear during one cycle."""

from enum import Enum

from settings import AMBER_MS, GREEN_MS, JUNCTION_CLEARANCE_MS, RED_AMBER_MS, RED_MS


class Phase(Enum):
    """Each member pairs its duration in milliseconds with the lamps to illuminate."""

    RED = RED_MS, ("red",)
    RED_AMBER = RED_AMBER_MS, ("red", "amber")
    GREEN = GREEN_MS, ("green",)
    AMBER = AMBER_MS, ("amber",)

    def __init__(self, duration_ms, lamps):
        self.duration_ms = duration_ms
        self.lamps = lamps


CYCLE_MS = sum(phase.duration_ms for phase in Phase)


def phase_at(elapsed_ms: int) -> Phase:
    """Find the active phase, starting with red at time zero and repeating each cycle."""
    remaining_ms = elapsed_ms % CYCLE_MS
    for phase in Phase:
        if remaining_ms < phase.duration_ms:
            return phase
        remaining_ms -= phase.duration_ms
    raise AssertionError("Signal durations must cover the cycle")


def approach_phase(elapsed_ms, section, side):
    """Opposing arms share a display. Cross traffic waits through the clearance interval."""
    if len(section.sides) == 2:
        return phase_at(elapsed_ms)
    active_ms = RED_AMBER_MS + GREEN_MS + AMBER_MS
    slot_ms = max(RED_MS, active_ms + JUNCTION_CLEARANCE_MS)
    local_ms = (elapsed_ms + (side % 2) * slot_ms) % (2 * slot_ms)
    if local_ms < slot_ms or local_ms >= slot_ms + active_ms:
        return Phase.RED
    local_ms -= slot_ms
    if local_ms < RED_AMBER_MS:
        return Phase.RED_AMBER
    if local_ms < RED_AMBER_MS + GREEN_MS:
        return Phase.GREEN
    return Phase.AMBER
