"""A Word file as text and tables, in document order. The file is only read.

python-docx skips content controls and tracked insertions, so this walks the XML itself:
what the user sees in Word must not be missing here without a note.
"""
from typing import Iterator

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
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


def _first(element, *tags: str):
    """The first child along a path of w: tags, or None."""
    for tag in tags:
        element = element.find(qn("w:" + tag)) if element is not None else None
    return element


def _style_id(element, properties: str, style: str) -> str | None:
    found = _first(element, properties, style)
    return found.get(qn("w:val")) if found is not None else None


class _Reader:
    """Styles are looked up once each: python-docx searches the whole style list every time."""

    def __init__(self, document) -> None:
        self._document = document
        self._defaults = run_defaults(document)
        self._styles: dict[str | None, tuple[int, bool]] = {}
        self._emphasis: dict[tuple, bool] = {}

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

    def _style(self, element, parent) -> tuple[int, bool]:
        """Heading level, and whether the paragraph is a list item."""
        name = _style_id(element, "pPr", "pStyle")
        if name not in self._styles:
            # A bare paragraph with this style: what remains is what the style itself says.
            bare = Paragraph(parse_xml(f'<w:p {nsdecls("w")}/>'), parent)
            if name is not None:
                bare._p.get_or_add_pPr().style = name
            style = bare.style
            self._styles[name] = heading_level(style.name if style is not None else ""), is_list_item(bare)
        heading, listed = self._styles[name]
        direct = _first(element, "pPr", "numPr", "numId")
        return heading, listed if direct is None else direct.get(qn("w:val")) != "0"

    def _bold_italic(self, run, element, parent) -> tuple[bool, bool]:
        found = []
        for tag in ("b", "i"):
            if _first(run, "rPr", tag) is not None:
                found.append(effective(Run(run, None), None, self._defaults, tag))
                continue
            key = _style_id(element, "pPr", "pStyle"), _style_id(run, "rPr", "rStyle"), tag
            if key not in self._emphasis:
                paragraph = Paragraph(element, parent)
                self._emphasis[key] = effective(Run(run, paragraph), paragraph, self._defaults, tag)
            found.append(self._emphasis[key])
        return found[0], found[1]

    def _paragraph(self, element, parent, label: str) -> Iterator[TextBlock | TableBlock]:
        spans = tuple(Span(run.text, *self._bold_italic(run, element, parent))
                      for run in _inside(element, qn("w:r")) if run.text)
        text = "".join(span.text for span in spans)
        if text.strip():
            yield TextBlock(text, *self._style(element, parent), spans, label)
        for box in _boxes(element):
            yield from self.blocks(box, parent, "Text box")

    def _lines(self, container) -> Iterator[str]:
        """The text of a cell, a header or a note; a nested table gives one line per row."""
        for child in container:
            if child.tag == qn("w:p"):
                text = "".join(run.text for run in _inside(child, qn("w:r")))
                if text.strip():
                    yield text
                for box in _boxes(child):
                    yield from self._lines(box)
            elif child.tag == qn("w:tbl"):
                for row in self._rows(child):
                    yield " ".join(cell for cell in row if cell)
            elif child.tag in _THROUGH:
                yield from self._lines(child)

    def _plain(self, container) -> str:
        return "\n".join(self._lines(container)).strip()

    def _rows(self, element) -> tuple[tuple[str, ...], ...]:
        rows, above = [], {}
        for tr in _inside(element, qn("w:tr")):
            if _first(tr, "trPr", "del") is not None:
                continue
            skipped = _first(tr, "trPr", "gridBefore")
            row = [""] * (int(skipped.get(qn("w:val"))) if skipped is not None else 0)
            for tc in _inside(tr, qn("w:tc")):
                span, merge = _first(tc, "tcPr", "gridSpan"), _first(tc, "tcPr", "vMerge")
                text, column = self._plain(tc), len(row)
                if merge is not None and merge.get(qn("w:val")) != "restart":
                    text = text or above.get(column, "")
                above[column] = text if merge is not None else ""
                row += [text] + [""] * (int(span.get(qn("w:val"))) - 1 if span is not None else 0)
            rows.append(row)
        return rectangle(rows)

    def _table(self, element, parent) -> TableBlock | None:
        rows = self._rows(element)
        if not rows or not rows[0]:
            return None
        return TableBlock(rows, looks_titled(rows, is_number, self._emphasized(element, parent)))

    def _emphasized(self, element, parent) -> bool:
        """Whether Word repeats the first row as a header, or only that row is bold."""
        trs = list(_inside(element, qn("w:tr")))[:2]
        if _first(trs[0], "trPr", "tblHeader") is not None:
            return True

        def bold(tr) -> bool:
            marks = [self._bold_italic(run, p, parent)[0] for p in tr.iter(qn("w:p"))
                     for run in _inside(p, qn("w:r")) if run.text.strip()]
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
                text = self._plain(part._element)
                if text:
                    yield TextBlock(text, label=kind.capitalize())

    def notes(self) -> Iterator[TextBlock]:
        for part in self._document.part.package.parts:
            for name, label in (("footnote", "Footnote"), ("endnote", "Endnote")):
                if str(part.partname) == f"/word/{name}s.xml":
                    for note in parse_xml(part.blob).iter(qn("w:" + name)):
                        text = self._plain(note)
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
