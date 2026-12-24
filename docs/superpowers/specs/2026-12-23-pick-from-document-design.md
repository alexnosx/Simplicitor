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
- When other tables have the same titles, on other pages or in other files, the hint offers **Add their rows too**. **Builder's call:** a timesheet over three pages is three tables. The same button joins the pages of a PDF table that has its titles only on the first page (Alex, 2026-12-24). A page without titles takes their names from the page where its table begins.

**Taking words.** Drag over words, or double-click one. The selection grows to whole words and whole numbers, so half of `7.850` can never land. The points of a list keep their own lines. Words go into the green cell, then the green cell moves on. The column gets a name from the text before the words, such as `Salariat:`, and the user can change it.

**Several files.** Opening the next file starts its row. The hint says what to select next, for example "Now select **Salariat** in **Contract Test Bogdan**."

**Several people in one file.** The next value goes to the row last worked on (Alex, 2026-12-24). In the mockup it could go back to the first row of that file, so to another person. A click on an empty cell still chooses another place.

**Checking.** Click a value to see its place in the document. That never changes anything. **Empty this cell** clears it so it can be selected again. Remove a column or a row with its cross. **Undo** goes back step by step.

**Sheets.** A table and loose words go to different sheets, shown as tabs like in Excel.

**Saving.** The usual Save window, then a new `.xlsx` with one worksheet per sheet and the titles in row 1. Long texts wrap, so each stays in its own cell (Alex, 2026-12-24). A source file is never replaced or changed.

## Values

A value becomes a number, a percentage or a date only when that is certain. Otherwise it stays text, exactly as in the document. **Builder's call**, following the rule of 2.5.1.

- Numbers: `7850`, `7.850,00`, `7,850.00`, with a sign and with a currency sign, code or `lei`. The shape decides first: `4.250,00` and `1.250.000` mean the same in every file. Then the file's own numbers decide: `32,50` proves a decimal comma, `32.50 lei` or `145.90` a decimal point. Only without such numbers does its language count: a Romanian file writes `7.850` for 7850.
- Text: `7.850` in a file that also writes `32.50 lei` or `7.5`, because it has two meanings there; leading zeros; 10 or more digits without separators (phone, personal and account numbers); more than 15 significant digits; two numbers that stand apart, on two lines or with a wide gap; dates before March 1900, which Excel cannot hold.
- Percentages: `15%` is 15% in Excel.
- Dates: English and Romanian month names, ISO, `01.03.2026`. With `/` or `-` only when the day and month cannot be swapped, or the file uses Romanian numbers.
- Text that starts with `=`, `+` or `@` never becomes a formula.

## Reading

- Word: content controls, tracked insertions and text boxes are shown. Deleted text is not.
- Struck-through text, such as an old price, is left out, and a note says so (Alex, 2026-12-24, for Word). A row that is struck as a whole is left out. It counts too when a style strikes the text, as in contracts compared by a program. PDFs work the same way. **Builder's call:** there an old and a new price, 450 and 390 lei, were read as 450390.
- A table inside a cell of another Word table is a table of its own under the outer one (Alex, 2026-12-24), as in PDFs. An outer table without any text of its own is not shown.
- Merged cells: a value merged down is repeated on each row, so every row is complete. A value merged across stays in its first column. A border moved by hand in one row does not make a new column.
- The first row holds titles when the file marks or bolds it, or when a word stands above a column of numbers. Text above text counts from three columns on, because two columns are often a form with labels on the left. A first row with numbers like those below it, or with labels such as "Name:", is data. So is one with a code such as `CO` that also stands among the hours below, or one that counts on, 13 above 14.
- Titles fill as many rows as their merged cells do: "Days" over 1 to 30 is one title block, and the columns are named 1 to 30. The name of the table and rows such as "Month: September" stand above the titles.
- A PDF table goes on on the next page when its cells stand at the same places in most rows and nothing new stands above it. One row is enough: the last page can hold one person. Its first row is data, unless it repeats the titles or clearly holds those of another table, such as "Costs 2025 2026" after "Income 2025 2026". When the app guesses wrong, the link above the table takes that page out of the sheet again.
- PDF tables are put together from the drawn lines on the page, so that every letter inside a table is in one of its cells. The library's own search is not used: on a wide page turned sideways it lost most rows without a word. The edges of a highlight are no lines. A text wider than its cell stays whole in its cell, also when it ends right where the next text begins. A line drawn through the days off does not make a second row. Pages turned in any direction, vertical titles and tables open at the sides read like any other.
- Rows without lines between them, as in most invoices, are parted where a free space runs between the items. Where that is not clear, they stay one row, so that no text lands beside the wrong number.
- Text printed twice at the same place counts once. Raised digits show as raised, `168¹`, and never join a number. Slanted text, such as a watermark, and what someone added on top of a PDF are left out and named in a note. Hidden text is left out.
- Limits stay as they are: 50 MiB per file, 300 PDF pages. A PDF without text is refused with a plain message.

## What happens to the AI way

**Builder's call:** the card opens the new screen, so nobody reaches the AI way any more. Its code stays until Alex has tried the new screen on his own files. Removing it is a separate change after that. This goes out in 2.6.0, which was never published.

## Limits

- The user selects in every file.
- The view shows text and tables, not the page as Word prints it.
- A PDF table without lines between its columns is shown as text, not as a table.
- Automatic numbers of lists show as dots.
- Ticks drawn as symbols, check boxes, comments and filled-in form fields are named in a note, not shown.
- In a PDF, a word broken inside a very narrow cell keeps a space at the break, except after a hyphen: `Ana-Maria`.
- When the end of a page cuts a tall row in two, as Word does, the rest is a row of its own on the next page. A note names those pages.
- A page of a table with nothing but its total, or the name of a group, shows it as text, and the table ends there.
- Text that someone struck out later with a PDF viewer shows like any other text. A note says so.
- In a PDF table that is open at the sides, a row merged over the whole width shows as a line of text between two tables.
- Two PDF tables on following pages can look like one when both hold only words, their titles are not bold and their columns are equally wide.
