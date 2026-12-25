# Simplicitor product requirements

Updated 2026-12-25: the code of the AI extraction is removed; picking from the document replaced it in 2.6.0. This file owns requirements and acceptance values. [Architecture](docs/superpowers/specs/2026-10-08-document-architecture-design.md) owns implementation detail; [UI design](docs/superpowers/specs/2026-10-08-document-workspace-ui-design.md), the [2.0.0 extraction plan](docs/superpowers/plans/2026-10-08-first-release-extraction.md), the [2.5.0 plan](docs/superpowers/plans/2026-10-16-release-2.5.0.md), the [2.6.0 plan](docs/superpowers/plans/2026-12-22-release-2.6.0.md), the [pick from the document design](docs/superpowers/specs/2026-12-23-pick-from-document-design.md) and [plan](docs/superpowers/plans/2026-12-23-pick-from-document.md), and [project status](docs/PROJECT_STATUS.md) complete the review set.

## Purpose

Make local AI useful for confidential documents without scripts or agent configuration. General document creation and selective editing remain the longer-term identity. The first release adds structured extraction into Excel; contracts and invoices are examples, not a restriction to accounting.

## Workflow scope

This is the single workflow table. Other documents link here.

| Workflow | Release scope |
|---|---|
| Prompt-only Create | Preserve Word, PDF, Excel and PowerPoint generation in 2.5.0. |
| PowerPoint creation from built-in templates | Built-in picker only; preserve the generation engine. |
| Create new from DOCX and text-layer PDF sources into XLSX | From 2.6.0 the user [picks from the document](#260-pick-from-the-document), without AI. The AI extraction of 2.0.0 is removed. |
| Invoice line items / one record per table row | From 2.6.0, by taking the table or its columns. |
| Edit for Word (2.3.0) | Selected whole body paragraphs; tables, headers, footers, fields, links, pictures, comments and tracked changes read-only; Excel and PowerPoint later. Preservation contract below. |
| XLSX-to-DOCX reporting | Post-first-release; blocked on the closed operation set below. |
| Local OCR/vision for scanned PDFs | Separate post-first-release milestone. |

The 2.6.0 prerequisites are Windows and local Ollama with a local model. A GPU with 8 GB VRAM is the recommended minimum and 16 GB is the main target; neither is required. The app checks model parameter count and whether the loaded model fits on the card, as described in the 2.6.0 section. Microsoft Office is not required by the application; the one-off Word compatibility check uses installed Word on Alex's PC. No COM, pywin32, Office helper process, OCR engine, or OCR packaging work is added to the application. Sources for extraction are DOCX and PDFs with a usable text layer only; source-based output remains XLSX only. Prompt-only Create retains PDF output and does not acquire a new approval pipeline. Source-based Word/PDF reports remain a later milestone.

English is the target language. From 2.6.0, picking also reads Romanian numbers and dates. Other languages may work but are not tested or claimed.

The published v1.2.1 safety release disabled legacy Edit at its UI and worker entry points, preserving Create/templates. The new Word editor uses an independent editing package; legacy editing remains disabled.

## 2.5.0 UI

> From 2.6.0, [picking](#260-pick-from-the-document) replaces everything below about Pull: columns, review, acknowledgement, file rows and progress.

Offer two modes: Create new (default) and Edit document. Edit document opens the selective Word editor described below. Show the shared product version in the window title, top bar and Settings.

Create new starts with two options, each with a one-line explanation: **Write a new document** and **Pull information into Excel**. The chosen option determines the request. Writing uses its description, file type and save folder, and never sends attached source files. PowerPoint offers the built-in templates business_pitch and technical_overview, with the chosen name and Clear. Pulling uses its request and DOCX/text-layer PDF attachments, always produces Excel, and advances through Choose columns, then Review and save. The user can edit, add, remove and confirm columns before extraction. Reports from source files remain unavailable.

The Azure presentation uses a blue brand row with the actual icon, name/version, **Powered by your local LLM** below the name and **Your documents. Your computer. Your control.** on the right. A second row holds modes, connection status and Settings. Write has four file-format choices. Keep save folders on one middle-elided line with the full path available in a tooltip. At 1280x800, Write and Pull Describe fit without scrolling and show three complete source rows; smaller windows may scroll while their actions remain reachable. Styling introduces no processing, cancellation, review or save rule.

Each option retains its own inputs during switching. Leaving Pull clears columns, review and acknowledgement through setup_changed and discards the owned job. Block switching while any work runs and ignore late results for the other option. Mode switching and Settings also remain disabled during work. Use body text of at least 11 pt, darker borders and numbered boxes, with blue hover, choice and focus states. Source names, paths and evidence are plain text.

File rows show Reading, Ready or Partly read; Partly read means the file has reading problems. Show progress on the file row and the main action. While extracting, retain at least four visible column rows and a light disabled selection. The UI spec owns the reading-problems heading and acknowledgement labels.

Show review acknowledgement whenever the candidate has issues, whether highlighted values, reading problems, or both. The UI spec owns the three acknowledgement labels. Successful generation or extraction export opens a Saved page; source extraction still uses the native XLSX Save As dialog.

Read the selected model's parameter size from Ollama metadata (/api/show). Below 8B or unknown, show this non-blocking warning: **Simplicitor works best with models of 8B parameters or more.** From 2.6.0 there is one more model check: whether the loaded model fits on the graphics card (Alex's decision, 2026-12-22; it replaces "the product's only model check"). Do not infer size from a name, inspect hardware, or disable actions because of either warning. Thinking is off for all extraction calls, including column suggestions.

Review the saved XLSX candidate in a read-only Qt grid. Highlight flagged Data cells; selecting any cell shows its value/proposal, quote, source anchor, and issue. Show coverage issues separately. Re-running replaces the job candidate and resets review and acknowledgement. No PDF preview is needed.

## 2.6.0 Pick from the document

Decided by Alex on 2026-12-23, after the AI extraction failed on his own files: "if we extract information to Excel, then I want to see the Word file, everything I put there, and select bits of it." He approved the [mockup](docs/design/pick-from-document/mockup.html). The [design](docs/superpowers/specs/2026-12-23-pick-from-document-design.md) owns the behavior.

**Pull information into Excel** shows the document on the left and the Excel table on the right. The user clicks column titles, takes a whole table, drags over cells, or drags over words. No AI is used, and Ollama is not needed. Several Word files and PDFs go into one table.

- Copy exactly what was selected. Whole words and whole numbers only.
- A value becomes a number, percentage or date only when that is certain. Otherwise it stays text as in the document. Text never becomes a formula.
- Clicking a value shows its place in the document and changes nothing. Undo goes back step by step.
- Content that cannot be shown is named. A file that cannot be read is named, and the others open.
- Save a new `.xlsx`, read it back and compare it before it replaces anything. Long texts wrap inside their cell. Never change or replace a source file.

**No AI on this screen**, decided by Alex on 2026-12-24 ("Okay, no AI here"). This replaces "not in this version" in the design: it is not planned for later either. Tried first with Gemma 4 12B on invented texts: translating a cell, short versions, grouping, and reading scans. Its mistakes looked right, such as 163 hours for 183, so every value would need checking.

**Decided by Alex on 2026-12-24, after the review of the new screen** ("Yes to all"):

1. Old logs. Versions up to 2.5.1 could write text from PDFs into the app's own log files on the user's PC, and never deleted any, although 7 days were planned. 2.6.0 deletes those files when it starts, and keeps 7 days of its own.
2. Struck-through text in Word, such as an old price, is left out, and a note says so. Before, it showed like any other text.
3. A PDF table over several pages with titles only on the first one: **Add their rows too** joins the pages. Before, only pages that repeat the titles could be joined.
4. A table inside a cell of another Word table shows as its own table under the outer one. Before, it was text inside that cell.
5. The next value goes to the row last worked on, also when one file holds several people. Before, and in the mockup, it could go to the first row of that file.

This replaces the Pull steps in [2.5.0 UI](#250-ui), one record per file, and the extraction parts of [help for smaller models](#260-help-for-smaller-models). Alex tried the new screen on his own files and said on 2026-12-25: "remove it". The code, its model checks and its test files are gone after 2.6.0; the tag `v2.6.0` still has them. One thing stays: at its start the app deletes work folders that versions 2.0.0 to 2.5.1 may have left behind, because they can hold text from documents. The grey Cancel button on **Write a new document** went too, on his word of the same day: writing cannot be cancelled.

**Accepted limits.** The user selects in every file. The view shows text and tables, not pictures or the printed page. A PDF table without lines between its columns is shown as text. Scanned PDFs are refused. The [design](docs/superpowers/specs/2026-12-23-pick-from-document-design.md#limits) has the full list.

## 2.6.0 Help for smaller models

Approved by Alex on 2026-12-22, with the four [mockups](docs/design/2.6.0). The model finds the text; code does everything it can prove. The parts about extraction (Repairs, Numbers, Reading window) are history: that code was removed after 2.6.0. Create, Edit warnings and the model check stay.

**Repairs.** The strict rule was that every value must appear word for word in its quote. Code may now correct a proposal, only when the proposal's own quote proves the correction:

- A date the model rewrote is replaced by the quote's date when the quote is in the source, holds exactly one full date with no other date, part of a date or joined number around it, and the model's value can mean the same day. The confirmed day/month order still decides ambiguous dates.
- A quote with a wrong place moves to the one source unit that contains it. A table label quoted together with its value, or with the date the model rewrote, resolves to the value's cell when exactly one row matches. Repeated quotes and quotes under six characters are not moved.

Everything else stays flagged. One accepted limit: when one table row holds the same quote both in a single cell and across cells, the evidence may point to the single cell. The date itself is the same. A corrected date is verified, green in review and noted in Evidence under **Corrected from**; the Data cell has no fill. Review shows the full sentence around each quote.

**Numbers.** The rule of 2.5.1 stays: a bare number converts, also with a currency sign or a currency code. Codes now come from a fixed list, so `5 MLD` is not a currency. A number the model returned together with other words, such as `7.850 lei`, `21 zile` or `30 (thirty-five) days`, stays flagged. One check is new and only ever adds marks: a number stays flagged as number_context when the document has a minus sign right before it, also beside a currency sign or code, or a word for hundred, thousand, million or billion right after it, in English or Romanian, unless the column names that word. So `458.750,40` from `458.750,40 milioane RON` is flagged. Keep this check short. What it misses is handled as in 2.5.1.

Alex's decision, 2026-12-23. It replaces the rules of the same day on known units and on known harmless text beside a number. In 51 test documents neither required model answered with a number and its unit, such as `7.850 lei`. Only a contract written as a trap made Qwen do so. The word lists also marked correct amounts without need.

**Accepted limit.** An unmarked number or date is written in the document. Code cannot know whether it is the right one for the column. These can stay unmarked: `30` from `30 (thirty-five) days`, `7.850` from `7.850 lei net` in a gross column, `2` from `2 luni` in a column of days, the wrong end of a period such as `from March to 15 April 2026`, a negative amount written as `(45)`, and a scale given elsewhere, such as `(mii lei)` in a table header. 2.5.1 has the same limit. Review shows the full sentence beside each value.

A single separator before exactly three digits, such as `7.850` in an English column, is flagged as ambiguous_number and never guessed. Suggested and manually added columns start with `.` and `,` separators when the files use only that style.

**Reading window.** Files that fit the standard 16,384-token window are unchanged. For longer files, try the smallest of 32,768 and 65,536 that holds every file whole, within the model's own limit. Use a larger window only when Ollama reports the model entirely on the card; otherwise step down and keep sections with mandatory review.

**Model too big.** After AI work, if the selected model is only partly on the card, show the dismissible line: **This model doesn't fully fit on your graphics card, so it may be slow. A smaller model will work better.** It never blocks work.

**Create.** Every Create request turns thinking off, asks for a 16,384-token window and allows 300 seconds. Ollama's own default is 4,096 tokens on cards under 24 GB, which cut slide decks off. A timeout says: **The AI took too long to write this document. Try again, or ask for a shorter one.**

**Edit warnings.** Review lists new emails and numbers nobody asked for, and replaced names still present in the selected part, at most five lines. The same number written differently is not new: `30-day` for `30 days`, `1st` for `1`, and `2.650` for `2650` when the text uses Romanian number style. The whole comparison uses one style, so `2.65` and `2,650` always differ. These are text comparisons, not a check of meaning. They never block or change the proposal and are not saved in the document.

A correctly quoted but wrong fact still cannot be detected by code.

## 2.3.0 Edit for Word

The editor introduced in 2.3.0 keeps its engine and preservation contract in 2.5.0. The D2 red Before markers and removed/merged-paragraph notice are a display-only review amendment for 2.5.0.

Open one standard Word document (.docx), select a continuous range of whole body paragraphs, describe a change, review the selected part before and after, and save a new file. A selection cannot cross a table or a read-only paragraph. Tables, headers and footers are shown read-only. Paragraphs containing fields, links, pictures, form fields, tracked changes, comments, section breaks, unsupported constructs or non-collapsed inline bookmarks are read-only with a reason. The collapsed Word _GoBack bookmark is supported. The [technical design](docs/superpowers/specs/2026-10-13-edit-for-word-design.md) defines the exact editability and formatting rules.

Refuse password-protected, digitally signed and Word-protected documents. Refuse unreadable or malformed packages, macro-enabled files, templates, Strict OOXML, unsupported encodings and field/comment structures that cannot be mapped safely. Protection is refused when enforced; Track Changes being on is allowed. File refusals leave the original unchanged and show a plain message.

| Acceptance value | Requirement |
|---|---|
| Input size | At most 50 MiB for one .docx. |
| Document length | At most 300 page equivalents, computed by the existing reader using 3,000 extracted characters per equivalent, without Word pagination. |
| Selection | At most 6,000 characters in a continuous whole-body-paragraph range. |
| Description | At most 2,000 characters. |
| D1: saved changes | One change per saved file. After saving, show the path, "The original is unchanged." and Open another document. Further changes require opening the saved file. |
| D2: review | Show only the selected part before and after. Highlight changed or added words in light green in After. Show removed or replaced text in pale red with a strike-through in Before, and a clear notice when original paragraphs are removed or merged. These markers are display-only; the original stays unchanged. Warn that longer text can change page breaks. |
| D3: Track Changes | Allow editing and show: "Track Changes is on in this document. This change is saved without revision marks." Do not create revision marks. |
| D4: model gate | From 2.6.0, each of gemma4:12b (Q4_K_M) and qwen3:8b-q4_K_M; before that, qwen3:8b-q4_K_M and llama3.1:8b-instruct-q4_K_M. Each must pass at least 11 of 12 fixed tasks with zero candidate verification failures. Confirm installed tag, digest and Q4_K_M identity. Run seed 0 with the approved prompts, tasks and mechanical checks; do not send checks to the model. |

Only selected paragraphs may be patched. Preserve every other package part's decompressed bytes and every byte outside the selected range of the main document part. All six candidate checks must pass before Review. Preserve unchanged formatting and supported bookmark boundaries according to the design; never silently substitute a broadly reserialized document. The preservation contract below is unchanged.

Save As defaults to `<name> (edited).docx` beside the original. Never overwrite the original, including equivalent paths. Require a .docx destination and normal overwrite confirmation for another existing file. The worker records the destination after dialog acceptance, stages and reads back the file, rechecks the original and destination at the commit point, then replaces the destination. An original that changed, disappeared or became unreadable requires reopening; a changed or unreadable destination requires choosing again. Write failures keep the proposal available without showing success.

Open and proposal work can be cancelled. An accepted save finishes before close; show the waiting message on the visible screen. If that save fails during closing, keep the window open with the failure on Save. Discarding a selection, description or unsaved proposal requires confirmation, with Keep editing as the default; pick a replacement file before asking so cancelling the picker retains the current work. Settings and mode switching are blocked during work, and cancelled or stale replies cannot reach Review.

English synthetic fixtures and the one-off read-only Word compatibility check are the acceptance evidence. No broader LibreOffice or Google Docs compatibility is claimed. Excel and PowerPoint editing, table editing, PDF preview and multiple unsaved changes remain later work.

## Source reading and records

> History: these rules belong to the AI extraction of 2.0.0 to 2.5.1. Its code was removed after 2.6.0, on Alex's word of 2026-12-25. [Picking](#260-pick-from-the-document) replaced it.

Read structured units with stable source references, without truncation or source changes. Read DOCX body paragraphs and table cells in document order, plus Word headers and footers as separately anchored units. Read PDF page text; PDF table extraction is unnecessary for this release. Disclose supported scope and flag unsupported structures.

Name detected unread Word content in coverage: text boxes, tracked insertions/deletions/moves, form fields, fields, embedded documents, footnotes/endnotes and nested tables. Text in tracked moves uses the same not-read warning as other tracked text. Tracked formatting or row changes instead require review in Word while their text remains readable. Show reading problems before the table is used, under the UI spec's incomplete-reading heading.

Every attachment defines exactly one output row, even when files share a name or identical contents. Send the whole file in one request whenever it fits the estimated num_ctx budget after accounting for prompt and output tokens. Use the approved conservative estimate described in architecture; it may section files that an exact tokenizer would fit. Only files exceeding this budget are sectioned, using that same context. Accumulate the file's fields across non-overlapping sections in code. Each section uses the whole-file request format with only its current source units; never send previous_fields or source_scope. Do not discover multiple narrative records or implement row-level continuation/header matching. Code owns the complete file/column roster; model omission cannot silently remove rows or fields.

Inspect every PDF page for zero/near-zero extracted text. List affected pages in review and Evidence; never presume they are empty. They block a claim of complete extraction. A fully unreadable source fails preflight; partially readable output requires explicit acknowledgement of incomplete coverage. This check cannot recognize image-borne text on otherwise text-bearing pages.

Track selected units as processed, structurally excluded, or failed, with reasons. An oversized unit or failed section is a visible coverage issue. Reading and sectioning details belong to [architecture](docs/superpowers/specs/2026-10-08-document-architecture-design.md#source-reading-and-sectioning).

## Columns and grounding

> History: these rules belong to the AI extraction of 2.0.0 to 2.5.1. Its code was removed after 2.6.0, on Alex's word of 2026-12-25. [Picking](#260-pick-from-the-document) replaced it.

The model proposes column names, descriptions, and types from the request and first source. The user edits and confirms the proposal before extracting all files; manual add/remove/edit remains available after a failed proposal. Types are text, integer, decimal, and date, defaulting from the proposal and falling back to text.

Use English numeric defaults: comma thousands separator and full-stop decimal separator, changeable per column. Accept numeric dates and English month-name forms, including "15 March 2026", "March 15, 2026", and "15-Mar-2026". Ask for day/month order only when the source contains ambiguous numeric dates. Preserve text identifiers and distinguish missing values from zero.

For every field, require a nullable string value, a verbatim quote, and a stable anchor. Code checks that the anchor belongs to that file and the quote occurs in its unit after whitespace normalization. For every column type, the value must appear word for word inside the quote at token boundaries: adjacent characters cannot be letters/digits, or commas/periods continuing a number. Check those boundaries in both the quote and its matched source context, so a shortened quote cannot hide a partial token. Sentence-ending punctuation is allowed. Only then does code convert that literal value to the confirmed column type; the model never normalizes it. From 2.6.0 code may first repair a proposal that its own quote proves; see [Help for smaller models](#260-help-for-smaller-models). For example, quote "Total: USD 12,500.00" with value "12,500.00" passes, and code converts it to 12500.00. Values "12500.00", "2,500.00", and "500.00" do not pass that quote. English date conversion includes ordinal days and legal wording such as "the 15th day of March 2026".

Build JSON schema from confirmed columns and permitted file record IDs; use the existing Ollama format argument and validate responses in code. Missing fields, schema failures, bad evidence, unsupported conversions, and conflicts remain present and flagged. Source/model text cannot execute commands or formulas.

A verified value wins over an unverified grounding/conversion proposal regardless of section order; retain the unverified proposal and its evidence in alternatives. Multiple unverified proposals cannot prevent a later verified value from winning. Two verified values that disagree remain a flagged conflict. Request/schema failures, including actual context truncation, cannot be hidden by this merge rule.

Numeric conversion accepts a currency symbol (£, $, €, ¥) or three-letter uppercase code immediately before or after the number, with optional space. Strip that marker only after the complete proposed value passes verbatim grounding. Preserve it in Evidence. In integer/decimal columns, a leading zero followed by another digit is flagged as leading_zero and retained as literal text; 0.50 remains valid. Empty or whitespace-only model values and the trimmed, case-insensitive string "null" represent absent nulls, remain flagged for review, and project to blank Data cells.

Grounding checks evidence consistency, not semantic correctness. A correctly quoted invoice date placed in a due-date column can pass it. Review exposes every cell's quote, and the labelled gate limits these unflagged errors.

## Workbook and save

> History: these rules belong to the AI extraction of 2.0.0 to 2.5.1. Its code was removed after 2.6.0, on Alex's word of 2026-12-25. [Picking](#260-pick-from-the-document) replaced it.

Write a dedicated Data/Evidence workbook. Data contains one row per file and all confirmed columns. Write grounded values under the confirmed types. Write validation-failed proposed values as literal text, highlighted, with their issues in Evidence. From 2.0.0 onward, every extracted Data cell from a file requiring sectioning must be highlighted and flagged with sectioned_source, including otherwise verified values and blank fields. This review flag preserves verified values, Excel types, and number/date formats; existing validation failures retain their literal proposals and original issues. The whole-file path retains its existing validation behavior. Fields with no proposal remain blank and flagged. Exporting flagged or incomplete output requires acknowledgement.

Evidence contains record, field, verbatim model value, quote, source anchor, status, and issue; each Data cell resolves its entry. Include file labels and stable row references without absolute paths. Distinguish coverage issues from model fields.

Keep identifiers and formula-like text literal in both sheets. Never activate formulas/hyperlinks or silently clip, round, or coerce values to fit Excel. Numbers Excel cannot represent exactly are retained as highlighted literal proposals with issue excel_precision; save the remaining fields normally. Over-long text and invalid control characters in values/evidence cause a visible error before saving a candidate.

Keep one candidate per job in the application-data folder. Re-running replaces it and resets review. Build the grid from the saved candidate file. Save uses a standard Save As dialog with normal Windows overwrite confirmation, then copies that candidate. Require an .xlsx destination suffix (case-insensitive) and refuse a destination equal to any source path. Stage the copy in the destination folder and rename only after a successful write; failure cannot leave a partial output or show success.

Delete job folders on normal close after handles/workers finish. At startup, delete only Simplicitor's own job folders older than 24 hours. No crash-recovery UI is required.

## Limits and evaluation gates

> History: these limits and gates belong to the AI extraction of 2.0.0 to 2.5.1. Its code was removed after 2.6.0, on Alex's word of 2026-12-25. [Picking](#260-pick-from-the-document) replaced it. The file limits of 50 MiB and 300 pages also hold for picking and editing. Editing has its own [checks](#230-edit-for-word).

| Measure | Requirement or retained proposal |
|---|---|
| Maximum source size per job | 300 pages total, approved. PDF uses actual pages; DOCX uses displayed page equivalents as defined in architecture, without Office pagination. |
| Labelled fixtures | At least 20 synthetic English DOCX/text-PDF contracts and invoices and 200 scored field slots. Include eight prose-based documents with parties in preambles, ordinal dates, sentence-contained amounts, and supplier/invoice identifiers in Word headers. One record per file, including table-contained fields, competing dates, missing fields, literal strings, and fields spread across pages. |
| Field accuracy | Whole-file path: at least 95% correct Data values against independent labels under confirmed column types. Missing records/fields count as incorrect except labelled absent values. Flagging alone does not make a wrong value correct. Sectioned accuracy is reported without gating it. |
| Unflagged wrong values | Whole-file path: at most 1% of its scored slots, including semantic errors that pass grounding. At 200 slots, at most two; fail at three. Sectioned path: zero unflagged values, whether correct or incorrect. Every sectioned Data cell requires review with sectioned_source. Flags come from extraction/validation, never labels. |
| Review burden | Report flag rates on correct values and expected missing values separately. Whole-file indiscriminate flagging is not a usability pass; sectioned sources intentionally require review of every value, including in 2.2.0. |
| Evaluation candidates | From 2.6.0 (Alex's decision, 2026-12-22): gemma4:12b at Q4_K_M is the main model and qwen3:8b at Q4_K_M the minimum; both must pass. This replaces qwen3:8b and llama3.1:8b. Models that need more than 16 GB VRAM are optional reference results and cannot be selected. |

Run evaluation on [B1](docs/PROJECT_STATUS.md#benchmark-environment) using the actual English fixture files, anchored readers, and shared grounding/scorer. The Task 1 fixtures fit one request; the full-pipeline corpus also includes larger sectioned files. Record the candidate, quantization, and fixed settings described in [architecture](docs/superpowers/specs/2026-10-08-document-architecture-design.md#model-requests).

Task 1 is the single early stop gate on actual fixture files, testing the common whole-file production path. Stop and report if neither candidate passes, including when only a reference model passes; Alex decides any scope change. Task 6 reruns the corpus through the full production pipeline as the release check, including the existing labelled files too large for a single request. For 2.0.0, the 40 sectioned slots are diagnostic and do not qualify autonomous extraction accuracy; no extra sectioned fixtures are required. The sectioned criterion checks mandatory review coverage, and its accuracy remains informational. Full-pipeline evaluation checks each path against its own criterion and exits non-zero if any evaluated non-reference candidate has a failing path. Saved-output and complete-coverage checks still apply. Aggregate counts are diagnostic and cannot hide a failing path. Timings may be recorded for information only; speed is not a release criterion and these measurements are not performance claims.

## Privacy and failure behavior

Processing stays local with a confirmed local model and local-only runtime configuration. No cloud fallback or remote OCR. Keep contents, prompts, responses, quotes, identifiers, and sensitive paths out of diagnostics and tracked evaluation reports. Use synthetic fixtures.

Retain instructions after failure, prevent duplicate jobs, and support cooperative cancellation. A blocking HTTP request can finish or time out before cancellation completes. Cancelled jobs cannot save results.

## Packaging

Use the existing Nuitka/PySide6 foundation and one standalone payload. Retain the per-user MSI introduced in 2.1.0, with a portable ZIP of that same payload and SHA256SUMS.json. Install into the fixed per-user Programs/Simplicitor folder, with Desktop and Start Menu shortcuts and current-user registration. The MSI refuses an existing 2.0.0 NSIS installation; users uninstall it first, preserving settings and documents. Distribute through GitHub Releases and simplicitor.com. No Microsoft Store or paid signing. Customers need no Python, Office, OCR runtime, or agent configuration for the new workflow.

Preserve settings, templates, and user documents during repair, upgrades and uninstall. Investigate unsigned Windows blocks with default protection enabled; MSI packaging does not establish publisher trust. [Packaging procedures](docs/code-signing.md) retain historical release evidence; the [2.1.0 plan](docs/superpowers/plans/2026-10-09-release-2.1.0.md#testing-policy-alex-2026-10-09) owns the current testing policy.

Run the isolated full local source suite after each task; synthetic temporary-file creation/deletion and mocked build tests are allowed. Never run installers, uninstallers, msiexec, Windows Sandbox, WiX, build.py or qualification on Alex's PC, or install tools/dependencies locally. Pushes run hosted source tests only. The 2.5.0 Task 5 milestone builds and qualifies the exact source commit by manual dispatch on GitHub. A passing milestone prepares the release; Task 6 tagging/publication still require Alex's separate go. Earlier milestone checks remain historical evidence.

## Post-first-release requirements

Edit for Word in 2.3.0 was built from its approved mockup, technical design and implementation plan and comes before invoice line-item/table-row extraction. Table-row extraction needs its own design. Multiple narrative records, table continuation/repeated-header matching, and OCR/vision remain outside this release.

Selective editing remains outside 2.2.0, with Word first and Excel/PowerPoint later. Confirm exact targets, patch a separate candidate, and review before saving. Apply edits directly to OOXML parts: w:t, a:t, cell values, and shared strings. Every unedited package part's bytes remain identical; edited parts differ only at approved target nodes. Word editing must preserve every byte of document.xml outside the approved selection without whole-part reserialization. Define shared-string alias handling so a selected cell edit cannot affect other cells. Do not broadly reserialize unrelated content.

Office COM is reserved for later PDF preview export and Excel recalculation on disposable copies. COM-saved copies cannot replace preserved patched output. Feature support and allowed node changes need a later design.

XLSX-to-DOCX reporting is blocked on a closed operation set: sum, count, average, difference, and percent, filtered by period or group over a confirmed range. The model selects a structured query; code validates and executes it.

PDF write-back, general agents, RAG/indexing, model management, cloud services, and other platforms remain outside this release.

## License decision

Decision made: Simplicitor 2.0.0 onward uses the MIT License. Copyright (c) 2026 Alexandru Pop. Releases up to and including v1.2.1 remain under PolyForm Noncommercial 1.0.0; their release licenses are unchanged. Bundle the application LICENSE at the payload root beside third_party/. Third-party libraries retain their separate terms and notices. Publication still requires explicit authorization.
