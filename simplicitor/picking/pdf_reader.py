"""A PDF with selectable text as lines and ruled tables, page by page. The file is only read.

The library gives the letters and the lines of a page. The tables are put together here: its own
search leaves out rows without a word when two lines differ by a rounding error. Here every
letter inside a table belongs to one of its cells.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import pairwise
from operator import itemgetter
import re
from typing import Callable, Iterable, Iterator, NamedTuple

import pdfplumber
from pdfplumber.utils import cluster_list, cluster_objects, extract_words

from app.config.defaults import EXTRACTION_MAX_JOB_PAGES
from picking.models import RAISED, PickError, TableBlock, TextBlock, is_point, join_lines, make_table
from picking.values import is_number

Box = tuple[float, float, float, float]  # x0, top, x1, bottom, in points
Lines = dict[float, list[tuple[float, float]]]  # Where a line stands: from where to where it runs.
_SIDES = itemgetter("x0", "top", "x1", "bottom")
_NEAR = 3  # Lines this close are one line, and pieces of a line this close are joined.
_THIN = 7  # A row or column thinner than this has no room for text.
_GAP = 0.2  # Of the letter size: a wider gap parts two words, also in a file without spaces.
_WIDE, _WIDE_IN_NUMBERS = 1.2, 0.5  # A gap this wide parts two columns: 5 and 150,00 are not 5150.
_MOST_PLACES, _MOST_CROSSINGS = 20_000, 400_000  # Above these it is a drawing, not a table.
# A font without a letter table comes out as "(cid:12)": selectable, but not readable.
_CODES = re.compile(r"\(cid:\d+\)")


def _readable(text: str) -> bool:
    codes = len(_CODES.findall(text))
    return codes <= 0.3 * max(1, len(_CODES.sub("", text).replace(" ", "")) + codes)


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


def _once(letters: Iterable[dict]) -> Iterator[dict]:
    """Letters without a second print at the same place: some programs make bold that way."""
    seen = defaultdict(list)
    for letter in letters:
        x, y, reach = letter["x0"], letter["top"], 0.1 * max(1, letter["size"])
        name, unit = (letter["text"], round(letter["size"], 1)), 2 * reach
        near = {(name, (x + dx) // unit, (y + dy) // unit) for dx in (-reach, reach) for dy in (-reach, reach)}
        if any(abs(x - a) <= reach and abs(y - b) <= reach for place in near for a, b in seen.get(place, ())):
            continue
        seen[name, x // unit, y // unit].append((x, y))
        yield letter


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


def _lines(letters: list[dict]) -> list[tuple[float, str]]:
    """Letters written in any direction as lines of text, each with its top on the page."""
    found, ways = [], defaultdict(list)
    for letter in letters:
        ways[letter["turns"]].append(letter)
    for turns, own in sorted(ways.items()):
        top = min(letter["top"] for letter in own)
        if turns:
            boxes = [_turned(_SIDES(letter), turns) for letter in own]
            own = [dict(letter, x0=a, top=b, x1=c, bottom=d, size=d - b)
                   for letter, (a, b, c, d) in zip(own, boxes)]
        for line in cluster_objects(extract_words(_raised(own), x_tolerance_ratio=_GAP), itemgetter("top"), _NEAR):
            found.append((top if turns else line[0]["top"], _spaced(line)))
    return found


# Lines and tables

def _strokes(page) -> Iterator[Box]:
    """Every straight piece of a line, a box or a shape."""
    for line in page.lines:
        yield _SIDES(line)
    for box in page.rects:
        x0, top, x1, bottom = _SIDES(box)
        yield from ((x0, top, x1, top), (x0, bottom, x1, bottom), (x0, top, x0, bottom), (x1, top, x1, bottom))
    for shape in page.curves:
        for (xa, ya), (xb, yb) in pairwise(shape["pts"]):
            yield min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)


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


def _parts(strokes: Iterable[Box]) -> Iterator[tuple[Lines, Lines]]:
    """The upright and the level lines of each drawing on the page whose lines touch."""
    strokes = list(strokes)
    upright = _runs((a, top, bottom) for a, top, b, bottom in strokes if b - a <= 1 and bottom - top > b - a)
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
    if width < 2 or height < 2 or width * height > _MOST_PLACES:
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


def _fill(grid: _Grid, letters: list[dict]) -> dict[int, list[dict]]:
    """Give every letter to the cell it stands in."""
    inside = defaultdict(list)
    for letter in letters:
        x, y = letter["middle"]
        row, column = (bisect_right(lines, at, 1, len(lines) - 1) - 1 for lines, at in ((grid.ys, y), (grid.xs, x)))
        inside[grid.cells[row][column]].append(letter)
    return inside


def _unruled(grid: _Grid, lines: dict[int, list[tuple[float, str]]]) -> list[float]:
    """Heights between rows that have no line between them, as in most invoices.

    Two columns with a number on each of three lines at the same heights are rows. Fewer lines
    can be one cell with two numbers in it.
    """
    heights = []
    for r, row in enumerate(grid.cells):
        around = {cell for other in (grid.cells[r - 1:r] + grid.cells[r + 1:r + 2]) for cell in other}
        numbers = [lines[cell] for cell in dict.fromkeys(row) if len(lines.get(cell, ())) > 1
                   and all(is_number(text) for _, text in lines[cell])]
        rows = cluster_list([top for column in numbers for top, _ in column], _NEAR)
        if around.isdisjoint(row) and sum(len(row) > 1 for row in rows) > 2:
            heights += [min(row) - 1 for row in rows[1:]]
    return heights


def _table(upright: Lines, level: Lines, grid: _Grid, letters: list[dict]) -> TableBlock:
    inside = _fill(grid, letters)
    lines = {cell: _lines(own) for cell, own in inside.items()}
    heights = _unruled(grid, lines)
    if heights:
        for height in heights:
            level[height].append((grid.xs[0], grid.xs[-1]))
        grid = _grid(upright, level, lambda side: False) or grid
        inside = _fill(grid, letters)
        lines = {cell: _lines(own) for cell, own in inside.items()}

    def bold(cell: int) -> bool:
        return all("bold" in letter["fontname"].lower() for letter in inside[cell] if letter["text"].strip())
    texts = {cell: [text for _, text in own] for cell, own in lines.items()}
    return make_table(grid.cells, {cell: join_lines(own, list(map(is_point, own))) for cell, own in texts.items()},
                      bold,
                      thin_rows=[i for i, (a, b) in enumerate(pairwise(grid.ys)) if b - a < _THIN],
                      thin_columns=[i for i, (a, b) in enumerate(pairwise(grid.xs)) if b - a < _THIN])


# Pages

def _has_fields(page) -> bool:
    """Whether the page has form fields. Their contents are kept apart from the page."""
    try:
        kinds = [(str(a["data"].get("Subtype")), str(a["data"].get("FT"))) for a in page.annots]
    except Exception:  # A damaged field must not keep the page from opening.
        return False
    return any("Widget" in kind and "Sig" not in field for kind, field in kinds)


def _page(page) -> tuple[list[TextBlock | TableBlock], bool, list[str]]:
    """The page's blocks from top to bottom, whether it had readable text, and what is not shown."""
    letters = [(_turns(letter), letter) for letter in _once(page.chars)]
    text = "".join(letter["text"] for turns, letter in letters if turns is not None)
    if not text.strip() or not _readable(text):
        return [], False, []
    slanted = any(turns is None and letter["text"].strip() for turns, letter in letters)
    # Most of the text tells which way up the page is. Its lines turn with it.
    ways = Counter(turns for turns, letter in letters if turns is not None and letter["text"].strip())
    main = ways.most_common(1)[0][0]
    free = []
    for turns, letter in letters:
        if turns is not None:
            x0, top, x1, bottom = _turned(_SIDES(letter), main)
            free.append(dict(letter, x0=x0, top=top, x1=x1, bottom=bottom, upright=True, turns=(turns - main) % 4,
                             size=bottom - top, middle=((x0 + x1) / 2, (top + bottom) / 2)))

    def within(box: Box) -> list[dict]:
        x0, top, x1, bottom = box
        return [n for n in free if x0 <= n["middle"][0] <= x1 and top <= n["middle"][1] <= bottom]

    def has_text(box: Box) -> bool:
        return any(letter["text"].strip() for letter in within(box))
    found = []
    drawn = [(part, _grid(*part, has_text)) for part in _parts(_turned(s, main) for s in _strokes(page))]
    # A table inside a cell of another one comes first and keeps its text.
    for part, grid in sorted((d for d in drawn if d[1] is not None), key=lambda d: d[1].size):
        if not has_text(grid.box):
            continue
        own = within(grid.box)
        table = _table(*part, grid, own)
        if len(table.rows) > 1 and table.width > 1:
            found.append((grid.ys[0], table))
            taken = set(map(id, own))
            free = [letter for letter in free if id(letter) not in taken]
    found += [(top, TextBlock(line)) for top, line in _lines(free)]
    notes = [note for note, there in (
        ("Pictures are not shown.", any(i["width"] > 10 and i["height"] > 10 for i in page.images)),
        ("What is filled in the form fields is not shown.", _has_fields(page)),
        ("Slanted text, such as a watermark, is not shown.", slanted)) if there]
    return [block for _, block in sorted(found, key=itemgetter(0))], True, notes


def read_pdf(path) -> tuple[tuple[TextBlock | TableBlock, ...], tuple[str, ...]]:
    """Every page with text, a "Page 2" line between pages, and what is left out."""
    blocks, notes, empty = [], [], []
    try:
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > EXTRACTION_MAX_JOB_PAGES:
                raise PickError(f"This file has more than {EXTRACTION_MAX_JOB_PAGES} pages.")
            for number, page in enumerate(pdf.pages, 1):
                shown, readable, left_out = _page(page)
                if number > 1:
                    blocks.append(TextBlock("", label=f"Page {number}"))
                blocks += shown
                notes += left_out
                if not readable:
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
    return tuple(blocks), (*dict.fromkeys(notes), *(
        f"Page {n} has no text that can be selected, so it is not shown." for n in empty))
