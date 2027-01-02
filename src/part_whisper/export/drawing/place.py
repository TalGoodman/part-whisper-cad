"""Finds a good place for every size in one of the three views.

All lengths here are millimeters on paper. Every size has many possible places: in each view that
shows it in full length, on both sides, at several distances. Each place has a cost, for example for
lines that cross. A place where a text would cover another text or a line is never used. A size
without a good place stays out of the views and is only in the table.

With very many sizes the search would take minutes, so it has a limit. The limit counts tries and
not seconds, because the same part must give the same sheet on every computer.

Owner: geometry.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from copy import copy
from dataclasses import dataclass
from itertools import pairwise

import cadquery as cq
import numpy as np
from numpy.typing import NDArray

from part_whisper.export.drawing.pdf import CAPITALS, text_width
from part_whisper.export.drawing.sizes import Wish, bend_spots
from part_whisper.export.drawing.views import Array, Point2, View

Box = tuple[float, float, float, float]
"""Left, bottom, right, top"""
Segment = tuple[Point2, Point2]

TEXT = 3.5
"""Size of the font of a number. Its digits are 2.5 mm high, the smallest height for paper A4."""
HIGH = TEXT * CAPITALS
ARROW = 2.6
LIFT = 0.9
"""Space between a line and the number above it"""
FIRST = 8.5
"""Distance between the part and the nearest dimension line"""
STEP = 6.8
"""Distance between two dimension lines"""
LEVELS = 5
SMALLEST = 0.7
"""A shorter size is only in the table, because its two ends would look like one line"""
NOT_DRAWN = 42.0
"""A place that costs more is so bad that the table is better"""
TRIES = 50_000
"""So many places are tried for one sheet, about 3 seconds. The examples need less than 4,000.

It counts tries, not seconds, so that the sheet is the same on a slow computer."""
ONLY_IN_TABLE = "Some sizes are only in the table, not in the views."
BUNDLE = 16
"""So many lines are looked at together"""
_LEADERS = (5.0, 7.5, 10.5, 14.0, 18.0, 23.0, 29.0, 36.0)


@dataclass(slots=True)
class Mark:
    """A drawn size: thin lines, arrows, and the number."""

    wish: Wish
    view: str
    lines: list[Segment]
    arrows: list[Segment]
    """Tip of an arrow, and a point behind it"""
    text: str
    at: Point2
    """Where the number starts, on the line on which its digits stand"""
    direction: Point2
    box: Box
    """What the number covers"""
    main: Segment | None = None
    """The dimension line itself"""
    level: int = 0
    """0 for the dimension line next to the part, and always for an arrow"""
    cost: float = 0.0
    fixed: float | None = None
    """What the lines of the part add to the cost. They stay where they are, so once is enough."""


class Lines:
    """Many short lines in bundles. Most bundles are far away, so their lines need no look."""

    def __init__(self, segments: Array) -> None:
        missing = -len(segments) % BUNDLE
        if missing:  # a line without length touches nothing that its neighbor does not touch
            segments = np.concatenate([segments, np.broadcast_to(segments[-1, 1], (missing, 2, 2))])
        self._bundles = segments.reshape(-1, BUNDLE, 2, 2)
        self._low = self._bundles.min(axis=(1, 2), initial=math.inf) - 0.01
        self._high = self._bundles.max(axis=(1, 2), initial=-math.inf) + 0.01

    def near(self, box: Box) -> Array:
        """All lines that can touch this box, and a few more."""
        found = ((self._low <= box[2:]) & (self._high >= box[:2])).all(axis=1)
        return self._bundles[found].reshape(-1, 2, 2)


class Board:
    """One view at one scale, with the sizes that were placed so far."""

    def __init__(self, view: View, scale: float) -> None:
        self.view, self.scale = view, scale
        self.box: Box = tuple(value * scale for value in view.box)  # type: ignore[assignment]
        self.seen = _segments([s.along() for s in view.visible], scale)
        self.smooth = _segments([s.along() for s in view.smooth], scale)
        self.hidden = _segments([s.along() for s in view.hidden], scale)
        self.seen_ends = _points([*self.seen, *self.smooth])
        self.hidden_ends = _points([*self.hidden])
        self._seen, self._hidden = Lines(self.seen), Lines(self.hidden)
        self._smooth = Lines(self.smooth)
        self.centres = np.array(
            [(a, b) for line in centre_lines(view, scale) for a, b in pairwise(line)]
        ).reshape(-1, 2, 2)
        self.marks: list[Mark] = []
        self._refresh()

    def flat(self, point: cq.Vector) -> Array:
        return np.array(self.view.way.flat(point)) * self.scale

    def fresh(self) -> Board:
        """The same view without any sizes."""
        board = copy(self)
        board.marks = []
        board._refresh()
        return board

    def put(self, mark: Mark) -> None:
        self.marks.append(mark)
        self._refresh()

    def take(self, mark: Mark) -> None:
        self.marks.remove(mark)
        self._refresh()

    def _refresh(self) -> None:
        self._lines = np.array([line for mark in self.marks for line in mark.lines]).reshape(
            -1, 2, 2
        )
        self._boxes = np.array([mark.box for mark in self.marks]).reshape(-1, 4)
        self._wider_boxes = self._boxes + np.array([-0.5, -0.5, 0.5, 0.5])
        self.extent = self._extent()
        """Everything that is drawn in this view"""

    def _extent(self) -> Box:
        left, bottom, right, top = self.box
        x, y = [left, right], [bottom, top]
        for group in (self._lines, self.centres):
            x += group[:, :, 0].ravel().tolist()
            y += group[:, :, 1].ravel().tolist()
        for a, b, c, d in self._boxes.tolist():
            x += [a, c]
            y += [b, d]
        return min(x), min(y), max(x), max(y)

    # ---- is a place good?

    def price(self, mark: Mark, limit: float) -> float:
        """What a place costs with everything that is already there. Infinite when it is taken.

        Above `limit` the exact price does not matter.
        """
        if mark.fixed is None:
            mark.fixed = self._price_on_part(mark)
        if mark.cost + mark.fixed >= limit:
            return math.inf
        box = _wider(mark.box, 0.7)
        others = self._boxes
        if len(others) and bool(
            np.any(
                (others[:, 0] < box[2])
                & (others[:, 2] > box[0])
                & (others[:, 1] < box[3])
                & (others[:, 3] > box[1])
            )
        ):
            return math.inf
        if _touch(np.array(box), self._lines).any():
            return math.inf
        if _touch(self._wider_boxes, np.array(mark.lines)[:, None]).any():
            return math.inf
        if mark.main is not None:
            for other in self.marks:
                if other.main is not None and _too_close(mark.main, other.main):
                    return math.inf
        cost = mark.cost + mark.fixed
        cost += 2.5 * sum(_crossings(line, self._lines) for line in mark.lines)
        now, later = self.extent, _around(mark)
        growth = sum(
            max(0.0, a)
            for a in (
                now[0] - later[0],
                now[1] - later[1],
                later[2] - now[2],
                later[3] - now[3],
            )
        )
        return cost + 0.12 * growth

    def _price_on_part(self, mark: Mark) -> float:
        """The same for the lines of the part alone."""
        box = _wider(mark.box, 0.7)
        for group in (self._seen, self._hidden, self._smooth):
            if _touch(np.array(box), group.near(box)).any():
                return math.inf
        if _touch(np.array(mark.box), self.centres).any():
            return math.inf
        cost = 0.0
        for line in mark.lines:
            around = _around_points(line)
            cost += 0.8 * _crossings(line, self._seen.near(around))
            cost += 0.4 * _crossings(line, self._hidden.near(around))
        return cost

    # ---- possible places

    def places(self, wish: Wish, levels: int) -> Iterator[Mark]:
        if wish.kind == "linear":
            yield from self._straight(wish, wish.start, wish.end, wish.at_centre, levels)
            return
        if wish.kind == "circle":
            yield from self._circle(wish)
            if wish.ends is not None:
                yield from self._from_the_side(wish, *wish.ends, levels)
            return
        yield from self._rounding(wish)

    def _straight(
        self,
        wish: Wish,
        first: cq.Vector,
        last: cq.Vector,
        at_centre: tuple[bool, bool],
        levels: int,
        extra: float = 0.0,
    ) -> Iterator[Mark]:
        """A dimension line beside the part, with two thin lines to what it measures."""
        a, b = self.flat(first), self.flat(last)
        length = math.dist(a, b)
        if length < SMALLEST or abs(length - (last - first).Length * self.scale) > 0.01 * length:
            return
        along = (b - a) / length
        if along[0] < -1e-6 or (abs(along[0]) <= 1e-6 and along[1] < 0):
            a, b, along, at_centre = b, a, -along, (at_centre[1], at_centre[0])
        if abs(along[0]) < 1e-6:
            along = np.array([0.0, 1.0])
        above = np.array([-along[1], along[0]])
        slanted = min(abs(along)) > 1e-6
        for side in (1.0, -1.0):
            out = above * side
            ends = [
                self._end(point, along, out, centre)
                for point, centre in zip((a, b), at_centre, strict=True)
            ]
            edge = max(float(x * out[0] + y * out[1]) for x, y in _corners(self.box))
            if slanted and len(self.seen_ends):
                edge = float((self.seen_ends @ out).max())
            over = sum(edge - float(point @ out) for point, _ in ends)
            base = extra + 0.05 * over + sum(cost for _, cost in ends) + (3.0 if slanted else 0.0)
            base += self._side_cost(out)
            for level in range(levels):
                height = edge + FIRST + STEP * level
                for cost, mark in self._beside(
                    wish, [point for point, _ in ends], along, out, height
                ):
                    mark.cost, mark.level = base + 1.6 * level + cost, level
                    yield mark

    def _side_cost(self, out: Array) -> float:
        """The outer sides of the sheet have more room, so they are a little better."""
        name = self.view.way.name
        if abs(out[0]) > 0.5:
            return 0.0 if (out[0] > 0) == (name == "right") else 0.8
        return 0.0 if (out[1] > 0) == (name == "top") else 0.6

    def _end(self, point: Array, along: Array, out: Array, centre: bool) -> tuple[Array, float]:
        """Where the thin line starts: at the last corner that can be seen in this direction."""
        if centre:
            return point, 0.0 if self._is_cross(point) else 6.0
        for ends, cost in ((self.seen_ends, 0.0), (self.hidden_ends, 7.0)):
            if len(ends):
                level = np.abs(ends @ along - point @ along) < 0.03
                if level.any():
                    found = ends[level]
                    return found[np.argmax(found @ out)], cost
        return point, min(12.0, float(self._on_lines(point[None])[0]))

    def _is_cross(self, point: Array) -> bool:
        return any(
            math.dist((cross.middle[0] * self.scale, cross.middle[1] * self.scale), point) < 0.05
            for cross in self.view.crosses
        )

    def _beside(
        self, wish: Wish, ends: list[Array], along: Array, out: Array, height: float
    ) -> Iterator[tuple[float, Mark]]:
        a, b = (point + out * (height - float(point @ out)) for point in ends)
        length = float((b - a) @ along)
        wide = text_width(wish.text, TEXT)
        arrows_inside = length >= 2 * ARROW + 1.5
        tail = 0.0 if arrows_inside else ARROW + 2.0
        thin = [
            (_pair(point + out), _pair(foot + out * 1.3))
            for point, foot in zip(ends, (a, b), strict=True)
        ]
        sign = 1.0 if arrows_inside else -1.0
        arrows = [
            (_pair(a), _pair(a + along * sign)),
            (_pair(b), _pair(b - along * sign)),
        ]
        above = np.array([-along[1], along[0]])
        choices: list[tuple[float, float, float, float]] = []  # cost, start of text, line from, to
        if wide + 1.2 <= length:
            room = (length - wide) / 2 - 0.6
            for cost, shift in ((0.0, 0.0), (0.5, -0.5), (0.5, 0.5), (0.8, -1.0), (0.8, 1.0)):
                if shift == 0 or room > 3:
                    start = (length - wide) / 2 + shift * room
                    choices.append((cost, start, -tail, length + tail))
        gap = tail + 0.4 if not arrows_inside else 1.4
        choices.append((1.0, length + gap, -tail, length + gap + wide + 0.4))
        choices.append((1.0, -gap - wide, -gap - wide - 0.4, length + tail))
        if not arrows_inside:  # the number may stand above the tail of an arrow
            choices.append((0.8, length + 1.4, -tail, length + max(tail, 1.8 + wide)))
            choices.append((0.8, -1.4 - wide, -max(tail, 1.8 + wide), length + tail))
        for cost, start, low, high in choices:
            at = a + along * start + above * LIFT
            main = _pair(a + along * low), _pair(a + along * high)
            yield (
                cost,
                Mark(
                    wish,
                    self.view.way.name,
                    [*thin, main],
                    arrows,
                    wish.text,
                    _pair(at),
                    _pair(along),
                    _text_box(at, along, above, wide),
                    main,
                ),
            )

    def _circle(self, wish: Wish) -> Iterator[Mark]:
        """An arrow to the edge of a hole or a pillar that is seen as a circle."""
        toward = cq.Vector(*self.view.way.toward).normalized()
        radius = wish.value / 2 * self.scale
        if 2 * radius < SMALLEST:
            return
        angles = range(0, 360, 15)
        ways = np.array(
            [(math.cos(math.radians(angle)), math.sin(math.radians(angle))) for angle in angles]
        )
        tips: list[tuple[float, Array, Array]] = []
        seen = [centre for centre, axis in wish.circles if abs(axis.dot(toward)) > 0.9999]
        for number, centre in enumerate(seen[:8]):
            points = self.flat(centre) + ways * radius
            found = self._on_lines(points, ways)
            # An open circle, such as a groove, is shown from its open side, in its middle.
            whole = bool(np.isfinite(found).all())
            for place, (angle, cost) in enumerate(zip(angles, found.tolist(), strict=True)):
                if math.isinf(cost) or (whole and angle % 90 in {0, 15, 75}):
                    continue
                cost += 0.1 * number + (0.0 if angle % 90 == 45 else 0.4)
                if not whole:
                    sides = [found[(place + step) % len(found)] for step in (-3, -2, -1, 1, 2, 3)]
                    cost += 0.7 * sum(map(math.isinf, sides))
                tips.append((cost, points[place], ways[place] * (1 if whole else -1)))
        yield from self._leaders(wish, tips)

    def _rounding(self, wish: Wish) -> Iterator[Mark]:
        """An arrow to a rounded edge or a bevel that is seen from its end."""
        toward = cq.Vector(*self.view.way.toward).normalized()
        if wish.value * self.scale < 0.25:
            return
        spots = [spot for bend in wish.bends[:60] for spot in bend_spots(bend, toward)]
        if not spots:
            return
        points = np.array([self.flat(point) for point, _ in spots])
        ways = np.array([self.view.way.flat(normal) for _, normal in spots])
        ways /= np.linalg.norm(ways, axis=1, keepdims=True)
        tips: list[tuple[float, Array, Array]] = []
        known: set[tuple[int, ...]] = set()
        for tip, way, cost in zip(points, ways, self._on_lines(points, ways), strict=True):
            key = tuple(round(float(value) * 20) for value in (*tip, *way))
            if math.isinf(cost) or key in known:
                continue
            known.add(key)
            angle = math.atan2(way[1], way[0])
            for turn in (0, 15, -15, 30, -30):
                turned = angle + math.radians(turn)
                # A line that is nearly level or upright looks like an edge of the part.
                steep = min(abs(math.cos(turned)), abs(math.sin(turned)))
                price = float(cost) + 0.02 * abs(turn) + (0.0 if steep > 0.4 else 1.5)
                tips.append((price, tip, np.array([math.cos(turned), math.sin(turned)])))
        tips.sort(key=lambda item: item[0])
        yield from self._leaders(wish, tips[:60])

    def _on_lines(self, tips: Array, ways: Array | None = None) -> Array:
        """What it costs to point at these places. Infinite where there is no line.

        A hidden line is not as good. With `ways` only lines across these directions count.
        """
        cost = np.full(len(tips), math.inf)
        cost[_touches(tips, self._hidden, ways)] = 7.0
        cost[_touches(tips, self._seen, ways)] = 0.0
        return cost

    def _leaders(self, wish: Wish, tips: list[tuple[float, Array, Array]]) -> Iterator[Mark]:
        wide = text_width(wish.text, TEXT)
        flat, up = np.array([1.0, 0.0]), np.array([0.0, 1.0])
        for cost, tip, way in tips:
            for length in _LEADERS:
                bend = tip + way * length
                right = way[0] >= 0
                start = bend + flat * (0.6 if right else -0.6 - wide)
                end = bend + flat * (wide + 1.0) * (1 if right else -1)
                at = start + up * LIFT
                left, bottom, far, top = _text_box(at, flat, up, wide)
                yield Mark(
                    wish,
                    self.view.way.name,
                    [(_pair(tip), _pair(bend)), (_pair(bend), _pair(end))],
                    [(_pair(tip), _pair(tip + way))],
                    wish.text,
                    _pair(at),
                    (1.0, 0.0),
                    (left, bottom - LIFT, far, top),
                    cost=cost + 0.5 + 0.14 * length,
                )

    def _from_the_side(
        self, wish: Wish, low: cq.Vector, high: cq.Vector, levels: int
    ) -> Iterator[Mark]:
        """The width of something round, with the sign for a diameter."""
        axis = (high - low).normalized()
        toward = cq.Vector(*self.view.way.toward).normalized()
        if abs(axis.dot(toward)) > 1e-4:
            return
        aside = axis.cross(toward).normalized() * (wish.value / 2)
        middle = (low + high) * 0.5
        yield from self._straight(
            wish, middle - aside, middle + aside, (False, False), levels, extra=-0.5
        )


class Places:
    """All possible places at one scale. They are searched once, and then used for every try."""

    def __init__(self, views: list[View], wishes: list[Wish], scale: float) -> None:
        self.empty = [Board(view, scale) for view in views]
        # Short sizes come first, because they lie next to the part.
        self.order = sorted(
            range(len(wishes)),
            key=lambda n: (wishes[n].kind != "linear", round(wishes[n].value, 6), n),
        )
        self.choices: dict[int, list[tuple[int, Mark]]] = {}
        for number in self.order:
            found = [
                (place, mark)
                for place, board in enumerate(self.empty)
                for mark in board.places(wishes[number], LEVELS)
            ]
            self.choices[number] = sorted(found, key=lambda item: item[1].cost)

    def arrange(self, levels: int, limit: int) -> tuple[list[Board], int]:
        """Place the sizes, with at most this many dimension lines beside each other.

        After `limit` tries the sizes that are left stay out. Also returns how many tries it took.
        """
        boards = [board.fresh() for board in self.empty]
        placed: dict[int, tuple[int, Mark]] = {}
        tries = 0
        for turn in range(3):
            changed = False
            for number in self.order:
                if tries >= limit:
                    return boards, tries
                before = placed.pop(number, None)
                if before is not None:
                    boards[before[0]].take(before[1])
                best, price = None, NOT_DRAWN
                for place, mark in self.choices[number]:
                    if mark.cost >= price:
                        break
                    if mark.level >= levels or mark.fixed == math.inf:
                        continue
                    tries += 3 if mark.fixed is None else 1  # the first look takes longer
                    if (now := boards[place].price(mark, price)) < price:
                        best, price = (place, mark), now
                if best is not None:
                    boards[best[0]].put(best[1])
                    placed[number] = best
                changed |= before is None or best is None or before[1] is not best[1]
            if turn and not changed:
                break
        return boards, tries


def centre_lines(view: View, scale: float) -> list[Array]:
    """Crosses and axes of round things, and the circles on which holes lie, on paper."""
    found = []
    for cross in view.crosses:
        x, y = cross.middle[0] * scale, cross.middle[1] * scale
        past = min(2.0, max(0.8, cross.radius * scale * 0.5))
        right, above, left, below = (
            past + (cross.radius * scale if there else 0.0) for there in cross.sides
        )
        found.append(np.array([(x - left, y), (x + right, y)]))
        found.append(np.array([(x, y - below), (x, y + above)]))
    for axis in view.axes:
        low, high = axis * scale
        way = (high - low) / max(math.dist(low, high), 1e-9) * 2.0
        found.append(np.array([low - way, high + way]))
    for (x, y), radius in view.rings:
        angles = np.linspace(0, math.tau, 73)
        ring = np.column_stack([np.cos(angles), np.sin(angles)]) * radius + (x, y)
        found.append(ring * scale)
    return found


# --------------------------------------------------------------------------- plane geometry


def _pair(point: Array) -> Point2:
    return float(point[0]), float(point[1])


def _corners(box: Box) -> list[Point2]:
    left, bottom, right, top = box
    return [(left, bottom), (right, bottom), (right, top), (left, top)]


def _wider(box: Box, by: float) -> Box:
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def _text_box(at: Array, along: Array, above: Array, wide: float) -> Box:
    (x, y), (right, up), (aside, high) = at.tolist(), along.tolist(), above.tolist()
    xs = [x + step * right * wide + rise * aside * HIGH for step in (0, 1) for rise in (0, 1)]
    ys = [y + step * up * wide + rise * high * HIGH for step in (0, 1) for rise in (0, 1)]
    return min(xs), min(ys), max(xs), max(ys)


def _around(mark: Mark) -> Box:
    x = [mark.box[0], mark.box[2], *(point[0] for line in mark.lines for point in line)]
    y = [mark.box[1], mark.box[3], *(point[1] for line in mark.lines for point in line)]
    return min(x), min(y), max(x), max(y)


def _around_points(points: Iterable[Point2]) -> Box:
    x, y = zip(*points, strict=True)
    return min(x), min(y), max(x), max(y)


def _segments(lines: list[Array], scale: float) -> Array:
    pieces = [np.stack([line[:-1], line[1:]], axis=1) for line in lines if len(line) > 1]
    return np.concatenate(pieces) * scale if pieces else np.zeros((0, 2, 2))


def _points(segments: list[Array]) -> Array:
    return np.array(segments).reshape(-1, 2) if segments else np.zeros((0, 2))


def _touch(boxes: Array, segments: Array) -> NDArray[np.bool_]:
    """Which segments touch the box? Also for many boxes and one segment."""
    low, high = boxes[..., :2], boxes[..., 2:]
    start, end = segments[..., 0, :], segments[..., 1, :]
    half, reach = (high - low) / 2, (end - start) / 2
    middle = (start + end) / 2 - (low + half)
    size, away = np.abs(reach), np.abs(middle)
    near = (away <= half + size + 1e-9).all(axis=-1)
    across = np.abs(middle[..., 0] * reach[..., 1] - middle[..., 1] * reach[..., 0])
    limit = half[..., 0] * size[..., 1] + half[..., 1] * size[..., 0] + 1e-9
    return near & (across <= limit)


def _crossings(line: Segment, segments: Array) -> int:
    """How many segments a line goes through. Touching at an end does not count."""
    length = math.dist(*line)
    if length < 0.8 or not len(segments):
        return 0
    (ax, ay), (bx, by) = line
    wx, wy = (bx - ax) / length, (by - ay) / length
    ax, ay, bx, by = ax + wx * 0.3, ay + wy * 0.3, bx - wx * 0.3, by - wy * 0.3
    x, y = segments[..., 0], segments[..., 1]
    # Are the two ends of a segment on different sides? A corner exactly on the line counts once.
    above = (y - ay) * wx - (x - ax) * wy > 1e-6
    across = above[:, 0] != above[:, 1]
    if not across.any():
        return 0
    (cx, dx), (cy, dy) = x[across].T, y[across].T
    first = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
    second = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
    return int((first * second < 0).sum())


def _touches(points: Array, lines: Lines, ways: Array | None) -> NDArray[np.bool_]:
    """Which points lie on one of the lines? With `ways`, only on one that runs across."""
    found = np.zeros(len(points), dtype=bool)
    for number, point in enumerate(points):
        segments = lines.near(_wider((*point, *point), 0.12))
        if not len(segments):
            continue
        start, step = segments[:, 0], segments[:, 1] - segments[:, 0]
        length = np.maximum(np.linalg.norm(step, axis=1), 1e-9)
        share = ((point - start) * step).sum(axis=1) / length**2
        nearest = start + step * np.clip(share, 0, 1)[:, None]
        near = ((nearest - point) ** 2).sum(axis=1) < 0.12**2
        if ways is not None:
            near &= np.abs(step @ ways[number]) < 0.35 * length
        found[number] = near.any()
    return found


def _too_close(one: Segment, other: Segment) -> bool:
    """Do two dimension lines lie beside each other without room for the number between them?"""
    (ax, ay), (bx, by) = one
    length = math.dist(*one)
    x, y = (bx - ax) / max(length, 1e-9), (by - ay) / max(length, 1e-9)
    (cx, cy), (dx, dy) = ((px - ax, py - ay) for px, py in other)
    if abs(x * (dy - cy) - y * (dx - cx)) > 0.05 * math.dist(*other):
        return False
    if abs(x * cy - y * cx) > STEP - 0.5:
        return False
    low, high = sorted((cx * x + cy * y, dx * x + dy * y))
    return low < length + 1.5 and high > -1.5
