"""A PDF with selectable text as lines and ruled tables, page by page. The file is only read.

The library gives the letters and the lines of a page. The tables are put together here: its own
search leaves out rows without a word when two lines differ by a rounding error. Here every
letter inside a table belongs to one of its cells.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import chain, groupby, pairwise
from operator import itemgetter
import re
from typing import Callable, Iterable, Iterator, NamedTuple

import pdfplumber
from pdfplumber.utils import cluster_objects, extract_words

from app.config.defaults import EXTRACTION_MAX_JOB_PAGES
from picking.models import (
    RAISED, PickError, TableBlock, TextBlock, is_point, join_lines, looks_titled, make_table,
)
from picking.values import is_number

Box = tuple[float, float, float, float]  # x0, top, x1, bottom, in points
Lines = dict[float, list[tuple[float, float]]]  # Where a line stands: from where to where it runs.
_SIDES = itemgetter("x0", "top", "x1", "bottom")
_NEAR = 3  # Lines this close are one line, and pieces of a line this close are joined.
_THIN = 7  # A row or column thinner than this has no room for text.
_GAP = 0.2  # Of the letter size: a wider gap parts two words, also in a file without spaces.
_WIDE, _WIDE_IN_NUMBERS = 1.2, 0.5  # A gap this wide parts two columns: 5 and 150,00 are not 5150.
_FREE = 0.35  # Of the line height: a free space this high parts two items of an invoice.
_NEXT = 0.03  # Of the letter size: the most between two letters of a word. Word, Excel, Edge and Qt stay below 0.02.
_TOUCHING = 0.15  # Of the letter size: as far as letters such as "Te" are pulled together.
_STRUCK = 0.1, 0.5  # Of the letter size, above the line the letters stand on. An underline is below it in every font.
_MOST_PLACES, _MOST_CROSSINGS = 20_000, 400_000  # Above these it is a drawing, not a table.
# A font without a letter table comes out as "(cid:12)": selectable, but not readable.
_CODES = re.compile(r"\(cid:\d+\)")


def _readable(text: str) -> bool:
    codes = len(_CODES.findall(text))
    return codes <= 0.3 * max(1, len(_CODES.sub("", text).replace(" ", "")) + codes)


class _Line(NamedTuple):
    top: float
    bottom: float
    text: str


# Letters

def _turns(letter: dict) -> int | None:
    """How many quarter turns to the left a letter is written with; None when it is slanted."""
    a, b = letter["matrix"][:2]
    if abs(b) <= 0.1 * abs(a) or a == b == 0:
        return 0 if a >= 0 else 2
    if abs(a) <= 0.1 * abs(b):
        return 1 if b > 0 else 3
    return None


def _turned(box: Box, turns: int) -> Box:
    """The box after turning the page to the right by quarter turns."""
    for _ in range(turns):
        x0, top, x1, bottom = box
        box = -bottom, x0, -top, x1
    return box


def _once(letters: list[dict]) -> list[dict]:
    """Letters without their second print at the same place: some programs make bold that way.

    They print each letter twice, or each word. Single letters can also lie on the same letters by
    chance, where the hidden end of a long text runs under the next cell.
    """
    def same(a: dict, b: dict) -> bool:
        reach = 0.1 * max(1, a["size"])
        return (a["text"] == b["text"] and abs(a["x0"] - b["x0"]) <= reach and abs(a["top"] - b["top"]) <= reach
                and abs(a["size"] - b["size"]) < 0.1)
    single = [letter for i, letter in enumerate(letters) if not i or not same(letters[i - 1], letter)]
    seen, kept = defaultdict(list), []
    for string in _strings(single):
        for word, group in groupby(string, lambda letter: letter["text"] != " "):
            own = list(group)
            first, unit = own[0], 0.2 * max(1, own[0]["size"])
            said, x, y = "".join(letter["text"] for letter in own), first["x0"] / unit, first["top"] / unit
            near = {(said, int(x + dx), int(y + dy)) for dx in (-0.5, 0.5) for dy in (-0.5, 0.5)}
            if not word or not any(same(first, other) for place in near for other in seen.get(place, ())):
                kept += own
                seen[said, int(x), int(y)].append(first)
    return kept


def _raised(letters: list[dict]) -> list[dict]:
    """Letters with small digits above the end of a word as the signs for raised digits."""
    by_end = sorted(letters, key=itemgetter("x1"))
    ends, raised = [letter["x1"] for letter in by_end], {}
    largest = max(letter["size"] for letter in letters)
    for digit in sorted(letters, key=itemgetter("x0")):
        size = digit["size"]
        if size > 0.8 * largest or digit["text"] not in "0123456789":
            continue
        near = by_end[bisect_left(ends, digit["x0"] - size / 2):bisect_right(ends, digit["x0"] + size / 2)]
        if any(size <= 0.8 * n["size"] and n["top"] - size / 2 <= digit["top"] and n["text"].strip()
               and digit["bottom"] < n["bottom"] - 0.15 * n["size"] and digit["bottom"] > n["top"]
               or id(n) in raised and abs(n["top"] - digit["top"]) < size / 4 for n in near if n is not digit):
            raised[id(digit)] = dict(digit, text=digit["text"].translate(RAISED))
    return [raised.get(id(letter), letter) for letter in letters] if raised else letters


def _spaced(words: list[dict]) -> str:
    """The words of one line, with a tab where the page leaves a wide gap."""
    text = words[0]["text"]
    for last, word in pairwise(words):
        limit = _WIDE_IN_NUMBERS if last["text"][-1].isdigit() and word["text"][0].isdigit() else _WIDE
        wide = word["x0"] - last["x1"] > limit * (word["bottom"] - word["top"])
        text += ("\t" if wide else " ") + word["text"]
    return text


def _lines(letters: list[dict]) -> list[_Line]:
    """Letters written in any direction as lines of text, each with its place on the page."""
    found, ways = [], defaultdict(list)
    for letter in letters:
        ways[letter["turns"]].append(letter)
    for turns, own in sorted(ways.items()):
        place = min(letter["top"] for letter in own), max(letter["bottom"] for letter in own)
        if turns:
            boxes = [_turned(_SIDES(letter), turns) for letter in own]
            own = [dict(letter, x0=a, top=b, x1=c, bottom=d, size=d - b)
                   for letter, (a, b, c, d) in zip(own, boxes)]
        for line in cluster_objects(extract_words(_raised(own), x_tolerance_ratio=_GAP), itemgetter("top"), _NEAR):
            top, bottom = place if turns else (line[0]["top"], max(word["bottom"] for word in line))
            found.append(_Line(top, bottom, _spaced(line)))
    return found


# Lines and tables

def _sides(box: Box) -> list[Box]:
    x0, top, x1, bottom = box
    return [(x0, top, x1, top), (x0, bottom, x1, bottom), (x0, top, x0, bottom), (x1, top, x1, bottom)]


def _strokes(page) -> tuple[list[Box], list[Box]]:
    """The straight pieces of all drawn lines, and the boxes that are only filled with a colour.

    A highlight behind a word is such a box, and its edges are no lines of a table. A box as
    thin as a line is a line, and so is a thicker one without any text, such as a thick border.
    """
    drawn, filled = [], []

    def add(x0: float, top: float, x1: float, bottom: float) -> None:
        """A thick line or a filled box."""
        thin, long = sorted((x1 - x0, bottom - top))
        if thin <= 8 and long > 10 * thin and not any(
                x0 <= (c["x0"] + c["x1"]) / 2 <= x1 and top <= (c["top"] + c["bottom"]) / 2 <= bottom for c in page.chars):
            x, y = (x0 + x1) / 2, (top + bottom) / 2
            drawn.append((x0, y, x1, y) if x1 - x0 > bottom - top else (x, top, x, bottom))
        else:
            filled.append((x0, top, x1, bottom))
    for shape in page.lines:
        x0, top, x1, bottom = _SIDES(shape)
        half = (shape.get("linewidth") or 0) / 2
        if 2 * half > _NEAR and min(x1 - x0, bottom - top) <= 1:
            level = x1 - x0 > bottom - top
            add(x0 - half * (not level), top - half * level, x1 + half * (not level), bottom + half * level)
        else:
            drawn.append((x0, top, x1, bottom))
    for shapes, straight in ((page.rects, True), (page.curves, False)):
        for shape in shapes:
            x0, top, x1, bottom = box = _SIDES(shape)
            if not shape.get("stroke") and min(x1 - x0, bottom - top) > _NEAR:
                add(*box)
            elif straight:
                drawn += _sides(box)
            else:
                drawn += [(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb))
                          for (xa, ya), (xb, yb) in pairwise(shape["pts"])]
    return drawn, filled


def _struck(letters: list[dict], drawn: list[Box]) -> tuple[set[int], set[int]]:
    """The letters that are struck through, by id, and the lines that do it, by their place in drawn.

    Such a line runs through letters, from the first to the last of them. A line of a table or a
    drawing goes on where no letters stand, a name typed over the line of a form goes on where the
    line has ended, and the side of a box meets other lines at both ends.
    """
    walls = [box for box in drawn if box[2] - box[0] <= 1]
    level, struck, lines = defaultdict(list), set(), set()
    for i, (x0, top, x1, bottom) in enumerate(drawn):
        if bottom - top <= 1 and x1 - x0 > bottom - top:
            level[round(top, 1)].append((x0, x1, i))
    upright = sorted((letter for letter in letters if not letter["turns"]), key=itemgetter("base"))
    bases = [letter["base"] for letter in upright]
    reach = _STRUCK[1] * max((letter["size"] for letter in upright), default=0)
    for y, pieces in level.items():
        near = sorted((letter for letter in upright[bisect_left(bases, y):bisect_right(bases, y + reach)]
                       if _STRUCK[0] <= (letter["base"] - y) / max(1, letter["size"]) <= _STRUCK[1]), key=itemgetter("x0"))
        if not near:
            continue
        for start, end in _joined((x0, x1) for x0, x1, _ in pieces):
            inside = [i for i, letter in enumerate(near) if start < letter["middle"][0] < end]
            under = [near[i] for i in inside]
            if not any(letter["text"].strip() for letter in under):
                continue
            size, left, right = under[0]["size"], under[0]["x0"], under[-1]["x1"]
            # How far the line goes on beside its letters, and where the next letter stands.
            sides = ((left - start, left - max((n["x1"] for n in near[:inside[0]] if n["text"].strip()), default=left - size)),
                     (end - right, min((n["x0"] for n in near[inside[-1] + 1:] if n["text"].strip()), default=right + size) - right))
            if all(abs(rest) <= 0.06 * size if gap < _TOUCHING * size else -0.15 * size <= rest <= 0.7 * size
                   for rest, gap in sides) and all(b["x0"] - a["x1"] <= 1.5 * size for a, b in pairwise(under)) and not all(
                    any(abs(x - side) <= 1 and a <= y + 1 and b >= y - 1 and b - a > _NEAR for x, a, _, b in walls)
                    for side in (start, end)):
                struck |= set(map(id, under))
                lines |= {i for x0, x1, i in pieces if start <= x0 and x1 <= end}
    return struck, lines


def _joined(pieces: Iterable[tuple[float, float]]) -> list[list[float]]:
    joined = []
    for start, end in sorted(pieces):
        if joined and start <= joined[-1][1] + _NEAR:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])
    return joined


def _runs(pieces: Iterable[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Parallel pieces (position, start, end) as whole lines. Dots, dashes and double lines are joined."""
    exact, runs, last = defaultdict(list), defaultdict(list), float("-inf")
    for position, start, end in pieces:
        exact[round(position, 1)].append((start, end))
    for position in sorted(exact):
        whole = [run for run in _joined(exact[position]) if run[1] - run[0] > 2 * _NEAR]
        if whole:
            last = position if position - last > _NEAR else last
            runs[last] += whole
    return [(position, start, end) for position, found in runs.items() for start, end in _joined(found)]


def _groups(count: int, pairs: Iterable[tuple[int, int]]) -> list[int]:
    """For each of count things, the first thing it hangs together with."""
    parent = list(range(count))

    def first(i: int) -> int:
        while parent[i] != i:
            parent[i] = i = parent[parent[i]]
        return i
    for a, b in pairs:
        a, b = sorted((first(a), first(b)))
        parent[b] = a
    return [first(i) for i in range(count)]


class _Grid(NamedTuple):
    """A ruled table: its column lines, its row lines and the cell that covers each place."""
    xs: list[float]
    ys: list[float]
    cells: list[list[int]]

    @property
    def box(self) -> Box:
        return self.xs[0], self.ys[0], self.xs[-1], self.ys[-1]

    @property
    def size(self) -> float:
        return (self.xs[-1] - self.xs[0]) * (self.ys[-1] - self.ys[0])


def _wall(lines: Lines, position: float, start: float, end: float) -> bool:
    """Whether a line runs along the whole side of a cell."""
    return any(a <= start + _NEAR and b >= end - _NEAR for a, b in lines[position])


def _upright(strokes: Iterable[Box]) -> list[tuple[float, float, float]]:
    return _runs((a, top, bottom) for a, top, b, bottom in strokes if b - a <= 1 and bottom - top > b - a)


def _parts(strokes: list[Box]) -> Iterator[tuple[Lines, Lines]]:
    """The upright and the level lines of each drawing on the page whose lines touch."""
    upright = _upright(strokes)
    level = _runs((top, a, b) for a, top, b, bottom in strokes if bottom - top <= 1 and b - a > bottom - top)
    if len(upright) * len(level) > _MOST_CROSSINGS:
        return
    groups = _groups(len(upright) + len(level), (
        (i, len(upright) + j) for i, (x, top, bottom) in enumerate(upright) for j, (y, left, right) in enumerate(level)
        if left - _NEAR <= x <= right + _NEAR and top - _NEAR <= y <= bottom + _NEAR))
    parts = defaultdict(lambda: (defaultdict(list), defaultdict(list)))
    for i, (group, (position, start, end)) in enumerate(zip(groups, upright + level)):
        parts[group][i >= len(upright)][position].append((start, end))
    yield from (part for part in parts.values() if all(part))


def _grid(upright: Lines, level: Lines, has_text: Callable[[Box], bool]) -> _Grid | None:
    """The table that these lines make, if they make one."""
    left, right = min(a for x in level.values() for a, _ in x), max(b for x in level.values() for _, b in x)
    top, bottom = min(a for y in upright.values() for a, _ in y), max(b for y in upright.values() for _, b in y)
    # A table can be open on a side: its lines end there, and so do its cells.
    x0, x1, y0, y1 = min(upright), max(upright), min(level), max(level)
    for lines, position, open_side, side in (
            (upright, left, left < x0 - _NEAR, (left, top, x0, bottom)),
            (upright, right, right > x1 + _NEAR, (x1, top, right, bottom)),
            (level, top, top < y0 - _NEAR, (left, top, right, y0)),
            (level, bottom, bottom > y1 + _NEAR, (left, y1, right, bottom))):
        if open_side and has_text(side):
            lines[position].append((top, bottom) if lines is upright else (left, right))
    xs, ys = sorted(upright), sorted(level)
    while True:  # Only a line along a whole side makes a cell, not one to write on.
        whole = ([x for x in xs if any(_wall(upright, x, a, b) for a, b in pairwise(ys))],
                 [y for y in ys if any(_wall(level, y, a, b) for a, b in pairwise(xs))])
        if whole == (xs, ys):
            break
        xs, ys = whole
    width, height = len(xs) - 1, len(ys) - 1
    if width < 2 or height < 1 or width * height > _MOST_PLACES:
        return None  # A frame, a line or a drawing.

    def open_sides() -> Iterator[tuple[int, int]]:
        for r in range(height):
            for c in range(width):
                place = r * width + c
                if c + 1 < width and not _wall(upright, xs[c + 1], ys[r], ys[r + 1]):
                    yield place, place + 1
                if r + 1 < height and not _wall(level, ys[r + 1], xs[c], xs[c + 1]):
                    yield place, place + width
    cells = _groups(width * height, open_sides())
    return _Grid(xs, ys, [cells[r * width:(r + 1) * width] for r in range(height)])


def _columns(grid: _Grid) -> list[tuple[tuple[float, float], ...]]:
    """For each row where its cells stand, counted from the left side of the table. Cells too thin
    for text are left out."""
    left, rows = grid.xs[0], []
    for row in grid.cells:
        edges = [grid.xs[c] - left for c in range(len(grid.xs)) if c in (0, len(row)) or row[c] != row[c - 1]]
        rows.append(tuple((a, b) for a, b in pairwise(edges) if b - a >= _THIN))
    return rows


def _alike(columns: tuple[tuple[float, float], ...], others: tuple[tuple[float, float], ...]) -> bool:
    return len(columns) == len(others) and all(
        abs(a - b) <= _NEAR for one, other in zip(columns, others) for a, b in zip(one, other))


def _strings(letters: list[dict]) -> Iterator[list[dict]]:
    """Letters as the program wrote them, one text after another."""
    text: list[dict] = []
    for letter in letters:
        if text:
            last, size = text[-1], max(1, letter["size"])
            level = not letter["turns"] and not last["turns"] and (
                abs(letter["middle"][1] - last["middle"][1]) < 0.3 * size)
            follows = level and -_TOUCHING * size <= letter["x0"] - last["x1"] <= _NEXT * size
            # Office marks the text of each cell in the PDFs it saves.
            if not follows or letter.get("mcid") != last.get("mcid") or letter["text"] == last["text"] == " ":
                yield text
                text = []
        text.append(letter)
    if text:
        yield text


def _said(letters: list[dict]) -> str:
    return "".join(letter["text"] for letter in letters).strip()


def _apart(strings: list[list[dict]], column: Callable[[float], int]) -> Iterator[list[dict]]:
    """Texts of neighbouring cells that touch each other, one by one.

    The end of a long name is hidden under the next cell, and can end by chance right where the
    text there begins. A new text stands where the texts of its column begin, end or have their
    middle, does not go on like a word, and is the only one in its cell. Codes in narrow columns,
    CM beside CM, are known from other cells.
    """
    places, known, begun = Counter(), Counter(), set()
    for string in strings:
        first, last = string[0], string[-1]
        begun.add((column(first["middle"][0]), round(first["middle"][1])))
        if column(first["middle"][0]) == column(last["middle"][0]):
            known[_said(string)] += 1
            places.update((side, column(first["middle"][0]), round(2 * x))
                          for side, x in enumerate((first["x0"], last["x1"], (first["x0"] + last["x1"]) / 2)))

    def usual(text: list[dict]) -> bool:
        own, y = column(text[0]["middle"][0]), round(text[0]["middle"][1])
        sides = text[0]["x0"], text[-1]["x1"], (text[0]["x0"] + text[-1]["x1"]) / 2
        return begun.isdisjoint((own, y + d) for d in (-1, 0, 1)) and any(
            sum(places[side, own, round(2 * x) + d] for d in (-1, 0, 1)) > 2 for side, x in enumerate(sides))

    def begins(before: str, text: list[dict]) -> bool:
        first, said = text[0]["text"], _said(text)
        if before == " " or before.isdigit() and first.isdigit():
            return before == " " and is_number(said)
        return before.isdigit() != first.isdigit() or before.islower() and first.isupper() or (
            len(said) > 3 and known[said] > 1)
    for string in strings:
        cells = [list(own) for _, own in groupby(string, lambda letter: column(letter["middle"][0]))]
        if len(cells) > 1 and all(known[_said(own)] > 1 for own in cells):
            yield from cells
            continue
        parts, end, own = [], len(string), column(string[0]["middle"][0])
        for i in range(len(string) - 1, 0, -1):
            if column(string[i]["middle"][0]) == own:
                break
            if string[i]["text"] != " " and begins(string[i - 1]["text"], string[i:end]) and usual(string[i:end]):
                parts.append(string[i:end])
                end = i
        yield from (string[:end], *reversed(parts))


def _written_at_once(strings: list[list[dict]], column: Callable[[float], int]) -> set[int]:
    """The letters of whole rows that a program wrote as one text and filled up with spaces, by id."""
    runs = [[string] for string in strings[:1]]
    for a, b in pairwise(strings):
        last, first = a[-1], b[0]
        if last["text"] == first["text"] == " " and abs(first["x0"] - last["x1"]) < 1 and (
                abs(first["middle"][1] - last["middle"][1]) < 1):
            runs[-1].append(b)
        else:
            runs.append([b])
    return {id(letter) for run in runs for string in run for letter in string
            if len(run) > 1 and column(run[-1][-1]["middle"][0]) - column(run[0][0]["middle"][0]) > 1}


def _fill(grid: _Grid, letters: list[dict]) -> dict[int, list[dict]]:
    """Give every letter to the cell it stands in. A text wider than its cell stays whole."""
    def column(x: float) -> int:
        return bisect_right(grid.xs, x, 1, len(grid.xs) - 1) - 1

    def cell(letter: dict) -> int:
        x, y = letter["middle"]
        return grid.cells[bisect_right(grid.ys, y, 1, len(grid.ys) - 1) - 1][column(x)]
    inside, strings = defaultdict(list), list(_strings(letters))
    rows, strings = _written_at_once(strings, column), list(_apart(strings, column))
    marks = Counter((string[0].get("mcid"), round(string[0]["middle"][1])) for string in strings)

    def runs_on(last: list[dict], word: list[dict]) -> bool:
        """Whether a table line between two words runs through one text, not between two columns."""
        if id(last[0]) in rows:
            return False
        if last[0].get("mcid") is not None and marks[last[0]["mcid"], round(last[0]["middle"][1])] == 1:
            return True  # A mark of its own proves one text.
        return not any(is_number(_said(part)) for part in (last, word))

    def home(string: list[dict]) -> int:
        """The cell of a wide text: it is fixed on the left, on the right or in the middle."""
        first, last = string[0], string[-1]
        near = 1.5 * first["size"]
        if first["x0"] - grid.xs[column(first["middle"][0])] <= near:
            return cell(first)
        if grid.xs[column(last["middle"][0]) + 1] - last["x1"] <= near:
            return cell(last)
        return cell(dict(first, middle=((first["x0"] + last["x1"]) / 2, first["middle"][1])))
    for string in strings:
        if cell(string[0]) == cell(string[-1]):
            inside[cell(string[0])] += string
            continue
        words: list[list[dict]] = [[]]
        for letter in string:
            if letter["text"] == " ":
                words.append([])
            else:
                words[-1].append(letter)
        words = [word for word in words if word]
        if any(cell(word[0]) != cell(word[-1]) for word in words) or all(
                cell(last[-1]) == cell(word[0]) or runs_on(last, word) for last, word in pairwise(words)):
            inside[home(string)] += string
        else:
            for word in words:
                inside[cell(word[0])] += word
    return inside


def _counts(texts: list[str]) -> bool:
    return all(text.isdigit() for text in texts) and all(int(b) == int(a) + 1 for a, b in pairwise(texts))


def _cuts(grid: _Grid, lines: dict[int, list[_Line]]) -> list[float]:
    """Heights between rows that have no line between them, as in most invoices.

    They are parted only when it is certain: a free space runs between the items, or every
    column has a line at each of the same heights. When lines part several rows that hold more
    than one number in a cell, they are all the rows there are, unless the first column counts
    the items, 1, 2, 3, as above the totals of an invoice.
    """
    found = []
    for r, row in enumerate(grid.cells):
        around = {cell for other in (grid.cells[max(0, r - 1):r] + grid.cells[r + 1:r + 2]) for cell in other}
        columns = [lines[cell] for cell in dict.fromkeys(row) if lines.get(cell)]
        numbers = [column for column in columns if len(column) > 1 and all(is_number(line.text) for line in column)]
        if around.isdisjoint(row) and len(numbers) > 1:
            found.append((columns, numbers))
    if len(found) > 1:
        found = [(columns, numbers) for columns, numbers in found if len(columns[0]) > 1 and _counts([
            line.text.strip(" .)") for line in columns[0]])]
    if len(found) != 1:
        return []
    (columns, numbers), items = found[0], []
    for line in sorted(chain(*columns)):
        if items and line.top - max(other.bottom for other in items[-1]) < _FREE * (line.bottom - line.top):
            items[-1].append(line)
        else:
            items.append([line])
    held = [sum(any(line in item for line in column) for column in numbers) for item in items]
    counts = any(column[0].text.isdigit() and column[1].text == str(int(column[0].text) + 1) for column in numbers)
    parted = (sum(n > 1 for n in held) > (1 if counts or len(numbers) > 2 else 2)
              and all(sum(line in item for line in column) < 2 for column in numbers for item in items))
    if not parted:
        items = [list(row) for row in zip(*columns)]
        if len(items) < 3 or len(set(map(len, columns))) > 1 or any(
                max(item).top - min(item).top > _NEAR for item in items):
            return []
    return [(max(line.bottom for line in above) + min(line.top for line in below)) / 2
            for above, below in pairwise(items)]


def _table(upright: Lines, level: Lines, grid: _Grid, letters: list[dict], gone: list[dict],
           before: TableBlock | None = None, apart: bool = False) -> TableBlock:
    """gone holds the letters that are struck through. A row with nothing else is left out."""
    inside = _fill(grid, letters)
    lines = {cell: _lines(own) for cell, own in inside.items()}
    cuts = _cuts(grid, lines)
    if cuts:
        for height in cuts:
            level[height].append((grid.xs[0], grid.xs[-1]))
        grid = _grid(upright, level, lambda side: False) or grid
        inside = _fill(grid, letters)
        lines = {cell: _lines(own) for cell, own in inside.items()}

    def bold(cell: int) -> bool:
        return all("bold" in letter["fontname"].lower() for letter in inside[cell] if letter["text"].strip())
    texts = {cell: [line.text for line in own] for cell, own in lines.items()}
    left, _, right, _ = grid.box
    struck = [letter["middle"][1] for letter in gone if left < letter["middle"][0] < right]
    # A line drawn through the days off cuts a person in two rows. One of them only repeats the other.
    said = [{cell for cell in row if texts.get(cell)} for row in grid.cells]
    halves = {i + d for i, pair in enumerate(pairwise(said)) for d in (0, 1)
              if len(said) > 2 and len(pair[d]) > 1 and pair[d] <= pair[1 - d]}
    return make_table(grid.cells, {cell: join_lines(own, list(map(is_point, own))) for cell, own in texts.items()},
                      bold,
                      thin_rows=[i for i, (a, b) in enumerate(pairwise(grid.ys))
                                 if b - a < _THIN or i in halves or any(a < y < b for y in struck)],
                      thin_columns=[i for i, (a, b) in enumerate(pairwise(grid.xs)) if b - a < _THIN],
                      before=before, apart=apart)


# Pages

def _added(page) -> list[str]:
    """Notes for what is kept apart from the page: form fields, and what someone put on top of it."""
    try:
        kinds = [(str(a["data"].get("Subtype")), str(a["data"].get("FT")), a["width"] * a["height"])
                 for a in page.annots]
    except Exception:  # A damaged field must not keep the page from opening.
        return []
    fields = any("Widget" in kind and "Sig" not in field for kind, field, _ in kinds)
    on_top = any(re.search("FreeText|Stamp|Ink|/'Text'", kind) or "Sig" in field and size
                 for kind, field, size in kinds)
    struck = any("StrikeOut" in kind for kind, *_ in kinds)
    return ["What is filled in the form fields is not shown."] * fields + [
        "Stamps, signatures and text added on top of a page are not shown."] * on_top + [
        "Text struck out with a PDF viewer shows like any other text."] * struck


class _Part(NamedTuple):
    """A table as the next page needs it to go on."""
    table: TableBlock  # The part with the titles.
    place: int  # The block of the last part.
    columns: tuple[tuple[float, float], ...]  # Where most of the rows have their cells.


class _Page(NamedTuple):
    """What a page shows, what it does not, and what can go on on the next page."""
    blocks: list[TextBlock | TableBlock]
    readable: bool
    notes: list[str]
    parts: tuple[_Part, ...] = ()  # Its tables from top to bottom.
    alone: tuple[_Part, ...] = ()  # The last row of cells that stands alone, such as titles without a table.
    words: frozenset[str] = frozenset()


def _plain(line: str) -> str:
    """A line as it stands on every page: without numbers, and empty when it only says that a page goes on."""
    line = re.sub(r"\d+", "#", line)
    return "" if re.search(r"\bcontinu", line, re.IGNORECASE) or re.fullmatch(
        r"\W*(?:(?:page|pagina|pag|p)\b\.?)?\W*#(?:\s*(?:/|of|din)\s*#)?\W*", line, re.IGNORECASE) else line


def _seen(page) -> Box:
    """What a viewer shows of the page. The library turns the page, but not this part of it."""
    turn = (page.rotation or 0) % 360
    if not turn:
        return page.cropbox
    x0, y0, x1, y1 = page.page_obj.cropbox  # As stored: from the lower left corner, before it is turned.
    left, low, right, high = page.page_obj.mediabox
    a, b, c, d, wide, tall = x0 - left, y0 - low, x1 - left, y1 - low, right - left, high - low
    box = {90: (b, a, d, c), 180: (wide - c, b, wide - a, d), 270: (tall - d, wide - c, tall - b, wide - a)}[turn]
    return box[0] + page.mediabox[0], box[1] + page.mediabox[1], box[2] + page.mediabox[0], box[3] + page.mediabox[1]


def _page(page, last: _Page, start: int = 0) -> _Page:
    """The page's blocks from top to bottom. start is the number of the first one in the file."""
    seen = _seen(page)
    letters = [(_turns(letter), letter) for letter in page.chars
               if seen[0] <= (letter["x0"] + letter["x1"]) / 2 <= seen[2]
               and seen[1] <= (letter["top"] + letter["bottom"]) / 2 <= seen[3]]
    text = "".join(letter["text"] for turns, letter in letters if turns is not None)
    if not text.strip() or not _readable(text):
        return _Page([], False, [])
    slanted = any(turns is None and letter["text"].strip() for turns, letter in letters)
    # Most of the text tells which way up the page is. Its lines turn with it.
    ways = Counter(turns for turns, letter in letters if turns is not None and letter["text"].strip())
    main = ways.most_common(1)[0][0]
    free = []
    for turns, letter in letters:
        if turns is not None:
            x0, top, x1, bottom = _turned(_SIDES(letter), main)
            x, y = letter["matrix"][4] + page.mediabox[0], letter["bottom"] + letter["y0"] - letter["matrix"][5]
            free.append(dict(letter, x0=x0, top=top, x1=x1, bottom=bottom, upright=True, turns=(turns - main) % 4,
                             size=bottom - top, middle=((x0 + x1) / 2, (top + bottom) / 2),
                             base=_turned((x, y, x, y), main)[1]))
    free = _once(free)
    drawn, filled = ([_turned(box, main) for box in kind] for kind in _strokes(page))
    struck, strikes = _struck(free, drawn)
    gone = [letter for letter in free if id(letter) in struck]
    free = [letter for letter in free if id(letter) not in struck]
    drawn = [box for i, box in enumerate(drawn) if i not in strikes]
    words = _lines(free)

    def within(letter: dict, box: Box) -> bool:
        return box[0] <= letter["middle"][0] <= box[2] and box[1] <= letter["middle"][1] <= box[3]

    def has_text(box: Box) -> bool:
        return any(letter["text"].strip() and within(letter, box) for letter in free)

    def of_table(box: Box) -> Iterator[dict]:
        """The letters in a table, with the rest of a text that runs out of its last column."""
        for string in _strings(free):
            begins = within(string[0], box)
            yield from (letter for letter in string if begins or within(letter, box))

    def like(grid: _Grid, parts: Iterable[_Part]) -> _Part | None:
        """The last of these tables with the same columns."""
        rows = _columns(grid)
        return next((part for part in reversed([*parts]) if any(_alike(row, part.columns) for row in rows)), None)
    found: list[tuple[_Grid, TableBlock, _Part | None]] = []  # With the table before that it can belong to.
    rows_alone: list[tuple[_Grid, tuple[Lines, Lines]]] = []

    def add_tables(strokes: list[Box], sure: bool) -> None:
        nonlocal free
        drawings = [(lines, grid) for lines in _parts(strokes) if (grid := _grid(*lines, has_text)) is not None]
        # A table inside a cell of another one comes first and keeps its text.
        for lines, grid in sorted(drawings, key=lambda drawing: drawing[1].size):
            if not has_text(grid.box):
                continue
            apart = any(_plain(line.text) not in last.words for line in words if line.bottom <= grid.ys[0] + _NEAR)
            part, titles = like(grid, last.parts), None
            if len(grid.ys) < 3 and (part is None or apart):
                rows_alone.append((grid, lines))  # A row of boxes. On the last page of a table it is a person.
                continue
            if part is None and not apart:
                titles = like(grid, last.alone)
            own, before = list(of_table(grid.box)), part.table if part else titles and replace(titles.table, titled=True)
            table = _table(*lines, grid, own, gone, before, apart)
            full = sum(sum(map(bool, row)) > 1 for row in table.rows)  # Rows with more than one text.
            if table.width > 1 and (part or len(table.rows) > 1 and (sure or full > 1)):
                if before and not table.titled and not apart and table.width == before.width:
                    if part and table.width == len(part.columns):
                        table = replace(table, goes_on=part.place)
                    elif titles and looks_titled((before.titles, *table.rows)) and not any(
                            text and text in column for text, column in zip(before.titles, zip(*table.rows))):
                        table = replace(table, above=before.titles)
                found.append((grid, table, None if apart else part))
                taken = set(map(id, own))
                free = [letter for letter in free if id(letter) not in taken]
    columns = [x for x, _, _ in _upright(drawn)]
    # A shaded row or cell ends on the lines of its table. A highlight does not.
    shaded = [box for box in filled if all(any(abs(x - line) <= _NEAR for line in columns) for x in (box[0], box[2]))]
    add_tables(drawn + [side for box in shaded for side in _sides(box)], sure=True)

    def outside(box: Box) -> bool:
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for (x0, top, x1, bottom) in (g.box for g, *_ in found))
    coloured = [box for box in filled if outside(box)]
    if coloured:  # Some tables have coloured cells and no lines.
        add_tables([*filter(outside, drawn), *(side for box in coloured for side in _sides(box))], sure=False)
    shown = [(grid.ys[0], table) for grid, table, _ in found] + [
        (line.top, TextBlock(line.text)) for line in _lines(free)]
    notes = [note for note, there in (
        ("Pictures are not shown.", any(i["width"] > 10 and i["height"] > 10 for i in page.images)),
        ("Slanted text, such as a watermark, is not shown.", slanted),
        ("Struck-through text is not shown.", any(letter["text"].strip() for letter in gone)),
        ("Some letters cannot be read. They show as codes, such as (cid:40).", "(cid:" in text)) if there]
    blocks, parts, alone = [block for _, block in sorted(shown, key=itemgetter(0))], [], []
    for grid, table, part in sorted(found, key=lambda item: item[0].ys[-1]):
        place = start + next(i for i, block in enumerate(blocks) if block is table)
        if part and table.goes_on is not None:
            parts.append(part._replace(place=place))
        elif part and not table.titled:
            parts.append(part)  # A part that cannot be joined is passed over.
        else:  # On a page with few rows, the name of a group can be as frequent as a person.
            columns = max(Counter(_columns(grid)).items(), key=lambda item: (item[1], len(item[0])))[0]
            parts.append(_Part(table, place, columns))
    if rows_alone:
        grid, lines = max(rows_alone, key=lambda item: item[0].ys[0])
        if not found or grid.ys[0] >= max(g.ys[-1] for g, *_ in found) - _NEAR:
            alone = [_Part(_table(*lines, grid, list(of_table(grid.box)), gone), 0, _columns(grid)[0])]
    return _Page(blocks, True, notes + _added(page), tuple(parts), tuple(alone),
                 frozenset({"", *(_plain(line.text) for line in words)}))


def _may_be_the_rest(first: tuple[str, ...], last: tuple[str, ...]) -> bool:
    """Whether the end of a page can have cut a row in two: a few texts that go on under other texts."""
    above = [last[c] for c, text in enumerate(first) if text]
    return 0 < 2 * len(above) <= sum(map(bool, last)) and all(text and not is_number(text) for text in above)


def read_pdf(path) -> tuple[tuple[TextBlock | TableBlock, ...], tuple[str, ...]]:
    """Every page with text, a "Page 2" line between pages, and what is left out."""
    blocks, notes, empty, cut, last = [], [], [], [], _Page([], False, [])
    try:
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > EXTRACTION_MAX_JOB_PAGES:
                raise PickError(f"This file has more than {EXTRACTION_MAX_JOB_PAGES} pages.")
            for number, page in enumerate(pdf.pages, 1):
                if number > 1:
                    blocks.append(TextBlock("", label=f"Page {number}"))
                last = _page(page, last, len(blocks))
                cut += [str(number) for block in last.blocks if isinstance(block, TableBlock)
                        and block.goes_on is not None and _may_be_the_rest(block.rows[0], blocks[block.goes_on].rows[-1])]
                blocks += last.blocks
                notes += last.notes
                if not last.readable:
                    empty.append(number)
                page.close()
            total = len(pdf.pages)
    except PickError:
        raise
    except Exception as error:
        # The library's own exception classes changed between versions; their names did not.
        if "Password" in repr(error):
            raise PickError("This file is protected with a password.") from None
        raise PickError("This PDF cannot be opened.") from None
    if len(empty) == total:
        raise PickError("There is no text here that can be selected. Scanned PDFs cannot be read.")
    if cut:
        where = f"pages {', '.join(cut[:-1])} and {cut[-1]}" if len(cut) > 1 else f"page {cut[0]}"
        notes.append(f"The first row on {where} may be the rest of the row before it.")
    return tuple(blocks), (*dict.fromkeys(notes), *(
        f"Page {n} has no text that can be selected, so it is not shown." for n in empty))
