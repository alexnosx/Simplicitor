# Pick from the document: implementation plan

> **For agentic workers:** built by Claude in one session with superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** replace the AI step behind "Pull information into Excel" with a screen where the user sees the document and selects what goes into the table.

**Architecture:** a new package `picking` holds everything without Qt: reading files into blocks, turning text into values, the state of the table with undo, and writing the workbook. Three widgets show it: the document, the table, and the screen that joins them. A worker reads and saves off the GUI thread. The main window shows the screen as its own page.

**Tech stack:** Python 3.11, PySide6 6.11.2, python-docx, pdfplumber, openpyxl. All present; nothing is added.

**Built** on 2026-12-23 and 2026-12-24 as planned, with these differences. The test PDFs are written with pypdf, because reportlab is not declared. The tests of the hint are in `test_session.py`. After Task 9's checks, invented files closer to real ones (a month over 30 columns, a page turned sideways, vertical titles, a watermark, an invoice without row lines) broke the library's table search. `pdf_reader.py` now puts the tables together itself, and `TableBlock` knows merged cells and title rows; the design says how they read.

**Spec:** [2026-12-23-pick-from-document-design.md](../specs/2026-12-23-pick-from-document-design.md). **Look:** [mockup](../../design/pick-from-document/mockup.html).

## Global constraints

- No new dependency. No change to LICENSE, prompts, fixtures, model gates or the Mac pilot.
- No AI call and no need for Ollama anywhere on this screen.
- Source files are opened read-only and never replaced.
- No document text, file name or path in logs. Test documents are invented.
- Long work runs in a QObject worker on a QThread. Workers never touch widgets.
- Shared colours and sizes live in `app/config/defaults.py`.
- App text in plain English, no long dashes.
- `extraction` and `editing` may be used, but `picking` must not import `extraction.grounding`, `pipeline` or `xlsx_writer`: they leave with the AI way.
- Full suite after each task, on an isolated profile. One commit per task.

## Review focus

1. Text in content controls, tracked insertions or text boxes is missing from the view, and nobody notices. Task 1.
2. Merged cells shift the columns, so hours land under the wrong person. Task 1.
3. A selection that starts inside a number takes half of it. Task 5.
4. Text that starts with `=` becomes a formula in Excel. Task 4.
5. One unreadable file stops all the others from opening. Tasks 1 and 7.

## Files

| File | Responsibility |
|---|---|
| `picking/models.py` | Blocks, documents, `PickError` |
| `picking/word_reader.py`, `picking/pdf_reader.py`, `picking/reading.py` | A file into blocks |
| `picking/values.py` | Text into a number, percentage, date or text |
| `picking/session.py` | Sheets, the green cell, picks, undo |
| `picking/guidance.py` | The one sentence that says what to do next |
| `picking/workbook.py` | Sheets into a verified `.xlsx` |
| `app/widgets/pick_page.py` | The document: draw, select, mark |
| `app/widgets/pick_table.py` | The table: draw, rename, remove |
| `app/widgets/pick_screen.py` | Files, hint, both sides, save |
| `app/workers/pick_worker.py` | Read and save off the GUI thread |

---

### Task 1: Read files into blocks

**Produces**
```python
@dataclass(frozen=True)
class TextBlock:  text: str; heading: int = 0; bullet: bool = False; spans: tuple[Span, ...] = (); label: str = ""
@dataclass(frozen=True)
class TableBlock: rows: tuple[tuple[str, ...], ...]; titled: bool = True   # rows are rectangular
@dataclass(frozen=True)
class PickDocument: path: Path; blocks: tuple[TextBlock | TableBlock, ...]; separators: tuple[str, str]; notes: tuple[str, ...] = ()
def read_document(path: Path) -> PickDocument                                  # raises PickError
def read_documents(paths) -> tuple[tuple[PickDocument, ...], tuple[str, ...]]  # documents, problems
```
`Span` is `editing.reading_view.Span`. `label` marks headers, footers, text boxes, footnotes and "Page 2".

- [x] Tests in `tests/picking/test_reading.py`, documents built in the test with python-docx, pypdf and raw XML:
  - order of paragraphs and tables; headings and bullets; header and footer labelled
  - `test_text_in_controls_insertions_and_boxes_is_shown`: the three texts are in the blocks, the deleted text is not, each once
  - `test_cells_merged_down_repeat_and_merged_across_do_not_shift`: `[["Dept", "Name"], ["Sales", "Ana"], ["Sales", "Dan"]]` and `["Total", "", "5"]`
  - `test_a_row_with_fewer_cells_is_padded`; nested table text is in its cell
  - titled: three columns yes; two columns plain no; two columns bold yes; `w:tblHeader` yes
  - PDF: 12 people over 3 pages are 3 tables with 4 equal rows each and equal titles; text around them stays in order; a line break inside a cell becomes a space
  - `test_one_bad_file_does_not_stop_the_others`: a PDF without text, a broken file and a good one give 1 document and 2 problems that name the files
  - a file over 50 MiB and an unknown type are refused; a picture gives the note "Pictures are not shown."
- [x] Implement. Walk the Word XML myself: python-docx skips content controls and insertions.
- [x] Suite, commit `feat: read Word files and PDFs into text and tables`

### Task 2: Values

**Produces**
```python
@dataclass(frozen=True)
class Value: kind: str; data: str | int | Decimal | date; shown: str   # kind: text, number, percent, date
def read_value(text: str, separators: tuple[str, str]) -> Value
```

- [x] Tests in `tests/picking/test_values.py`. Romanian style `(".", ",")`: `7.850` and `7.850 lei` are 7850; `9.432,50 RON` is 9432.50; `-45` is -45; `15%` is percent 0.15; `5,5%` is 0.055; `1 martie 2026`, `01.03.2026` and `01/03/2026` are 2026-03-01, shown `01.03.2026`. English style: `7,850.00` is 7850; `7.850` is text; `March 1, 2026` is a date, shown `2026-03-01`; `03/04/2026` is text; `25/03/2026` is a date. Text in both: `00123`, `1900515990021`, `0722 123 456`, `30 zile`, `5 mld lei`, `=1+1`, `31.02.2026`, an empty string. Spaces around the text are dropped, words inside stay as they are.
- [x] Implement, suite, commit `feat: turn picked text into numbers and dates only when certain`

### Task 3: The session

**Produces**
```python
@dataclass(frozen=True)
class Source: document: int; block: int; start: int = 0; end: int = 0; last_block: int = -1; row: int = -1; column: int = -1
@dataclass(frozen=True)
class Cell: text: str; value: Value; source: Source
class Column: name: str; color: int; origin: tuple[int, int, int] | None     # document, block, column
class Row: document: int; cells: list[Cell | None]
class Sheet: name: str; kind: str; columns: list[Column]; rows: list[Row]; titles: tuple[str, ...]   # kind: empty, table, facts
class PickSession:
    documents, current, sheets, sheet_index, target, looked_at, landed
    add_documents(documents); open_document(i); open_sheet(i)
    pick_words(source); pick_cells(block, r1, c1, r2, c2); toggle_column(block, c); take_table(block)
    same_tables() -> list[tuple[int, int]]; add_same_tables()
    look_at(r, c) -> Source | None; aim_at(r, c); empty_looked_at()
    rename_column(c, name); remove_column(c); remove_row(r); undo(); can_undo
    tints(document) -> Tints
def guidance(session) -> Guidance     # html, action, label
```
The rules are the ones the mockup's script already follows, and its 19 checks become tests.

- [x] Tests in `tests/picking/test_session.py` and `test_guidance.py`: the mockup's 19 checks; plus
  - `test_looking_at_a_value_never_lets_the_next_pick_replace_it`
  - `test_same_titles_on_other_pages_add_their_rows`: 4 rows become 12, and only the columns taken so far
  - `test_a_name_is_suggested_from_the_label`: `Salariat: ` gives `Salariat`; `Concediul anual de odihnă este de ` gives `Concediul anual de odihnă`; a two-column table gives the cell to the left
  - words across paragraphs become one value joined with a space
  - undo after each kind of change; 50 steps at most
- [x] Implement, suite, commit `feat: keep the picked table, the next cell and undo`

### Task 4: The workbook

**Produces** `write_workbook(sheets: Sequence[Sheet], destination: Path, sources: Sequence[Path]) -> Path`, raises `PickError`.

- [x] Tests in `tests/picking/test_workbook.py`: types and formats after reopening (`0`, `0.00`, `0.0%`, `dd.mm.yyyy`); `=1+1` stays text; empty sheets are left out; sheet names are cut to 31 characters, cleaned and unique; unnamed columns become `Column 2`; a source file and a wrong suffix are refused; a failed write leaves an existing file as it was and no temporary file behind
- [x] Implement: stage beside the destination, reopen and compare, then replace. Commit `feat: write the picked table to Excel and check it`

### Task 5: The document view

**Produces** `PickPage(QListView)`: `show_document(document)`, `set_tints(tints)`, `reveal(source)`; signals `words_picked(object)`, `cells_picked(int, int, int, int, int)`, `column_clicked(int, int)`, `table_requested(int)`.

One list item per paragraph and per table row, so only what is visible is drawn.

- [x] Tests in `tests/test_pick_page.py` with real mouse events: dragging over words, also backwards and across paragraphs; a drag from inside `7.850` takes `7.850`; a double click takes one word and a triple click nothing more; a click on a title, on a cell, a drag over cells, a drag inside one long cell; the button above the table; `test_a_large_table_opens_fast`: 2,000 rows by 7 columns under 2 seconds
- [x] Implement, suite, commit `feat: show the document and pick from it with the mouse`

### Task 6: The table view

**Produces** `PickTable(QTableView)`: `show_sheet(session)`; signals `cell_clicked(int, int)`, `column_renamed(int, str)`, `column_removed(int)`, `row_removed(int)`.

- [x] Tests in `tests/test_pick_table.py`: letters, numbers and titles in row 1; "lands here" in the green cell only; numbers on the right; the cross on a column and on a row; renaming; the green cell scrolls into view
- [x] Implement, suite, commit `feat: show the picked table like a worksheet`

### Task 7: The screen and its worker

**Produces** `PickScreen(QWidget)` with signals `read_requested(object)`, `save_requested(object, object)`, `cancel_requested()`, `back_requested()`, `busy_changed(bool)`, and `PickWorker(QObject)` with actions `read` and `save`.

- [x] Tests in `tests/test_pick_screen.py` and `tests/test_pick_worker.py`: drop and browse; one bad file; the whole timesheet and contracts flow by mouse; the hint's three buttons; save, failure and saved page; discard question; cancel while reading; no document text in the log
- [x] Implement, suite, commit `feat: add the pick screen and its worker`

### Task 8: Put it in the app

- [x] Tests in `tests/test_main_window_pick.py`: the card opens the screen without Ollama; leaving with picks asks first; both nav buttons; closing the window while reading and while saving; the footer says "No AI is used on this screen"
- [x] `CreateScreen` gets `pick_requested`; the card emits it instead of changing the route. `MainWindow` owns the page, thread and close handling, like Edit. Adjust `tests/test_create_appearance.py:76`.
- [x] Suite, commit `feat: open the pick screen from Pull information into Excel`

### Task 9: Prove it and hand it over

- [x] New captures `11a` to `11d`, compared side by side with the mockup pictures
- [x] Try it on the 16 ordinary documents and the 35 test documents: every table and every number in the file is in the view
- [x] PRD, changelog, release notes, README, status, map. `REVIEW.md` from the template. Push, draft PR.
- [ ] Alex tries it on his own files. Then the review request to Codex.
