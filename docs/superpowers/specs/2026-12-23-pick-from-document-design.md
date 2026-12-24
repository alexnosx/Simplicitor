# Pick from the document: design

Approved by Alex on 2026-12-23 ("Better, yes. This is the plan: ... write it, and then build it"), from the [clickable mockup](../../design/pick-from-document/mockup.html) and its pictures of a [timesheet](../../design/pick-from-document/1-timesheet.png) and [contracts](../../design/pick-from-document/2-contracts.png). Lines marked **Builder's call** were not in the mockup. Alex can change them.

## Why

Alex tried the 2.6.0 test build on his own files. A timesheet came back with every column empty, a long Word document came back useless. His words: "if we extract information to Excel, then I want to see the Word file, everything I put there, and select bits of it."

The AI way makes one row per file. A timesheet with 12 people gives the first person only, with no mark, in 2.5.1 and in 2.6.0. Taking the same table directly, without AI, gives 12 of 12 in 0.2 seconds.

## What it is

**Create new > Pull information into Excel** opens a screen with the document on the left and the Excel table on the right. What the user selects on the left lands in the table. No AI is used, so it works without Ollama.

**Goals:** copy exactly what was selected; bring several files into one table; show where every value came from; stay fast on large tables.

**Not in this version:** repeating a selection on other files by itself; typing values into the table; pictures and exact page layout; scanned PDFs.

**Never on this screen:** AI. Decided by Alex on 2026-12-24, see the [PRD](../../../PRD.md#260-pick-from-the-document).

**It has failed if** a value is wrong or missing without the user being able to see it.

## Ways considered

1. **The user selects everything.** Always what was picked, but done for each file. Chosen.
2. Select once and the app repeats it on files with the same layout. A good second step.
3. The AI fills the table and the user corrects it. Dropped: today's problem on a nicer screen.

## How it works

**Add files.** Drop or browse Word files and PDFs. Each file gets a tab. A file that cannot be read is named with the reason; the others still open.

**The document.** Text, headings, lists, tables, headers, footers, text boxes and footnotes, in document order. PDFs show the same way: lines of text and tables. A cell over several columns is drawn as one cell. A note names content that is not shown, such as pictures, ticks, form fields or a watermark.

**Taking from a table**
- Click a column title to take the column. Click it again to give it back. A title over several columns, such as "Days", takes all of them. **Builder's call.**
- **Take the whole table** takes every column.
- Drag over cells to take a part, with its titles. Click one cell to take one value.
- When the app guesses wrong about the titles, a link above the table switches its first rows between titles and data. **Builder's call.**
- When other tables have the same titles, on other pages or in other files, the hint offers **Add their rows too**. **Builder's call:** a timesheet over three pages is three tables.

**Taking words.** Drag over words, or double-click one. The selection grows to whole words and whole numbers, so half of `7.850` can never land. The points of a list keep their own lines. Words go into the green cell, then the green cell moves on. The column gets a name from the text before the words, such as `Salariat:`, and the user can change it.

**Several files.** Opening the next file starts its row. The hint says what to select next, for example "Now select **Salariat** in **Contract Test Bogdan**."

**Checking.** Click a value to see its place in the document. That never changes anything. **Empty this cell** clears it so it can be selected again. Remove a column or a row with its cross. **Undo** goes back step by step.

**Sheets.** A table and loose words go to different sheets, shown as tabs like in Excel.

**Saving.** The usual Save window, then a new `.xlsx` with one worksheet per sheet and the titles in row 1. Long texts wrap, so each stays in its own cell (Alex, 2026-12-24). A source file is never replaced or changed.

## Values

A value becomes a number, a percentage or a date only when that is certain. Otherwise it stays text, exactly as in the document. **Builder's call**, following the rule of 2.5.1.

- Numbers: `7850`, `7.850,00`, `7,850.00`, with a sign and with a currency sign, code or `lei`. The style comes from the file. A Romanian file counts as written with a decimal point when its table cells hold numbers like `7.5` and none like `7,5`.
- Text: a single separator before exactly three digits that could mean either, leading zeros, 10 or more digits without separators (phone, personal and account numbers), more than 15 significant digits.
- Percentages: `15%` is 15% in Excel.
- Dates: English and Romanian month names, ISO, `01.03.2026`. With `/` or `-` only when the day and month cannot be swapped, or the file uses Romanian numbers.
- Text that starts with `=`, `+` or `@` never becomes a formula.

## Reading

- Word: content controls, tracked insertions and text boxes are shown. Deleted text is not.
- Merged cells: a value merged down is repeated on each row, so every row is complete. A value merged across stays in its first column. A border moved by a hair in one row does not make a new column.
- The first row holds titles when the file marks or bolds it, or when a word stands above a column of numbers. Text above text counts from three columns on, because two columns are often a form with labels on the left. A first row with numbers like those below it, or with labels such as "Name:", is data.
- Titles fill as many rows as their merged cells do: "Days" over 1 to 30 is one title block, and the columns are named 1 to 30. A line over the whole table, such as its name, stands above the titles.
- PDF tables are put together from the lines on the page, so that every letter inside a table is in one of its cells. The library's own search is not used: on a wide page turned sideways it lost most rows without a word. Pages turned in any direction, vertical titles, tables open at the sides, and rows without lines between them, as in most invoices, read like any other. Letters printed twice at the same place count once. Slanted text, such as a watermark, is left out and named in a note.
- Limits stay as they are: 50 MiB per file, 300 PDF pages. A PDF without text is refused with a plain message.

## What happens to the AI way

**Builder's call:** the card opens the new screen, so nobody reaches the AI way any more. Its code stays until Alex has tried the new screen on his own files. Removing it is a separate change after that. This goes out in 2.6.0, which was never published.

## Limits

- The user selects in every file.
- The view shows text and tables, not the page as Word prints it.
- A PDF table without lines between its columns is shown as text, not as a table.
- Automatic numbers of lists show as dots.
- Ticks drawn as symbols, check boxes and filled-in form fields are named in a note, not shown.
