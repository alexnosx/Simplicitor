"""Where a pick lands, what comes next, and that nothing is replaced or mixed up by accident."""
from pathlib import Path

import pytest

from picking.guidance import guidance
from picking.models import PickDocument, TableBlock, TextBlock
from picking.session import PickSession, Source, suggest_name

H = ("Nr.", "Numele", "Funcția", "Ore lucrate", "Ore nelucrate")
PEOPLE = (("1", "Exemplu Ana-Maria", "Operator", "168", "8"), ("2", "Test Bogdan", "Șofer", "152", "24"),
          ("3", "Model Cristina", "Contabil", "176", "0"), ("4", "Fictiv Dan", "Electrician", "144", "32"))
STYLE = (".", ",")


def _document(name, *blocks):
    return PickDocument(Path(name), blocks, STYLE)


def _contract(name, person, job, pay):
    return _document(name, TextBlock("Contract de muncă", 1), TextBlock(f"Salariat: {person}, din Ploiești."),
                     TextBlock(f"Funcția: {job}, cod COR 432111."),
                     TextBlock(f"Salariul de bază lunar brut: {pay} lei."),
                     TextBlock("Concediul anual de odihnă este de 21 de zile."))


@pytest.fixture
def session():
    s = PickSession()
    s.add_documents((
        _document("Pontaj.docx", TextBlock("Foaie de prezență", 1), TableBlock((H, *PEOPLE))),
        _contract("Contract Ana.docx", "Exemplu Ana-Maria", "Operator depozit", "7.850"),
        _contract("Contract Bogdan.docx", "Test Bogdan", "Șofer", "9.430")))
    return s


def words(session, block, text):
    start = session.documents[session.current].blocks[block].text.index(text)
    session.pick_words(Source(session.current, block, start, start + len(text)))


def names(session):
    return [c.name for c in session.sheet.columns]


def row(session, index):
    return [cell and cell.value.shown for cell in session.sheet.rows[index].cells]


def test_the_whole_table_and_its_crosses(session):
    session.take_table(1)
    assert names(session) == list(H) and len(session.sheet.rows) == 4 and session.sheet.name == "Pontaj"
    session.remove_column(0)
    assert names(session)[0] == "Numele" and row(session, 0)[0] == "Exemplu Ana-Maria"
    session.remove_row(1)
    assert len(session.sheet.rows) == 3 and row(session, 1)[0] == "Model Cristina"
    session.undo()
    session.undo()
    assert len(session.sheet.columns) == 5 and len(session.sheet.rows) == 4


def test_a_title_takes_its_column_and_gives_it_back(session):
    for column in (1, 3, 4):
        session.toggle_column(1, column)
    assert names(session) == ["Numele", "Ore lucrate", "Ore nelucrate"]
    assert row(session, 1) == ["Test Bogdan", "152", "24"]
    assert session.sheet.rows[1].cells[1].value.data == 152
    session.toggle_column(1, 3)
    assert names(session) == ["Numele", "Ore nelucrate"]
    session.toggle_column(1, 1)
    session.toggle_column(1, 4)
    assert session.sheet.kind == "empty" and session.target == (0, 0)


def test_part_of_a_table_keeps_its_titles(session):
    session.pick_cells(1, 3, 2, 2, 1)  # dragged from the lower right to the upper left
    assert names(session) == ["Numele", "Funcția"]
    assert [row(session, r) for r in range(2)] == [["Test Bogdan", "Șofer"], ["Model Cristina", "Contabil"]]
    session.pick_cells(1, 2, 3, 3, 3)
    assert names(session) == ["Numele", "Funcția", "Ore lucrate"] and row(session, 1)[2] == "176"


def test_dragging_over_titles_takes_whole_columns(session):
    session.pick_cells(1, 0, 1, 0, 2)
    assert names(session) == ["Numele", "Funcția"] and len(session.sheet.rows) == 4


def test_one_cell_is_one_value_named_after_its_title(session):
    session.pick_cells(1, 1, 1, 1, 1)
    assert names(session) == ["Numele"] and row(session, 0) == ["Exemplu Ana-Maria"] and session.target == (0, 1)


def test_opening_another_file_changes_nothing(session):
    session.pick_cells(1, 2, 1, 4, 2)
    session.open_document(1)
    assert len(session.sheet.rows) == 3 and session.target is None and len(session.sheets) == 1


def test_words_go_to_their_own_sheet_and_become_values(session):
    session.take_table(1)
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    assert [s.kind for s in session.sheets] == ["table", "facts"] and session.sheet.name == "Sheet 2"
    words(session, 3, "7.850")
    assert names(session) == ["Salariat", "Salariul de bază lunar brut"]
    assert session.sheet.rows[0].cells[1].value.data == 7850
    session.open_sheet(0)
    assert len(session.sheet.rows) == 4 and session.target is None


def test_the_second_file_fills_the_same_columns(session):
    session.open_document(1)
    for block, text in ((1, "Exemplu Ana-Maria"), (2, "Operator depozit"), (3, "7.850")):
        words(session, block, text)
    session.open_document(2)
    assert session.target == (1, 0)
    for block, text in ((1, "Test Bogdan"), (2, "Șofer"), (3, "9.430")):
        words(session, block, text)
    assert [row(session, r) for r in range(2)] == [
        ["Exemplu Ana-Maria", "Operator depozit", "7850"], ["Test Bogdan", "Șofer", "9430"]]
    assert session.target is None and names(session) == ["Salariat", "Funcția", "Salariul de bază lunar brut"]


def test_looking_at_a_value_never_lets_the_next_pick_replace_it(session):
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    source = session.look_at(0, 0)
    assert source.block == 1 and session.looked_at == (0, 0) and session.target == (0, 1)
    words(session, 2, "Operator depozit")
    assert row(session, 0) == ["Exemplu Ana-Maria", "Operator depozit"] and session.looked_at is None


def test_looking_at_another_files_value_never_mixes_the_rows(session):
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 2, "Operator depozit")
    session.open_document(2)
    words(session, 1, "Test Bogdan")
    session.look_at(0, 0)
    assert session.current == 1  # the document that holds the value is on screen now
    words(session, 3, "7.850")
    assert row(session, 0) == ["Exemplu Ana-Maria", "Operator depozit", "7850"]
    assert [c.value.shown for c in session.sheet.rows[1].cells if c] == ["Test Bogdan"]
    session.open_document(2)
    assert session.target == (1, 1)


def test_an_emptied_cell_is_filled_again(session):
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 3, "7.850")
    session.look_at(0, 1)
    session.empty_looked_at()
    assert row(session, 0) == ["Exemplu Ana-Maria", None] and session.target == (0, 1)
    words(session, 4, "21")
    assert row(session, 0) == ["Exemplu Ana-Maria", "21"]


def test_a_missing_fact_can_be_skipped(session):
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 2, "Operator depozit")
    words(session, 3, "7.850")
    session.open_document(2)
    words(session, 1, "Test Bogdan")
    session.aim_at(1, 2)
    words(session, 3, "9.430")
    assert row(session, 1) == ["Test Bogdan", None, "9430"] and session.target == (1, 1)


def test_a_second_person_from_the_same_file_gets_a_row(session):
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 2, "Operator depozit")
    session.aim_at(1, 0)
    words(session, 1, "Ploiești")
    assert row(session, 1)[0] == "Ploiești" and session.target == (1, 1)


def test_one_more_value_goes_to_the_person_worked_on_last(session):
    """One file holds two people. What comes after the second one's row is complete is about the second one."""
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 2, "Operator depozit")
    session.aim_at(1, 0)
    words(session, 1, "Ploiești")
    words(session, 2, "432111")
    words(session, 4, "21")
    assert row(session, 0) == ["Exemplu Ana-Maria", "Operator depozit"] and row(session, 1) == ["Ploiești", "432111", "21"]
    session.open_document(2)
    words(session, 1, "Test Bogdan")
    session.open_document(1)  # Back in the first file, the work goes on where it was.
    words(session, 3, "7.850")
    assert row(session, 1) == ["Ploiești", "432111", "21", "7850"]
    session.undo()
    words(session, 3, "7.850")
    assert row(session, 1)[-1] == "7850"
    session.aim_at(0, 2)  # Back to the first person, by hand.
    words(session, 4, "21")
    session.open_document(2)
    session.open_document(1)
    assert session.target == (0, 3)


def test_an_extra_fact_adds_a_column(session):
    test_the_second_file_fills_the_same_columns(session)
    words(session, 4, "21")
    assert names(session)[-1] == "Concediul anual de odihnă" and row(session, 1)[-1] == "21"
    session.open_document(1)
    assert session.target == (0, 3)


def test_words_across_paragraphs_become_one_value(session):
    session.open_document(1)
    session.pick_words(Source(1, 1, 10, 17, last_block=2))
    assert row(session, 0) == ["Exemplu Ana-Maria, din Ploiești. Funcția: Operator"]


def test_words_inside_a_cell(session):
    session.pick_words(Source(0, 1, 0, 7, row=1, column=1))
    assert row(session, 0) == ["Exemplu"] and names(session) == ["Numele"]


def _pages(count=3):
    rows = [(H, *((str(4 * p + i), *person[1:]) for i, person in enumerate(PEOPLE, 1))) for p in range(count)]
    blocks = []
    for page in rows:
        blocks += [TextBlock("Pontaj"), TableBlock(page)]
    return _document("Pontaj lung.pdf", *blocks, TableBlock((("Alt", "Tabel", "Aici"), ("a", "b", "c"))))


def test_same_titles_on_other_pages_add_their_rows():
    s = PickSession()
    s.add_documents((_pages(),))
    s.toggle_column(1, 1)
    s.toggle_column(1, 3)
    assert s.same_tables() == [(0, 3), (0, 5)] and len(s.sheet.rows) == 4
    s.add_same_tables()
    assert len(s.sheet.rows) == 12 and names(s) == ["Numele", "Ore lucrate"] and s.same_tables() == []
    s.toggle_column(3, 0)  # a title on page 2 adds that column to all pages
    assert [row(s, r)[2] for r in (0, 4, 11)] == ["1", "5", "12"]
    s.toggle_column(1, 0)
    assert names(s) == ["Numele", "Ore lucrate"]
    s.undo()
    s.undo()
    s.undo()
    assert len(s.sheet.rows) == 4


def test_a_title_in_a_second_equal_table_adds_its_rows():
    s = PickSession()
    s.add_documents((_pages(2),))
    s.toggle_column(1, 1)
    s.toggle_column(3, 1)
    assert len(s.sheet.rows) == 8 and names(s) == ["Numele"] and len(s.sheets) == 1


def _over_pages(name="Lista.pdf", titled=True):
    """One table over three pages, with titles only on the first one."""
    people = [(str(i), f"Exemplu Ana{i}", str(150 + i)) for i in range(1, 7)]
    head = (("Nr.", "Nume", "Ore"),) if titled else ()
    return _document(name, TextBlock("Lista"), TableBlock((*head, *people[:3]), titled=titled), TextBlock("", label="Page 2"),
                     TableBlock(tuple(people[3:5]), titled=False, goes_on=1), TextBlock("", label="Page 3"),
                     TableBlock((people[5],), titled=False, goes_on=3))


def _opened(*documents):
    session = PickSession()
    session.add_documents(documents)
    return session


@pytest.mark.parametrize("titled", [True, False])
def test_a_table_that_goes_on_on_other_pages_adds_their_rows(titled):
    s = _opened(_over_pages(titled=titled))
    s.toggle_column(1, 1) if titled else s.take_table(1)
    assert s.same_tables() == [(0, 3), (0, 5)] and guidance(s).label == "Add their rows too"
    assert "2 more tables have the same columns in your files" in guidance(s).html
    s.add_same_tables()
    assert [row(s, r)[0 if titled else 1] for r in range(len(s.sheet.rows))] == [f"Exemplu Ana{i}" for i in range(1, 7)]
    assert s.same_tables() == [] and guidance(s).action == ""
    if titled:
        s.toggle_column(1, 2)  # A title on page 1 is the title for all pages.
        assert names(s) == ["Nume", "Ore"] and row(s, 5) == ["Exemplu Ana6", "156"]


def test_a_page_without_titles_takes_them_from_the_page_before():
    s = _opened(_over_pages())
    s.take_table(3)
    assert names(s) == ["Nr.", "Nume", "Ore"] and s.same_tables() == [(0, 1), (0, 5)]
    s.take_table(5)
    assert len(s.sheets) == 1 and [row(s, r)[0] for r in range(3)] == ["4", "5", "6"]
    s = _opened(_over_pages())
    s.pick_cells(3, 1, 2, 1, 2)
    assert names(s) == ["Ore"] and row(s, 0) == ["155"]


def test_the_same_table_in_other_files_brings_all_of_its_pages():
    s = _opened(_over_pages("a.pdf"), _over_pages("b.pdf"), _over_pages("c.pdf", titled=False))
    s.take_table(1)
    assert s.same_tables() == [(0, 3), (0, 5), (1, 1), (1, 3), (1, 5)]
    s.add_same_tables()
    assert len(s.sheet.rows) == 12


def test_the_titles_link_also_corrects_a_table_over_several_pages():
    s = _opened(_over_pages())
    s.take_table(1)
    s.add_same_tables()
    s.rename_column(2, "Total ore")
    assert s.flip_titles(1) and names(s) == ["", "", "Total ore"]
    assert [row(s, r)[0] for r in range(len(s.sheet.rows))] == ["Nr.", "1", "2", "3", "4", "5", "6"]
    assert s.flip_titles(1) and names(s) == ["Nr.", "Nume", "Total ore"] and len(s.sheet.rows) == 6


def test_the_titles_link_takes_another_table_out_of_the_sheet():
    """The user says that page 2 begins a table of its own. Its rows do not stay under the titles of page 1."""
    s = _opened(_over_pages())
    s.take_table(1)
    s.add_same_tables()
    assert s.flip_titles(3) and [row(s, r)[0] for r in range(len(s.sheet.rows))] == ["1", "2", "3"]
    assert s.same_tables() == [] and s.documents[0].titles(5) == ("4", "Exemplu Ana4", "154")  # Page 3 goes along.
    s.take_table(3)
    s.add_same_tables()
    assert len(s.sheets) == 2 and names(s) == ["4", "Exemplu Ana4", "154"] and len(s.sheet.rows) == 2
    assert s.flip_titles(3) and names(s) == ["Nr.", "Nume", "Ore"] and [row(s, r)[0] for r in range(3)] == ["4", "5", "6"]
    for _ in range(5):
        s.undo()
    assert len(s.sheets) == 1 and s.same_tables() == [(0, 3), (0, 5)] and not s.documents[0].blocks[3].titled


def test_titles_that_stand_alone_on_the_page_before_name_the_columns():
    people = tuple((str(i), f"Exemplu Ana{i}", str(150 + i)) for i in range(1, 4))
    s = _opened(_document("Lista.pdf", TextBlock("Nr. Nume Ore"), TextBlock("", label="Page 2"), TableBlock(people, titled=False, above=("Nr.", "Nume", "Ore")),
                          TextBlock("", label="Page 3"), TableBlock(people[:1], titled=False, goes_on=2)))
    s.take_table(2)
    s.add_same_tables()
    assert names(s) == ["Nr.", "Nume", "Ore"] and len(s.sheet.rows) == 4


@pytest.mark.parametrize("join_first", [True, False])
def test_titles_that_come_again_on_every_page_follow_the_titles_link(join_first):
    """Two columns of words look like a form, so the user has to say that the first row holds titles."""
    head, people = ("Nume", "Functia"), [(f"Exemplu Ana{i}", "Operator") for i in range(6)]
    s = _opened(_document("Lista.pdf", TableBlock((head, *people[:2]), titled=False), TextBlock("", label="Page 2"),
                          TableBlock((head, *people[2:4]), titled=False, goes_on=0), TextBlock("", label="Page 3"),
                          TableBlock(tuple(people[4:]), titled=False, goes_on=2)))
    if join_first:
        s.take_table(0)
        s.add_same_tables()
        assert len(s.sheet.rows) == 8
    s.flip_titles(0)
    if not join_first:
        s.take_table(0)
        s.add_same_tables()
    assert names(s) == list(head) and [row(s, r)[0] for r in range(len(s.sheet.rows))] == [p[0] for p in people]
    s.flip_titles(0)
    assert names(s) == ["", ""] and len(s.sheet.rows) == 8 and row(s, 3) == list(head)


def test_a_table_of_one_row_cannot_be_all_titles():
    """The last page can hold one person alone."""
    s = _opened(_over_pages())
    assert not s.flip_titles(5) and not s.documents[0].blocks[5].titled and not s.can_undo


def test_a_title_after_a_part_of_the_table_never_repeats_people(session):
    session.pick_cells(1, 2, 1, 3, 2)
    session.toggle_column(1, 3)
    assert [len(sheet.rows) for sheet in session.sheets] == [2, 4] and names(session) == ["Ore lucrate"]


def test_the_whole_table_is_taken_only_with_all_rows_and_columns(session):
    session.pick_cells(1, 1, 0, 2, 4)
    assert session.tints(0).whole == set()
    session.undo()
    session.take_table(1)
    assert session.tints(0).whole == {1}
    session.remove_column(2)
    assert session.tints(0).whole == set()
    s = _opened(_over_pages())
    s.take_table(1)
    s.add_same_tables()
    assert s.tints(0).whole == {1, 3, 5}


def test_a_different_table_gets_its_own_sheet():
    s = PickSession()
    s.add_documents((_pages(1),))
    s.take_table(1)
    s.take_table(2)
    assert [len(x.columns) for x in s.sheets] == [5, 3] and [x.name for x in s.sheets] == ["Pontaj lung", "Pontaj lung (2)"]


def test_a_table_without_titles_gives_all_rows_as_data():
    s = PickSession()
    form = TableBlock((("Nume:", "Exemplu Ana"), ("Funcție", "Operator")), titled=False)
    s.add_documents((_document("Fișă.docx", form),))
    s.pick_cells(0, 0, 1, 0, 1)
    s.pick_cells(0, 1, 1, 1, 1)
    assert names(s) == ["Nume", "Funcție"] and row(s, 0) == ["Exemplu Ana", "Operator"]
    s.take_table(0)
    assert names(s) == ["", ""] and len(s.sheet.rows) == 2


def test_the_user_can_say_the_first_row_is_data(session):
    session.flip_titles(1)
    session.take_table(1)
    assert len(session.sheet.rows) == 5 and row(session, 0) == list(H) and set(names(session)) == {""}
    session.flip_titles(1)
    assert session.documents[0].blocks[1].titled


def test_undo_goes_back_step_by_step(session):
    assert not session.can_undo
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    words(session, 2, "Operator depozit")
    session.undo()
    assert row(session, 0) == ["Exemplu Ana-Maria"] and session.target == (0, 1)
    session.undo()
    assert session.sheet.kind == "empty" and not session.can_undo
    for _ in range(60):
        words(session, 1, "Exemplu Ana-Maria")
    assert len(session._past) == 50


def test_removing_the_last_column_drops_the_sheet(session):
    session.toggle_column(1, 1)
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    session.remove_column(0)
    assert [s.kind for s in session.sheets] == ["table"] and session.sheet_index == 0


def test_renaming_a_column(session):
    session.toggle_column(1, 1)
    session.rename_column(0, "Angajat")
    assert names(session) == ["Angajat"]


def test_tints_show_everything_that_was_taken(session):
    session.toggle_column(1, 1)
    session.toggle_column(1, 3)
    session.remove_row(0)
    tints = session.tints(0)
    assert tints.titles == {(1, 1): 0, (1, 3): 1}
    assert (1, 1, 1) not in tints.cells and tints.cells[1, 2, 1] == 0 and tints.cells[1, 4, 3] == 1
    session.open_document(1)
    words(session, 1, "Exemplu Ana-Maria")
    session.pick_words(Source(1, 2, 9, 5, last_block=3))
    tints = session.tints(1)
    assert tints.words[1] == [(10, 27, 2)] and tints.words[2] == [(9, 42, 3)] and tints.words[3] == [(0, 5, 3)]
    assert session.tints(2).words == {}


def test_colours_do_not_repeat_beside_each_other(session):
    session.take_table(1)
    session.remove_column(1)
    session.toggle_column(1, 1)
    assert len({c.color for c in session.sheet.columns}) == 5


@pytest.mark.parametrize("before,name", [
    ("Salariat: ", "Salariat"), ("Părțile: Angajator: X, Salariat: ", "Salariat"),
    ("Concediul anual de odihnă este de ", "Concediul anual de odihnă"),
    ("S-a semnat. Total de plată: ", "Total de plată"), ("Final invoice total: USD ", "Final invoice total"),
    ("Chiria lunară este de EUR ", "Chiria lunară"), ("The total price is ", "The total price"),
    ("Prezentul contract se încheie pe o perioadă foarte lungă de ", ""), ("", ""), ("Contract nr. ", "Contract"),
])
def test_a_name_is_suggested_from_the_words_before(before, name):
    assert suggest_name(before) == name


def test_a_label_on_the_line_above_names_the_column():
    s = PickSession()
    s.add_documents((_document("Formular.pdf", TextBlock("Numele salariatului:"), TextBlock("Exemplu Ana")),))
    words(s, 1, "Exemplu Ana")
    assert names(s) == ["Numele salariatului"]


# What the hint says


def test_the_hint_leads_through_a_table(session):
    assert "column titles" in guidance(session).html and guidance(session).action == ""
    session.toggle_column(1, 1)
    assert "click a title again to remove it" in guidance(session).html
    session.open_document(1)
    assert "go in a new sheet" in guidance(session).html


def test_the_hint_leads_through_the_files(session):
    session.open_document(1)
    assert "green cell" in guidance(session).html
    words(session, 1, "Exemplu Ana-Maria")
    step = guidance(session)
    assert (step.action, step.argument, step.label) == ("file", 2, "Next file: Contract Bogdan")
    session.open_document(2)
    assert "Now select <b>Salariat</b> in <b>Contract Bogdan</b>." in guidance(session).html
    words(session, 1, "Test Bogdan")
    assert "This row is complete" in guidance(session).html and guidance(session).action == ""


def test_the_next_file_is_one_of_the_same_kind():
    s = PickSession()
    invoice = TableBlock((("Produs", "Bucăți", "Preț"), ("Masă", "2", "450")))
    s.add_documents((_document("a.docx", TextBlock("Factura: 1"), invoice), _document("b.docx", TextBlock("Text")),
                     _document("c.docx", TextBlock("Factura: 2"), invoice)))
    words(s, 0, "1")
    assert guidance(s).argument == 2


def test_the_hint_offers_the_same_tables_and_emptying():
    s = PickSession()
    s.add_documents((_pages(),))
    s.toggle_column(1, 1)
    step = guidance(s)
    assert step.action == "same" and step.label == "Add their rows too" and "2 more tables" in step.html
    s.look_at(0, 0)
    step = guidance(s)
    assert step.action == "empty" and "<b>Exemplu Ana-Maria</b> came from the marked place" in step.html


def test_file_names_and_values_cannot_inject_markup():
    s = PickSession()
    s.add_documents((_document("<b>x&.docx", TextBlock("Nume: <i>Ana</i>")),))
    words(s, 0, "<i>Ana</i>")
    s.look_at(0, 0)
    assert "&lt;i&gt;Ana&lt;/i&gt;" in guidance(s).html and "&lt;b&gt;x&amp;" in guidance(s).html


def _month():
    """Titles over two rows, as in a monthly timesheet."""
    session = PickSession()
    session.add_documents([PickDocument(Path("Pontaj.pdf"), (TableBlock(
        (("Nume", "Zilele lunii", "", "", "Total"), ("Nume", "1", "2", "3", "Total"),
         ("Exemplu Ana", "8", "CO", "8", "16"), ("Test Bogdan", "8", "8", "", "16")),
        heads=2, wide=frozenset({(0, 2), (0, 3)})),), (".", ","))])
    return session


def _shown(session):
    return [[c.name for c in session.sheet.columns],
            *[[cell.text if cell else "" for cell in row.cells] for row in session.sheet.rows]]


def test_titles_over_two_rows_never_become_a_row():
    session = _month()
    session.take_table(0)
    assert _shown(session) == [["Nume", "1", "2", "3", "Total"], ["Exemplu Ana", "8", "CO", "8", "16"],
                               ["Test Bogdan", "8", "8", "", "16"]]


def test_a_title_over_several_columns_takes_and_gives_back_all_of_them():
    session = _month()
    session.toggle_column(0, 0)
    session.pick_cells(0, 0, 1, 0, 3)
    assert _shown(session)[:2] == [["Nume", "1", "2", "3"], ["Exemplu Ana", "8", "CO", "8"]]
    session.pick_cells(0, 0, 1, 0, 3)
    assert _shown(session)[0] == ["Nume"]
    session.undo()  # One click is one step back.
    session.toggle_column(0, 2)
    assert _shown(session)[0] == ["Nume", "1", "3"]
    session.pick_cells(0, 0, 1, 0, 3)  # Not all of them were taken, so the missing one comes along.
    assert _shown(session)[0] == ["Nume", "1", "3", "2"]


def test_flipping_the_titles_frees_all_of_their_rows():
    session = _month()
    session.flip_titles(0)
    session.take_table(0)
    assert [row[0] for row in _shown(session)[1:]] == ["Nume", "Nume", "Exemplu Ana", "Test Bogdan"]


def test_a_value_beside_a_merged_label_gets_its_name():
    session = PickSession()
    session.add_documents([PickDocument(Path("Fisa.docx"), (TableBlock(
        (("Nume și prenume:", "", "Exemplu Ana", ""), ("Funcția:", "Operator", "Ore:", "168")),
        titled=False, wide=frozenset({(0, 1), (0, 3)})),), (".", ","))])
    session.pick_cells(0, 0, 2, 0, 3)  # A click on a cell over two columns.
    assert _shown(session) == [["Nume și prenume"], ["Exemplu Ana"]]


def test_the_points_of_a_list_keep_their_own_lines():
    session = PickSession()
    blocks = (TextBlock("Sarcini:"), TextBlock("Predă echipamentul", bullet=True), TextBlock("Semnează fișa", bullet=True),
              TextBlock("- Analiza stocurilor"), TextBlock("din depozit"), TextBlock("- Planul de livrări"), TextBlock("Rest"))
    session.add_documents([PickDocument(Path("Raport.docx"), blocks, (".", ","))])
    texts = [session.text_of(Source(0, first, start, len(blocks[last].text), last_block=last))
             for first, start, last in ((0, 0, 2), (3, 0, 5), (3, 10, 5), (4, 0, 4), (5, 0, 6))]
    assert texts == ["Sarcini:\nPredă echipamentul\nSemnează fișa", "- Analiza stocurilor din depozit\n- Planul de livrări",
                     "stocurilor din depozit\n- Planul de livrări", "din depozit", "- Planul de livrări Rest"]


@pytest.mark.parametrize("other", ["Nume și\nprenume", "Nume  și prenume", "Nume\u00a0și prenume", "NUME ȘI PRENUME"])
def test_titles_are_the_same_with_other_spaces_and_capitals(other):
    session = PickSession()
    session.add_documents([PickDocument(Path(f"{name}.docx"), (TableBlock(((title, "Ore"), (person, "168"))),), (".", ","))
                           for name, title, person in (("a", "Nume și prenume", "Ana"), ("b", other, "Dan"))])
    session.take_table(0)
    assert guidance(session).action == "same"
    session.add_same_tables()
    assert _shown(session) == [["Nume și prenume", "Ore"], ["Ana", "168"], ["Dan", "168"]]


def _people(titled=True):
    session = PickSession()
    rows = (("Exemplu Ana", "Operator", "Iași"), ("Test Bogdan", "Șofer", "Cluj"), ("Model Dan", "Contabil", "Arad"))
    session.add_documents([PickDocument(Path("Lista.docx"), (TableBlock(rows, titled=titled),), (".", ","))])
    return session


def test_the_titles_link_corrects_a_table_that_was_taken():
    session = _people()
    session.take_table(0)
    session.rename_column(2, "Orașul")
    session.remove_row(1)
    assert session.flip_titles(0)
    assert _shown(session) == [["", "", "Orașul"], ["Exemplu Ana", "Operator", "Iași"], ["Test Bogdan", "Șofer", "Cluj"]]
    session.undo()
    assert _shown(session) == [["Exemplu Ana", "Operator", "Orașul"], ["Test Bogdan", "Șofer", "Cluj"]]
    assert session.documents[0].blocks[0].titled  # The document shows its titles again.
    session.flip_titles(0)
    session.toggle_column(0, 0)
    assert [len(sheet.columns) for sheet in session.sheets] == [2]  # The same sheet, not a second one.


def test_the_titles_link_can_find_titles_after_all():
    session = _people(titled=False)
    session.take_table(0)
    session.flip_titles(0)
    assert _shown(session) == [["Exemplu Ana", "Operator", "Iași"], ["Test Bogdan", "Șofer", "Cluj"], ["Model Dan", "Contabil", "Arad"]]


def test_a_new_name_is_a_step_of_its_own():
    session = _people()
    session.take_table(0)
    for text in ("A", "An", "Angajat"):
        session.rename_column(0, text)
    session.rename_column(1, "Funcția")
    session.undo()
    assert [c.name for c in session.sheet.columns] == ["Angajat", "Operator", "Iași"]
    session.undo()
    assert [c.name for c in session.sheet.columns] == ["Exemplu Ana", "Operator", "Iași"]
    session.undo()
    assert session.sheet.kind == "empty"


def test_a_file_added_later_stays_after_undo():
    session = _people()
    session.take_table(0)
    session.add_documents([PickDocument(Path("b.docx"), (TextBlock("Alt fișier"),), (".", ","))])
    session.undo()
    assert [document.name for document in session.documents] == ["Lista.docx", "b.docx"]
