from dataclasses import dataclass
from enum import Enum



class PointColor(Enum):
    lightgreen = 0
    green = 1
    orange = 2
    red = 3
    darkred = 4


@dataclass
class Coord:
    lat: float
    lon: float

@dataclass
class Point:
    name: str
    idx: int
    coord: Coord
    color: PointColor = None