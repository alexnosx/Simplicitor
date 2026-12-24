"""The saved workbook holds exactly what was picked, and a failure never harms a file."""
from datetime import datetime

import pytest
from openpyxl import load_workbook

from picking import workbook
from picking.models import PickError
from picking.session import Cell, Column, Row, Sheet, Source
from picking.values import read_value
from picking.workbook import write_workbook

STYLE = (".", ",")


def _sheet(name, titles, *rows):
    return Sheet(name, "facts", [Column(t, i) for i, t in enumerate(titles)], [
        Row(0, [None if v is None else Cell(v, read_value(v, STYLE), Source(0, 0)) for v in row]) for row in rows])


def _save(tmp_path, *sheets, name="table.xlsx", sources=()):
    path = write_workbook(sheets, tmp_path / name, sources)
    assert path == tmp_path / name and [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []
    return load_workbook(path)


def test_values_arrive_with_their_type_and_format(tmp_path):
    book = _save(tmp_path, _sheet("Contracte", ["Salariat", "Salariu", "Brut", "Spor", "Dobândă", "Data", "Cod"],
                                  ["Ana", "7.850 lei", "9.432,50", "15%", "5,5%", "1 martie 2026", "00123"]))
    sheet = book["Contracte"]
    assert [c.value for c in sheet[1]] == ["Salariat", "Salariu", "Brut", "Spor", "Dobândă", "Data", "Cod"]
    assert [c.value for c in sheet[2]] == ["Ana", 7850, 9432.5, 0.15, 0.055, datetime(2026, 3, 1), "00123"]
    assert [c.number_format for c in sheet[2]][1:6] == ["0", "0.00", "0%", "0.0%", "dd.mm.yyyy"]
    assert sheet["A1"].font.bold and sheet.freeze_panes == "A2"


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "@SUM(A1)", "-abc", "'quoted", "=HYPERLINK(\"http://x\")"])
def test_text_never_becomes_a_formula(tmp_path, text):
    cell = _save(tmp_path, _sheet("S", [text], [text])).active["A2"]
    assert cell.value == text and cell.data_type == "s" and cell.hyperlink is None


def test_an_english_date_keeps_the_iso_format(tmp_path):
    sheet = _sheet("S", ["Date"], ["x"])
    sheet.rows[0].cells[0] = Cell("March 1, 2026", read_value("March 1, 2026", (",", ".")), Source(0, 0))
    assert _save(tmp_path, sheet).active["A2"].number_format == "yyyy-mm-dd"


def test_empty_cells_short_rows_and_unnamed_columns(tmp_path):
    sheet = _save(tmp_path, _sheet("S", ["Nume", " ", ""], ["Ana", None], ["Dan", "2", "3"])).active
    assert [[c.value for c in row] for row in sheet.iter_rows()] == [
        ["Nume", "Column 2", "Column 3"], ["Ana", None, None], ["Dan", 2, 3]]


def test_sheets_are_named_cleanly_and_empty_ones_left_out(tmp_path):
    long = "Pontaj septembrie 2026 pentru toata firma"
    book = _save(tmp_path, _sheet(long, ["A"], ["1"]), Sheet("Sheet 2"), _sheet(long, ["A"], ["2"]),
                 _sheet("a/b:c*?[d]", ["A"], ["3"]), _sheet("'", ["A"], ["4"]))
    assert book.sheetnames == [long[:31], long[:27] + " (2)", "a b c d", "Sheet"]
    assert _save(tmp_path, _sheet("Situatia lucrarilor santier 'A' din Cluj", ["A"], ["1"])).sheetnames == [
        "Situatia lucrarilor santier 'A"]


def test_lines_and_long_or_strange_text(tmp_path):
    sheet = _save(tmp_path, _sheet("S", ["A"], ["Rând unu\nrând doi"], ["a\x00b\x01c"])).active
    assert sheet["A2"].value == "Rând unu\nrând doi" and sheet["A2"].alignment.wrap_text
    assert sheet["A3"].value == "abc"
    with pytest.raises(PickError, match="too long"):
        write_workbook([_sheet("S", ["A"], ["x" * 32768])], tmp_path / "long.xlsx", ())


def test_long_text_stays_in_its_own_cell(tmp_path):
    long = "- Analiza stocurilor din depozitul de exemplu. " * 6
    sheet = _save(tmp_path, _sheet("S", ["Activități", "Observații", "Ore"], [long, "scurt", "168"], ["x", None, "8"])).active
    assert all(sheet[place].alignment.wrap_text for place in ("A1", "A2", "B2", "A3"))
    assert not sheet["C2"].alignment.wrap_text and sheet["C2"].alignment.vertical == "top"
    assert sheet.row_dimensions[2].height is None  # Excel sets the height when it opens the file.
    assert sheet.column_dimensions["A"].width == 60


def test_short_capitals_stay_on_one_line_and_very_long_texts_get_a_wide_column(tmp_path):
    """Excel needs 1.1 digits of width for a capital and up to 1.9 for a W. Its rows end at 409 points."""
    sheet = _save(tmp_path, _sheet("S", ["A", "B", "C"], ["ATELIER MODEL WILLIAM", "abc def " * 300, "WWWWWWWWWW"])).active
    widths = [sheet.column_dimensions[c].width for c in "ABC"]
    assert widths[0] >= 24 and widths[1] == 100 and widths[2] >= 19


@pytest.mark.parametrize("name,words", [("table.docx", "Excel file"), ("table", "Excel file")])
def test_only_excel_files_are_written(tmp_path, name, words):
    with pytest.raises(PickError, match=words):
        write_workbook([_sheet("S", ["A"], ["1"])], tmp_path / name, ())


def test_a_source_file_is_never_replaced(tmp_path):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"original")
    with pytest.raises(PickError, match="your documents"):
        write_workbook([_sheet("S", ["A"], ["1"])], source, (source,))
    assert source.read_bytes() == b"original"


def test_nothing_to_save_is_refused(tmp_path):
    with pytest.raises(PickError, match="nothing"):
        write_workbook([Sheet("Sheet 1")], tmp_path / "x.xlsx", ())


@pytest.mark.parametrize("broken", ["replace", "verify", "folder"])
def test_a_failed_save_leaves_the_old_file_and_no_rubbish(tmp_path, monkeypatch, broken):
    path = tmp_path / "table.xlsx"
    path.write_bytes(b"old file")
    if broken == "replace":
        def locked(*_):
            raise PermissionError("open in Excel")
        monkeypatch.setattr(workbook.os, "replace", locked)
    elif broken == "verify":
        monkeypatch.setattr(workbook, "_matches", lambda *_: False)
    destination = path if broken != "folder" else tmp_path / "missing" / "table.xlsx"
    with pytest.raises(PickError, match="could not be saved"):
        write_workbook([_sheet("S", ["A"], ["1"])], destination, ())
    assert path.read_bytes() == b"old file" and list(tmp_path.iterdir()) == [path]


def test_a_large_table_is_saved_in_a_few_seconds(tmp_path):
    import time
    rows = [[str(i), f"Persoana {i}", "168", "8"] for i in range(5000)]
    started = time.perf_counter()
    assert _save(tmp_path, _sheet("S", ["Nr", "Nume", "Ore", "Lipsă"], *rows)).active.max_row == 5001
    assert time.perf_counter() - started < 15


def test_the_old_file_is_replaced_when_the_save_works(tmp_path):
    (tmp_path / "table.xlsx").write_bytes(b"old file")
    assert _save(tmp_path, _sheet("S", ["A"], ["1"])).active["A2"].value == 1
