"""Small invented PDFs with text and ruled tables, written with the declared pypdf library."""
from math import cos, radians, sin

from pdfminer.fontmetrics import FONT_METRICS
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROW = 28


def text(x, y, value, angle=0, size=9):
    raw = value.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    a, b = cos(radians(angle)), sin(radians(angle))
    return b"BT /F1 %d Tf %.6f %.6f %.6f %.6f %.2f %.2f Tm (%s) Tj ET\n" % (size, a, b, -b, a, x, y, raw)


def width(value, size=9):
    """How wide a text is."""
    return sum(FONT_METRICS["Helvetica"][1][letter] for letter in value) * size / 1000


def marked(number, content):
    """Content with the mark that Office gives to the text of each cell."""
    return b"/P <</MCID %d>> BDC " % number + content + b"EMC\n"


def line(x1, y1, x2, y2):
    return b"0.5 w %.2f %.2f m %.2f %.2f l S\n" % (x1, y1, x2, y2)


def box(x1, y1, x2, y2, colour="1 1 0"):
    """A filled box without an outline, such as a highlight or a shaded cell."""
    return b"q %s rg %.2f %.2f %.2f %.2f re f Q\n" % (colour.encode(), x1, y1, x2 - x1, y2 - y1)


def table(x, top, widths, rows, merged_down=(), merged_across=(), sides=True, height=ROW):
    """A ruled table, one piece of line per cell side.

    merged_down holds the (row, column) places without a line above them, merged_across those
    without a line on their left. Without sides, the table is open on the left and the right.
    """
    out, edges = b"", [x]
    for width in widths:
        edges.append(edges[-1] + width)
    for r in range(len(rows) + 1):
        for c in range(len(widths)):
            if (r, c) not in merged_down:
                out += line(edges[c], top - height * r, edges[c + 1], top - height * r)
    for r, row in enumerate(rows):
        for c in range(len(widths) + 1):
            if (r, c) not in merged_across and (sides or 0 < c < len(widths)):
                out += line(edges[c], top - height * r, edges[c], top - height * (r + 1))
        for c, value in enumerate(row):
            for i, part in enumerate(value.split("\n")):
                out += text(edges[c] + 4, top - height * r - 11 - 11 * i, part)
    return out


def write_pdf(path, pages, password=None, change=lambda writer: None, size=(595, 842)):
    """One content stream per page, with Helvetica. change can edit the finished pages."""
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    for content in pages:
        page = writer.add_blank_page(*size)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(content or b" ")
        page[NameObject("/Contents")] = writer._add_object(stream)
    change(writer)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    writer.write(path)
    return path


def timesheet(path, people=12, per_page=4):
    """The same table on every page, with a wrapped name in each row."""
    pages = []
    for start in range(0, people, per_page):
        rows = [["Nr.", "Nume", "Ore lucrate"]] + [
            [str(i + 1), f"Exemplu\nPersoana{i + 1}", str(150 + i)]
            for i in range(start, min(people, start + per_page))]
        pages.append(text(60, 780, "Foaie de pontaj pentru luna septembrie 2026")
                     + table(60, 760, [40, 110, 90], rows) + text(60, 560, "Semnat"))
    return write_pdf(path, pages)
