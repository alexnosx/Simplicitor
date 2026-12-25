"""The picked sheets as a new Excel file: written beside the target, read back, then put in place."""
from datetime import date, datetime
from decimal import Decimal
import logging
from math import ceil
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable, Sequence

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.config.defaults import APP_FONT_FAMILY, FONT_SIZE_BODY_PT, PRIMARY_ACCENT_COLOR, WHITE
from app.utils.file_utils import same_path
from picking.models import PickError
from picking.session import Sheet
from picking.values import Value

logger = logging.getLogger(__name__)
_FAILED = "The file could not be saved. If it is open in Excel, close it and try again."
_MAX_TEXT, _MAX_ROWS, _MAX_COLUMNS, _MAX_NAME = 32767, 1048576, 16384, 31
_WIDE, _WIDEST, _TALLEST = 60, 100, 22  # Column widths in digits, and the lines in Excel's tallest row.


def column_name(sheet: Sheet, column: int) -> str:
    return sheet.columns[column].name.strip() or f"Column {column + 1}"


def _sheet_name(wanted: str, used: set[str]) -> str:
    """Excel allows 31 characters, no []:*?/\\ and no name twice."""
    clean = " ".join(re.sub(r"[\[\]:*?/\\]", " ", ILLEGAL_CHARACTERS_RE.sub("", wanted)).split()).strip("'") or "Sheet"
    name, number = clean[:_MAX_NAME].rstrip(" '"), 2  # Excel refuses an apostrophe at the end.
    while name.casefold() in used:
        ending = f" ({number})"
        name, number = clean[:_MAX_NAME - len(ending)].rstrip() + ending, number + 1
    used.add(name.casefold())
    return name


def _format(value: Value) -> str:
    places = len(value.shown.rstrip("%").replace(",", ".").partition(".")[2])
    decimals = "0." + "0" * places if places else "0"
    if value.kind == "date":
        return "dd.mm.yyyy" if "." in value.shown else "yyyy-mm-dd"
    return {"number": decimals, "percent": decimals + "%"}.get(value.kind, "General")


def _room(line: str) -> float:
    """The width of a line in Excel's unit, one digit; measured in Excel with the app's font."""
    return sum(1.9 if c in "MWmw@%" else 1.15 if c.isupper() or c.isdigit() else 1 for c in line)


def _width(title: str, texts: Iterable[str]) -> float:
    """Room for the longest line, within reason: a longer one goes on below, in its own cell."""
    rooms = [[_room(line) for line in text.splitlines()] for text in texts]
    longest = max((room for lines in rooms for room in lines), default=0)
    too_tall = any(sum(ceil(room / _WIDE) for room in lines) > _TALLEST for lines in rooms)
    return min(_WIDEST if too_tall else _WIDE, max(10, longest + 2, _room(title) + 5))


def _put(worksheet, row: int, column: int, data, number_format: str = "General") -> None:
    if isinstance(data, str):
        data = ILLEGAL_CHARACTERS_RE.sub("", data)
        if len(data.encode("utf-16-le")) // 2 > _MAX_TEXT:
            raise PickError("One of the texts is too long for an Excel cell. Select a shorter part.")
    cell = worksheet.cell(row, column, float(data) if isinstance(data, Decimal) else data)
    if isinstance(data, str):
        cell.data_type = "s"  # Text that starts with = must never become a formula.
    cell.number_format = number_format
    cell.font = Font(name=APP_FONT_FAMILY, size=FONT_SIZE_BODY_PT)
    # Without wrapping, a long text runs over the empty cells beside it.
    cell.alignment = Alignment(vertical="top", wrap_text=isinstance(data, str))


def _fill(worksheet, sheet: Sheet) -> None:
    if len(sheet.rows) + 1 > _MAX_ROWS or len(sheet.columns) > _MAX_COLUMNS:
        raise PickError("This table is too large for one Excel sheet.")
    for c in range(len(sheet.columns)):
        _put(worksheet, 1, c + 1, column_name(sheet, c))
        title = worksheet.cell(1, c + 1)
        title.fill = PatternFill("solid", fgColor=PRIMARY_ACCENT_COLOR.lstrip("#"))
        title.font = Font(name=APP_FONT_FAMILY, size=FONT_SIZE_BODY_PT, bold=True, color=WHITE.lstrip("#"))
        worksheet.column_dimensions[get_column_letter(c + 1)].width = _width(
            title.value, (row.cells[c].value.shown for row in sheet.rows if c < len(row.cells) and row.cells[c]))
    for r, row in enumerate(sheet.rows, 2):
        for c, cell in enumerate(row.cells, 1):
            if cell is not None:
                _put(worksheet, r, c, cell.value.data, _format(cell.value))
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions


def _matches(book: Workbook, stream) -> bool:
    """Whether the file on disk holds every value with its type and format."""
    saved = load_workbook(stream)
    try:
        for expected in book:
            actual = saved[expected.title]
            if (actual.max_row, actual.max_column) != (expected.max_row, expected.max_column):
                return False
            for wanted_row, found_row in zip(expected.iter_rows(), actual.iter_rows()):
                for wanted, found in zip(wanted_row, found_row):
                    value = wanted.value
                    if isinstance(value, date) and not isinstance(value, datetime):
                        value = datetime(value.year, value.month, value.day)
                    if found.value != value or found.number_format != wanted.number_format or (
                            value is not None and found.data_type != wanted.data_type):
                        return False
        return True
    finally:
        saved.close()


def write_workbook(sheets: Sequence[Sheet], destination: Path, sources: Sequence[Path]) -> Path:
    """Write every sheet that holds something. Raises PickError; a failure changes no file."""
    destination = Path(destination)
    filled = [sheet for sheet in sheets if sheet.columns and sheet.rows]
    if not filled:
        raise PickError("There is nothing to save yet.")
    if destination.suffix.lower() != ".xlsx":
        raise PickError("Save the table as an Excel file (.xlsx).")
    if any(same_path(destination, source) for source in sources):
        raise PickError("This is one of your documents. Choose another name.")
    book, used, temporary = Workbook(), set(), None
    book.remove(book.active)
    try:
        for sheet in filled:
            _fill(book.create_sheet(_sheet_name(sheet.name, used)), sheet)
        descriptor, name = tempfile.mkstemp(prefix=".simplicitor-", suffix=".tmp", dir=destination.parent)
        os.close(descriptor)
        temporary = Path(name)
        book.save(temporary)
        with temporary.open("rb") as stream:
            if not _matches(book, stream):
                raise OSError("read-back mismatch")
        os.replace(temporary, destination)
        temporary = None
    except OSError as error:
        logger.warning("Saving a table failed: %s", type(error).__name__)
        raise PickError(_FAILED) from None
    finally:
        book.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
