"""A Word file as text and tables, in document order. The file is only read.

python-docx skips content controls and tracked insertions, so this walks the XML itself:
what the user sees in Word must not be missing here without a note.
"""
from itertools import takewhile
import re
from typing import Iterator

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from editing.reading_view import Span, effective, heading_level, is_list_item, run_defaults
from picking.models import LOWERED, RAISED, PickError, TableBlock, TextBlock, make_table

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
    (qn("w:sym"), "Some symbols, such as ticks, are not shown."),
    (qn("w:checkBox"), "Check boxes and lists to choose from are not shown."),
    (qn("w:ddList"), "Check boxes and lists to choose from are not shown."),
    (qn("w:altChunk"), "A document placed inside this one is not shown."))
_THIN = 150  # Twips, 2.6 mm: a table column with no room for text.
_LOOKS = ("b", "i", "vanish", "strike", "dstrike")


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


def _height(style) -> str | None:
    """Whether a style, or one it is based on, raises or lowers its text."""
    seen = set()
    while style is not None and style.style_id not in seen:
        seen.add(style.style_id)
        found = _first(style.element, "rPr", "vertAlign")
        if found is not None:
            return found.get(qn("w:val"))
        style = style.base_style
    return None


def _rows(table) -> Iterator:
    """The rows of a table without those that are marked as deleted."""
    return (tr for tr in _inside(table, qn("w:tr")) if _first(tr, "trPr", "del") is None)


def _style_id(element, properties: str, style: str) -> str | None:
    found = _first(element, properties, style)
    return found.get(qn("w:val")) if found is not None else None


class _Reader:
    """Styles are looked up once each: python-docx searches the whole style list every time."""

    def __init__(self, document) -> None:
        self._document = document
        self._defaults = run_defaults(document)
        self._styles: dict[str | None, tuple[int, bool]] = {}
        self._looks: dict[tuple, dict] = {}
        self._struck = 0  # How many struck pieces of text were left out.
        self.stories = [document.element.body]  # Everything that was read: body, headers, footers, notes.

    def blocks(self, container, label: str = "") -> Iterator[TextBlock | TableBlock]:
        for child in container:
            if child.tag == qn("w:p"):
                yield from self._paragraph(child, label)
            elif child.tag == qn("w:tbl"):
                yield from self._tables(child)
            elif child.tag in _THROUGH:
                yield from self.blocks(child, label)

    def _bare(self, name: str | None) -> Paragraph:
        """An empty paragraph with this style: what it says is what the style itself says."""
        bare = Paragraph(parse_xml(f'<w:p {nsdecls("w")}><w:r/></w:p>'), self._document)
        if name is not None:
            bare._p.get_or_add_pPr().style = name
        return bare

    def _style(self, element) -> tuple[int, bool]:
        """Heading level, and whether the paragraph is a list item."""
        name = _style_id(element, "pPr", "pStyle")
        if name not in self._styles:
            bare = self._bare(name)
            self._styles[name] = heading_level(bare.style.name if bare.style is not None else ""), is_list_item(bare)
        heading, listed = self._styles[name]
        direct = _first(element, "pPr", "numPr", "numId")
        return heading, listed if direct is None else direct.get(qn("w:val")) != "0"

    def _look(self, run, paragraph) -> dict:
        """What the styles of a run and the run itself say about its look, by the names in the file."""
        key = _style_id(paragraph, "pPr", "pStyle"), _style_id(run, "rPr", "rStyle")
        if key not in self._looks:
            bare = self._bare(key[0])
            plain = bare.runs[0]
            if key[1] is not None:
                plain._r.get_or_add_rPr().style = key[1]
            self._looks[key] = {tag: effective(plain, bare, self._defaults, tag) for tag in _LOOKS}
            self._looks[key]["vertAlign"] = _height(plain.style) or _height(bare.style)
        look, own = self._looks[key], _first(run, "rPr")
        if own is None:
            return look
        said = {tag: effective(Run(run, None), None, None, tag) for tag in _LOOKS if _first(own, tag) is not None}
        if (height := _first(own, "vertAlign")) is not None:
            said["vertAlign"] = height.get(qn("w:val"))
        return {**look, **said}

    def _runs(self, paragraph) -> Iterator[tuple[str, dict]]:
        """The text of each run as a reader takes it, and its look.

        Hidden and struck text is left out. Raised digits stay apart from the number before them.
        """
        for run in _inside(paragraph, qn("w:r")):
            text, look = run.text, self._look(run, paragraph)
            if look["vanish"]:
                continue
            if (look["strike"] or look["dstrike"]) and text.strip():
                self._struck += 1
                text = re.sub(r"\S(?:.*\S)?", "", text, flags=re.DOTALL)  # The spaces around it still part two words.
            if look["vertAlign"] in ("superscript", "subscript"):
                text = text.translate(RAISED if look["vertAlign"] == "superscript" else LOWERED)
            if text:
                yield text, look

    def _paragraph(self, element, label: str) -> Iterator[TextBlock | TableBlock]:
        spans = tuple(Span(text, look["b"], look["i"]) for text, look in self._runs(element))
        text = "".join(span.text for span in spans)
        if text.strip():
            heading, listed = self._style(element)
            yield TextBlock(text, heading, listed and not heading, spans, label)
        for box in _boxes(element):
            yield from self.blocks(box, "Text box")

    def _lines(self, container, nested: list | None = None) -> Iterator[str]:
        """The text of a cell, a header or a note. Tables inside it go to nested; without it, they
        give one line per row."""
        for child in container:
            if child.tag == qn("w:p"):
                text = "".join(text for text, _ in self._runs(child))
                if text.strip():
                    yield text
                for box in _boxes(child):
                    yield from self._lines(box, nested)
            elif child.tag == qn("w:tbl") and nested is not None:
                nested.append(child)
            elif child.tag == qn("w:tbl"):
                cells, texts, *_ = self._cells(child)
                for row in cells:
                    yield " ".join(texts[cell] for cell in dict.fromkeys(row) if texts.get(cell))
            elif child.tag in _THROUGH:
                yield from self._lines(child, nested)

    def _plain(self, container, nested: list | None = None) -> str:
        return "\n".join(self._lines(container, nested)).strip()

    def _cells(self, element, nested: list | None = None) -> tuple[list[list], dict, dict, int]:
        """The cell that covers each place of a table, the text and the XML of each cell, and how
        many rows the file marks as titles.

        A cell is known by the row and column where it starts. A row in which everything is struck
        through is left out.
        """
        rows, texts, elements, titles, gone = [], {}, {}, [], set()
        for tr in _rows(element):
            skipped, struck = _first(tr, "trPr", "gridBefore"), self._struck
            row = [None] * (int(skipped.get(qn("w:val"))) if skipped is not None else 0)
            for tc in _inside(tr, qn("w:tc")):
                span, merge = _first(tc, "tcPr", "gridSpan"), _first(tc, "tcPr", "vMerge")
                cell, text = (len(rows), len(row)), self._plain(tc, nested)
                above = rows[-1][len(row)] if rows and len(row) < len(rows[-1]) else None
                if (merge is not None and merge.get(qn("w:val")) != "restart" and not text and above in elements
                        and _first(elements[above], "tcPr", "vMerge") is not None):
                    cell = above
                else:
                    texts[cell], elements[cell] = text, tc
                row += [cell] * max(1, int(span.get(qn("w:val"))) if span is not None else 1)
            if self._struck > struck and not any(texts[cell] for cell in {*row} - {None} if cell[0] == len(rows)):
                gone.add(len(rows))
            titles.append(_first(tr, "trPr", "tblHeader") is not None)
            rows.append(row)
        kept = [i for i in range(len(rows)) if i not in gone]
        return [rows[i] for i in kept], texts, elements, len(list(takewhile(titles.__getitem__, kept)))

    def _tables(self, element) -> Iterator[TableBlock]:
        """A table, and under it the tables that stand inside its cells."""
        nested: list = []
        cells, texts, elements, marked = self._cells(element, nested)

        def bold(cell) -> bool:
            return all(look["b"] for p in _inside(elements[cell], qn("w:p")) for text, look in self._runs(p)
                       if text.strip())
        widths = [column.get(qn("w:w")) or "" for column in element.iterfind(f"{qn('w:tblGrid')}/{qn('w:gridCol')}")]
        thin = [i for i, width in enumerate(widths) if width.isdigit() and 0 < int(width) < _THIN]
        if any(cells) and (any(texts.values()) or not nested):  # Else it only holds others in place.
            yield make_table(cells, texts, bold, marked=marked, thin_columns=thin)
        for inner in nested:
            yield from self._tables(inner)

    def margins(self, kind: str) -> Iterator[TextBlock]:
        """Each different header or footer once, without those that are switched off."""
        seen, even = set(), self._document.settings.odd_and_even_pages_header_footer
        for section in self._document.sections:
            for variant, on in ((kind, True), ("first_page_" + kind, section.different_first_page_header_footer),
                                ("even_page_" + kind, even)):
                part = getattr(section, variant)
                if not on or part.is_linked_to_previous or part.part.partname in seen:
                    continue
                seen.add(part.part.partname)
                self.stories.append(part._element)
                text = self._plain(part._element)
                if text:
                    yield TextBlock(text, label=kind.capitalize())

    def notes(self) -> Iterator[TextBlock]:
        for name, label in (("footnote", "Footnote"), ("endnote", "Endnote")):
            for part in self._parts(name + "s"):
                story = parse_xml(part.blob)
                self.stories.append(story)
                for note in story.iter(qn("w:" + name)):
                    text = self._plain(note)
                    if text and note.get(qn("w:type")) in (None, "normal"):
                        yield TextBlock(text, label=label)

    def _parts(self, kind: str) -> Iterator:
        """Parts by what the file says they are. Their names can differ."""
        for link in self._document.part.rels.values():
            if not link.is_external and link.reltype.endswith("/" + kind):
                yield link.target_part

    def missing(self) -> Iterator[str]:
        """What stands in the file and is not shown."""
        for tag, note in _NOT_SHOWN:
            if any(next(story.iter(tag), None) is not None for story in self.stories):
                yield note
        if self._struck:
            yield "Struck-through text is not shown."
        if any(next(parse_xml(part.blob).iter(qn("w:comment")), None) is not None for part in self._parts("comments")):
            yield "Comments are not shown."
        for number in self.stories[0].iterfind(f".//{qn('w:tc')}/{qn('w:p')}/{qn('w:pPr')}/{qn('w:numPr')}"):
            if not any(text.text for text in number.getparent().getparent().iter(qn("w:t"))):
                yield "Automatic numbers in table cells are not shown."
                break


def read_word(path) -> tuple[tuple[TextBlock | TableBlock, ...], tuple[str, ...]]:
    """Headers, body, notes and footers of a .docx, and what could not be shown."""
    try:
        document = Document(path)
    except Exception:
        raise PickError("This file cannot be opened. Check that it is a Word file (.docx) "
                        "without a password.") from None
    reader = _Reader(document)
    blocks = (*reader.margins("header"), *reader.blocks(document.element.body), *reader.notes(),
              *reader.margins("footer"))
    if not blocks:
        raise PickError("There is no text in this file.")
    return blocks, tuple(dict.fromkeys(reader.missing()))
