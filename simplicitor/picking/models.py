"""What a file looks like on the pick screen: text and tables, in document order."""
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
import re
from typing import Callable, Collection, Mapping, Sequence

from editing.reading_view import Span
from picking.values import is_number


# "- text", "\u2022 text", "2) text" or "a. text": how the points of a list begin.
_POINT = re.compile(r"\s*(?:[-\u2013\u2014]\s*[^\W\d]|[\u2022\u25aa\u25cf\u25e6\u00b7*]\s*\S"
                    r"|(?:\d{1,2}|[a-z])[.)]\s+\S)")
# "Ana-" at the end of a line and "Maria" are one name. "pre-" before "și postnatal" is a word of its own.
_BROKEN = re.compile(r"\w-\n(?!(?:și|şi|si|sau|ori|and|or)\b)\w", re.IGNORECASE)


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
    that the cell on their left covers too. goes_on is the block of the table on the page before
    that goes on here, with the same columns. above holds the titles when they stand alone at the
    end of the page before.
    """
    rows: tuple[tuple[str, ...], ...]
    titled: bool = True
    heads: int = 1
    wide: frozenset[tuple[int, int]] = frozenset()
    goes_on: int | None = None
    above: tuple[str, ...] = ()

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def title_rows(self) -> int:
        return self.heads if self.titled else 0

    @property
    def can_flip(self) -> bool:
        """Whether rows are left when its first ones hold titles."""
        return len(self.rows) > self.heads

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

    def beginning(self, block: int) -> int:
        """The block where this table begins: on an earlier page, or here when it has titles of its own."""
        table = self.blocks[block]
        return block if table.titled or table.goes_on is None else self.beginning(table.goes_on)

    def titles(self, block: int) -> tuple[str, ...]:
        """The titles of a table's columns, also when they stand on an earlier page."""
        first = self.blocks[self.beginning(block)]
        return first.above if first.above and not first.titled else first.titles


# 168 with a raised mark 1 must not read 1681.
RAISED, LOWERED = (str.maketrans("0123456789", signs) for signs in (
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079", "".join(chr(0x2080 + i) for i in range(10))))


def is_point(line: str) -> bool:
    """Whether a line begins like a point of a list."""
    return _POINT.match(line) is not None


def join_lines(lines: Sequence[str], points: Sequence[bool]) -> str:
    """One text from its lines. A wrapped line goes on after a space, or at once after a hyphen.
    The points of a list keep their own lines, and so do numbers under each other: 5 and 150,00
    are not 5150. One point alone is no list: "Monday" and "- Friday" are one line."""
    text, last, several = "", "", sum(points) > 1
    for line, point in zip(lines, points):
        if line := line.strip():
            own = several and point or is_number(last) and is_number(line)
            if text.endswith("\u00ad"):  # A hyphen that only stands there because the line ends.
                text = text[:-1]
            elif text:
                text += "\n" if own else "" if _BROKEN.match(f"{last[-2:]}\n{line}") else " "
            text, last = text + line, line
    return text


def same_titles(titles: Sequence[str], others: Sequence[str]) -> bool:
    """Whether two tables have the same titles; spaces, line breaks and capitals do not count."""
    return len(titles) == len(others) and all(
        "".join(a.split()).casefold() == "".join(b.split()).casefold() for a, b in zip(titles, others))


def make_table(cells: Sequence[Sequence], texts: Mapping, is_bold: Callable, marked: int = 0,
               thin_rows: Collection[int] = (), thin_columns: Collection[int] = (),
               before: TableBlock | None = None, apart: bool = False) -> TableBlock:
    """A table from the cell that covers each place; None stands where a row has no cell.

    A cell that reaches down is repeated on each row, so that every row is complete. A cell that
    reaches across keeps its text in its first column. texts and is_bold are asked by cell.
    marked is how many rows the file itself calls titles. before is the table with the same columns
    on the page before. Its titles are the titles here too, unless another table begins. With
    apart, new text stands between the two.
    """
    width = max(map(len, cells))
    cells = _without_needless([[*row, *[None] * (width - len(row))] for row in cells], texts, thin_columns)
    if thin_rows:
        cells = _turn(_without_thin(_turn(cells), texts, thin_rows))
    wide = frozenset((r, c) for r, row in enumerate(cells) for c in range(1, len(row))
                     if row[c] is not None and row[c] == row[c - 1])
    rows = tuple(tuple("" if (r, c) in wide else texts.get(cell, "") for c, cell in enumerate(row))
                 for r, row in enumerate(cells))
    table = TableBlock(rows, False, 1, wide)
    for start in range(before.title_rows if before is not None else 0):  # All of its title rows, or the last ones.
        again = before.rows[start:before.title_rows]
        if len(again) < len(rows) and all(map(same_titles, rows, again)):
            return replace(table, titled=True, heads=len(again))

    def bold(row: int) -> bool:
        marks = [is_bold(cell) for cell in dict.fromkeys(cells[row]) if texts.get(cell)]
        return bool(marks) and all(marks)

    def has_label(row: int) -> bool:
        return any(text.rstrip().endswith(":") for text in rows[row])

    def is_above(row: int) -> bool:
        """Whether each text covers several cells of the next row, as the name of a table does, or
        the row only tells about the table."""
        spans = [table.span(row, c) for c, text in enumerate(rows[row]) if text]
        return _informs(rows[row]) or bool(spans) and not has_label(row) and all(
            len({*cells[row + 1][first:last + 1]} - {None}) > 1 for first, last in spans)

    def names_columns(row: int) -> bool:
        """Whether a row can be the titles: its words stand nowhere below it, and its numbers are days or years."""
        return _counts_on([text for text in rows[row] if is_number(text)]) and not any(
            text and text == other[c] and not is_number(text) for other in rows[row + 1:] for c, text in enumerate(rows[row]))
    marked, last = marked if marked < len(rows) else 0, min(4, len(rows) - 1)
    # Rows such as the name of the table or "Month: September" can stand above the titles.
    over = next((r for r in range(last) if not is_above(r)), last)
    labels = next((r for r in range(over, last) if not (is_above(r) or has_label(r))), last)
    # Below other rows, the first bold row with a text in every column. A total or a person can be bold as well.
    strong = next((r for r in range(last) if all(rows[r])), None)
    if strong is None or not bold(strong) or bold(strong + 1) or not names_columns(strong) or any(
            bold(r) and sum(map(bool, rows[r])) > 1 and not (is_above(r) or has_label(r)) for r in range(strong)):
        strong = over
    found = []
    for start in dict.fromkeys((strong, over, labels, 0)):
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
        proven = merged or marked > 0 or all(map(bold, range(start, end))) and (
            not bold(end) or names_columns(end - 1) and not names_columns(end))
        if end - start > 1 and not proven:  # A group of rows, not a title.
            found.append(replace(table, heads=start + 1))
            continue
        titles = replace(table, titled=True, heads=end)
        if before is None:
            titled = proven or looks_titled((titles.titles, *rows[end:]), start in (over, 0))
        else:
            titled = same_titles(titles.titles, before.titles) or _begins_anew(titles.titles, rows[end:], before, proven, apart)
        found.append(replace(titles, titled=titled and sum(map(bool, titles.titles)) > 1))
    return next((option for option in found if option.titled), found[0] if found else table)


def _counts_on(numbers: Sequence[str]) -> bool:
    """Whether numbers can be titles: days that count on, 1 2 3, or years. Amounts and hours are data."""
    whole = [text.strip() for text in numbers]
    return all(text.isdigit() for text in whole) and all(int(b) == int(a) + 1 for a, b in pairwise(whole)) and (
        len(whole) != 1 or 1990 <= int(whole[0]) <= 2100)


def _begins_anew(titles: Sequence[str], below: Sequence[tuple[str, ...]], before: TableBlock, proven: bool, apart: bool) -> bool:
    """Whether the first rows of a page hold the titles of another table with the same columns.

    Costs must not land under income. But a person, a total or the name of a group at the top of a
    page is no title: their words stand among the values too, or in other places than the titles
    before, or their numbers are amounts, or they read like the names below them.
    """
    titles, theirs = [text.strip() for text in titles], [text.strip() for text in before.titles]
    if len(titles) != len(theirs):
        return False
    columns = [[row[c].strip() for row in (*below, *before.rows[before.title_rows:]) if row[c].strip()] for c in range(len(titles))]
    numbers = {c: text for c, text in enumerate(titles) if is_number(text)}
    in_places = all(titles) if not any(theirs) else all(
        (bool(mine), is_number(mine)) == (bool(other), is_number(other)) for mine, other in zip(titles, theirs))
    days = [*numbers.values()]
    are_days = all(text == theirs[c] for c, text in numbers.items()) or _counts_on(days) and (len(days) > 2 or int(days[0]) >= 1990)
    if not in_places or not are_days or any(text in columns[c] for c, text in enumerate(titles) if text and c not in numbers):
        return False
    if proven:
        return True

    def like_a_name(text: str) -> bool:
        return " " in text and all(word[0].isupper() for word in text.split())
    if len(titles) < 3 or any(like_a_name(text) and 2 * sum(map(like_a_name, own)) > len(own) for text, own in zip(titles, columns)):
        return False
    counted = [c for c, own in enumerate(columns) if 2 * sum(map(is_number, own)) > len(own)]
    if not counted:  # Words over words: where jobs or towns repeat, a word that is none of them can be a title.
        return apart and any(len(own) > 3 and 2 * len(set(own)) <= len(own) for own in columns)
    words = [titles[c] for c in counted if titles[c] and c not in numbers]
    return all(word[0].isupper() and not (word.isupper() and len(word) < 4) for word in words)


def _informs(row: Sequence[str]) -> bool:
    """Whether a row only tells about the table, such as "Month: September". Titles do not read like that."""
    texts = [text for text in row if text.strip()]
    return bool(texts) and all(re.search(r"\w ?:\s+\S", text) for text in texts)


def _turn(cells: list[list]) -> list[list]:
    return [list(row) for row in zip(*cells)]


def _without_thin(cells: list[list], texts: Mapping, thin: Collection[int], needless: bool = False) -> list[list]:
    """Drop columns too thin to hold text, unless a text stands only there. With needless, drop
    every column in which no cell stands alone."""
    for column in range(len(cells[0]) - 1, -1, -1):
        if len(cells[0]) == 1:
            break
        alone = {row[column] for row in cells if row[column] is not None and row[column] not in (
            row[column - 1] if column else None, row[column + 1] if column + 1 < len(row) else None)}
        if needless and not alone or column in thin and not any(map(texts.get, alone)):
            cells = [row[:column] + row[column + 1:] for row in cells]
    return cells


def _without_needless(cells: list[list], texts: Mapping, thin: Collection[int]) -> list[list]:
    """The columns that the rows need. A border moved by hand in one row makes a column in which
    no cell stands alone, and it would split the values below."""
    return _without_thin(cells, texts, thin, needless=True)


def looks_titled(rows: tuple[tuple[str, ...], ...], words_count: bool = True) -> bool:
    """Whether the first row names the columns, when nothing in the file says so.

    Yes when a word stands above a column of numbers, unless it is a code such as CO that also
    stands among the numbers, or when years stand above amounts. A first row with a number like
    those below it is data, and so is one that counts on, 13 above 14, or has labels such as
    "Name:". With words_count, text above text counts from three columns on; two columns are often
    a form with labels on the left.
    """
    first = [title.strip() for title in rows[0]]
    if len(rows) < 2 or sum(map(bool, first)) < 2 or _informs(first):
        return False
    if first[0].isdigit() and rows[1][0].strip() == str(int(first[0]) + 1):
        return False
    columns = [[row[c].strip() for row in rows[1:] if row[c].strip()] for c in range(len(first))]
    counted = [bool(below) and sum(map(is_number, below)) >= 0.8 * len(below) for below in columns]
    codes = {text for below, numbers in zip(columns, counted) if numbers for text in below if not is_number(text)}
    labels = [title.endswith(":") for title in first if title]
    if any(labels) and not all(labels):
        return False  # "Name:" and its value.
    if any(numbers and title and title not in codes and not is_number(title) for title, numbers in zip(first, counted)):
        return True
    years = [title for title in first if is_number(title)]
    if len(years) > 1 and years[0] != first[0] and _counts_on(years) and 1990 <= int(years[0]) <= 2100:
        return True
    return words_count and len(first) >= 3 and not any(labels) and not any(
        is_number(title) or title in codes for title in first)
