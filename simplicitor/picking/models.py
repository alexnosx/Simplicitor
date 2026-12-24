"""What a file looks like on the pick screen: text and tables, in document order."""
from dataclasses import dataclass, replace
from pathlib import Path
import re
from typing import Callable, Collection, Mapping, Sequence

from editing.reading_view import Span
from picking.values import is_number


# "- text", "\u2022 text", "2) text" or "a. text": how the points of a list begin.
_POINT = re.compile(r"\s*(?:[-\u2013\u2014]\s*[^\W\d]|[\u2022\u25aa\u25cf\u25e6\u00b7*]\s*\S|(?:\d{1,2}|[a-z])[.)]\s+\S)")


class PickError(ValueError):
    """A failure whose message is safe and plain enough to show."""


@dataclass(frozen=True)
class TextBlock:
    """One paragraph, or one line of a PDF. label names a part that is not body text."""
    text: str
    heading: int = 0
    bullet: bool = False
    spans: tuple[Span, ...] = ()
    label: str = ""


@dataclass(frozen=True)
class TableBlock:
    """A table with equally long rows.

    titled: the first rows hold the column titles, as many as heads says. wide lists the places
    that the cell on their left covers too.
    """
    rows: tuple[tuple[str, ...], ...]
    titled: bool = True
    heads: int = 1
    wide: frozenset[tuple[int, int]] = frozenset()

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def title_rows(self) -> int:
        return self.heads if self.titled else 0

    @property
    def titles(self) -> tuple[str, ...]:
        """For each column the title nearest to its values: "1", not "Days" that stands over it."""
        above = self.rows[:self.title_rows][::-1]
        return tuple(next((row[c] for row in above if row[c].strip()), "") for c in range(self.width))

    def span(self, row: int, column: int) -> tuple[int, int]:
        """The first and the last column of the cell at this place."""
        first = last = column
        while (row, first) in self.wide:
            first -= 1
        while (row, last + 1) in self.wide:
            last += 1
        return first, last


@dataclass(frozen=True)
class PickDocument:
    """One file, read once. separators are its thousands and decimal signs."""
    path: Path
    blocks: tuple[TextBlock | TableBlock, ...]
    separators: tuple[str, str]
    notes: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.path.name


# 168 with a raised mark 1 must not read 1681.
RAISED, LOWERED = (str.maketrans("0123456789", signs) for signs in (
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079", "".join(chr(0x2080 + i) for i in range(10))))


def is_point(line: str) -> bool:
    """Whether a line begins like a point of a list."""
    return _POINT.match(line) is not None


def join_lines(lines: Sequence[str], points: Sequence[bool]) -> str:
    """One text from its lines. A wrapped line goes on after a space. The points of a list keep
    their own lines, and so do numbers under each other: 5 and 150,00 are not 5150. One point
    alone is no list: "Monday" and "- Friday" are one line."""
    text, last, several = "", "", sum(points) > 1
    for line, point in zip(lines, points):
        if line := line.strip():
            own = several and point or is_number(last) and is_number(line)
            text, last = text + (("\n" if own else " ") if text else "") + line, line
    return text


def make_table(cells: Sequence[Sequence], texts: Mapping, is_bold: Callable, marked: int = 0,
               thin_rows: Collection[int] = (), thin_columns: Collection[int] = ()) -> TableBlock:
    """A table from the cell that covers each place; None stands where a row has no cell.

    A cell that reaches down is repeated on each row, so that every row is complete. A cell that
    reaches across keeps its text in its first column. texts and is_bold are asked by cell.
    marked is how many rows the file itself calls titles.
    """
    width = max(map(len, cells))
    cells = _without_thin([[*row, *[None] * (width - len(row))] for row in cells], texts, thin_columns)
    if thin_rows:
        cells = _turn(_without_thin(_turn(cells), texts, thin_rows))
    wide = frozenset((r, c) for r, row in enumerate(cells) for c in range(1, len(row))
                     if row[c] is not None and row[c] == row[c - 1])
    rows = tuple(tuple("" if (r, c) in wide else texts.get(cell, "") for c, cell in enumerate(row))
                 for r, row in enumerate(cells))

    table = TableBlock(rows, False, 1, wide)

    def bold(row: int) -> bool:
        marks = [is_bold(cell) for cell in dict.fromkeys(cells[row]) if texts.get(cell)]
        return bool(marks) and all(marks)

    def stands_over(row: int) -> bool:
        """Whether each text covers several cells of the next row, as the name of a table does."""
        spans = [table.span(row, c) for c, text in enumerate(rows[row]) if text]
        return bool(spans) and not any(text.rstrip().endswith(":") for text in rows[row]) and all(
            len({*cells[row + 1][first:last + 1]} - {None}) > 1 for first, last in spans)
    marked = marked if marked < len(rows) else 0
    over = 0
    while over < len(rows) - 1 and stands_over(over):
        over += 1
    found = []
    for start in dict.fromkeys((over, 0)):
        end = start + 1
        while end < len(rows) and any(cell is not None and cell == above
                                      for cell, above in zip(cells[end], cells[end - 1])):
            end += 1  # A title that reaches down takes its whole row along.
        end = max(end, marked)
        if end >= len(rows):
            continue
        # Beside a title that reaches down, the others reach down or across too.
        merged = end - start > 1 and all(
            not text or not rows[start + 1][c] or cells[start][c] == cells[start + 1][c] or (start, c + 1) in wide
            for c, text in enumerate(rows[start]))
        proven = merged or marked > 0 or all(map(bold, range(start, end))) and not bold(end)
        if end - start > 1 and not proven:  # A group of rows, not a title.
            found.append(replace(table, heads=start + 1))
            continue
        titles = replace(table, titled=True, heads=end)
        found.append(replace(titles, titled=looks_titled((titles.titles, *rows[end:]), proven)))
    return next((option for option in found if option.titled), found[0] if found else table)


def _turn(cells: list[list]) -> list[list]:
    return [list(row) for row in zip(*cells)]


def _without_thin(cells: list[list], texts: Mapping, thin: Collection[int]) -> list[list]:
    """Drop columns too thin to hold text, unless a text stands only there.

    A border moved by a hair in one row makes such a column, and would split the values below.
    """
    for column in sorted((column for column in thin if column < len(cells[0])), reverse=True):
        only = {row[column] for row in cells if row[column] not in (row[:column] + row[column + 1:])}
        if len(cells[0]) > 1 and not any(texts.get(cell) for cell in only):
            cells = [row[:column] + row[column + 1:] for row in cells]
    return cells


def looks_titled(rows: tuple[tuple[str, ...], ...], emphasized: bool) -> bool:
    """Whether the first row names the columns.

    Yes when the file marks or bolds it, or when a word stands above a column of numbers. A
    first row with a number like those below it is data, and so is one with labels such as
    "Name:". Text above text counts from three columns on, because two columns are often a
    form with labels on the left.
    """
    if len(rows) < 2 or sum(bool(cell.strip()) for cell in rows[0]) < 2:
        return False
    if emphasized:
        return True
    numbers, labels = False, any(title.rstrip().endswith(":") for title in rows[0])
    for column, title in enumerate(rows[0]):
        below = [row[column] for row in rows[1:] if row[column].strip()]
        mostly = bool(below) and sum(map(is_number, below)) >= 0.8 * len(below)
        if mostly and title.strip() and not is_number(title) and (not labels or title.rstrip().endswith(":")):
            return True
        numbers = numbers or is_number(title)
    return len(rows[0]) >= 3 and not numbers and not labels
