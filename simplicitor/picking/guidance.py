"""The one sentence above the document that says what to do next."""
from dataclasses import dataclass
from html import escape

from picking.models import TableBlock
from picking.session import PickSession


@dataclass(frozen=True)
class Guidance:
    """action is "", empty, same or file; argument is the file to open."""
    html: str
    action: str = ""
    label: str = ""
    argument: int = 0


def _bold(text: str) -> str:
    return f"<b>{escape(' '.join(text.split()))}</b>"


def _has_table(session: PickSession, document: int) -> bool:
    return any(isinstance(block, TableBlock) for block in session.documents[document].blocks)


def _next_file(session: PickSession) -> int | None:
    """The next file without a row yet, of the same kind: contracts do not lead to a timesheet."""
    used = {row.document for row in session.sheet.rows}
    kind = _has_table(session, session.sheet.rows[0].document)
    count = len(session.documents)
    order = [(session.current + step) % count for step in range(1, count)]
    return next((i for i in order if i not in used and _has_table(session, i) == kind), None)


def _name(session: PickSession, document: int) -> str:
    return session.documents[document].path.stem


def guidance(session: PickSession) -> Guidance:
    """What to do next, with at most one button."""
    sheet = session.sheet
    if session.looked_at is not None:
        cell = session.cell(*session.looked_at)
        return Guidance(f"{_bold(cell.value.shown)} came from the marked place in "
                        f"{_bold(_name(session, cell.source.document))}. Wrong? Empty the cell and select again.",
                        "empty", "Empty this cell")
    tables = [b for b in session.documents[session.current].blocks if isinstance(b, TableBlock)]
    if sheet.kind == "empty":
        if any(table.titled for table in tables):
            return Guidance("Click the <b>column titles</b> you want in the document, or take the whole table.")
        if tables:
            return Guidance("Take the whole table, or drag over the cells you want.")
        return Guidance("Drag over the words you want. They land in the <b>green cell</b>.")
    if session.target is None and sheet.kind == "table":
        same = len(session.same_tables())
        if same:
            which = "1 more table has" if same == 1 else f"{same} more tables have"
            return Guidance(f"{which} the same columns in your files.", "same", "Add their rows too")
        if tables:
            return Guidance("Click more titles to add columns, or click a title again to remove it. Then save.")
        return Guidance("Drag over words in this document. They go in a new sheet.")
    following = _next_file(session) if sheet.kind == "facts" else None
    button = () if following is None else ("file", f"Next file: {_name(session, following)}", following)
    if session.target is not None and session.target[1] < len(sheet.columns):
        name = sheet.columns[session.target[1]].name
        what = _bold(name) if name.strip() else "the next value"
        skip = " Not there? Click the next cell." if session.target[0] else ""
        return Guidance(f"Now select {what} in {_bold(_name(session, session.current))}.{skip}")
    if session.target is not None:
        return Guidance("Select the next thing you want from this file"
                        + (", or go to the next file." if button else ", or save."), *button)
    return Guidance("This row is complete. " + ("Go on with the next file, or save." if button
                                                else "You can save now."), *button)
