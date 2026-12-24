"""Everything readable in a file is shown, in order, and table columns never shift."""
import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, TextStringObject,
)

from picking import reading
from picking.models import PickError, TableBlock, TextBlock, join_lines
from picking.reading import read_document, read_documents
from picking.values import read_value
from tests.picking.pdf_maker import box, line, marked, table, text, timesheet, width, write_pdf

ruled = table  # Where a test has a table of its own.

W = nsdecls("w")
WPS = ('xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
       'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
       'xmlns:v="urn:schemas-microsoft-com:vml"')


def _save(document, tmp_path, name="file.docx"):
    path = tmp_path / name
    document.save(path)
    return path


def _texts(document):
    return [b.text for b in document.blocks if isinstance(b, TextBlock) and b.text]


def _tables(document):
    return [b for b in document.blocks if isinstance(b, TableBlock)]


def _table(document, rows):
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    for row, values in zip(table.rows, rows):
        for cell, value in zip(row.cells, values):
            cell.text = value
    return table


def test_word_blocks_keep_their_order_and_shape(tmp_path):
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Exemplu Logistic SRL"
    document.sections[0].footer.paragraphs[0].text = "Pagina 1"
    document.add_heading("Contract", 1)
    document.add_paragraph("Primul paragraf.")
    _table(document, [["Nume", "Funcția", "Ore"], ["Ana", "Operator", "168"]])
    document.add_paragraph("")
    document.add_paragraph("Un punct", style="List Bullet")
    run = document.add_paragraph("Text ").add_run("îngroșat")
    run.bold = True
    result = read_document(_save(document, tmp_path))
    kinds = ["table" if isinstance(b, TableBlock) else b.label or "text" for b in result.blocks]
    assert kinds == ["Header", "text", "text", "table", "text", "text", "Footer"]
    heading, plain, bullet, bold = [b for b in result.blocks if isinstance(b, TextBlock) and not b.label]
    assert (heading.text, heading.heading) == ("Contract", 1) and plain.heading == 0
    assert bullet.bullet and bullet.text == "Un punct"
    assert bold.text == "Text îngroșat" and [s.bold for s in bold.spans] == [False, True]
    assert _tables(result)[0].rows == (("Nume", "Funcția", "Ore"), ("Ana", "Operator", "168"))
    assert result.notes == () and result.name == "file.docx"


def test_text_in_controls_insertions_and_boxes_is_shown(tmp_path):
    document = Document()
    body = document.element.body
    end = body.sectPr
    box = ('<w:txbxContent><w:p><w:r><w:t>În casetă</w:t></w:r></w:p></w:txbxContent>')
    for xml in (
        f'<w:sdt {W}><w:sdtContent><w:p><w:r><w:t>Din formular</w:t></w:r></w:p></w:sdtContent></w:sdt>',
        f'<w:p {W}><w:r><w:t xml:space="preserve">Preț </w:t></w:r><w:ins w:id="1" w:author="a"><w:r><w:t>nou</w:t></w:r></w:ins>'
        f'<w:del w:id="2" w:author="a"><w:r><w:delText>vechi</w:delText></w:r></w:del>'
        f'<w:sdt><w:sdtContent><w:r><w:t xml:space="preserve"> 45</w:t></w:r></w:sdtContent></w:sdt></w:p>',
        f'<w:p {W} {WPS}><w:r><w:t>Lângă casetă</w:t></w:r><w:r><mc:AlternateContent><mc:Choice Requires="wps">'
        f'<w:drawing><wps:txbx>{box}</wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict><v:textbox>{box}'
        f'</v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>',
    ):
        end.addprevious(parse_xml(xml))
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == ["Din formular", "Preț nou 45", "Lângă casetă", "În casetă"]
    assert [b.label for b in result.blocks][-1] == "Text box"


def test_a_numbered_heading_is_no_list_item(tmp_path):
    document = Document()
    for paragraph in (document.add_heading("Obiectul contractului", 1), document.add_paragraph("Un punct")):
        paragraph._p.get_or_add_pPr().append(parse_xml(
            f'<w:numPr {W}><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'))
    heading, point = read_document(_save(document, tmp_path)).blocks
    assert heading.heading == 1 and not heading.bullet and point.bullet


def test_line_breaks_and_tabs_stay_inside_a_paragraph(tmp_path):
    document = Document()
    paragraph = document.add_paragraph("Rând unu")
    paragraph.add_run().add_break(WD_BREAK.LINE)
    paragraph.add_run("rând\tdoi")
    assert _texts(read_document(_save(document, tmp_path))) == ["Rând unu\nrând\tdoi"]


def test_cells_merged_down_repeat_and_merged_across_do_not_shift(tmp_path):
    document = Document()
    table = _table(document, [["Departament", "Nume", "Ore"], ["Vânzări", "Ana", "168"],
                              ["", "Dan", "152"], ["Total", "", "320"]])
    table.cell(1, 0).merge(table.cell(2, 0)).text = "Vânzări"
    table.cell(3, 0).merge(table.cell(3, 1)).text = "Total"
    rows = _tables(read_document(_save(document, tmp_path)))[0].rows
    assert rows == (("Departament", "Nume", "Ore"), ("Vânzări", "Ana", "168"),
                    ("Vânzări", "Dan", "152"), ("Total", "", "320"))


def test_short_rows_are_padded(tmp_path):
    document = Document()
    table = _table(document, [["A", "B", "C"], ["1", "2", "3"], ["4", "5", "6"]])
    last = table.rows[2]._tr
    last.remove(last.tc_lst[-1])
    assert _tables(read_document(_save(document, tmp_path)))[0].rows[2] == ("4", "5", "")


def _fill_table(table, rows):
    for row, values in zip(table.rows, rows):
        for cell, value in zip(row.cells, values):
            cell.text = value


def test_a_table_inside_a_cell_is_a_table_of_its_own(tmp_path):
    items = [["Nr.", "Denumire", "Cantitate"], ["1", "Ciment", "10"], ["2", "Nisip", "5"]]
    document = Document()
    outer = _table(document, [["Factura EXM 7", "Exemplu Logistic SRL"], ["", ""], ["Semnat", "Test Ioana"]])
    cell = outer.cell(1, 0)
    _fill_table(cell.add_table(3, 3), items)
    cell.add_paragraph("Total: 15")
    deep = outer.cell(1, 1).add_table(1, 2)
    deep.cell(0, 0).text = "Observații"
    _fill_table(deep.cell(0, 1).add_table(2, 2), [["Zi", "Ore"], ["Luni", "8"]])
    document.add_paragraph("După")
    result = read_document(_save(document, tmp_path))
    assert [table.rows for table in _tables(result)] == [
        (("Factura EXM 7", "Exemplu Logistic SRL"), ("Total: 15", ""), ("Semnat", "Test Ioana")),
        tuple(map(tuple, items)), (("Observații", ""),), (("Zi", "Ore"), ("Luni", "8"))]
    assert _tables(result)[1].titled and result.blocks[-1].text == "După"


def test_a_table_that_only_holds_others_in_place_is_not_shown(tmp_path):
    document = Document()
    outer = document.add_table(1, 2)
    for column, rows in enumerate(([["Nume", "Ore"], ["Ana", "168"]], [["Zi", "Ore"], ["Luni", "8"]])):
        _fill_table(outer.cell(0, column).add_table(2, 2), rows)
    header = document.sections[0].header
    letterhead = header.add_table(1, 1, 5000000)
    letterhead.cell(0, 0).text = "Exemplu Logistic SRL"
    _fill_table(letterhead.cell(0, 0).add_table(1, 2), [["Tel.", "0722 000 000"]])
    result = read_document(_save(document, tmp_path))
    assert [table.rows[1] for table in _tables(result)] == [("Ana", "168"), ("Luni", "8")]
    assert _texts(result) == ["Exemplu Logistic SRL\nTel. 0722 000 000"]  # A header stays one text.


@pytest.mark.parametrize("rows,bold,marked,titled", [
    ([["Nume", "Funcția", "Oraș"], ["Ana", "Șofer", "Pitești"]], False, False, True),
    ([["Nume", "Ore"], ["Ana", "168"], ["Dan", "152"]], False, False, True),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], False, False, False),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], True, False, True),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], False, True, True),
    ([["1", "Ana", "168"], ["2", "Dan", "152"]], False, False, False),
    ([["Nr.", "Nume", "1", "2"], ["1", "Ana", "8", "CO"], ["2", "Dan", "8", "8"]], False, False, True),
    ([["Nume", "Ore", "Zile"]], False, False, False),
    ([["Nume:", "Ore:"], ["Ana", "168"], ["Dan", "152"]], False, False, True),
    ([["Nume:", "Exemplu Ana"], ["Varsta:", "35"]], False, False, False),
    ([["Nume:", "Exemplu Ana", "Oras:", "Iasi"], ["Functia:", "Operator", "Strada:", "Lunga"]], False, False, False),
])
def test_the_first_row_holds_titles_only_when_it_looks_like_it(tmp_path, rows, bold, marked, titled):
    document = Document()
    table = _table(document, rows)
    if bold:
        for cell in table.rows[0].cells:
            cell.paragraphs[0].runs[0].bold = True
    if marked:
        table.rows[0]._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {W}/>"))
    assert _tables(read_document(_save(document, tmp_path)))[0].titled is titled


def test_a_picture_is_named_in_a_note(tmp_path):
    document = Document()
    document.add_paragraph("Text")
    document.element.body.sectPr.addprevious(parse_xml(
        f'<w:p {W} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<w:r><w:drawing><a:blip/></w:drawing></w:r></w:p>'))
    assert read_document(_save(document, tmp_path)).notes == ("Pictures are not shown.",)


def _numbers(tmp_path, cells, words="Situația plăților"):
    """The values of a column in a file; None for what stays text."""
    document = Document()
    document.add_paragraph(words)
    _table(document, [["Denumire", "Valoare"], *[["Ciment", cell] for cell in cells]])
    result = read_document(_save(document, tmp_path))
    values = [read_value(row[1], result.separators) for row in _tables(result)[0].rows[1:]]
    return [None if value.kind == "text" else float(value.data) for value in values]


@pytest.mark.parametrize("cells,numbers", [
    (["1,000", "2,000", "1,250", "32,50", "4.250,00"], [1, 2, 1.25, 32.5, 4250]),
    (["2.000", "1.250", "32.50 lei", "65.00 lei"], [None, None, 32.5, 65]),
    (["1.250 lei", "85.50 lei"], [None, 85.5]),
    (["162.750", "7.5 h"], [None, None]),
    (["7.459 lei", "338.04 lei", "1,250.00 lei"], [7.459, 338.04, 1250]),
    (["2.000", "145.90"], [None, 145.9]),
    (["2.000", "145.90", "1,250.00"], [2, 145.9, 1250]),
    (["7.850", "12.300 lei"], [7850, 12300]),
    (["7.850", "1,000"], [7850, None]),
    (["8", "7.5", "160.5"], [8, 7.5, 160.5]),
    (["12.300", "7.850", "1.1"], [None, None, 1.1]),
    (["7,5", "12.300", "1.1"], [7.5, 12300, None]),
    (["4.250,00", "4,250.00", "7.850", "1,000", "7,5", "7.5"], [4250, 4250, None, None, 7.5, 7.5]),
    (["1250,000", "1.250.000", "0,125"], [1250, 1250000, .125]),
    (["1,000", "32,50", "7,850 lei"], [1, 32.5, None]),  # The other half of a contract can be English.
    (["7,850 lei", "0,05%", "4.250,00"], [7.85, .0005, 4250]),
])
def test_numbers_in_a_romanian_file(tmp_path, cells, numbers):
    """What proves the decimal sign decides. A single sign before three digits proves nothing."""
    assert _numbers(tmp_path, cells) == numbers


@pytest.mark.parametrize("words,cells,numbers", [
    ("Foaie de prezenta, luna septembrie", ["160", "152,5", "147,5"], [160, 152.5, 147.5]),
    ("Situatie cheltuieli", ["32,50", "1250,00", "1.325"], [32.5, 1250, 1325]),
    ("Situatie cheltuieli", ["1.325", "12.400"], [None, None]),
    ("Payroll in lei", ["7,850 lei", "12,400"], [7850, 12400]),
    ("Payroll", ["7,850", "7.850", "7.5"], [7850, None, 7.5]),
    ("Weights, see sections 10,12 and 14", ["3.125", "7,850"], [None, 7850]),
    ("Interest is 0,05% per day", ["7.850"], [7850]),
])
def test_numbers_in_files_without_romanian_letters(tmp_path, words, cells, numbers):
    assert _numbers(tmp_path, cells, words) == numbers


def test_numbers_in_the_text_prove_the_style_too(tmp_path):
    document = Document()
    document.add_paragraph("Bon fiscal. Motorină 45.320 litri x 7.459 lei = 338.04 lei.")
    style = read_document(_save(document, tmp_path)).separators
    assert [read_value(text, style).kind for text in ("338.04 lei", "7.459 lei", "45.320")] == ["number", "text", "text"]


def test_a_pdf_timesheet_gives_every_person_on_every_page(tmp_path):
    result = read_document(timesheet(tmp_path / "pontaj.pdf"))
    tables = _tables(result)
    assert [len(t.rows) for t in tables] == [5, 5, 5] and all(t.titled for t in tables)
    assert {t.rows[0] for t in tables} == {("Nr.", "Nume", "Ore lucrate")}
    people = [row for t in tables for row in t.rows[1:]]
    assert people == [(str(i + 1), f"Exemplu Persoana{i + 1}", str(150 + i)) for i in range(12)]
    assert [b.label for b in result.blocks if isinstance(b, TextBlock) and b.label] == ["Page 2", "Page 3"]
    first_page = [b.text if isinstance(b, TextBlock) else "table" for b in result.blocks[:3]]
    assert first_page == ["Foaie de pontaj pentru luna septembrie 2026", "table", "Semnat"]


def test_a_pdf_cell_merged_down_repeats(tmp_path):
    rows = [["Dept", "Name", "Hours"], ["Sales", "Ana", "168"], ["", "Dan", "152"]]
    path = write_pdf(tmp_path / "merged.pdf", [
        text(60, 780, "Hours worked in September 2026 by department")
        + table(60, 760, [80, 80, 60], rows, merged_down={(2, 0)})])
    assert _tables(read_document(path))[0].rows == (
        ("Dept", "Name", "Hours"), ("Sales", "Ana", "168"), ("Sales", "Dan", "152"))


def test_a_frame_around_text_is_not_a_table(tmp_path):
    frame = line(60, 780, 460, 780) + line(60, 690, 460, 690) + line(60, 690, 60, 780) + line(460, 690, 460, 780)
    sentence = "This agreement is made between two invented companies."
    result = read_document(write_pdf(tmp_path / "frame.pdf", [frame + text(72, 760, sentence)]))
    assert not _tables(result) and _texts(result) == [sentence]


def test_a_page_without_text_is_named(tmp_path):
    path = write_pdf(tmp_path / "part.pdf", [text(60, 780, "A first page with enough words to be read here."), b""])
    assert read_document(path).notes == ("Page 2 has no text that can be selected, so it is not shown.",)


def test_one_bad_file_does_not_stop_the_others(tmp_path):
    good = Document()
    good.add_paragraph("Un contract bun.")
    paths = [write_pdf(tmp_path / "scan.pdf", [b""]), _save(good, tmp_path, "bun.docx"), tmp_path / "stricat.docx",
             tmp_path / "lipsa.docx",
             write_pdf(tmp_path / "secret.pdf", [text(60, 780, "Locked words " * 5)], password="x")]
    paths[2].write_bytes(b"not a word file")
    documents, problems = read_documents(paths)
    assert [d.name for d in documents] == ["bun.docx"]
    assert [p.split(":")[0] for p in problems] == ["scan.pdf", "stricat.docx", "lipsa.docx", "secret.pdf"]
    assert "Scanned PDFs cannot be read" in problems[0] and "password" in problems[3]


def test_reading_can_be_cancelled_and_reports_progress(tmp_path):
    good = Document()
    good.add_paragraph("Text")
    paths = [_save(good, tmp_path, f"{i}.docx") for i in range(3)]
    seen = []
    documents, _ = read_documents(paths, cancelled=lambda: len(seen) == 2,
                                  progress=lambda done, total: seen.append((done, total)))
    assert seen == [(0, 3), (1, 3)] and len(documents) == 1


@pytest.mark.parametrize("name,size,words", [("x.docx", 11, "50 MB"), ("x.txt", 1, "Word file or a PDF"),
                                             ("x.docx", 0, "empty"), ("x.DOC", 1, "save it as .docx")])
def test_files_outside_the_limits_are_refused(tmp_path, monkeypatch, name, size, words):
    monkeypatch.setattr(reading, "EXTRACTION_MAX_FILE_BYTES", 10)
    path = tmp_path / name
    path.write_bytes(b"x" * size)
    with pytest.raises(PickError, match=words):
        read_document(path)


def test_reading_never_changes_the_file(tmp_path):
    document = Document()
    document.add_paragraph("Text")
    path = _save(document, tmp_path)
    before = path.read_bytes(), path.stat().st_mtime_ns
    read_document(path)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_footnotes_are_shown(tmp_path):
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    document = Document()
    document.add_paragraph("Text cu notă")
    xml = (f'<w:footnotes {W}><w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote><w:footnote w:id="1"><w:p>'
           '<w:r><w:t>Nota de subsol</w:t></w:r></w:p></w:footnote></w:footnotes>')
    part = Part(PackURI("/word/footnotes2.xml"),  # The name is free; the link says what it is.
                "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                xml.encode("utf-8"), document.part.package)
    document.part.relate_to(part, RELATIONSHIP_TYPE.FOOTNOTES)
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == ["Text cu notă", "Nota de subsol"]
    assert result.blocks[-1].label == "Footnote"


def test_a_page_full_of_small_shapes_is_read_quickly(tmp_path):
    import time
    shapes = b"".join(box(60 + i % 80 * 6, 100 + i // 80 * 6, 64 + i % 80 * 6, 104 + i // 80 * 6) for i in range(6000))
    path = write_pdf(tmp_path / "shapes.pdf", [shapes + text(60, 800, "Un plan cu multe forme mici")])
    started = time.perf_counter()
    assert _texts(read_document(path)) == ["Un plan cu multe forme mici"] and time.perf_counter() - started < 6


def test_a_long_word_file_is_read_quickly(tmp_path):
    """python-docx searches every style for every paragraph; a long file once took a minute."""
    import time
    document = Document()
    for i in range(600):
        document.add_paragraph(f"Articolul {i}. Termenul de plată este de 30 de zile.")
    table = document.add_table(rows=150, cols=8)
    for r, tr in enumerate(table._tbl.tr_lst):
        for c, tc in enumerate(tr.tc_lst):
            tc.p_lst[0].add_r().text = f"{r}.{c}"
    path = _save(document, tmp_path)
    started = time.perf_counter()
    result = read_document(path)
    assert time.perf_counter() - started < 3 and len(result.blocks) == 601


TWO_ROWS = [["Nr.", "Nume", "Zilele lunii", "", "", "Total"], ["", "", "1", "2", "3", ""],
            ["1", "Exemplu Ana", "8", "CO", "8", "16"], ["2", "Test Bogdan", "8", "8", "", "16"]]
NAMED = [["Lista angajatilor", "", ""], ["Nume", "Functia", "Ore"], ["Exemplu Ana", "Operator", "168"],
         ["Test Bogdan", "Sofer", "152"]]
GROUPS = [["Depozit", "Exemplu Ana", "Operator"], ["", "Test Bogdan", "Sofer"], ["Birou", "Model Dan", "Contabil"]]


def _merged(tmp_path, kind, rows, down=(), across=()):
    """The same table as a Word file or a PDF. down and across: (first row, first column, last row or column)."""
    if kind == "pdf":
        return write_pdf(tmp_path / "merged.pdf", [text(60, 780, "Pontaj") + table(
            60, 760, [90] * len(rows[0]), rows,
            merged_down={(r, c) for first, c, last in down for r in range(first + 1, last + 1)},
            merged_across={(r, c) for r, first, last in across for c in range(first + 1, last + 1)})])
    document = Document()
    made = _table(document, rows)
    for first, c, last in down:
        made.cell(first, c).merge(made.cell(last, c)).text = rows[first][c]
    for r, first, last in across:
        made.cell(r, first).merge(made.cell(r, last)).text = rows[r][first]
    return _save(document, tmp_path)


@pytest.mark.parametrize("kind", ["word", "pdf"])
def test_titles_fill_as_many_rows_as_their_merged_cells(tmp_path, kind):
    found, = _tables(read_document(_merged(
        tmp_path, kind, TWO_ROWS, down=[(0, 0, 1), (0, 1, 1), (0, 5, 1)], across=[(0, 2, 4)])))
    assert found.titled and found.title_rows == 2
    assert found.titles == ("Nr.", "Nume", "1", "2", "3", "Total")
    assert found.rows[0] == ("Nr.", "Nume", "Zilele lunii", "", "", "Total")
    assert [found.span(0, c) for c in (1, 2, 4, 5)] == [(1, 1), (2, 4), (2, 4), (5, 5)]
    assert found.rows[2:] == tuple(map(tuple, TWO_ROWS[2:]))


@pytest.mark.parametrize("kind", ["word", "pdf"])
def test_a_line_over_the_whole_table_stands_above_the_titles(tmp_path, kind):
    found, = _tables(read_document(_merged(tmp_path, kind, NAMED, across=[(0, 0, 2)])))
    assert found.titled and found.title_rows == 2 and found.titles == ("Nume", "Functia", "Ore")
    assert found.rows == tuple(map(tuple, NAMED)) and found.span(0, 1) == (0, 2)


@pytest.mark.parametrize("kind", ["word", "pdf"])
def test_a_group_of_rows_is_not_a_title(tmp_path, kind):
    found, = _tables(read_document(_merged(tmp_path, kind, GROUPS, down=[(0, 0, 1)])))
    assert not found.titled and found.titles == ("", "", "")
    assert found.rows[1] == ("Depozit", "Test Bogdan", "Sofer")


def test_rows_that_word_repeats_on_every_page_are_titles(tmp_path):
    document = Document()
    made = _table(document, [["Nume", "Ore"], ["complet", "h"], ["Ana", "168"]])
    for row in made.rows[:2]:
        row._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {W}/>"))
    found, = _tables(read_document(_save(document, tmp_path)))
    assert found.title_rows == 2 and found.titles == ("complet", "h")


def test_deleted_rows_and_broken_merge_marks_do_no_harm(tmp_path):
    document = Document()
    made = _table(document, [["vechi", "vechi"], ["Nume", "Ore"], ["Ana", "168"], ["", "152"]])
    for row in made.rows[:2]:
        row._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {W}/>"))
    made.rows[0]._tr.trPr.append(parse_xml(f'<w:del {W} w:id="1" w:author="a"/>'))
    made.cell(3, 0)._tc.get_or_add_tcPr().append(parse_xml(f"<w:vMerge {W}/>"))  # Nothing above it is merged.
    found, = _tables(read_document(_save(document, tmp_path)))
    assert found.title_rows == 1 and found.rows == (("Nume", "Ore"), ("Ana", "168"), ("", "152"))


def _word_grid(document, widths, rows):
    """A table from raw XML; rows hold (columns covered, text)."""
    xml = f"<w:tbl {W}><w:tblPr/><w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"
    for row in rows:
        xml += "<w:tr>" + "".join(
            f'<w:tc><w:tcPr><w:gridSpan w:val="{span}"/></w:tcPr><w:p><w:r><w:t>{value}</w:t></w:r></w:p></w:tc>'
            for span, value in row) + "</w:tr>"
    document.element.body.sectPr.addprevious(parse_xml(xml + "</w:tbl>"))


def test_a_border_moved_by_a_hair_does_not_split_a_column(tmp_path):
    document = Document()
    _word_grid(document, [2000, 60, 1000], [[(1, "Nume"), (2, "Ore")], [(2, "Ana"), (1, "168")], [(1, "Dan"), (2, "152")]])
    _word_grid(document, [2000, 60, 1000], [[(1, "Nume"), (1, "x"), (1, "Ore")], [(1, "Ana"), (1, ""), (1, "168")]])
    split, kept = _tables(read_document(_save(document, tmp_path)))
    assert split.rows == (("Nume", "Ore"), ("Ana", "168"), ("Dan", "152")) and split.wide == frozenset()
    assert kept.rows == (("Nume", "x", "Ore"), ("Ana", "", "168"))
    rows = [["Nume", "Ore"], ["Ana", "168"], ["Dan", "152"]]
    path = write_pdf(tmp_path / "hair.pdf", [text(60, 780, "Pontaj") + b"".join(
        table(60, 760 - 28 * r, [100 + 5 * (r == 1), 80 - 5 * (r == 1)], [row]) for r, row in enumerate(rows))])
    assert _tables(read_document(path))[0].rows == tuple(map(tuple, rows))


def test_a_word_grid_can_list_more_columns_than_the_rows_use(tmp_path):
    document = Document()
    _word_grid(document, [2000, 1000, 40, 1000, 40], [[(1, "Nume"), (1, "Ore")], [(1, "Ana"), (1, "168")]])
    assert _tables(read_document(_save(document, tmp_path)))[0].rows == (("Nume", "Ore"), ("Ana", "168"))


def test_people_in_wide_cells_never_become_titles(tmp_path):
    """The lower part of a table can have a finer grid than the upper part."""
    document = Document()
    people = [["Nume", "Functia", "Orasul"], ["Ana", "Operator", "Iasi"], ["Dan", "Sofer", "Cluj"]]
    _word_grid(document, [900] * 6, [[(2, value) for value in row] for row in people]
               + [[(1, value) for value in "Unu Doi Trei Patru Cinci Sase".split()]] * 2)
    _word_grid(document, [900] * 4, [[(4, "Date personale")], [(2, "Nume:"), (2, "Exemplu Ana")],
                                     [(1, "Varsta:"), (1, "35"), (1, "Oras:"), (1, "Iasi")]])
    table, form = _tables(read_document(_save(document, tmp_path)))
    assert table.titled and table.title_rows == 1 and table.titles == ("Nume", "", "Functia", "", "Orasul", "")
    assert [row[0] for row in table.rows[1:3]] == ["Ana", "Dan"]
    assert not form.titled


def test_a_long_group_of_rows_offers_its_first_row_as_titles(tmp_path):
    rows = [["Depozit" if not i else "", f"Exemplu Ana{i}", "Operator"] for i in range(5)] + [["Birou", "Test Dan", "Sofer"]]
    found, = _tables(read_document(_merged(tmp_path, "word", rows, down=[(0, 0, 4)])))
    assert not found.titled and found.heads == 1


@pytest.mark.parametrize("rows", [
    [["13", "Exemplu Ana", "8", "CO", "8"], ["14", "Test Bogdan", "8", "8", "8"], ["15", "Model Dan", "CO", "8", "8"]],
    [["Exemplu Ana", "CO", "8"], ["Test Bogdan", "8", "CO"], ["Model Dan", "8", "8"], ["Test Ioana", "8", "8"],
     ["Fictiv Dan", "8", "8"], ["Model Irina", "8", "8"]],
])
def test_a_person_with_a_code_among_hours_is_no_title(tmp_path, rows):
    """The second page of a timesheet begins with a person. CO above hours is no title."""
    document = Document()
    _table(document, rows)
    found, = _tables(read_document(_save(document, tmp_path)))
    assert not found.titled and found.rows == tuple(map(tuple, rows))


def _information(tmp_path, above, bold=False):
    """Titles and people below rows such as "Luna: septembrie 2026"; above holds (columns, text)."""
    document = Document()
    titles = [(1, value) for value in ("Nr.", "Nume", "1", "2", "Total")]
    people = [[(1, value) for value in (str(i), f"Exemplu Ana{i}", "8", "8", str(150 + i))] for i in range(1, 8)]
    _word_grid(document, [900] * 5, [*above, titles, *people])
    table = document.tables[0]
    if bold:
        for cell in table.rows[len(above)].cells:
            cell.paragraphs[0].runs[0].bold = True
    return _tables(read_document(_save(document, tmp_path)))[0]


@pytest.mark.parametrize("above,bold", [(above, bold) for bold in (False, True) for above in (
    [[(5, "FOAIE DE PREZENTA")]], [[(5, "FOAIE DE PREZENTA")], [(1, "Luna:"), (4, "septembrie 2026")]],
    [[(3, "Unitatea: EXEMPLU SRL"), (2, "Luna: septembrie 2026")]],
    [[(4, "Unitatea: EXEMPLU SRL"), (1, "Luna: septembrie 2026")]],
)] + [([[(1, "Unitatea"), (2, "EXEMPLU SRL"), (1, "Luna"), (1, "septembrie 2026")]], True)])
def test_rows_with_information_above_the_titles(tmp_path, above, bold):
    found = _information(tmp_path, above, bold)
    assert found.titled and found.title_rows == len(above) + 1 and found.titles == ("Nr.", "Nume", "1", "2", "Total")
    assert [row[1] for row in found.rows[found.title_rows:]] == [f"Exemplu Ana{i}" for i in range(1, 8)]


def test_information_above_a_table_of_words(tmp_path):
    """One title with a colon is still a title, so the first person never goes into the titles."""
    people = [[(1, "Exemplu Ana"), (1, "Operator"), (1, "Iasi")], [(1, "Test Bogdan"), (1, "Sofer"), (1, "Cluj")]]
    document = Document()
    _word_grid(document, [2000] * 3, [[(2, "Unitatea: EXEMPLU SRL"), (1, "Luna: septembrie 2026")],
                                      [(1, "Nume"), (1, "Functia"), (1, "Orasul")], *people])
    _word_grid(document, [2000] * 3, [[(1, "Nume"), (1, "Functia"), (1, "Locul: orasul")], *people])
    first, second = _tables(read_document(_save(document, tmp_path)))
    assert first.titles == ("Nume", "Functia", "Orasul") and first.title_rows == 2
    assert second.titles == ("Nume", "Functia", "Locul: orasul") and second.title_rows == 1


BUDGET = [["", "Ianuarie", "Februarie"], ["Venituri totale", "120.000", "135.000"], ["din vanzari", "90.000", "100.000"],
          ["din servicii", "30.000", "35.000"]]


@pytest.mark.parametrize("rows,bold", [
    (BUDGET, (0, 1)), (BUDGET, (1,)),
    ([["Nr.", "Nume", "", "Ore"], ["1", "Exemplu Ana", "Director", "168"], ["2", "Test Bogdan", "Sofer", "152"], ["3", "Model Dan", "Contabil", "176"]], (0, 1)),
    ([["Nume", "", "Ore"], ["Exemplu Ana", "Director", "168"], ["Test Bogdan", "Sofer", "152"], ["Model Dan", "Contabil", "176"]], (1,)),
    ([["Produs", "", "Pret"], ["Ciment", "nou", "32,50"], ["Nisip", "", "80,00"], ["Var", "", "45,90"]], (0, 1)),
    ([["Nume", "", "Orasul"], ["Exemplu Ana", "Director", "Iasi"], ["Test Bogdan", "Sofer", "Iasi"], ["Model Dan", "Sofer", "Cluj"]], (1,)),
])
def test_a_bold_line_below_the_titles_stays_a_row(tmp_path, rows, bold):
    """A total, the manager or an offer in bold. The titles above have an empty place."""
    document = Document()
    drawn = _table(document, rows)
    for row in bold:
        for cell in drawn.rows[row].cells:
            for run in cell.paragraphs[0].runs:
                run.bold = True
    found, = _tables(read_document(_save(document, tmp_path)))
    assert found.titled and found.title_rows == 1 and found.titles == tuple(rows[0])


def test_a_bold_person_in_a_table_without_titles_stays_a_row(tmp_path):
    document = Document()
    rows = [["1", "Exemplu Ana", "", "168"], ["2", "Test Bogdan", "", "152"], ["3", "Model Dan", "Contabil", "176"], ["4", "Fictiv Irina", "Sofer", "160"]]
    for cell in _table(document, rows).rows[2].cells:
        cell.paragraphs[0].runs[0].bold = True
    found, = _tables(read_document(_save(document, tmp_path)))
    assert not found.titled


def test_a_title_row_with_an_empty_corner_stays_the_title_row(tmp_path):
    document = Document()
    _table(document, [["", "Ianuarie", "Februarie"], ["Ana", "100", "200"], ["Dan", "110", "210"]])
    _table(document, [["Nume", "", "Orasul"], ["Ana", "Operator", "Iasi"], ["Dan", "Sofer", "Cluj"]])
    first, second = _tables(read_document(_save(document, tmp_path)))
    assert first.titles == ("", "Ianuarie", "Februarie") and second.titles == ("Nume", "", "Orasul")


@pytest.mark.parametrize("shift", [60, 170, 450, 850])
def test_a_border_moved_by_hand_does_not_split_a_column(tmp_path, shift):
    """Word adds a grid line for the moved border. Every row still has its three cells."""
    document = Document()
    rows = [["Nume", "Ore", "Zile"], ["Ana", "168", "0"], ["Dan", "152", "2"], ["Ion", "176", "0"], ["Total", "496"]]
    spans = [(1, 2, 1), (1, 2, 1), (2, 1, 1), (1, 2, 1), (1, 3)]
    _word_grid(document, [4000, shift, 2000 - shift, 2000], [list(zip(*pair)) for pair in zip(spans, rows)])
    found, = _tables(read_document(_save(document, tmp_path)))
    assert found.rows == (*map(tuple, rows[:4]), ("Total", "496", "")) and found.span(4, 1) == (1, 2)


def test_vertical_text_reads_in_its_own_direction(tmp_path):
    rows = [["Nr.", "Nume", "", "", ""], ["1", "Exemplu Ana", "160", "4", "2"], ["2", "Test Bogdan", "152", "", "1"]]
    path = write_pdf(tmp_path / "vertical.pdf", [
        table(60, 760, [40, 110, 40, 40, 40], rows) + text(222, 734, "Total ore", 90, 6)
        + text(260, 734, "Ore de", 90, 6) + text(268, 734, "noapte", 90, 6) + text(302, 758, "Zile CO", -90, 6)
        + text(30, 300, "Formular intern", 90) + text(60, 600, "Semnat")])
    result = read_document(path)
    assert _tables(result)[0].titles == ("Nr.", "Nume", "Total ore", "Ore de noapte", "Zile CO")
    assert _tables(result)[0].rows[1:] == tuple(map(tuple, rows[1:]))
    assert sorted(_texts(result)) == ["Formular intern", "Semnat"]


def test_letters_printed_twice_count_once(tmp_path):
    rows = [["Nume", "Ore"], ["Exemplu Ana", ""], ["Test Bogdan", "188"]]
    path = write_pdf(tmp_path / "twice.pdf", [
        text(60, 780, "Total 1.680 lei, colleg") + text(60.3, 780, "Total 1.680 lei, colleg")
        + table(60, 760, [110, 60], rows) + text(174, 721, "160") + text(174.25, 721.2, "160")])
    result = read_document(path)
    assert _texts(result) == ["Total 1.680 lei, colleg"]
    assert _tables(result)[0].rows == (("Nume", "Ore"), ("Exemplu Ana", "160"), ("Test Bogdan", "188"))


def test_a_letter_on_the_same_letter_by_chance_is_no_second_print(tmp_path):
    """The hidden end of a long name runs under the next cell."""
    import pdfplumber

    def places(value):
        with pdfplumber.open(write_pdf(tmp_path / "place.pdf", [text(100, 700, value)])) as pdf:
            return [letter["x0"] for letter in pdf.pages[0].chars]
    name, job = "Model Cristina-Alexandrina", "Contabil"
    shift = places(name)[-1] - places(job)[4]  # The last a of the name lies on the a of the job.
    content = table(96, 712, [shift, 80, 60], [["", "", "176"], ["Test Bogdan", "Sofer", "152"]])
    content += text(100, 700, name) + text(100 + shift, 700, job)
    found, = _tables(read_document(write_pdf(tmp_path / "chance.pdf", [content])))
    assert found.rows == ((name, job, "176"), ("Test Bogdan", "Sofer", "152"))


def test_letters_printed_twice_one_by_one_count_once(tmp_path):
    letters = b"".join(text(60 + 7 * i + shift, 700, letter) for i, letter in enumerate("Total188") for shift in (0, .3))
    assert _texts(read_document(write_pdf(tmp_path / "each.pdf", [letters + text(60, 650, "8") * 2])))[0].replace(" ", "") == "Total188"
    assert _texts(read_document(tmp_path / "each.pdf"))[1] == "8"


def test_a_watermark_stays_out_of_the_values(tmp_path):
    rows = [["Nr.", "Nume", "Ore"], *[[str(i), f"Exemplu Ana{i}", str(150 + i)] for i in range(1, 9)]]
    plain = text(60, 780, "Pontaj pentru luna septembrie") + table(60, 760, [60, 200, 160], rows)
    expected = read_document(write_pdf(tmp_path / "plain.pdf", [plain]))
    result = read_document(write_pdf(tmp_path / "mark.pdf", [text(90, 520, "CONFIDENTIAL", 35, 60) + plain]))
    assert result.blocks == expected.blocks
    assert result.notes == ("Slanted text, such as a watermark, is not shown.",) and expected.notes == ()


@pytest.mark.parametrize("angle,marked", [(90, True), (90, False), (270, False)])
def test_a_wide_page_turned_sideways_reads_like_an_upright_one(tmp_path, angle, marked):
    """Turning leaves tiny rounding differences in long lines. They once cost most of the rows."""
    rows = [["Nr.", "Nume", "Ore", "Zile", "Total"], *[[str(i), f"Exemplu Ana{i}", "8", "CO", str(150 + i)] for i in range(1, 11)]]
    edges = [157.16, 217.56, 398.16, 493.66, 589.16, 684.73]
    top, bottom = 519.28, 519.28 - 28 * len(rows)
    old = text(160, 540, "Varianta veche") + line(158, 542.3, 222, 542.3)  # Struck through.
    content = text(160, 560, "Pontaj pentru luna septembrie") + old + b"".join(
        line(edges[0], top - 28 * r, edges[-1], top - 28 * r) for r in range(len(rows) + 1)) + b"".join(
        line(x, top, x, bottom) for x in edges) + b"".join(
        text(edges[c] + 4, top - 28 * r - 11, value) for r, row in enumerate(rows) for c, value in enumerate(row))

    def turn(writer):
        page = writer.pages[0]
        page.rotate(angle)
        page.transfer_rotation_to_content()
        if marked:  # The file says that viewers must turn the page back.
            page.rotate(270)
    wide = 841.8898, 595.2756
    expected = read_document(write_pdf(tmp_path / "upright.pdf", [content], size=wide))
    result = read_document(write_pdf(tmp_path / "turned.pdf", [content], change=turn, size=wide))
    assert _tables(result)[0].rows == tuple(map(tuple, rows)) and result.blocks == expected.blocks
    assert _texts(result) == ["Pontaj pentru luna septembrie"] and result.notes == expected.notes == (STRUCK,)


def test_two_numbers_apart_never_become_one(tmp_path):
    """Under each other in a cell, or wide apart without a line between them."""
    rows = [["Lucrare", "Cantitate si pret"], ["Montaj", "2\n150,50"], ["Zugraveli", ""], ["Suma", "12 345,50"]]
    path = write_pdf(tmp_path / "apart.pdf", [table(60, 760, [110, 200], rows) + text(174, 693, "5")
                                              + text(260, 693, "150,00") + text(60, 600, "Gresie 3") + text(160, 600, "150,00")])
    result = read_document(path)
    found = [row[1] for row in _tables(result)[0].rows[1:]]
    assert found == ["2\n150,50", "5\t150,00", "12 345,50"] and _texts(result) == ["Gresie 3\t150,00"]
    assert [read_value(cell, result.separators).kind for cell in found] == ["text", "text", "number"]


def test_a_raised_mark_does_not_join_its_number(tmp_path):
    document = Document()
    table = _table(document, [["Nume", "Ore"], ["Ana", "168"], ["Dan", "49"], ["Total", "120 m"]])
    for row, mark in ((1, "1"), (2, "99"), (3, "2")):
        table.cell(row, 1).paragraphs[0].add_run(mark).font.superscript = True
    formula = document.add_paragraph("CO")
    formula.add_run("2").font.subscript = True
    word = read_document(_save(document, tmp_path))
    assert [row[1] for row in _tables(word)[0].rows] == ["Ore", "168\u00b9", "49\u2079\u2079", "120 m\u00b2"]
    assert _texts(word) == ["CO\u2082"]
    rows = [["Nume", "Ore"], ["Ana", ""], ["Dan", "152"], ["Total", ""]]
    path = write_pdf(tmp_path / "mark.pdf", [
        ruled(60, 760, [110, 90], rows) + text(174, 720, "168", size=11) + text(192.4, 724, "12", size=7)
        + text(174, 664, "234,50", size=11) + text(207.8, 667.6, "1", size=7) + text(60, 600, "Litera mica 2026", size=7)
        + text(60, 580, "Pret 100 lei", size=11)])
    pdf = read_document(path)
    assert [row[1] for row in _tables(pdf)[0].rows] == ["Ore", "168\u00b9\u00b2", "152", "234,50\u00b9"]
    assert _texts(pdf) == ["Litera mica 2026", "Pret 100 lei"]
    assert [read_value(row[1], pdf.separators).kind for row in _tables(pdf)[0].rows[1:]] == ["text", "number", "text"]


STRUCK = "Struck-through text is not shown."


def test_struck_and_hidden_text_in_word_is_left_out(tmp_path):
    document = Document()
    price = document.add_paragraph("Preț: ")
    price.add_run("450").font.strike = True
    price.add_run("390 lei")
    table = _table(document, [["Produs", "Preț"], ["Masă", ""], ["Scaun", "85 lei"]])
    cell = table.cell(1, 1).paragraphs[0]
    cell.add_run("450").font.double_strike = True
    cell.add_run(" 390 lei")
    secret = document.add_paragraph("Salariu: ")
    secret.add_run("5000").font.hidden = True
    secret.add_run("7850")
    document.add_paragraph().add_run("Anulat").font.strike = True
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == ["Preț: 390 lei", "Salariu: 7850"]
    assert _tables(result)[0].rows == (("Produs", "Preț"), ("Masă", "390 lei"), ("Scaun", "85 lei"))
    assert result.notes == (STRUCK,)


@pytest.mark.parametrize("before,struck,after,shown", [
    ("12", " 15 ", "30", "12  30"), ("1", "5", "68", "168"), ("Exemplu", " ", "Ana", "Exemplu Ana"),
    ("Masă", " veche\n", "nouă", "Masă \nnouă")])
def test_the_spaces_around_struck_text_stay(tmp_path, before, struck, after, shown):
    """Else two numbers with a struck one between them would grow together."""
    document = Document()
    paragraph = document.add_paragraph(before)
    paragraph.add_run(struck).font.strike = True
    paragraph.add_run(after)
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == [shown] and result.notes == ((STRUCK,) if struck.strip() else ())


def test_a_style_can_strike_hide_or_raise_text(tmp_path):
    """Programs that compare contracts mark deleted text with a style."""
    document = Document()
    for name, change in (("Deletion", "strike"), ("Note mark", "superscript"), ("Instruction", "hidden")):
        setattr(document.styles.add_style(name, WD_STYLE_TYPE.CHARACTER).font, change, True)
    document.styles.add_style("Old text", WD_STYLE_TYPE.PARAGRAPH).font.strike = True
    paragraph = document.add_paragraph("Termen: ")
    paragraph.add_run("30", style="Deletion")
    paragraph.add_run("45", style="Instruction")
    paragraph.add_run("60 de zile")
    paragraph.add_run("1", style="Note mark")
    paragraph.add_run(" lucrătoare", style="Deletion").font.strike = False
    document.add_paragraph("Clauza veche", style="Old text")
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == ["Termen: 60 de zile\u00b9 lucrătoare"] and result.notes == (STRUCK,)


def _strike(row):
    for cell in row.cells:
        for run in cell.paragraphs[0].runs:
            run.font.strike = True


def test_a_row_that_is_struck_as_a_whole_is_left_out(tmp_path):
    document = Document()
    table = _table(document, [["Raion", "Produs", "Preț"], ["Raion", "Articol", "Preț vechi"], ["Mobilă", "Masă", "390"],
                              ["Haine", "Palton", "250"], ["", "Fustă", "120"], ["Jucării", "Mașinuță", "45"]])
    for row in table.rows[:2]:
        row._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {W}/>"))
    table.cell(3, 0).merge(table.cell(4, 0)).text = "Haine"
    for row in (1, 3):
        _strike(table.rows[row])
    result, = _tables(read_document(_save(document, tmp_path)))
    assert result.titles == ("Raion", "Produs", "Preț") and result.title_rows == 1
    assert result.rows[1:] == (("Mobilă", "Masă", "390"), ("", "Fustă", "120"), ("Jucării", "Mașinuță", "45"))


def test_struck_text_in_a_pdf_is_left_out(tmp_path):
    """Word prints a thin box through the letters and Excel a line. Else 450 390 lei would be one number."""
    rows = [["Produs", "Pret", "Buc."], ["Masa", "", "3"], ["Scaun", "", "12"], ["Dulap", "1.250 lei", "\n1"], ["", "", ""], ["Raft", "99 lei", "2"]]
    content = table(60, 760, [110, 90, 23], rows)
    for x, words, width in ((64, "Pat", 13), (174, "500 lei", 27.5), (264, "1", 5)):  # A row that is struck as a whole.
        content += text(x, 637, words) + line(x, 639.3, x + width, 639.3)
    content += text(174, 721, "450") + box(174, 723, 189, 723.5, "0 0 0") + text(191.5, 721, "390 lei")
    content += text(174, 693, "85") + line(174, 695.3, 184, 695.3) + text(186.5, 693, "79 lei")
    content += line(261.5, 667.5, 281.5, 667.5) + text(261.5, 665.2, "1500")  # As wide as its cell.
    content += text(60, 600, "Oferta veche") + line(60, 602.3, 111, 602.3)
    content += text(60, 580, "Oferta noua") + line(60, 579, 108, 579) + text(60, 560, "Total 5 lei") + line(40, 562.3, 300, 562.3)
    content += text(60, 540, "Cota 4850") + line(83, 542.3, 114, 542.3) + line(50, 542.3, 78, 542.3)  # Lines of a drawing.
    result = read_document(write_pdf(tmp_path / "taiat.pdf", [content]))
    assert [row for row in _tables(result)[0].rows[1:]] == [
        ("Masa", "390 lei", "3"), ("Scaun", "79 lei", "12"), ("Dulap", "1.250 lei", "1"), ("Raft", "99 lei", "2")]
    assert _texts(result) == ["Oferta noua", "Total 5 lei", "Cota 4850"] and result.notes == (STRUCK,)


@pytest.mark.parametrize("thick", [2, 4.5, 6])
def test_a_thick_line_below_the_titles_is_a_line(tmp_path, thick):
    """Word prints thick borders as filled boxes. A highlight looks the same, but has text in it."""
    rows = [["Nr.", "Nume", "Ore"], ["1", "Exemplu Ana", "168"], ["2", "Test Bogdan", "152"]]
    content = table(60, 760, [40, 110, 60], rows, merged_down=[(1, 0), (1, 1), (1, 2)], sides=False)
    for x1, y1, x2, y2 in ((60, 732, 270, 732), (60, 676, 60, 760), (270, 676, 270, 760)):
        content += box(x1 - thick / 2, y1 - thick / 2, x2 + thick / 2, y2 + thick / 2, "0 0 0")
    assert _tables(read_document(write_pdf(tmp_path / "gros.pdf", [content])))[0].rows == tuple(map(tuple, rows))


def test_a_marker_and_a_cross_in_a_box_strike_nothing(tmp_path):
    marker = b"q 1 1 0 RG 12 w 60 703 m %.2f 703 l S Q\n" % (60 + width("Exemplu Ana")) + text(60, 700, "Exemplu Ana lucreaza")
    cross = b"0.7 w 60 660 8 8 re S\n" + text(61, 657.5, "X") + text(80, 657.5, "Da")
    result = read_document(write_pdf(tmp_path / "marcat.pdf", [marker + cross]))
    assert _texts(result) == ["Exemplu Ana lucreaza", "X\tDa"] and result.notes == ()


def test_a_name_typed_over_the_line_of_a_form_stays(tmp_path):
    """The text goes on beyond the line. A strike ends exactly where its letters end, also inside a word."""
    content = text(60, 520, "Exemplu Ana-Maria Popescu") + line(63.5, 522.7, 150, 522.7)
    content += text(60, 500, "Termen 2025 zile") + line(103.5, 502.3, 108.5, 502.3)
    result = read_document(write_pdf(tmp_path / "formular.pdf", [content]))
    assert _texts(result) == ["Exemplu Ana-Maria Popescu", "Termen 20\t5 zile"]  # Text, never the number 205.


def test_a_table_open_on_its_sides_keeps_its_outer_columns(tmp_path):
    rows = [["Nume", "Functia", "Ore"], ["Exemplu Ana", "Operator", "168"], ["Test Bogdan", "Sofer", "152"]]
    path = write_pdf(tmp_path / "open.pdf", [table(60, 760, [110, 90, 60], rows, sides=False)])
    assert _tables(read_document(path))[0].rows == tuple(map(tuple, rows)) and not _texts(read_document(path))


def test_a_line_to_write_on_does_not_split_a_cell(tmp_path):
    rows = [["Nume", "Semnatura", "Ore"], ["Exemplu Ana", "", "168"], ["Test Bogdan", "", "152"]]
    content = table(60, 760, [110, 90, 60], rows) + line(171, 720, 240, 720) + line(171, 692, 240, 692)
    assert _tables(read_document(write_pdf(tmp_path / "sign.pdf", [content])))[0].rows == tuple(map(tuple, rows))


def test_rows_without_lines_between_them_are_rows(tmp_path):
    """The usual invoice has lines between its columns only."""
    widths, titles = [40, 200, 70, 90], ["Nr.", "Denumire", "Cantitate", "Valoare"]
    items = [("1", "Servicii", "2", "1.250,00"), ("2", "Transport", "1", "300,00"), ("3", "Consultanta", "5", "7.850,00")]
    content = table(60, 760, widths, [titles]) + table(60, 612, widths, [["", "Total", "", "9.400,00"]])
    for x in (60, 100, 300, 370, 460):
        content += line(x, 732, x, 612)
    for i, item in enumerate(items):
        for x, value in zip((64, 104, 304, 374), item):
            content += text(x, 718 - 24 * i, value)
    content += text(104, 718 - 24 - 11, "cu masina")  # The second item needs two lines.
    found, = _tables(read_document(write_pdf(tmp_path / "factura.pdf", [content])))
    assert found.titles == tuple(titles) and found.rows[1:] == (
        items[0], ("2", "Transport cu masina", "1", "300,00"), items[2], ("", "Total", "", "9.400,00"))


def test_two_numbers_in_a_cell_stay_in_it(tmp_path):
    rows = [["Nume", "1", "2"], ["Exemplu\nAna", "8\n2", "8\n0"], ["Test\nBogdan", "8\n1", "8\n3"]]
    found, = _tables(read_document(write_pdf(tmp_path / "ore.pdf", [table(60, 760, [110, 50, 50], rows)])))
    assert found.rows[1:] == (("Exemplu Ana", "8\n2", "8\n0"), ("Test Bogdan", "8\n1", "8\n3"))


def test_the_points_of_a_list_in_a_pdf_cell_keep_their_own_lines(tmp_path):
    rows = [["Proiect", "Activitati"],
            ["EXEMPLU", "- Analiza stocurilor\ndin depozit\n- Planul de livrari\n- Instruire"],
            ["TEST", "De facut:\n1. Raport\nlunar\n2. Comenzi"], ["MODEL", "Program luni\n- vineri"]]
    found, = _tables(read_document(write_pdf(tmp_path / "lista.pdf", [table(60, 760, [90, 200], rows, height=60)])))
    assert [row[1] for row in found.rows[1:]] == [
        "- Analiza stocurilor din depozit\n- Planul de livrari\n- Instruire",
        "De facut:\n1. Raport lunar\n2. Comenzi", "Program luni - vineri"]


PEOPLE = [["Nr.", "Nume", "Functia", "Ore"], ["1", "Exemplu Ana", "Operator", "168"], ["2", "Test Bogdan", "Sofer", "152"],
          ["3", "Model Dan", "Contabil", "176"]]


@pytest.mark.parametrize("boxes", [
    box(104, 718, 153, 731), box(104, 704, 226, 732), box(104, 718, 140, 731, "1 1 1"),  # words, a whole cell, white
    box(60, 732, 460, 760, ".85 .9 .95") + box(60, 676, 460, 704, ".85 .9 .95"),  # shaded rows
    b"".join(box(x + 5, y, x + w - 5, y + 14, ".9 .9 .9") for x, w in ((60, 40), (100, 130), (230, 130), (360, 100))
             for y in (704, 718)),  # a cell shaded in pieces, one for each line of text
])
def test_a_highlight_does_not_change_the_table(tmp_path, boxes):
    content = boxes + table(60, 760, [40, 130, 130, 100], PEOPLE)
    found, = _tables(read_document(write_pdf(tmp_path / "mark.pdf", [content])))
    assert found.rows == tuple(map(tuple, PEOPLE)) and found.titled


def test_a_table_of_coloured_cells_is_a_table_and_a_marked_paragraph_is_not(tmp_path):
    content = b"".join(box(60 + 100 * c, 700 - 24 * r, 158 + 100 * c, 722 - 24 * r, ".9 .9 .95") + text(66 + 100 * c, 708 - 24 * r, v)
                       for r, row in enumerate([["Nume", "Ore"], ["Ana", "168"], ["Dan", "152"]]) for c, v in enumerate(row))
    for i, (words, end) in enumerate((("Termenul de plata este de 30 de zile", 230), ("de la primirea facturii,", 170), ("conform anexei", 125))):
        content += box(60, 500 - 12 * i, end, 512 - 12 * i) + text(60, 503 - 12 * i, words)
    result = read_document(write_pdf(tmp_path / "colour.pdf", [content + line(60, 400, 300, 400)]))
    assert [t.rows for t in _tables(result)] == [(("Nume", "Ore"), ("Ana", "168"), ("Dan", "152"))]
    assert _texts(result) == ["Termenul de plata este de 30 de zile", "de la primirea facturii,", "conform anexei"]


def _invoice(tmp_path, items, place, gap=8, pitch=11, totals=(("", "Total", "", "9.400,00"),)):
    """Items without lines between them; numbers at the top, the middle or the bottom of their item."""
    widths, titles = [40, 200, 70, 90], ["Nr.", "Denumire", "Cantitate", "Valoare"]
    content, y = table(60, 760, widths, [titles]), 728
    for number, words, count, value in items:
        height = pitch * (len(words) - 1)
        for i, part in enumerate(words):
            content += text(104, y - 9 - pitch * i, part)
        at = y - 9 - {"top": 0, "middle": height / 2, "bottom": height}[place]
        for x, cell in ((64, number), (304, count), (374, value)):
            content += text(x, at, cell) if cell else b""
        y -= height + 9 + gap
    bottom = y - 10
    for x in (60, 100, 300, 370, 460):
        content += line(x, 732, x, bottom)
    content += table(60, bottom, widths, totals, height=42)
    found, = _tables(read_document(write_pdf(tmp_path / "factura.pdf", [content])))
    return found.rows[1:-1]


ITEMS = [("1", ["Servicii de mentenanta", "pentru centrala termica"], "1", "850,00"), ("2", ["Inlocuire vana"], "2", "640,00"),
         ("3", ["Deplasare la sediu,", "dus si intors,", "cu masina firmei"], "1", "150,00"), ("4", ["Garnituri"], "10", "45,00")]


@pytest.mark.parametrize("place", ["top", "middle", "bottom"])
def test_each_text_stays_beside_its_own_numbers(tmp_path, place):
    assert _invoice(tmp_path, ITEMS, place) == tuple((n, " ".join(words), c, v) for n, words, c, v in ITEMS)


def test_two_items_and_a_heading_between_items(tmp_path):
    two = [("1", ["Laptop"], "3", "4.500,00"), ("2", ["Mouse"], "125", "45,00")]
    assert _invoice(tmp_path, two, "top") == (("1", "Laptop", "3", "4.500,00"), ("2", "Mouse", "125", "45,00"))
    parts = [("1", ["Ciment"], "10", "320,00"), ("", ["Manopera:"], "", ""), ("2", ["Zidarie"], "8", "360,00"), ("3", ["Var"], "1", "9,00")]
    assert _invoice(tmp_path, parts, "top") == tuple((n, words[0], c, v) for n, words, c, v in parts)


@pytest.mark.parametrize("totals", [
    [["", "Subtotal\nReducere\nTotal", "14\n0\n14", "1.685,00\n-85,00\n1.600,00"]],
    [["", "Total\nTotal de plata", "14\n14", "1.685,00\n2.005,15"]],
    [["", "Total", "14", "1.685,00"], ["", "TVA 19%\nTVA 9%", "12\n2", "1.600,00\n85,00"]]])
def test_several_totals_do_not_keep_the_items_in_one_row(tmp_path, totals):
    found = _invoice(tmp_path, ITEMS, "top", totals=totals)
    assert found[:4] == tuple((n, " ".join(words), c, v) for n, words, c, v in ITEMS) and len(found) == 3 + len(totals)


def test_a_row_between_two_merged_rows_stays(tmp_path):
    """It shares its first text with the row above and the others with the row below, so it says something of its own."""
    rows = [["Sectia", "Nume", "Ore"], ["A", "Ana", "168"], ["", "Dan", "152"], ["B", "", ""], ["C", "Ion", "160"]]
    content = table(60, 760, [60, 90, 60], rows, merged_down=[(2, 0), (3, 1), (3, 2)])
    found, = _tables(read_document(write_pdf(tmp_path / "trepte.pdf", [content])))
    assert found.rows[1:] == (("A", "Ana", "168"), ("A", "Dan", "152"), ("B", "Dan", "152"), ("C", "Ion", "160"))
    two = table(60, 760, [60, 90, 60], [["A", "Ana", "168"], ["", "", ""]], merged_down=[(1, 1), (1, 2)])
    assert len(_tables(read_document(write_pdf(tmp_path / "doua.pdf", [two])))[0].rows) == 2


@pytest.mark.parametrize("days", ["", "8"])
def test_a_line_through_the_days_off_does_not_double_a_person(tmp_path, days):
    rows = [["Nr.", "Nume", "1", "2", "3", "4", "Total"], ["1", "Exemplu Ana", "8", "8", "8", "8", "32"],
            ["2", "Test Bogdan", "8", days, days, "8", "16"], ["3", "Model Dan", "8", "8", "8", "8", "32"]]
    content = table(60, 760, [30, 110, 30, 30, 30, 30, 50], rows) + line(231, 760 - 2.5 * 28, 289, 760 - 2.5 * 28)
    assert _tables(read_document(write_pdf(tmp_path / "linie.pdf", [content])))[0].rows == tuple(map(tuple, rows))


def test_items_printed_tightly_stay_whole_when_nothing_parts_them(tmp_path):
    """The second line can belong to the item above or below. Then nothing is cut, and nothing lands wrong."""
    items = [("1", ["Servicii", "de montaj"], "1", "850,00"), ("2", ["Vana"], "2", "640,00"), ("3", ["Teava"], "3", "90,00")]
    assert _invoice(tmp_path, items, "top", gap=2) == (("1\n2\n3", "Servicii de montaj Vana Teava", "1\n2\n3", "850,00\n640,00\n90,00"),)
    even = [(str(i), [f"Articol {i}"], str(i), f"{i},50") for i in range(1, 5)]
    assert _invoice(tmp_path, even, "top", gap=2) == tuple((n, words[0], c, v) for n, words, c, v in even)


def test_lines_between_people_win_over_three_lines_in_each_day(tmp_path):
    rows = [["Nume", "Luni", "Marti"], ["Exemplu\nAna-Maria", "8:00\n16:30\n8", "8:00\n16:30\n8"],
            ["Test Bogdan", "9:00\n17:30\n8", "CO"], ["Model\nCristina-\nAlexandra", "8:00\n12:00\n4", "8:00\n16:30\n8"]]
    found, = _tables(read_document(write_pdf(tmp_path / "zile.pdf", [table(60, 760, [120, 80, 80], rows, height=45)])))
    assert [row[0] for row in found.rows] == ["Nume", "Exemplu Ana-Maria", "Test Bogdan", "Model Cristina-Alexandra"]


@pytest.mark.parametrize("lines,joined", [
    (("Exemplu Ana-", "Maria"), "Exemplu Ana-Maria"), (("Cluj-", "Napoca"), "Cluj-Napoca"), (("AB-", "1234"), "AB-1234"),
    (("pre-", "și postnatal"), "pre- și postnatal"), (("Luni -", "Vineri"), "Luni - Vineri"), (("Total -", "5"), "Total - 5"),
    (("Suma:", "- 5 lei"), "Suma: - 5 lei"), (("docu\u00ad", "ment"), "document"), (("Ana", "Maria"), "Ana Maria")])
def test_a_name_broken_after_its_hyphen_is_whole_again(lines, joined):
    assert join_lines(lines, [False] * len(lines)) == joined


def test_text_wider_than_its_cell_stays_in_it(tmp_path):
    rows = [["Nr.", "Nume", "Functia", "Ore", "Observatii"], ["1", "Exemplu Alexandru-Constantin", "", "168", ""],
            ["2", "Test Bogdan", "Lucreaza in tura de noapte", "", "CO"], ["3", "Model Cristina-Alexandrina", "Contabil", "176", ""],
            ["4", "Fictiv Dan", "Sofer", "152", "Pleaca din firma la sfarsitul lunii"]]
    result = read_document(write_pdf(tmp_path / "lat.pdf", [table(60, 760, [30, 90, 70, 40, 90], rows)]))
    assert _tables(result)[0].rows == tuple(map(tuple, rows)) and not _texts(result)


LONG = "Testescu Constantin Alexandru"


def _sheet(tmp_path, edges, rows, marks=False):
    """A table whose texts stand where rows say, each as (x, text), as a spreadsheet prints them: a text wider than its
    cell is written whole, and the program hides the rest."""
    content, number = b"", 0
    for r in range(len(rows) + 1):
        content += line(edges[0], 760 - 16 * r, edges[-1], 760 - 16 * r)
    for x in edges:
        content += line(x, 760, x, 760 - 16 * len(rows))
    for r, row in enumerate(rows):
        for x, value in row:
            number += 1
            one = text(x, 760 - 16 * r - 11, value)
            content += marked(number, one) if marks else one
    found, = _tables(read_document(write_pdf(tmp_path / "foaie.pdf", [content])))
    return found.rows


@pytest.mark.parametrize("gap", [-0.9, 0, 0.1, 0.5])
@pytest.mark.parametrize("kind", ["right", "left", "centre"])
def test_a_name_that_ends_where_the_next_text_begins_stays_apart(tmp_path, kind, gap):
    """Spreadsheets hide the end of a long name under the next cell. It must not melt with the text there."""
    values = {"right": ["159", "168", "152", "176", "144"], "left": ["Sudor", "Sofer", "Sudor", "Operator", "Sudor"],
              "centre": ["CM", "CO", "CM", "8", "CM"]}[kind]
    start = 64 + width(LONG) + gap
    left = start - {"right": 25, "left": 2, "centre": 3}[kind]
    right = start + (width("Operator") if kind == "left" else width(values[0])) + {"right": 2, "left": 2, "centre": 3}[kind]

    def place(value):
        return {"left": left + 2, "right": right - 2 - width(value), "centre": (left + right - width(value)) / 2}[kind]
    names = [LONG, "Test Ana", "Test Dan", "Test Ion", "Test Mia"]
    rows = [[(64, name), (place(value), value), (right + 4, "2")] for name, value in zip(names, values)]
    assert _sheet(tmp_path, [60, left, right, right + 30], rows) == tuple(zip(names, values, "22222"))
    del rows[0][1]  # The next cell is empty, so the name runs over it.
    assert _sheet(tmp_path, [60, left, right, right + 30], rows)[0] == (LONG, "", "2")


def test_a_name_over_an_empty_cell_is_never_cut_where_texts_of_that_column_begin(tmp_path):
    for cut in range(20, 29):  # Each letter of the last name stands once where the jobs begin.
        start = 64 + width(LONG[:cut])
        rows = [[(64, LONG), (300, "2")], *([(64, "Test Ana"), (start, job), (300, "2")] for job in ("Sudor", "Sofer", "Sudor", "Lacatus"))]
        assert _sheet(tmp_path, [60, start - 2, 290, 320], rows)[0] == (LONG, "", "2")


def test_the_hidden_rest_of_a_name_stays_with_it(tmp_path):
    name, start = "Testescu Gabriela Alexandru", 64 + width("Testescu Gabriela ")
    rows = [[(64, name), (start + 60, "142")], [(64, "Test Ana"), (start + 60, "168")]]
    assert _sheet(tmp_path, [60, start - 1, start + 80], rows) == ((name, "142"), ("Test Ana", "168"))


def test_a_hidden_name_that_begins_like_a_job_stays_hidden(tmp_path):
    """"Andreea" stands by chance where the jobs begin. But that cell has a text of its own."""
    name, start = "Testescu CristinaAndreea", 64 + width("Testescu Cristina")
    rows = [[(64, name), (start, "Sudor"), (300, "2")], *([(64, "Test Ana"), (start, "Sofer"), (300, "2")] for _ in range(4))]
    assert _sheet(tmp_path, [60, start - 2, 290, 320], rows)[0] == (name, "Sudor", "2")


def test_a_row_written_at_once_with_spaces_goes_to_its_columns(tmp_path):
    """Some programs write each row as one text and fill it up with spaces."""
    lines = ["Test Ana    CO CO CO   40", "Test Ana    CO CO CO   16", "Test Ana    CO CO CO    8"]
    ends = ("Test Ana   ", "Test Ana    CO", "Test Ana    CO CO", "Test Ana    CO CO CO ")
    edges = [60, *(65 + width(end) for end in ends), 230]
    assert _sheet(tmp_path, edges, [[(64, line)] for line in lines]) == tuple(
        ("Test Ana", "CO", "CO", "CO", total) for total in ("40", "16", "8"))


def test_letters_on_the_same_hidden_letters_stay(tmp_path):
    """Two letters of a job can lie on the same two letters of a hidden name. Only whole words are printed twice."""
    name, job = "Testescu Andreea Cristina", "Magaziner"
    start = 64 + width(name[:name.index("in")]) - width(job[:job.index("in")])
    rows = [[(64, name), (start, job), (start + 60, "145")], [(64, "Test Ana"), (start, "Sofer"), (start + 60, "168")]]
    assert _sheet(tmp_path, [60, start - 2, start + 56, start + 80], rows)[0] == (name, job, "145")


def test_marks_in_the_file_part_texts_that_touch(tmp_path):
    """Office marks the text of each cell in the PDFs it saves."""
    start = 64 + width("Testescu Ana")
    rows = [[(64, "Testescu Ana"), (start, "pleaca la 12")], [(64, "Test Dan"), (start, "Sofer")]]
    assert _sheet(tmp_path, [60, start - 2, start + 60], rows, marks=True) == (("Testescu Ana", "pleaca la 12"), ("Test Dan", "Sofer"))


@pytest.mark.parametrize("free", [0.1, 0.5, 1])
def test_codes_in_tight_day_columns_stay_apart(tmp_path, free):
    days = [["CM", "CM", "CM", "8", "CM"], ["CO", "CM", "8", "CM", "CM"], ["8", "CO", "CO", "CO", "8"], ["CM", "8", "12", "CM", "CO"]]
    wide = width("CM") + free
    edges = [60, 120, *(120 + wide * i for i in range(1, 6))]
    rows = [[(64, f"Test Ana{r}"), *((120 + wide * (i + 0.5) - width(day) / 2, day) for i, day in enumerate(row))] for r, row in enumerate(days)]
    assert _sheet(tmp_path, edges, rows) == tuple((f"Test Ana{r}", *row) for r, row in enumerate(days))


def test_cells_without_any_padding_stay_apart(tmp_path):
    rows = [("Ore", "Nume"), ("168", "Test Ana"), ("152", "Test Dan")]
    assert _sheet(tmp_path, [60, 80, 130], [[(79.6 - width(a), a), (80.4, b)] for a, b in rows]) == tuple(rows)


@pytest.mark.parametrize("cut", [True, False])
def test_a_centred_text_wider_than_its_cell_and_numbers_side_by_side(tmp_path, cut):
    rows = [["A", "B", "C", "D"], ["", "", "", "1"], ["2", "3", "4", "5"]]
    content = table(60, 760, [60, 60, 60, 60], rows)
    content += text(108, 721, "Total general luna") if cut else text(112, 721, "mai general lat")  # The middle is in B.
    content += text(60 + 4, 640, "8 9 10")
    found, = _tables(read_document(write_pdf(tmp_path / "centru.pdf", [content])))
    assert found.rows[1] == ("", "Total general luna" if cut else "mai general lat", "", "1")
    assert found.rows[2] == ("2", "3", "4", "5")


def test_a_line_printed_as_one_text_over_several_columns_is_parted_at_its_numbers(tmp_path):
    content = table(60, 760, [100, 20, 40], [["Nume", "Ore", "Zile"], ["", "", ""], ["Dan", "152", "2"]])
    content += text(124, 721, "Operator 168 21")
    found, = _tables(read_document(write_pdf(tmp_path / "rand.pdf", [content])))
    assert found.rows[1] == ("Operator", "168", "21")


def test_a_table_that_goes_on_has_no_titles_of_its_own(tmp_path):
    """The second page begins with a person, also in a table with words only."""
    people = [[f"Exemplu Ana{i}", "Operator", "Iasi"] for i in range(12)]
    widths, titles = [150, 100, 100], ["Nume", "Functia", "Orasul"]
    head, foot = text(60, 800, "EXEMPLU SRL, pagina 1"), text(60, 40, "Intocmit: Test Ioana")
    pages = [head + table(60, 760, widths, [titles, *people[:6]]) + foot, head + table(60, 760, widths, people[6:]) + foot]
    first, second = _tables(read_document(write_pdf(tmp_path / "lista.pdf", pages)))
    assert first.titles == tuple(titles) and not second.titled and len(first.rows[1:] + second.rows) == 12
    pages[1] = head + text(60, 780, "Alta lista") + table(60, 760, widths, [["Firma", "Domeniul", "Judetul"], *people[6:]])
    assert _tables(read_document(write_pdf(tmp_path / "alta.pdf", pages)))[1].titled
    pages[1] = head + table(60, 760, widths, [titles, *people[6:]])
    assert _tables(read_document(write_pdf(tmp_path / "titluri.pdf", pages)))[1].titles == tuple(titles)


def _goes_on(result):
    """For each table the number of the table that goes on in it."""
    places = [i for i, block in enumerate(result.blocks) if isinstance(block, TableBlock)]
    return [None if result.blocks[i].goes_on is None else places.index(result.blocks[i].goes_on) for i in places]


WIDTHS, HEAD = [30, 150, 60, 60], ["Nr.", "Nume", "Ore", "CO"]


def _people(first, last):
    return [[str(i), f"Exemplu Ana{i}", str(150 + i), "2"] for i in range(first, last + 1)]


def test_a_table_over_several_pages_is_one_table(tmp_path):
    """Titles only on page 1. The last page can hold one person alone, or stand a bit further to the right."""
    head, foot = text(60, 800, "EXEMPLU SRL, pagina 1"), text(60, 40, "Intocmit: Test Ioana")
    pages = [head + table(60, 760, WIDTHS, [HEAD, *_people(1, 5)]) + foot, head + table(60, 760, WIDTHS, _people(6, 10)) + foot,
             head + table(90, 760, WIDTHS, _people(11, 11)) + foot]
    result = read_document(write_pdf(tmp_path / "lista.pdf", pages))
    assert _goes_on(result) == [None, 0, 1] and [t.titled for t in _tables(result)] == [True, False, False]
    assert [row[0] for t in _tables(result) for row in t.rows[t.title_rows:]] == [str(i) for i in range(1, 12)]
    last = [i for i, block in enumerate(result.blocks) if isinstance(block, TableBlock)][-1]
    assert result.titles(last) == tuple(HEAD) and result.beginning(last) == result.blocks.index(_tables(result)[0])
    pages[2] = head + text(60, 780, "Alta lista") + table(60, 760, WIDTHS, _people(11, 14))
    assert _goes_on(read_document(write_pdf(tmp_path / "alta.pdf", pages))) == [None, 0, None]
    pages[2] = head + table(60, 760, [30, 110, 100, 60], _people(11, 14))
    assert _goes_on(read_document(write_pdf(tmp_path / "alte.pdf", pages))) == [None, 0, None]
    alone = [text(60, 800, "Cod numeric personal") + table(60, 760, [20] * 5, [list("19005")])]
    assert not _tables(read_document(write_pdf(tmp_path / "cnp.pdf", alone)))  # One row of boxes is no table.


def test_a_row_cut_in_two_by_the_end_of_a_page_is_named(tmp_path):
    """Word does that with rows of several lines. The rest stays a row of its own, so a note says so."""
    head = ["Nr.", "Nume", "Ore", "Observatii"]
    def person(number, note=""):
        return [str(number), f"Exemplu Ana{number}", str(150 + number), note]
    pages = [[head, *map(person, range(1, 5)), person(5, "Lucreaza in")], [["", "", "", "tura de noapte"], *map(person, range(6, 9))],
             [*map(person, range(9, 12)), person(12, "Lucreaza in")], [["", "13", "", "tura de noapte"], person(14)],
             [["", "Total", "1.234", ""], person(15)]]
    pages[2][-1][1] = "Exemplu Ana"
    path = write_pdf(tmp_path / "taiat.pdf", [table(60, 760, [30, 110, 50, 120], rows) for rows in pages])
    result = read_document(path)
    assert _goes_on(result) == [None, 0, 1, 2, 3] and _tables(result)[1].rows[0] == ("", "", "", "tura de noapte")
    assert result.notes == ("The first row on pages 2 and 4 may be the rest of the row before it.",)
    two = read_document(write_pdf(tmp_path / "doua.pdf", [table(60, 760, [30, 110, 50, 120], rows) for rows in pages[:2]]))
    assert two.notes == ("The first row on page 2 may be the rest of the row before it.",)


@pytest.mark.parametrize("number", ["2", "- 2 -", "Pagina 2 din 3", "Pag. 2/3", "Page 2 of 3"])
def test_a_page_number_that_begins_on_page_2_does_not_part_a_table(tmp_path, number):
    people = [[f"Exemplu Ana{i}", "Operator", "Iasi"] for i in range(6)]
    pages = [table(60, 760, [150, 100, 100], [["Nume", "Functia", "Orasul"], *people[:3]]),
             text(280, 810, number) + table(60, 760, [150, 100, 100], people[3:])]
    assert _goes_on(read_document(write_pdf(tmp_path / "numar.pdf", pages))) == [None, 0]
    pages[1] += text(60, 780, "Sectia 2")  # A heading does.
    assert _goes_on(read_document(write_pdf(tmp_path / "sectia.pdf", pages))) == [None, None]


def test_rows_with_other_borders_do_not_part_the_pages_of_a_table(tmp_path):
    """The name of the table and the month above the titles, two lines close together, a total at the end."""
    widths = [30, 100, 50, 4, 60, 60]  # The month begins inside the names. Two lines stand before the hours.
    def cells(rows):
        return [[a, b, "", "", c, d] for a, b, c, d in rows]
    names = [(r, 2) for r in range(20)]
    first = [["Foaie de prezenta", "", "", "", "", ""], ["Luna:", "", "septembrie 2026", "", "", ""], *cells([HEAD, *_people(1, 4)])]
    across = [(0, c) for c in range(1, 6)] + [(1, 1), (1, 3), (1, 4), (1, 5)] + [(r, 2) for r in range(2, 7)]
    last = [*cells(_people(9, 9)), ["TOTAL", "", "", "", "1.395", "18"]]
    group = [["Sectia 2", "", "", "", "", ""], *cells(_people(5, 5))]
    pages = [table(60, 760, widths, first, merged_across=across),
             table(60, 760, widths, group, merged_across=[*((0, c) for c in range(1, 6)), (1, 2)]),
             table(60, 760, widths, cells(_people(6, 8)), merged_across=names),
             table(60, 760, widths, last, merged_across=[*names, (1, 1), (1, 2), (1, 3)])]
    result = read_document(write_pdf(tmp_path / "luna.pdf", pages))
    assert _goes_on(result) == [None, 0, 1, 2] and _tables(result)[0].titles == tuple(HEAD)
    assert [row for t in _tables(result) for row in t.rows[t.title_rows:]] == [
        *map(tuple, _people(1, 4)), ("Sectia 2", "", "", ""), *map(tuple, _people(5, 9)), ("TOTAL", "", "1.395", "18")]


def bold(writer):
    """Letters in the font F2 are bold."""
    for page in writer.pages:
        page["/Resources"]["/Font"][NameObject("/F2")] = writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica-Bold"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))


def _two_pages(tmp_path, first, second, strong=(), above=b"", widths=(150, 90, 90)):
    """Two tables with equally wide columns, each on its own page. strong says whose first row is bold."""
    pages = []
    for number, rows in enumerate((first, second)):
        head = table(60, 760, widths, rows[:1])
        pages.append((head.replace(b"/F1", b"/F2") if number in strong else head) + table(60, 732, widths, rows[1:]) + above * number)
    return read_document(write_pdf(tmp_path / "doua.pdf", pages, change=bold))


MONEY_ROWS = [["Vanzari", "120.000", "135.000"], ["Servicii", "30.000", "35.000"], ["Chirii", "5.000", "4.500"]]
PEOPLE_ROWS = [["Exemplu Ana", "Operator", "168"], ["Test Bogdan", "Sofer", "152"], ["Model Dan", "Operator", "CO"]]


@pytest.mark.parametrize("first,second,rows,strong", [
    (["Venituri", "2025", "2026"], ["Cheltuieli", "2025", "2026"], MONEY_ROWS, (0, 1)),
    (["Venituri", "2023", "2024"], ["Cheltuieli", "2025", "2026"], MONEY_ROWS, (0, 1)),
    (["Venituri", "2025", "2026"], ["Cheltuieli", "2025", "2026"], MONEY_ROWS, ()),
    (["", "Ianuarie", "Februarie"], ["", "Martie", "Aprilie"], MONEY_ROWS, (0, 1)),
    (["", "Ianuarie", "Februarie"], ["", "Martie", "Aprilie"], MONEY_ROWS, ()),
    (["Nume", "Functia", "Ore"], ["Material", "Furnizor", "Pret"], PEOPLE_ROWS, ()),
])
def test_another_table_at_the_top_of_a_page_is_not_joined(tmp_path, first, second, rows, strong):
    """Costs must not land under income. Word gives all tables with three columns the same widths."""
    result = _two_pages(tmp_path, [first, *rows], [second, *rows], strong)
    one, other = _tables(result)
    assert one.titles == tuple(first) and other.titles == tuple(second) and other.goes_on is None


@pytest.mark.parametrize("row,strong", [
    (["Fictiv Irina", "Operator", "CO"], ()), (["Fictiv Irina", "Operator", "concediu"], ()), (["Fictiv Irina", "Director", "CIC"], ()),
    (["Fictiv Irina", "Operator", "Concediu medical"], ()), (["Fictiv Irina", "Director", "160"], (1,)), (["Total depozit", "", "488"], (1,)),
    (["Sectia 2", "", ""], (1,)), (["Fictiv Irina", "Operator", "CO"], (1,)), (["Fictiv Irina", "Director", "Concediu"], ())])
def test_a_first_row_of_the_same_table_is_never_a_title(tmp_path, row, strong):
    result = _two_pages(tmp_path, [["Nume", "Functia", "Ore"], *PEOPLE_ROWS], [row, *PEOPLE_ROWS], strong)
    assert _goes_on(result) == [None, 0] and _tables(result)[1].rows[0] == tuple(row)


@pytest.mark.parametrize("number,days", [("9", "10"), ("2", "3")])
def test_numbers_that_count_on_by_chance_are_no_titles(tmp_path, number, days):
    """Person 9 with 10 days."""
    for titles in (["Nr.", "Nume", "Zile"], ["1", "Nume", "3"]):
        result = _two_pages(tmp_path, [titles, ["7", "Ana", "21"], ["8", "Dan", "20"]],
                            [[number, "Irina", days], ["10", "Vlad", "21"], ["11", "Paul", "18"]], (0,))
        assert _goes_on(result) == [None, 0]


def test_two_columns_of_words_below_another_header_stay_rows(tmp_path):
    people = [[f"Exemplu Ana{i}", "Operator"] for i in range(8)]
    result = _two_pages(tmp_path, [["Nume", "Functia"], *people[:4]], [["Test Bogdan", "Jurist"], *people[4:]],
                        above=text(60, 800, "Anexa la dosar"), widths=(150, 90))
    assert not _tables(result)[1].titled


def test_a_table_goes_on_beside_a_ruled_footer_or_a_continuation_line(tmp_path):
    """The lowest table of each page is the box at its foot. Words only, so a person must not become a title."""
    widths, people = [200, 130, 130], [[f"Exemplu Ana{i}", "Operator Sofer Contabil".split()[i % 3], "Iasi Cluj".split()[i % 2]] for i in range(12)]
    foot = [table(60, 90, [230, 230], [["Cod: PO-07", "Editia 1"], ["Intocmit: Model Cristina", f"Pagina {n} din 3"]]) for n in (1, 2, 3)]
    parts = [[["Nume", "Functia", "Orasul"], *people[:4]], people[4:8], people[8:]]
    result = read_document(write_pdf(tmp_path / "subsol.pdf", [table(60, 760, widths, rows) + box for rows, box in zip(parts, foot)]))
    assert _goes_on(result) == [None, None, 0, 1, 2, 3] or _goes_on(result)[2] == 0 and _goes_on(result)[4] == 2
    assert not _tables(result)[2].titled and not _tables(result)[4].titled
    result = read_document(write_pdf(tmp_path / "continuare.pdf", [
        table(60, 760, widths, parts[0]), text(60, 800, "Lista de personal (continuare)") + table(60, 760, widths, parts[1])]))
    assert _goes_on(result) == [None, 0]
    result = read_document(write_pdf(tmp_path / "antet.pdf", [
        table(60, 760, widths, parts[0]), text(60, 800, "Anexa la pontaj") + table(60, 760, widths, parts[1])]))
    assert _goes_on(result) == [None, None] and not _tables(result)[1].titled


@pytest.mark.parametrize("titles,row", [
    (["Nume", "Functia", "Orasul"], ["Exemplu Ana", "Operator", "Iasi"]), (["Nr.", "Nume", "Ore"], ["1", "Exemplu Ana", "168"])])
def test_titles_alone_at_the_end_of_a_page_name_the_columns_of_the_next(tmp_path, titles, row):
    rows = [row, [*row[:1], *row[1:]], ["2", "Test Bogdan", "152"] if row[0] == "1" else ["Test Bogdan", "Sofer", "Iasi"]]
    pages = [text(60, 780, "Prevederi generale") + table(60, 100, [150, 90, 90], [titles]) + text(60, 30, "Pagina 1"),
             table(60, 780, [150, 90, 90], rows) + text(60, 30, "Pagina 2")]
    result = read_document(write_pdf(tmp_path / "singur.pdf", pages))
    place, = [i for i, block in enumerate(result.blocks) if isinstance(block, TableBlock)]
    assert not result.blocks[place].titled and result.titles(place) == tuple(titles) and len(result.blocks[place].rows) == 3


def test_a_total_in_bold_at_the_top_of_a_page_is_no_title(tmp_path):
    def page(first, others):
        return table(60, 760, WIDTHS, [first]).replace(b"/F1", b"/F2") + table(60, 732, WIDTHS, others)
    total = ["", "Total depozit", "765", "10"]
    pages = [page(HEAD, _people(1, 5)), page(total, _people(6, 9))]
    first, second = _tables(read_document(write_pdf(tmp_path / "total.pdf", pages, change=bold)))
    assert first.titled and not second.titled and second.goes_on is not None and second.rows[0] == tuple(total)
    pages[1] = table(60, 788, [300], [["Luna octombrie"]]) + page(HEAD, _people(6, 9))
    third = _tables(read_document(write_pdf(tmp_path / "luni.pdf", pages, change=bold)))[1]
    assert third.titles == tuple(HEAD) and third.title_rows == 2 and third.goes_on is None
    other = ["Cod", "Material", "Pret", "Buc."]  # Another table with the same columns, and titles of its own.
    pages[1] = page(other, _people(6, 9))
    fourth = _tables(read_document(write_pdf(tmp_path / "alt.pdf", pages, change=bold)))[1]
    assert fourth.titles == tuple(other) and fourth.goes_on is None
    pages = [table(60, 760, WIDTHS, _people(1, 5)), page(total, _people(6, 9))]  # The same without titles on page 1.
    fifth = _tables(read_document(write_pdf(tmp_path / "fara.pdf", pages, change=bold)))[1]
    assert not fifth.titled and fifth.goes_on is not None


def test_items_without_lines_go_on_over_the_page(tmp_path):
    def page(titles, items):
        top = 760 - 28 * len(titles)
        content = table(60, 760, WIDTHS, titles) if titles else line(60, 760, 360, 760)
        for i, item in enumerate(items):
            content += b"".join(text(x, top - 11 - 22 * i, value) for x, value in zip((64, 94, 244, 304), item))
        bottom = top - 22 * len(items)
        return content + b"".join(line(x, top, x, bottom) for x in (60, 90, 240, 300, 360)) + line(60, bottom, 360, bottom)
    result = read_document(write_pdf(tmp_path / "factura.pdf", [page([HEAD], _people(1, 5)), page([], _people(6, 9))]))
    assert _goes_on(result) == [None, 0] and _tables(result)[1].rows == tuple(map(tuple, _people(6, 9)))


def test_what_a_pdf_page_shows_apart_from_its_text_is_named(tmp_path):
    def add(writer):
        page = writer.pages[0]
        image = DecodedStreamObject()
        image.set_data(b"\x80")
        image.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                      NameObject("/Width"): NumberObject(1), NameObject("/Height"): NumberObject(1),
                      NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(8)})
        page["/Resources"][NameObject("/XObject")] = DictionaryObject({NameObject("/Im1"): writer._add_object(image)})
        page[NameObject("/Annots")] = ArrayObject([writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("nume"),
            NameObject("/V"): TextStringObject("Exemplu Ana"),
            NameObject("/Rect"): ArrayObject(map(NumberObject, (100, 700, 300, 720)))}))])
    content = text(60, 780, "Cerere de concediu") + b"q 100 0 0 50 60 600 cm /Im1 Do Q\n"
    result = read_document(write_pdf(tmp_path / "form.pdf", [content], change=add))
    assert result.notes == ("Pictures are not shown.", "What is filled in the form fields is not shown.")


ON_TOP = "Stamps, signatures and text added on top of a page are not shown."


@pytest.mark.parametrize("kind,more,note", [
    ("/FreeText", {}, ON_TOP), ("/Stamp", {}, ON_TOP), ("/Widget", {"/FT": NameObject("/Sig")}, ON_TOP),
    ("/StrikeOut", {}, "Text struck out with a PDF viewer shows like any other text.")])
def test_what_someone_put_on_top_of_a_pdf_is_named(tmp_path, kind, more, note):
    def add(writer):
        writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(kind),
            NameObject("/Contents"): TextStringObject("Exemplu Ana"),
            NameObject("/Rect"): ArrayObject(map(NumberObject, (100, 700, 300, 720))),
            **{NameObject(key): value for key, value in more.items()}}))])
    result = read_document(write_pdf(tmp_path / "top.pdf", [text(60, 780, "Cerere de concediu")], change=add))
    assert result.notes == (note,)


def test_pictures_and_ticks_in_a_footer_comments_and_automatic_numbers_are_named(tmp_path):
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    document = Document()
    document.sections[0].footer.paragraphs[0]._p.append(parse_xml(
        f'<w:r {W} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:drawing><a:blip/></w:drawing>'
        '<w:sym w:font="Wingdings" w:char="F0FE"/><w:t>Conform cu originalul</w:t></w:r>'))
    table = _table(document, [["Nr. crt.", "Produs"], ["", "Masa"]])
    table.cell(1, 0).paragraphs[0]._p.get_or_add_pPr().append(parse_xml(
        f'<w:numPr {W}><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr>'))
    comments = Part(PackURI("/word/comments7.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
                    f'<w:comments {W}><w:comment w:id="0" w:author="a"><w:p/></w:comment></w:comments>'.encode(), document.part.package)
    document.part.relate_to(comments, RELATIONSHIP_TYPE.COMMENTS)
    assert read_document(_save(document, tmp_path)).notes == (
        "Pictures are not shown.", "Some symbols, such as ticks, are not shown.", "Comments are not shown.",
        "Automatic numbers in table cells are not shown.")


def test_a_header_that_is_switched_off_is_not_shown(tmp_path):
    document = Document()
    section = document.sections[0]
    section.first_page_header.paragraphs[0].text = "Antet vechi"
    section.even_page_header.paragraphs[0].text = "Antet par"
    section.header.paragraphs[0].text = "Antet curent"
    document.add_paragraph("Text")
    section.different_first_page_header_footer = False
    assert _texts(read_document(_save(document, tmp_path))) == ["Antet curent", "Text"]
    section.different_first_page_header_footer = True
    document.settings.odd_and_even_pages_header_footer = True
    assert _texts(read_document(_save(document, tmp_path))) == ["Antet curent", "Antet vechi", "Antet par", "Text"]


@pytest.mark.parametrize("origin", [(0, 0), (100, -50)])
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_text_outside_the_visible_part_of_a_page_is_left_out(tmp_path, turn, origin):
    from pypdf.generic import RectangleObject
    x, y = origin

    def crop(writer):
        page = writer.pages[0]
        page.mediabox = RectangleObject((x, y, x + 595, y + 842))
        page.cropbox = RectangleObject((x + 40, y + 480, x + 400, y + 640))
        page.rotate(turn)
    content = b"".join(text(x + 60, y + at, words) for at, words in (
        (800, "Salariul vechi 5.000 lei"), (600, "Salariul de baza 7.850 lei"), (500, "Exemplu Ana"), (300, "Ascuns")))
    result = read_document(write_pdf(tmp_path / "crop.pdf", [content], change=crop))
    assert _texts(result) == ["Salariul de baza 7.850 lei", "Exemplu Ana"]


def test_ticks_and_check_boxes_in_word_are_named(tmp_path):
    document = Document()
    document.element.body.sectPr.addprevious(parse_xml(
        f'<w:p {W}><w:r><w:sym w:font="Wingdings" w:char="F0FE"/><w:t>Da</w:t></w:r><w:r><w:fldChar w:fldCharType="begin">'
        '<w:ffData><w:checkBox><w:default w:val="1"/></w:checkBox></w:ffData></w:fldChar></w:r></w:p>'))
    assert read_document(_save(document, tmp_path)).notes == (
        "Some symbols, such as ticks, are not shown.", "Check boxes and lists to choose from are not shown.")
