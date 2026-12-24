"""What has been picked so far: the sheets, the cell the next pick lands in, and undo.

Two rules keep the table honest. Looking at a value never changes where the next pick lands,
and opening a file always continues that file's own row, the one last worked on.
"""
from dataclasses import dataclass, field, replace
import re
from typing import Iterable, Sequence

from app.config.defaults import PICK_COLORS
from picking.models import PickDocument, TableBlock, TextBlock, is_point, join_lines, same_titles
from picking.values import MONEY, Value, is_number, read_value

_UNDO_STEPS = 50


@dataclass(frozen=True)
class Source:
    """Where a value stands. Words end in last_block when they run over several paragraphs."""
    document: int
    block: int
    start: int = 0
    end: int = 0
    last_block: int = -1
    row: int = -1
    column: int = -1


@dataclass(frozen=True)
class Cell:
    text: str
    value: Value
    source: Source


@dataclass
class Column:
    name: str
    color: int


@dataclass
class Row:
    """place is the document, block and table row it was taken from, for a table sheet.

    Else worked counts up with each pick: the row with the highest number got the last one.
    """
    document: int
    cells: list[Cell | None] = field(default_factory=list)
    place: tuple[int, int, int] | None = None
    worked: int = 0


@dataclass
class Sheet:
    """kind: empty, table (rows of a document table) or facts (one row per file).

    For a table, taken lists the document column behind each sheet column, and parts the
    document, block, first and last row of every table that gave rows.
    """
    name: str
    kind: str = "empty"
    columns: list[Column] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    titles: tuple[str, ...] = ()
    taken: list[int] = field(default_factory=list)
    parts: list[tuple[int, int, int, int]] = field(default_factory=list)

    def copy(self) -> "Sheet":
        return replace(self, columns=[replace(c) for c in self.columns],
                       rows=[Row(r.document, list(r.cells), r.place, r.worked) for r in self.rows],
                       taken=list(self.taken), parts=list(self.parts))


@dataclass(frozen=True)
class Tints:
    """Colours to show in one document: words, whole cells, words in cells, taken titles.

    whole lists the tables that were taken with all of their rows and columns.
    """
    words: dict[int, list[tuple[int, int, int]]]
    cells: dict[tuple[int, int, int], int]
    cell_words: dict[tuple[int, int, int], list[tuple[int, int, int]]]
    titles: dict[tuple[int, int], int]
    whole: set[int] = field(default_factory=set)


def _name(title: str) -> str:
    return " ".join(title.split())


def suggest_name(before: str) -> str:
    """A column name from the words before the pick: "Salariat: " gives "Salariat"."""
    sentence = re.split(r"[.;]\s+(?=\w)|\n", before.replace("\t", " "))[-1].strip()
    sentence = re.sub(rf"(?:^|\s+){MONEY}$", "", sentence)  # "Total: EUR " is still "Total".
    if sentence.endswith(":"):
        return re.split(r",\s|:\s", sentence[:-1])[-1].strip()
    label = re.sub(r"(?:\s+(?:este|sunt|is|are|de|of|la|din|în|in|nr\.?|no\.?))+$", "", sentence,
                   flags=re.IGNORECASE).strip(" ,(")
    return label if len(label.split()) <= 7 and ":" not in label else ""


class PickSession:
    """The state behind the pick screen, without any widget."""

    def __init__(self) -> None:
        self.documents: list[PickDocument] = []
        self.current = 0
        self.sheets = [Sheet("Sheet 1")]
        self.sheet_index = 0
        self.target: tuple[int, int] | None = (0, 0)
        self.looked_at: tuple[int, int] | None = None
        self.landed: tuple[int, int, int, int] | None = None
        self._past: list[tuple] = []
        self._renaming: int | None = None  # The column whose name is being typed.

    @property
    def sheet(self) -> Sheet:
        return self.sheets[self.sheet_index]

    @property
    def can_undo(self) -> bool:
        return bool(self._past)

    @property
    def has_picks(self) -> bool:
        return any(sheet.columns for sheet in self.sheets)

    # Files and sheets

    def add_documents(self, documents: Iterable[PickDocument]) -> None:
        self.documents.extend(documents)

    def open_document(self, index: int) -> None:
        """Show a file and continue its own row."""
        self.current, self.looked_at, self.landed = index, None, None
        self.target = self._free_cell(self.sheet, index)

    def open_sheet(self, index: int) -> None:
        self.sheet_index, self.looked_at, self.landed = index, None, None
        self.target = self._free_cell(self.sheet, self.current)

    def flip_titles(self, block: int) -> bool:
        """The first rows of a table are data after all, or hold titles after all.

        The same titles on its next pages follow, and so does a sheet with this whole table. A page
        with other titles than the sheet it was joined to is a table of its own: its rows leave that
        sheet. Returns whether a sheet changed.
        """
        if not self.documents[self.current].blocks[block].can_flip:
            return False
        self._remember()
        old, pages = self.documents[self.current], {block}
        blocks = list(old.blocks)
        titled, titles = not blocks[block].titled, replace(blocks[block], titled=True).titles
        blocks[block] = replace(blocks[block], titled=titled)
        for i, table in enumerate(blocks):
            if isinstance(table, TableBlock) and table.goes_on in pages:
                again = len(table.rows) > 1 and same_titles(table.rows[0], titles)
                if again:
                    blocks[i] = replace(table, titled=titled, heads=1)
                if again or not table.titled:
                    pages.add(i)
        wholes = {i: self._whole(self.current, i) for i in sorted(pages)}
        self.documents[self.current] = new = replace(old, blocks=tuple(blocks))
        changed = False
        for sheet in self.sheets:
            if sheet.kind != "table" or wholes[block] not in sheet.parts:
                continue
            others = [part for part in sheet.parts if part[0] != self.current or part[1] not in pages]
            if others and not same_titles(titles, sheet.titles):
                if titled:
                    sheet.rows = [row for row in sheet.rows if row.place[0] != self.current or row.place[1] not in pages]
                    sheet.parts = others
                    changed = True
                continue
            for i, part in wholes.items():
                if part in sheet.parts and part != self._whole(self.current, i):
                    self._begin_at(sheet, part, self._whole(self.current, i))
            if not others:
                before, sheet.titles = sheet.titles, new.titles(block)
                for column, taken in zip(sheet.columns, sheet.taken):
                    if column.name == _name(before[taken]):  # Not one that the user typed.
                        column.name = _name(sheet.titles[taken])
            changed = True
        return changed

    def _begin_at(self, sheet: Sheet, part: tuple[int, int, int, int], whole: tuple[int, int, int, int]) -> None:
        """Give a sheet the rows of this table from another row on."""
        first = next((i for i, row in enumerate(sheet.rows) if row.place[:2] == part[:2]), 0)
        kept = [row for row in sheet.rows if row.place[:2] != part[:2] or row.place[2] >= whole[2]]
        sheet.rows = kept[:first] + self._rows(sheet, whole, range(whole[2], part[2])) + kept[first:]
        sheet.parts[sheet.parts.index(part)] = whole

    # Picking

    def text_of(self, source: Source) -> str:
        """The picked text as one text, also when it runs over several paragraphs."""
        blocks = self.documents[source.document].blocks
        if source.row >= 0:
            return blocks[source.block].rows[source.row][source.column][source.start:source.end]
        last = max(source.block, source.last_block)
        if last == source.block:
            return blocks[last].text[source.start:source.end]
        chosen = [b for b in blocks[source.block:last + 1] if isinstance(b, TextBlock)]
        lines = [chosen[0].text[source.start:], *(b.text for b in chosen[1:-1]), chosen[-1].text[:source.end]]
        return join_lines(lines, [b.bullet or is_point(b.text) for b in chosen])

    def pick_words(self, source: Source) -> None:
        """Put words from a paragraph, or from inside a cell, into the green cell."""
        text = self.text_of(source)
        if not text.strip():
            return
        self._remember()
        self._place(self._cell(source, text), self._name_for(source))

    def pick_cells(self, block: int, r1: int, c1: int, r2: int, c2: int) -> None:
        """One cell is one value. More cells come with their titles, and titles with their columns."""
        table = self.documents[self.current].blocks[block]
        r1, r2, c1, c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)
        if r2 < table.title_rows:
            self.toggle_columns(block, range(c1, c2 + 1))
            return
        if r1 == r2 and table.span(r1, c1) == table.span(r2, c2):
            c1 = table.span(r1, c1)[0]
            text = table.rows[r1][c1]
            if text.strip():
                source = Source(self.current, block, 0, len(text), row=r1, column=c1)
                self._remember()
                self._place(self._cell(source, text), self._name_for(source))
            return
        self._remember()
        self._take(block, max(table.title_rows, r1), r2, range(c1, c2 + 1))

    def toggle_columns(self, block: int, columns: Sequence[int]) -> None:
        """Take the columns under a title, or give them back when all of them were taken."""
        sheet, part = self.sheet, self._whole(self.current, block)
        self._remember()
        if sheet.kind == "table" and part in sheet.parts and all(c in sheet.taken for c in columns):
            for column in columns:
                self._drop(sheet.taken.index(column))
            self._after_removal()
        else:
            self._take(block, part[2], part[3], columns)

    def toggle_column(self, block: int, column: int) -> None:
        self.toggle_columns(block, (column,))

    def take_table(self, block: int) -> None:
        table = self.documents[self.current].blocks[block]
        self._remember()
        self._take(block, *self._whole(self.current, block)[2:], range(table.width))

    def same_tables(self) -> list[tuple[int, int]]:
        """What else belongs in this sheet: its table on other pages, and tables with its titles in any file.

        Tables that have given rows already are left out.
        """
        sheet = self.sheet
        if sheet.kind != "table":
            return []
        taken = {part[:2] for part in sheet.parts}
        begun = {(d, self.documents[d].beginning(b)) for d, b in taken}
        return [(d, b) for d, document in enumerate(self.documents) for b, table in enumerate(document.blocks)
                if isinstance(table, TableBlock) and (d, b) not in taken and (
                    (d, document.beginning(b)) in begun
                    or any(sheet.titles) and same_titles(document.titles(b), sheet.titles))]

    def add_same_tables(self) -> None:
        """Add the rows of those tables, with the columns taken so far."""
        found = self.same_tables()
        if found:
            self._remember()
            before = len(self.sheet.rows)
            for document, block in found:
                self._add_rows(self._whole(document, block))
            self.landed = (before, 0, len(self.sheet.rows) - 1, len(self.sheet.columns) - 1)

    # The table on the right

    def look_at(self, row: int, column: int) -> Source | None:
        """Show where a value came from. The next pick still lands where it would have."""
        cell = self.cell(row, column)
        if cell is None:
            return None
        if cell.source.document != self.current:
            self.open_document(cell.source.document)
        self.looked_at, self.landed = (row, column), None
        return cell.source

    def aim_at(self, row: int, column: int) -> None:
        """Let the next pick land in an empty cell the user clicked."""
        sheet = self.sheet
        self.looked_at = self.landed = None
        inside = row < len(sheet.rows) and column < len(sheet.columns)
        if inside or (sheet.kind == "facts" and row <= len(sheet.rows) and column <= len(sheet.columns)):
            self.target = (row, column)

    def empty_looked_at(self) -> None:
        if self.looked_at is not None:
            row, column = self.looked_at
            self._remember()
            self.sheet.rows[row].cells[column] = None
            self.target = (row, column)

    def cell(self, row: int, column: int) -> Cell | None:
        rows = self.sheet.rows
        if 0 <= row < len(rows) and 0 <= column < len(rows[row].cells):
            return rows[row].cells[column]
        return None

    def rename_column(self, column: int, name: str) -> None:
        """Typing a name is one step for undo, however many letters it has."""
        if self._renaming != column:
            self._remember()
            self._renaming = column
        self.sheet.columns[column].name = name
        if self._past[-1][0][self.sheet_index].columns[column].name == name:
            self._past.pop()  # Typed and taken back again.
            self._renaming = None

    def remove_column(self, column: int) -> None:
        self._remember()
        self._drop(column)
        self._after_removal()

    def _drop(self, column: int) -> None:
        sheet = self.sheet
        del sheet.columns[column]
        if sheet.taken:
            del sheet.taken[column]
        for row in sheet.rows:
            if column < len(row.cells):
                del row.cells[column]

    def remove_row(self, row: int) -> None:
        self._remember()
        del self.sheet.rows[row]
        self._after_removal()

    def undo(self) -> None:
        if self._past:
            self.sheets, self.sheet_index, self.target, self.current, documents = self._past.pop()
            self.documents[:len(documents)] = documents  # Files added since then stay.
            self.looked_at = self.landed = self._renaming = None

    def tints(self, document: int) -> Tints:
        tints = Tints({}, {}, {}, {})
        for sheet in self.sheets:
            for row in sheet.rows:
                for column, cell in zip(sheet.columns, row.cells):
                    if cell is not None and cell.source.document == document:
                        self._tint(tints, cell, column.color)
            for part in sheet.parts:
                if part[0] != document:
                    continue
                if any(sheet.titles):
                    tints.titles.update({(part[1], c): column.color for c, column in zip(sheet.taken, sheet.columns)})
                if part == self._whole(*part[:2]) and len(sheet.taken) == self.documents[document].blocks[part[1]].width:
                    tints.whole.add(part[1])
        for marks in (*tints.words.values(), *tints.cell_words.values()):
            marks.sort()
        return tints

    def _tint(self, tints: Tints, cell: Cell, color: int) -> None:
        source = cell.source
        blocks = self.documents[source.document].blocks
        if source.row >= 0:
            place = (source.block, source.row, source.column)
            if source.start == 0 and source.end == len(blocks[source.block].rows[source.row][source.column]):
                tints.cells[place] = color
            else:
                tints.cell_words.setdefault(place, []).append((source.start, source.end, color))
            return
        last = max(source.block, source.last_block)
        for index in range(source.block, last + 1):
            if isinstance(blocks[index], TextBlock) and blocks[index].text:
                tints.words.setdefault(index, []).append((
                    source.start if index == source.block else 0,
                    source.end if index == last else len(blocks[index].text), color))

    # Inside

    def _remember(self) -> None:
        self.looked_at = self.landed = self._renaming = None
        self._past.append(([s.copy() for s in self.sheets], self.sheet_index, self.target, self.current,
                           list(self.documents)))
        del self._past[:-_UNDO_STEPS]

    def _cell(self, source: Source, text: str) -> Cell:
        return Cell(text, read_value(text, self.documents[source.document].separators), source)

    def _color(self) -> int:
        """A colour this sheet does not use, and if possible no other sheet either."""
        here = {column.color for column in self.sheet.columns}
        anywhere = {column.color for sheet in self.sheets for column in sheet.columns}
        colors = range(len(PICK_COLORS))
        free = [c for c in colors if c not in anywhere] or [c for c in colors if c not in here]
        return free[0] if free else len(self.sheet.columns) % len(PICK_COLORS)

    def _free_name(self, wanted: str) -> str:
        names, name, number = {s.name.casefold() for s in self.sheets}, wanted, 2
        while name.casefold() in names:
            name, number = f"{wanted} ({number})", number + 1
        return name

    def _name_for(self, source: Source) -> str:
        block = self.documents[source.document].blocks[source.block]
        if source.row < 0:
            before = block.text[:source.start]
            if not before.strip() and source.block:
                above = self.documents[source.document].blocks[source.block - 1]
                before = above.text if isinstance(above, TextBlock) and above.text.rstrip().endswith(":") else ""
            return suggest_name(before)
        name = self.documents[source.document].titles(source.block)[source.column]
        if not name and source.column:
            left = block.rows[source.row][block.span(source.row, source.column - 1)[0]]
            name = "" if is_number(left) or len(left.split()) > 7 else left
        return " ".join(name.split()).rstrip(": ")

    def _free_cell(self, sheet: Sheet, document: int) -> tuple[int, int] | None:
        """Where the next pick from this file lands: its own row, or a new one."""
        if sheet.kind == "empty":
            return 0, 0
        if sheet.kind == "table":
            return None
        row = self._row_of(sheet, document)
        return (len(sheet.rows), 0) if row is None else self._next_in_row(sheet, row, -1)

    @staticmethod
    def _row_of(sheet: Sheet, document: int) -> int | None:
        """The row of this file, or the one last worked on when the file has several, one for each person."""
        own = [r for r, found in enumerate(sheet.rows) if found.document == document]
        return max(own, key=lambda r: sheet.rows[r].worked, default=None)

    @staticmethod
    def _next_in_row(sheet: Sheet, row: int, column: int) -> tuple[int, int] | None:
        """The next empty cell of a row, going round. The first row can grow a new column."""
        cells = sheet.rows[row].cells
        for step in range(1, len(sheet.columns) + 1):
            c = (column + step) % len(sheet.columns)
            if c >= len(cells) or cells[c] is None:
                return row, c
        return (0, len(sheet.columns)) if row == 0 else None

    def _place(self, cell: Cell, name: str) -> None:
        if self.target is None and self.sheet.kind == "table":
            index = next((i for i, s in enumerate(self.sheets) if s.kind != "table"), None)
            if index is None:
                self.sheets.append(Sheet(self._free_name(f"Sheet {len(self.sheets) + 1}")))
                index = len(self.sheets) - 1
            self.sheet_index = index
        sheet = self.sheet
        if self.target is None:
            self.target = self._free_cell(sheet, self.current)
        if self.target is None:  # The file's row is full, so this is one more fact.
            self.target = self._row_of(sheet, self.current), len(sheet.columns)
        row, column = self.target
        if sheet.kind == "empty":
            sheet.kind = "facts"
        if row >= len(sheet.rows):
            sheet.rows.append(Row(self.current))
        if column >= len(sheet.columns):
            sheet.columns.append(Column(name, self._color()))
        elif not sheet.columns[column].name:
            sheet.columns[column].name = name
        cells = sheet.rows[row].cells
        cells.extend([None] * (column + 1 - len(cells)))
        cells[column] = cell
        sheet.rows[row].worked = 1 + max(found.worked for found in sheet.rows)
        self.landed = (row, column, row, column)
        self.target = self._next_in_row(sheet, row, column) if sheet.kind == "facts" else None

    def _whole(self, document: int, block: int) -> tuple[int, int, int, int]:
        table = self.documents[document].blocks[block]
        return document, block, table.title_rows, len(table.rows) - 1

    def _take(self, block: int, first: int, last: int, columns: Iterable[int]) -> None:
        """Take table columns: into this sheet when it holds the same rows or titles."""
        titles, part = self.documents[self.current].titles(block), (self.current, block, first, last)
        sheet = self.sheet
        if sheet.kind == "table" and part not in sheet.parts:
            if part == self._whole(self.current, block) and part[:2] in self.same_tables():
                self._add_rows(part)
            else:
                sheet = None
        elif sheet.kind == "facts":
            sheet = None
        if sheet is None:
            self.sheets.append(Sheet(""))
            self.sheet_index = len(self.sheets) - 1
        sheet = self.sheet
        if sheet.kind == "empty":
            sheet.name = self._free_name(self.documents[self.current].path.stem)
            sheet.kind, sheet.titles = "table", titles
            self._add_rows(part)
        before = len(sheet.columns)
        for column in columns:
            if column in sheet.taken:
                continue
            sheet.taken.append(column)
            sheet.columns.append(Column(_name(titles[column]), self._color()))
            for row in sheet.rows:
                row.cells.append(self._table_cell(*row.place, column))
        self.landed = (0, before, len(sheet.rows) - 1, len(sheet.columns) - 1)
        self.target = None

    def _add_rows(self, part: tuple[int, int, int, int]) -> None:
        self.sheet.parts.append(part)
        self.sheet.rows += self._rows(self.sheet, part, range(part[2], part[3] + 1))

    def _rows(self, sheet: Sheet, part: tuple[int, int, int, int], numbers: Iterable[int]) -> list[Row]:
        """These rows of a document table, with the columns taken so far."""
        document, block = part[:2]
        return [Row(document, [self._table_cell(document, block, r, c) for c in sheet.taken], (document, block, r))
                for r in numbers]

    def _table_cell(self, document: int, block: int, row: int, column: int) -> Cell | None:
        text = self.documents[document].blocks[block].rows[row][column]
        if not text.strip():
            return None
        return self._cell(Source(document, block, 0, len(text), row=row, column=column), text)

    def _after_removal(self) -> None:
        if not self.sheet.columns or not self.sheet.rows:
            if len(self.sheets) > 1:
                del self.sheets[self.sheet_index]
                self.sheet_index = max(0, self.sheet_index - 1)
            else:
                self.sheets[0] = Sheet("Sheet 1")
        self.target = self._free_cell(self.sheet, self.current)
