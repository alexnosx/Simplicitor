"""Everything readable in a file is shown, in order, and table columns never shift."""
import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from picking import reading
from picking.models import PickError, TableBlock, TextBlock
from picking.reading import read_document, read_documents
from tests.picking.pdf_maker import line, table, text, timesheet, write_pdf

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


def test_short_rows_are_padded_and_a_nested_table_stays_in_its_cell(tmp_path):
    document = Document()
    table = _table(document, [["A", "B", "C"], ["1", "2", "3"], ["4", "5", "6"]])
    last = table.rows[2]._tr
    last.remove(last.tc_lst[-1])
    inner = table.cell(1, 1).add_table(1, 2)
    inner.cell(0, 0).text, inner.cell(0, 1).text = "x", "y"
    rows = _tables(read_document(_save(document, tmp_path)))[0].rows
    assert rows[2] == ("4", "5", "") and rows[1][1] == "2\nx y" and rows[1][2] == "3"


@pytest.mark.parametrize("rows,bold,marked,titled", [
    ([["Nume", "Funcția", "Oraș"], ["Ana", "Șofer", "Pitești"]], False, False, True),
    ([["Nume", "Ore"], ["Ana", "168"], ["Dan", "152"]], False, False, True),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], False, False, False),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], True, False, True),
    ([["Nume", "Oraș"], ["Ana", "Pitești"]], False, True, True),
    ([["1", "Ana", "168"], ["2", "Dan", "152"]], False, False, False),
    ([["Nr.", "Nume", "1", "2"], ["1", "Ana", "8", "CO"], ["2", "Dan", "8", "8"]], False, False, True),
    ([["Nume", "Ore", "Zile"]], False, False, False),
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


def test_the_number_style_comes_from_the_file(tmp_path):
    romanian, english, plain = Document(), Document(), Document()
    _table(romanian, [["Nume", "Salariu", "Oraș"], ["Ana", "8.500", "Iași"]])
    english.add_paragraph("Total 12,500.00 for Ștefan")
    plain.add_paragraph("Total 8.500")
    assert read_document(_save(romanian, tmp_path, "a.docx")).separators == (".", ",")
    assert read_document(_save(english, tmp_path, "b.docx")).separators == (",", ".")
    assert read_document(_save(plain, tmp_path, "c.docx")).separators == (",", ".")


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
                                             ("x.docx", 0, "empty")])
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
    part = Part(PackURI("/word/footnotes.xml"),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                xml.encode("utf-8"), document.part.package)
    document.part.relate_to(part, RELATIONSHIP_TYPE.FOOTNOTES)
    result = read_document(_save(document, tmp_path))
    assert _texts(result) == ["Text cu notă", "Nota de subsol"]
    assert result.blocks[-1].label == "Footnote"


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
