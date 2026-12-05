"""Road sections on an integer grid. Camera movement never changes this layout."""

import json
from dataclasses import dataclass
from enum import Enum, IntEnum


class Side(IntEnum):
    NORTH, EAST, SOUTH, WEST = range(4)

    @property
    def step(self):
        return ((0, -1), (1, 0), (0, 1), (-1, 0))[self]

    def turned(self, quarters):
        return Side((self + quarters) % 4)

    def neighbour(self, cell):
        dx, dy = self.step
        return cell[0] + dx, cell[1] + dy


class RoadType(Enum):
    STRAIGHT = "Straight", (Side.WEST, Side.EAST)
    BEND = "Bend", (Side.NORTH, Side.EAST)
    T_JUNCTION = "T-junction", (Side.WEST, Side.NORTH, Side.EAST)
    CROSSROADS = "Crossroads", tuple(Side)
    ROUNDABOUT = "Roundabout", tuple(Side)

    def __init__(self, label, sides):
        self.label = label
        self.sides = sides


class Sign(Enum):
    NONE = "Unsigned"
    GIVE_WAY = "Give way (205)"
    STOP = "Stop and give way (206)"
    PRIORITY = "Priority at this junction (301)"
    ROUNDABOUT = "Give way at roundabout (205 + 215)"


UNSIGNED = (Sign.NONE,) * 4


@dataclass(frozen=True)
class Section:
    kind: RoadType
    turns: int = 0
    lights: bool = False
    signs: tuple = UNSIGNED  # World order: north, east, south, west.

    def __post_init__(self):
        if type(self.lights) is not bool or len(self.signs) != 4 or not all(isinstance(s, Sign) for s in self.signs):
            raise ValueError("Invalid traffic light or sign settings.")
        if self.signs == UNSIGNED:
            return
        sides = self.sides
        if len(sides) < 3 or any(self.signs[s] is not Sign.NONE for s in Side if s not in sides):
            raise ValueError("Place priority signs on an incoming arm of a junction.")
        signs = [self.signs[s] for s in sides]
        if Sign.ROUNDABOUT in signs:
            if self.kind is not RoadType.ROUNDABOUT or any(s is not Sign.ROUNDABOUT for s in signs):
                raise ValueError("Use the paired roundabout signs on every entrance of a roundabout.")
        if self.kind is RoadType.ROUNDABOUT:
            return  # Each entrance is a separate merge with the circulating lane.
        priority = [s for s in sides if self.signs[s] is Sign.PRIORITY]
        if len({s % 2 for s in priority}) > 1:
            raise ValueError("Crossing approaches cannot both claim priority.")
        if priority and any(self.signs[s] in (Sign.GIVE_WAY, Sign.STOP)
                            for s in sides if s % 2 == priority[0] % 2):
            raise ValueError("The opposing arms of a straight priority road have conflicting signs.")
        if priority and any(self.signs[s] is Sign.NONE for s in sides if s % 2 != priority[0] % 2):
            raise ValueError("Add Give way or Stop on each approach crossing the priority road.")
        if all(s in (Sign.GIVE_WAY, Sign.STOP) for s in signs):
            raise ValueError("Every approach yields. Leave a priority approach or use an unsigned junction.")

    @property
    def sides(self):
        return tuple(side.turned(self.turns) for side in self.kind.sides)

    def rotated(self):
        return Section(self.kind, (self.turns + 1) % 4, self.lights, self.signs[-1:] + self.signs[:-1])


def connects(roads, cell, side):
    """Two neighbours connect when both open onto their shared edge."""
    neighbour = roads.get(side.neighbour(cell))
    return side in roads[cell].sides and neighbour is not None and side.turned(2) in neighbour.sides


def starter_layout():
    """An editable circuit with junctions and a few open ends to extend."""
    bend, straight = RoadType.BEND, RoadType.STRAIGHT
    return {
        (-2, -1): Section(bend, 1), (-1, -1): Section(straight),
        (0, -1): Section(RoadType.CROSSROADS), (1, -1): Section(straight),
        (2, -1): Section(bend, 2), (-2, 0): Section(straight, 1),
        (0, 0): Section(straight, 1), (2, 0): Section(RoadType.T_JUNCTION, 1),
        (3, 0): Section(straight), (-2, 1): Section(bend),
        (-1, 1): Section(straight), (0, 1): Section(RoadType.ROUNDABOUT),
        (1, 1): Section(straight), (2, 1): Section(bend, 3),
    }


def encode_layout(roads):
    sections = [
        {"x": x, "y": y, "type": section.kind.name, "turns": section.turns,
         "lights": section.lights,
         "signs": {s.name: section.signs[s].name for s in section.sides if section.signs[s] is not Sign.NONE}}
        for (x, y), section in sorted(roads.items())
    ]
    return json.dumps({"version": 2, "sections": sections}, indent=2) + "\n"


def decode_layout(contents):
    """Read the whole map before the editor replaces the current one."""
    data = json.loads(contents)
    if (not isinstance(data, dict) or type(data.get("version")) is not int
            or data["version"] not in (1, 2) or not isinstance(data.get("sections"), list)):
        raise ValueError("Expected a TrafficLab road layout (version 1 or 2).")
    roads = {}
    for item in data["sections"]:
        if not isinstance(item, dict):
            raise ValueError("Expected a road section.")
        x, y, turns = (item.get(key) for key in ("x", "y", "turns"))
        if any(type(value) is not int for value in (x, y, turns)) or turns not in range(4):
            raise ValueError("Invalid grid position or rotation.")
        if (x, y) in roads:
            raise ValueError("Two sections occupy the same cell.")
        try:
            kind = RoadType[item["type"]]
        except (KeyError, TypeError) as error:
            raise ValueError("Unknown road type.") from error
        signs = list(UNSIGNED)
        controls = item.get("signs", {})
        if not isinstance(controls, dict):
            raise ValueError("Expected signs keyed by approach.")
        try:
            for side, sign in controls.items():
                signs[Side[side]] = Sign[sign]
            roads[x, y] = Section(kind, turns, item.get("lights", False), tuple(signs))
        except (KeyError, TypeError) as error:
            raise ValueError(f"Unknown approach or sign at {(x, y)}.") from error
        except ValueError as error:
            raise ValueError(f"At {(x, y)}: {error}") from error
    return roads
