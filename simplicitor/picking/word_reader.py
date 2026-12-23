"""A Word file as text and tables, in document order. The file is only read.

python-docx skips content controls and tracked insertions, so this walks the XML itself:
what the user sees in Word must not be missing here without a note.
"""
from typing import Iterator

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from editing.reading_view import Span, effective, heading_level, is_list_item, run_defaults
from picking.models import PickError, TableBlock, TextBlock, looks_titled, rectangle
from picking.values import is_number

_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_V = "{urn:schemas-microsoft-com:vml}"
_CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
_DIAGRAM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}relIds"
# Wrappers whose content is part of the page, and content that is not.
_THROUGH = {qn("w:" + tag) for tag in (
    "sdt", "sdtContent", "ins", "moveTo", "customXml", "smartTag", "hyperlink", "fldSimple")}
_NOT_SHOWN = (
    (_A + "blip", "Pictures are not shown."), (_V + "imagedata", "Pictures are not shown."),
    (_CHART, "Charts and diagrams are not shown."), (_DIAGRAM, "Charts and diagrams are not shown."),
    (_M + "oMath", "Equations are not shown."),
    (qn("w:altChunk"), "A document placed inside this one is not shown."))


def _inside(element, wanted: str) -> Iterator:
    """The nearest wanted elements below element, through visible wrappers only."""
    for child in element:
        if child.tag == wanted:
            yield child
        elif child.tag in _THROUGH:
            yield from _inside(child, wanted)


def _boxes(element) -> Iterator:
    """Text boxes anchored in a paragraph. A box is stored twice: Choice and Fallback."""
    for child in element:
        if child.tag == _MC + "Fallback" or child.tag in (qn("w:del"), qn("w:moveFrom")):
            continue
        if child.tag == qn("w:txbxContent"):
            yield child
        else:
            yield from _boxes(child)


class _Reader:
    def __init__(self, document) -> None:
        self._document = document
        self._defaults = run_defaults(document)

    def blocks(self, container, parent, label: str = "") -> Iterator[TextBlock | TableBlock]:
        for child in container:
            if child.tag == qn("w:p"):
                yield from self._paragraph(child, parent, label)
            elif child.tag == qn("w:tbl"):
                table = self._table(child, parent)
                if table is not None:
                    yield table
            elif child.tag in _THROUGH:
                yield from self.blocks(child, parent, label)

    def _runs(self, element, paragraph) -> Iterator[tuple[Run, str]]:
        for run in _inside(element, qn("w:r")):
            text = Run(run, paragraph).text
            if text:
                yield Run(run, paragraph), text

    def _paragraph(self, element, parent, label: str) -> Iterator[TextBlock | TableBlock]:
        paragraph = Paragraph(element, parent)
        spans = tuple(Span(text, effective(run, paragraph, self._defaults, "b"),
                           effective(run, paragraph, self._defaults, "i"))
                      for run, text in self._runs(element, paragraph))
        text = "".join(span.text for span in spans)
        if text.strip():
            style = paragraph.style.name if paragraph.style is not None else ""
            yield TextBlock(text, heading_level(style), is_list_item(paragraph), spans, label)
        for box in _boxes(element):
            yield from self.blocks(box, parent, "Text box")

    def _plain(self, container, parent) -> str:
        """All text of a cell, a header or a note; a nested table gives one line per row."""
        lines = []
        for block in self.blocks(container, parent):
            if isinstance(block, TextBlock):
                lines.append(block.text)
            else:
                lines += [" ".join(cell for cell in row if cell) for row in block.rows]
        return "\n".join(lines).strip()

    def _table(self, element, parent) -> TableBlock | None:
        rows, above = [], {}
        for tr in _inside(element, qn("w:tr")):
            if tr.xpath("./w:trPr/w:del"):
                continue
            skipped = tr.xpath("./w:trPr/w:gridBefore/@w:val")
            row = [""] * (int(skipped[0]) if skipped else 0)
            for tc in _inside(tr, qn("w:tc")):
                span = tc.xpath("./w:tcPr/w:gridSpan/@w:val")
                merge = tc.xpath("./w:tcPr/w:vMerge")
                text = self._plain(tc, parent)
                column = len(row)
                if merge and merge[0].get(qn("w:val")) != "restart":
                    text = text or above.get(column, "")
                above[column] = text if merge else ""
                row += [text] + [""] * (int(span[0]) - 1 if span else 0)
            rows.append(row)
        rows = rectangle(rows)
        if not rows or not rows[0]:
            return None
        return TableBlock(rows, looks_titled(rows, is_number, self._emphasized(element, parent)))

    def _emphasized(self, element, parent) -> bool:
        """Whether Word repeats the first row as a header, or only that row is bold."""
        trs = list(_inside(element, qn("w:tr")))
        if trs[0].xpath("./w:trPr/w:tblHeader"):
            return True

        def bold(tr) -> bool:
            marks = [effective(run, Paragraph(p, parent), self._defaults, "b")
                     for p in tr.iter(qn("w:p")) for run, text in self._runs(p, Paragraph(p, parent))
                     if text.strip()]
            return bool(marks) and all(marks)
        return len(trs) > 1 and bold(trs[0]) and not bold(trs[1])

    def margins(self, kind: str) -> Iterator[TextBlock]:
        """Each different header or footer once."""
        seen = set()
        for section in self._document.sections:
            for variant in (kind, "first_page_" + kind, "even_page_" + kind):
                part = getattr(section, variant)
                if part.is_linked_to_previous or part.part.partname in seen:
                    continue
                seen.add(part.part.partname)
                text = self._plain(part._element, part)
                if text:
                    yield TextBlock(text, label=kind.capitalize())

    def notes(self) -> Iterator[TextBlock]:
        for part in self._document.part.package.parts:
            for name, label in (("footnote", "Footnote"), ("endnote", "Endnote")):
                if str(part.partname) == f"/word/{name}s.xml":
                    for note in parse_xml(part.blob).iter(qn("w:" + name)):
                        text = self._plain(note, self._document)
                        if text and note.get(qn("w:type")) in (None, "normal"):
                            yield TextBlock(text, label=label)


def read_word(path) -> tuple[tuple[TextBlock | TableBlock, ...], tuple[str, ...]]:
    """Headers, body, notes and footers of a .docx, and what could not be shown."""
    try:
        document = Document(path)
    except Exception:
        raise PickError("This file cannot be opened. Check that it is a Word file (.docx) "
                        "without a password.") from None
    reader = _Reader(document)
    body = document.element.body
    blocks = (*reader.margins("header"), *reader.blocks(body, document), *reader.notes(),
              *reader.margins("footer"))
    missing = tuple(dict.fromkeys(note for tag, note in _NOT_SHOWN if next(body.iter(tag), None) is not None))
    if not blocks:
        raise PickError("There is no text in this file.")
    return blocks, missing
