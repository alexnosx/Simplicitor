# Review: 2.6.0 Pick from the document

**Reviewer, start here**
1. Pull first. Read this file, then the code.
2. Continue from "Not checked yet" and the open findings. If the code changed since the last review, check the changes too. A pass covers only the version it names.
3. Add your review below under your own name. Number new findings after the last one.
4. Commit and push only this file, after each part you finish. Have no other unpushed commits. If the push is refused, pull and try again. Never force.
5. Do not change the code. No client data in this file.

Version to review: `05cb6c4e4441ce4f7147fead4fd1ad89b6e1e95c`, compared with `2e64f0c` on main.

Roles, on Alex's word: Claude is the builder. For this review he assigned a fresh Opus reviewer on 2026-12-24, instead of Codex. The builder starts it, and it sees the code and this file, not the builder's conversation.

Built: **Create new > Pull information into Excel** opens a screen with the document on the left and the Excel table on the right. The user selects column titles, cells or words, and they land in the table. No AI, no Ollama. New package `simplicitor/picking` (no Qt), three widgets `app/widgets/pick_*.py`, one worker. The AI way cannot be reached any more; its code stays until Alex has tried the new screen, and leaves in a separate change.

Decided by Alex on 2026-12-23: he rejected the AI extraction after trying it on his own files, approved the [mockup](docs/design/pick-from-document/mockup.html), and asked for it to be written and built. The [design](docs/superpowers/specs/2026-12-23-pick-from-document-design.md) marks what was the builder's call. The [plan](docs/superpowers/plans/2026-12-23-pick-from-document.md) says what was built differently.

**What counts as a finding:** a value in Excel that differs from what was selected, something in the document that is missing from the screen without a note, a changed or replaced source file, lost picks without a question, a freeze or a crash, or a step that worked in 2.5.1 outside this card and does not now.

Accepted limits, from the design: the user selects in every file; the page is not drawn as Word prints it; a PDF table without lines between its columns is text; automatic numbers of lists show as dots; ticks drawn as symbols, check boxes and form fields are named in a note. In a PDF table that is open at the sides, a row merged over the whole width shows as a line of text between two tables.

Alex's first try, 2026-12-24, with a PDF of his own: picking and saving worked. In Excel, long texts ran over the cells beside them. Fixed in `ac82bf8`, with lists that keep their lines and hours like 7.5 as numbers.

Tested, on Windows, Python 3.12 and PySide6 6.11.2, with invented files only:
- Full suite on a fresh clone: 1,937 of 1,937 passed.
- In real Excel: long texts wrap, the rows grow with them, and short capitals stay on one line. PDFs printed by Word and Excel read right, with lists in cells, vertical titles and a two-row header.
- Every word of 65 test documents is on the screen, compared with the raw file.
- Random picks: 54,000 steps, about 950 saved Excel files reopened and compared, no mismatch. Random mouse and keys on the real screen: 8,100 events, no error.
- Random ruled PDF tables with merged cells, six line styles, pages turned in all directions: about 14,500 compared with the known truth, 1,350 of them with the final reader. Only the open-sided case above differs.
- Speed: a Word file with 3,000 paragraphs and 1,000 table rows opens in under 1 second, a 100-page PDF in 4 to 5 seconds, a table of 2,000 rows in 0.2 seconds.
- Screens compared with the mockup at 1280x800, and at 1024x640.

Not tested: Alex's own files, the packaged app, a screen reader.

Please check, most important first:
1. `picking/pdf_reader.py`: letters and lines into tables. It replaces the library's table search, which lost most rows of a wide page turned sideways without a word.
2. `picking/models.py` `make_table`: which rows are titles, merged cells, thin columns. A person must never disappear into the titles.
3. `picking/word_reader.py`: content controls, tracked changes, text boxes, merged cells.
4. `picking/values.py`: a value becomes a number, percentage or date only when that is certain.
5. `picking/session.py` and `picking/workbook.py`: the green cell, undo, several files, staged saving.
6. `app/main_window.py`: closing or leaving while reading or saving, and with unsaved picks.

## Reviews
