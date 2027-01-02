"""Made-up cameras, for the stills that a case shows, and a recorder that keeps them for two days.

A world that has any says in ``scenes(at)`` what each one sees: rectangles over a background, which is enough to tell a belt that
stands still from one that runs. With ``cameras: true`` in ``simulator.yaml`` the simulator serves them at its door::

    /cameras/CAM-1/now.png
    /cameras/CAM-1/1797753600.png    # as it was then, in Unix seconds

Every picture says that it is made up. A camera shows what is there and not what the instruments say, so it can tell a false alarm
from a real one. The recorder writes down what changed in each minute, so it has its two days after a restart too.
"""

from __future__ import annotations

import json
import struct
import zlib
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

WIDE, HIGH, TIMES = 320, 180, 2  # pixels of a scene, and how many in the picture each of them becomes
KEEPS = 2 * 86400  # seconds
NEAR = 300  # seconds: an older picture would pass for that moment's
Color = tuple[int, int, int]
Pass = tuple[float, str, bool]  # when somebody passed, on the way to or from which place, and whether they came
SAYS = (255, 255, 255)
# Letters three wide and five high, a row each, as bits.
FONT = (
    "0:75557 1:26227 2:71747 3:71717 4:55711 5:74717 6:74757 7:71122 8:75757 9:75717 A:25755 B:65656 C:34443 D:65556 E:74647 "
    "F:74644 G:34553 H:55755 I:72227 J:11152 K:55655 L:44447 M:57755 N:65555 O:25552 P:65644 Q:25563 R:65655 S:34216 T:72222 "
    "U:55557 V:55552 W:55775 X:55255 Y:55222 Z:71247 -:00700"
)
LETTERS = {x[0]: x[2:] for x in FONT.split()} | {":": "02020", " ": "00000"}


@dataclass(frozen=True)
class Box:
    """A rectangle of one color, ``x`` and ``y`` from the top left. What is outside the picture isn't drawn."""

    color: Color
    x: float
    y: float
    wide: float
    high: float


@dataclass(frozen=True)
class Scene:
    behind: Color
    boxes: tuple[Box, ...]


class Watched(Protocol):
    def scenes(self, at: float, passed: Sequence[Pass] = ()) -> dict[str, Scene]: ...


def words(text: str, x: int, y: int, size: int = 2) -> list[Box]:
    """A line of capitals, digits and dashes."""
    out = []
    for n, letter in enumerate(text.upper()):
        for row, bits in enumerate(LETTERS[letter]):
            for col in range(3):
                if int(bits) >> (2 - col) & 1:
                    out.append(Box(SAYS, x + size * (4 * n + col), y + size * row, size, size))
    return out


def truck(x: float, y: float, facing_in: bool = True) -> tuple[Box, ...]:
    """A pickup, 54 wide and 30 high: from behind as it comes in, with its tail lights, or from the front with its headlights."""
    light = (230, 50, 40) if facing_in else (255, 245, 190)
    body = (Box((235, 235, 238), x, y + 10, 54, 14), Box((60, 70, 84), x + 8, y, 38, 10))
    lights = (Box(light, x + 2, y + 12, 7, 5), Box(light, x + 45, y + 12, 7, 5))
    return (*body, *lights, Box((15, 15, 18), x + 5, y + 24, 10, 7), Box((15, 15, 18), x + 39, y + 24, 10, 7))


def png(camera: str, scene: Scene, at: float) -> bytes:
    """The scene as a picture, with the camera's name, the time and that it is made up in it."""
    said = f"{camera}  {datetime.fromtimestamp(at, UTC):%Y-%m-%d %H:%M} UTC"
    label = [Box((0, 0, 0), 0, 0, WIDE, 18), *words(said, 4, 4), Box((0, 0, 0), 0, HIGH - 18, WIDE, 18)]
    rows = [bytearray(bytes(scene.behind) * WIDE) for _ in range(HIGH)]
    for b in (*scene.boxes, *label, *words("MADE UP FOR AN EXERCISE", 4, HIGH - 14)):
        left, right = (min(max(round(v), 0), WIDE) for v in (b.x, b.x + b.wide))
        top, end = (min(max(round(v), 0), HIGH) for v in (b.y, b.y + b.high))
        for y in range(top, end):
            rows[y][3 * left : 3 * right] = bytes(b.color) * (right - left)
    lines = []
    for row in rows:
        line = b"\0" + b"".join(bytes(row[i : i + 3]) * TIMES for i in range(0, 3 * WIDE, 3))  # 0: no filter
        lines += [line] * TIMES

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", WIDE * TIMES, HIGH * TIMES, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(b"".join(lines))) + chunk(b"IEND", b"")


def _color(c: Sequence[int]) -> Color:
    return c[0], c[1], c[2]


def _line(at: float, scenes: dict[str, Scene], last: dict[str, Scene]) -> str:
    new = {c: [s.behind, [[b.color, b.x, b.y, b.wide, b.high] for b in s.boxes]] for c, s in scenes.items() if last.get(c) != s}
    return json.dumps({"at": at, "new": new, "gone": [c for c in last if c not in scenes]}) + "\n"


class Recorder:
    """What each camera saw, a scene a minute. With a ``file`` it is there too, a line a minute with the scenes that changed."""

    def __init__(self, file: Path | None = None, anew: bool = False) -> None:
        self.kept: deque[tuple[float, dict[str, Scene]]] = deque()
        self.file, self.lines = file, 0  # written since the file was last made: none yet, so the first look makes it
        if file and file.exists() and not anew:
            self._read(file)

    def look(self, world: Watched, at: float, passed: Sequence[Pass] = ()) -> None:
        while self.kept and self.kept[-1][0] >= at:  # it was stopped before the world of that minute was written down
            self.kept.pop()
            self.lines = 0
        last = self.kept[-1][1] if self.kept else {}
        # most of what a camera sees is as it was a minute ago, and is kept once
        self.kept.append((at, {c: last[c] if last.get(c) == s else s for c, s in world.scenes(at, passed).items()}))
        while self.kept[0][0] < at - KEEPS:
            self.kept.popleft()
        if self.file:
            self._write(self.file, last)

    def _write(self, file: Path, last: dict[str, Scene]) -> None:
        if self.lines and self.lines < KEEPS // 60:
            at, scenes = self.kept[-1]
            with file.open("a") as f:
                f.write(_line(at, scenes, last))
            self.lines += 1
            return
        fresh, before = file.with_suffix(".new"), dict[str, Scene]()
        with fresh.open("w") as f:
            for at, scenes in self.kept:
                f.write(_line(at, scenes, before))
                before = scenes
        fresh.replace(file)
        self.lines = 1

    def _read(self, file: Path) -> None:
        """What was written, up to a line that isn't whole, as the last one can be."""
        scenes: dict[str, Scene] = {}
        for line in file.read_text().splitlines():
            try:
                said = json.loads(line)
                new = {c: Scene(_color(s[0]), tuple(Box(_color(b[0]), *b[1:]) for b in s[1])) for c, s in said["new"].items()}
                at, gone = float(said["at"]), said["gone"]
            except (ValueError, TypeError, LookupError):
                return
            scenes = {c: s for c, s in scenes.items() if c not in gone} | new
            self.kept.append((at, scenes))

    def picture(self, camera: str, at: float) -> bytes | None:
        """The last one from ``at`` or just before. None when there is none."""
        for then, scenes in reversed(self.kept):
            if then <= at:
                return png(camera, scenes[camera], then) if camera in scenes and at - then <= NEAR else None
        return None
