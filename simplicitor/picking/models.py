"""What a file looks like on the pick screen: text and tables, in document order."""
from dataclasses import dataclass
from pathlib import Path

from editing.reading_view import Span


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
    """A table with equally long rows. titled: the first row holds the column titles."""
    rows: tuple[tuple[str, ...], ...]
    titled: bool = True

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def titles(self) -> tuple[str, ...]:
        return self.rows[0] if self.titled else ("",) * self.width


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


def rectangle(rows: list[list[str]]) -> tuple[tuple[str, ...], ...]:
    """Pad short rows, so a column index means the same thing on every row."""
    width = max(map(len, rows), default=0)
    return tuple(tuple(row) + ("",) * (width - len(row)) for row in rows)


def looks_titled(rows: tuple[tuple[str, ...], ...], is_number, emphasized: bool) -> bool:
    """Whether the first row names the columns.

    Yes when the file marks or bolds it, or when a word stands above a column of numbers. A
    first row with a number like those below it is data. Text above text counts from three
    columns on, because two columns are often a form with labels on the left.
    """
    if len(rows) < 2 or sum(bool(cell.strip()) for cell in rows[0]) < 2:
        return False
    if emphasized:
        return True
    numbers = False
    for column, title in enumerate(rows[0]):
        below = [row[column] for row in rows[1:] if row[column].strip()]
        mostly = bool(below) and sum(map(is_number, below)) >= 0.8 * len(below)
        if mostly and title.strip() and not is_number(title):
            return True
        numbers = numbers or is_number(title)
    return len(rows[0]) >= 3 and not numbers
