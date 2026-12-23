"""A PDF with selectable text as lines and ruled tables, page by page. The file is only read."""
import re

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from app.config.defaults import EXTRACTION_MAX_JOB_PAGES
from picking.models import PickError, TableBlock, TextBlock, looks_titled, rectangle
from picking.values import is_number

# A font without a letter table comes out as "(cid:12)": selectable, but not readable.
_CODES = re.compile(r"\(cid:\d+\)")


def _readable(text: str) -> bool:
    codes = len(_CODES.findall(text))
    return codes <= 0.3 * max(1, len(_CODES.sub("", text).replace(" ", "")) + codes)


def _cell(text: str | None) -> str:
    return " ".join((text or "").split())


def _rows(table) -> tuple[tuple[str, ...], ...]:
    """Cell texts. A cell that reaches down over the next rows is repeated on each of them."""
    texts = [[_cell(value) for value in row] for row in table.extract()]
    for r, row in enumerate(table.rows):
        for c, box in enumerate(row.cells):
            if box is not None:
                continue
            for above in range(r - 1, -1, -1):
                cell = table.rows[above].cells[c]
                if cell is not None:
                    if cell[3] >= row.bbox[3] - 1:
                        texts[r][c] = texts[above][c]
                    break
    return rectangle(texts)


def _bold(page, box) -> bool:
    fonts = [c["fontname"] for c in page.crop(box, strict=False).chars if c["text"].strip()]
    return bool(fonts) and all("bold" in font.lower() for font in fonts)


def _page(page) -> tuple[list, bool]:
    """The page's blocks from top to bottom, and whether it had readable text."""
    text = page.extract_text() or ""
    if not text.strip() or not _readable(text):
        return [], False
    found, boxes = [], []
    for table in page.find_tables():
        rows = _rows(table)
        # One row or one column is a frame or a line, not a table.
        if len(rows) < 2 or len(rows[0]) < 2 or not any(map(any, rows)):
            continue
        emphasized = _bold(page, table.rows[0].bbox) and not _bold(page, table.rows[1].bbox)
        found.append((table.bbox[1], TableBlock(rows, looks_titled(rows, is_number, emphasized))))
        boxes.append(table.bbox)

    def outside(item) -> bool:
        x, y = (item["x0"] + item["x1"]) / 2, (item["top"] + item["bottom"]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for x0, top, x1, bottom in boxes)
    for line in page.filter(outside).extract_text_lines(return_chars=False):
        if line["text"].strip():
            found.append((line["top"], TextBlock(line["text"].strip())))
    return [block for _, block in sorted(found, key=lambda item: item[0])], True


def read_pdf(path) -> tuple[tuple[TextBlock | TableBlock, ...], tuple[str, ...]]:
    """Every page with text, a "Page 2" line between pages, and the pages left out."""
    blocks, empty = [], []
    try:
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > EXTRACTION_MAX_JOB_PAGES:
                raise PickError(f"This file has more than {EXTRACTION_MAX_JOB_PAGES} pages.")
            for number, page in enumerate(pdf.pages, 1):
                shown, readable = _page(page)
                if number > 1:
                    blocks.append(TextBlock("", label=f"Page {number}"))
                blocks += shown
                if not readable:
                    empty.append(number)
                page.close()
            total = len(pdf.pages)
    except PickError:
        raise
    except (PDFPasswordIncorrect, PdfminerException) as error:
        if isinstance(error, PDFPasswordIncorrect) or "Password" in repr(error):
            raise PickError("This file is protected with a password.") from None
        raise PickError("This PDF cannot be opened.") from None
    if len(empty) == total:
        raise PickError("There is no text here that can be selected. Scanned PDFs cannot be read.")
    return tuple(blocks), tuple(f"Page {n} has no text that can be selected, so it is not shown."
                                for n in empty)
