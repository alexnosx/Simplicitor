"""Small invented PDFs with text and ruled tables, written with the declared pypdf library."""
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROW = 28


def text(x, y, value):
    raw = value.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"BT /F1 9 Tf %d %d Td (%s) Tj ET\n" % (x, y, raw)


def line(x1, y1, x2, y2):
    return b"0.5 w %d %d m %d %d l S\n" % (x1, y1, x2, y2)


def table(x, top, widths, rows, merged_down=()):
    """A ruled table. merged_down holds (row, column) cells without a line above them."""
    out, edges = b"", [x]
    for width in widths:
        edges.append(edges[-1] + width)
    bottom = top - ROW * len(rows)
    for edge in edges:
        out += line(edge, top, edge, bottom)
    for r in range(len(rows) + 1):
        for c in range(len(widths)):
            if (r, c) not in merged_down:
                out += line(edges[c], top - ROW * r, edges[c + 1], top - ROW * r)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            for i, part in enumerate(value.split("\n")):
                out += text(edges[c] + 4, top - ROW * r - 11 - 11 * i, part)
    return out


def write_pdf(path, pages, password=None):
    """One content stream per page, on A4 with Helvetica."""
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    for content in pages:
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(content or b" ")
        page[NameObject("/Contents")] = writer._add_object(stream)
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
