# Review: 2.6.0 Help for smaller models

**Reviewer, start here**
1. Pull first. Read this file, then the code.
2. Continue from "Not checked yet" and the open findings. If the code changed since the last review, check the changes too. A pass covers only the version it names.
3. Add your review below under your own name. Number new findings after the last one.
4. Commit and push only this file, after each part you finish. Have no other unpushed commits. If the push is refused, pull and try again. Never force.
5. Do not change the code. No client data in this file.

Version to review: `30b452b582ec6cedbca0f91b091415585b769b0e`, compared with `ad0a5be` on main. Changes since the last review: `git diff eb0ebb4 30b452b`.

**Finish line, decided by Alex on 2026-12-23, replacing the earlier one:** only two things block the merge: a number or date without a mark that is not in the document, or a workflow that got worse than in the published 2.5.1. Whether a value is the right one for its column is for the user to check. That is an accepted limit, listed in the [PRD](PRD.md#260-help-for-smaller-models), and the same as in 2.5.1. Anything else goes under "For later" at the end of the review and does not start another round.

Roles from 2026-12-23, on Alex's word: Claude is the builder, Codex the reviewer.

Built: Tasks 0 to 6 of the [approved plan](docs/superpowers/plans/2026-12-22-release-2.6.0.md). Quote-proven repairs and evidence, fitting windows, Create timeouts, Word review warnings, Romanian fixtures, approved screens and 2.6.0 release preparation.

Decided by Alex: [PRD 2.6.0](PRD.md#260-help-for-smaller-models) records the replacement of strict literal-only grounding, the additional model-fit check, Gemma 4 12B and Qwen3 8B Q4_K_M as required test models, and the approved screens. The existing prompts, English corpus, labels, preservation rules and evaluation thresholds remain in force.

## Tested

Windows local isolated suite, Python 3.12.14 and PySide6 6.11.2. All five patch hashes matched the plan. The recurring pytest cache permission warning was the only warning in each full run.

| Task | Commit | Targeted passed | Full passed |
|---|---|---:|---:|
| 0 | `7414df6` | Baseline | 1,395 |
| 1 | `27b5264` | 384 | 1,450 |
| 2 | `7b81430` | 329 | 1,454 |
| 3 | `7d547a3` | 473 | 1,480 |
| 4 | `1a4b79a` | 237 | 1,498 |
| 5 | `9a742b8`, `2efb027` | 38 source captures and all model checks | 1,499 |
| 6 | `6de1b3e` | Version and notes preparation | 1,499 |

The seven-test discrepancy from the plan begins in the supplied Task 1 patch, with nine additional regression cases added by Codex across Tasks 1, 3 and 4. The strengthened cancellation test retains its existing count. Task 1's test-first collection error was the expected missing `number_separators` import.

Live model check reports, produced once in the specified order on the RTX 5090 Laptop GPU with 24,463 MiB. Both installed model identities and Q4_K_M quantization were confirmed by the edit report.

| Check | Gemma 4 12B | Qwen3 8B |
|---|---|---|
| English short | 279/280, 8 flagged | 280/280, 9 flagged |
| English long | 40/40, 1 flagged, whole at 65,536 | 35/40, 40 flagged, sectioned at 32,768 |
| Unflagged wrong in English | 0 | 0 |
| Word edits | 11/12, 0 verification failures | 11/12, 0 verification failures |
| Romanian (report-only) | 27/27, 0 unflagged wrong | 26/27, 1 unflagged wrong |

[English extraction report](docs/evaluation/2.6.0-extraction.json) and [Word edit report](docs/evaluation/2.6.0-edit.json) both exited 0. The [Romanian report](docs/evaluation/2.6.0-romanian.json) exited 1 as expected because the English gate is applied by the evaluator. The plan makes Romanian report-only. Qwen's sectioned accuracy was lower than Claude's run but every value was flagged, satisfying the unchanged sectioned gate. Neither Word edit passed the shorten task on this run. Model checks on a real 16 GB card remain pending.

The four approved PNGs match their supplied files by SHA-256. Captured 38 synthetic screenshots at 1280x800 logical, 1.25 scale, and compared the four new screens. The full suite also checks the 1024x640 captures and action reachability. Local captures are in `.venv/screens-2.6.0`.

## Builder corrections to the supplied patches

- Task 1: a row repair could borrow an unrelated value from a different cell or a quote crossing cell boundaries. Two new cases failed before the fix. The repair now maps the original quote's literal value span to a single cell, retaining grounding boundaries before substituting the cell quote.
- Task 2: supplied patch unchanged.
- Task 3: when a small or unknown-size model moved from partly loaded to fully loaded, the existing size recommendation disappeared. Two new cases failed first. The size recommendation is restored when the fit warning clears, while respecting dismissal. The cancellation test also failed because a cancelled job queried metadata before checking cancellation. The early check now skips that call.
- Task 4: five regression cases failed because requested `45` matched `4500`, `4.5`, `-45`, or a substring of `145`, and a partial email matched a different explicit address. Use exact tokens for emails and conservative numeric equality for supported English formatting, retaining signs and decimal magnitude. The existing numeric formatting test still passes. Warnings remain display-only.
- Task 5: the first capture lacked the approved mixed green/yellow review and both Word warnings. Use three synthetic Romanian sources including a missing leave value and a synthetic agreement with an unasked email change plus a name left behind. Match the warning-review legend wording to the approved PNG and check the new capture names and acknowledgement gate. Clarify the PRD revision header and the two model checks. Regenerate the map, including the actual plan, new tests and report files.
- Task 6: update the README's language description to account for the measured Romanian extraction feature, plus the requested version, GPU recommendation, release notes, status and map. The review-only follow-up pins the preparation commit without rewriting history.

## Builder changes after the first review, 2026-12-23

Commit `b15ce26`, answering F1 to F3. Tests were written first and failed for the listed cases.

- **F1 and F3:** `_without_unit` now accepts a number with a unit only when every word is known: currencies, units of time and a short list of neutral words. Each unit of time must also be named by the column. The list of refused words is gone. PRD and changelog state the rule and Alex's decision.
- **F2:** edit warnings compare the number, not its spelling. `30-day`, `1st`, `99.5%`, `3-5`, `2,400` for `2,400.00` and `2.650` for `2650` are not new numbers. `45` against `4500`, `4.5` and `145` still warns.
- **Table dates:** a date the model rewrote and quoted together with its table label is now repaired, through the same proof as before: one matching row, one date in the quote, the same day.

| Check on the new version | Result |
|---|---|
| Source suite | 1,544 collected and run. 1,535 passed; 9 build and notice tests need PySide6 6.11.2 and are covered by the hosted run |
| English extraction | Passed. Gemma 279/280 short and 40/40 long. Qwen 280/280 short and 35/40 long, all 40 marked. 0 wrong and unmarked |
| Word edits | Passed. 11/12 each, 0 verification failures |
| Romanian, report only | Gemma 27/27. Qwen 26/27, 1 wrong and unmarked, the known amendment date |

Correction to Claude's review below: its "1,483 passed" came from a split runner that skipped 7 screen tests because of a space in a test name. Codex's full run and the hosted run covered them. The runner now fails if any collected test does not run.

## Builder changes after Codex's review, 2026-12-23

Commits `f0a9955` (F4 to F8) and `1c361d4` (F9 and the limit below it). Tests were written first and failed for the reported cases.

- **F4:** currency codes come from a fixed list. The text after a number may hold only known words and plain separators, so `%`, `+` and `m²` stay marked.
- **F5:** a date is repaired only when the quote holds one full date that is not joined to another part of a range.
- **F6:** direct matches and matches across a table row are counted together. More than one place means no move.
- **F7:** `extraction/number_style.py` holds one rule for number style, now used by extraction and by edit warnings. Each comparison uses one style, English unless the text is clearly Romanian. This follows your recommendation and restores the warnings without losing the Romanian example.
- **F8:** only time units and ordinals are removed from a number. A two-part number at the start of a paragraph is a label only with its closing mark, as in `2.1.`.
- **F9 and the bare number, decided by Alex on 2026-12-23:** the source text beside a number counts, whichever way the model copied it. A minus sign, percent, scale word or contradicting time unit keeps the mark, with the new issue `number_context`. This closes `5` from `5 mld lei` as well as `45` from `-45 lei`.
- **Opposite qualifiers:** `net` in a gross column and `business days` in a calendar column stay marked when they are part of the value.
- **Corrections on yellow values** are shown together with the reason for the mark.

| Check on this version | Result |
|---|---|
| Source suite, PySide6 6.11.2 | 1,626 of 1,626 passed |
| English extraction | Passed, same scores as before. No value was marked by `number_context` |
| Word edits | Passed, 11/12 each, 0 verification failures |
| Romanian, report only | 27/27 and 26/27, the known amendment date |
| Invented contract with `5 mld lei`, `-45 lei`, `2 %`, `1 lună` and a compact date range | Both models: every trap marked or stored correctly |

Known limits: amounts in accounting brackets such as `(45.00)` are not read as negative. A scale in a table header or another cell is not seen. `30 (treizeci) de zile` returned as a whole stays marked, although it is right. A bare `20` from `20 zile` stays unmarked in a column that names no unit.

## Builder changes after Codex's third review, 2026-12-23

This was the third round on the same subject, so Alex chose a redesign over more patches.

- **F10 and F11, the reversed rule:** `extraction/number_context.py` replaces the list of words to refuse. A number stays unmarked only when the text right beside it is known to leave the amount unchanged. Unfamiliar text keeps the mark. The same check applies before the number: an attached minus, a minus with a currency symbol, a joined number.
- **F12:** a date is repaired only when nothing around it suggests another date, part of a date or a range.
- **F13:** a grouped amount at the start of a paragraph, such as `2.500.000`, is no longer read as a heading number.
- **F14:** accepted by Alex as a limit and recorded in the PRD.
- `30 (treizeci) de zile` now converts, because the spelled-out number in brackets is recognized.

| Check on this version | Result |
|---|---|
| Source suite, PySide6 6.11.2 | 1,725 of 1,725 passed |
| English extraction and Word edits | Both passed, same scores as before. The rule marked no value |
| Romanian, report only | 27/27 and 26/27, the known amendment date |
| 48 harmful sentences in two batches, each written before it was tried | First batch 22 of 24 marked, both misses then fixed. Second batch 24 of 24. All 48 marked on this version |
| 48 harmless sentences, same method | 45 stay unmarked on this version. The other three are needless marks |
| Whole user path with gemma4:12b | Columns, extraction, save and edit worked. All present values right, two dates corrected |

Needless marks are the accepted cost of this rule. The list of ordinary words may grow later.

## Builder changes after Codex's fourth review, 2026-12-23

F15 and F16 are both real. Alex asked for a simpler version instead of one more fix, so this change mostly removes code.

- **Numbers follow the 2.5.1 rule again.** `number_context.py`, numbers with units and number words in brackets are gone. A number the model returned together with words stays marked, as in 2.5.1. This closes F15.
- **One short check stays:** a minus sign right before the number, also beside a currency sign or code, or a word for hundred, thousand, million or billion right after it. It only adds marks. Both models needed it: they answered `458.750,40` for `458.750,40 milioane RON` in an ordinary report.
- **F16 is an accepted limit.** 15 April 2026 is in the document. 2.5.1 saves it without a mark too, when the model copies it as written. In six tries on such periods neither model took the wrong end.
- **F9 to F11:** the minus sign and the words above stay checked. Any other wording beside a number is the accepted limit.

| Check on this version | Result |
|---|---|
| Source suite, PySide6 6.11.2, fresh clone | 1,642 of 1,642 passed. The earlier 1,725 included the tests of the removed rules |
| 200,000 random number cases against the 2.5.1 code | No number that 2.5.1 marks for its wording is unmarked here. The previous version had 56 |
| 240,000 generated documents with known numbers and dates | No value without a mark was missing from its document |
| 667 saved answers of both models, 35 test documents | Same result as the previous version for every answer. 5 marked, against 22 in 2.5.1 |
| 16 ordinary documents written by another local model, 126 number and 32 date answers | No needless new mark on a number. All 5 answers without `milioane` marked. Dates marked: 6, against 27 in 2.5.1 |
| English extraction, live | Passed. Gemma 279/280 short and 40/40 long, Qwen 280/280 short and 35/40 long. No wrong value without a mark |
| Romanian extraction, live, report only | Gemma 27/27, Qwen 26/27 with 1 wrong value without a mark, the known amendment date |
| Word edits | Not repeated. No editing code changed since the last passing run |

For later: an answer such as `15%` stays marked even in a column named `(%)`. 2.5.1 does the same.

## Please check now

Check only the changes since `eb0ebb4`, against the finish line above.

1. Apart from a quote moved to its only place, is there a number that 2.5.1 marks and this version does not?
2. Can a number or date without a mark be missing from the document?
3. Did removing the number rules break anything else?

## First review request, kept for the record

Start with the plan's five Review Focus cases, the builder corrections above and saved-output gate behavior. Check the original and modified patch against the approved rules, particularly table-cell quote proof, separator and unit interpretation, window fallback, loaded-model notice after selection and cancellation, and Word review warnings without changes to the saved document bytes. Verify the four captures, report-only Romanian distinction, and version/notes. Review the existing public release and Mac pilot boundaries by diff against the base. Source checks are the only hosted checks authorized for this branch. Alex owns the merge and any milestone, tag or publication decision.

## Reviews

Not checked yet: the changes up to `30b452b`, by Codex. A real 16 GB card and the native Windows build remain untested.

### Claude, 2026-12-23, version `6de1b3e`

**Result:** changes needed before merge, all in small areas. F1 needs Alex's decision first. Claude wrote the original patches, so this review is independent only for the builder corrections. Those are correct and fixed real defects in the supplied code.

**Checked**
- Every code difference from the supplied patches, and each builder correction by reading and by separate probes.
- Full suite on a fresh clone: 1,483 passed. Nine build and notice tests fail on Claude's PC, as they do on `ad0a5be`, because it has PySide6 6.11.1. Hosted run 51179914723 passed on the branch head.
- The three model reports: identities, quantization, windows and gate results match this file. They hold no document text or personal paths.
- Captures `10a` and `10b` rendered again and compared with the approved screens: they match.
- Prompts, English documents and labels, LICENSE, build scripts, packaging and dependencies are unchanged. The only fixture change is `profiles.json`, as planned.
- `/api/chat` with thinking off also works for a model that has no thinking mode (llama3.1:8b).

**F1. A number with an unknown unit is stored without a mark. Important.** Status: fixed in `b15ce26`, by Alex's decision of 2026-12-23.
- What goes wrong: `_without_unit` rejects a list of known scale words and accepts everything else. The list has gaps, so wrong amounts reach the table unmarked. 2.5.1 marked every value below.

| Column | Value in the document | Stored by 2.6.0, no mark |
|---|---|---|
| Valoare contract | 5 mld lei | 5 |
| Valoare contract | 5 mio EUR | 5 |
| Rate | 5 per cent | 5 |
| Zile preaviz | 1 an | 1 |
| Notice days | 2 quarters | 2 |
| Preaviz | 20 zile, then 1 lună | 20, then 1 |

- Also accepted: mrd, trillion, dozen, pct, bps, basis points, thousandths, fortnight, trimestru.
- Agreed behavior: PRD 2.6.0, Numbers, says scale words and a time unit that differs from the one the column names stay flagged. The first five rows break that. The last row follows the current text, because the column names no unit, but it mixes days and months in one column.
- Recommended fix: accept only what is known instead of rejecting what is known. After optional words such as `de`, `working` or `calendar`, the first unit word must be a currency, or a time unit that the column's name or description mentions. Everything else stays marked, as in 2.5.1.
- What else it changes: `5 bucăți` and `20 zile` in a column that names no unit become marked. This narrows the PRD sentence "One number followed by a unit in words converts to that number", so it is Alex's decision. A throwaway version passed all 162 tests in `test_value_repairs.py`, `test_grounding.py` and `test_pipeline.py`, and kept every approved example.
- Tests to add: every row above, plus `21 de zile lucrătoare`, `10 working days`, `7.850 lei brut` and `40 ore/săptămână` as accepted values.

**F2. The edit warning fires on ordinary rewording. Minor.** Status: fixed in `b15ce26`.
- What goes wrong: "within 30 days" rewritten as "a 30-day period" shows "You didn't ask for this: 30 became 30-day". The same happens with `24-month`, `1st March` and `99.5 %` becoming `99.5%`. Hyphenated periods are common when text is shortened, and false warnings teach people to ignore the box.
- Agreed behavior: PRD 2.6.0, Edit warnings, lists new numbers nobody asked for. These numbers are not new.
- Fix: compare the number itself, without a following `-word`, an ordinal ending or a space before `%`. Keep `45` against `4500`, `4.5` and `145` as warnings.
- What else it changes: nothing. Warnings are display-only.

**F3. PRD wording for F1.** Status: fixed in `b15ce26`. Update the Numbers paragraph and the changelog with Alex's decision when F1 is fixed.

**Not worth the work, kept visible** (Alex asked for everything to be fixed; the first two are fixed in `b15ce26`)
- "Raise the fee to 2650 lei" with the result `2.650 lei` gives a false warning. Edit targets English.
- A rewritten date whose quote joins a table label and its value stays marked, although it could be proven. That is safe.
- Qwen3 8B scored 35 and 39 of 40 on the long files in two runs. Every value was marked both times, so the gate holds.

### Codex, 2026-12-23, version `40902914c28f9d10de328babdcbd8afb90616221`

**Result:** changes needed before merge. The new whitelist rejects the supplied lowercase examples, and the ordinary table-date repair and requested number rewording work. Additional probes found holes in the evidence and warning rules. I recommend fixing the deterministic cases below and letting Alex decide the explicitly identified limits of semantic checking. This is a review of the entire branch, including `b15ce26` and the corrections since `6de1b3e`.

**Checked**

- Full isolated suite on Python 3.12.14 and PySide6 6.11.2: **1,544 passed in 290.76 seconds**, with the existing pytest-cache permission warning. [Hosted run 51186575358](https://github.com/alexnosx/Simplicitor/actions/runs/51186575358) on head `9251d79` passed **1,544 tests in 263.57 seconds** and skipped the build. The head differs from the reviewed version only in this review file.
- Read the corrected grounding, number-separator suggestions, saved workbook and review path, adaptive window and Ollama client/worker changes, Create generation and templates, edit warning and review/save path, capture changes, version, requirements and release notes. The original task patches were also independently read during implementation. No additional finding in the window fallback, cancellation/worker lifetime, Create request or save preservation paths. The original tests and the added checks cover the agreed normal behavior.
- Independently generated a synthetic XLSX candidate from the probes for F4 and F5, reopened it with the production reader, and observed numeric `5` in both affected amount cells and `2026-03-01` in the date cell. All three Evidence rows were `verified`, the date had `Corrected from = 01.03.2026`, and `candidate.issues == ()`. These would be saved without acknowledgement.
- Inspected all three committed evaluation reports. Both English path gates and both Edit gates pass, both model tags have the recorded Q4_K_M identity, and Qwen's sectioned 35/40 has zero unflagged cells. Romanian 27/27 and 26/27 remains report-only, with one unflagged wrong value for Qwen. No document text, replies, quotes or personal paths in the reports. I reviewed the reported results and did not rerun Ollama against this revision.
- Rendered 38 source captures at 1280x800 logical and 1.25 scale from `9251d79`. All four new screens match the approved wording, colors, layout and actions. The four committed reference PNGs are byte-identical to Alex's approvals. The full suite includes the 1024x640 capture checks. Local captures: `.venv/screens-2.6.0-review-4090291`.
- Confirmed `main` remains `ad0a5be` and the Mac pilot `66a9f45`. LICENSE, prompts, English documents/labels, dependencies, packaging and workflows have no changes. The model-profile selection is the approved exception. No native build or real 16 GB qualification was run.

**F4. Important. An unrestricted three-letter prefix or suffix bypasses the unit whitelist (residual F1).** Status: fixed in `f0a9955`.

- Trigger/result: in a decimal Amount or Rate column, proposals with exact source quotes `5 MLD`, `5 BPS`, `5 PCT` and `MIO 5` all produce the number 5 with `flagged=False`. The first two were saved and reopened as verified numeric cells without candidate issues. Lowercase `5 mld lei` now correctly remains flagged.
- Evidence: [`_number`](simplicitor/extraction/grounding.py#L216) removes `[A-Z]{3}` as if it were a currency marker before `_without_unit` ever sees it. The same bypass existed on the base, but Alex's new approved rule explicitly requires every unit to be known. Also, `_without_unit` discards punctuation when forming `words`: `5 lei %` passes as 5, even though it contains the unsupported percent sign.
- Agreed behavior: [PRD 2.6.0, Numbers](PRD.md#260-help-for-smaller-models), Alex's 2026-12-23 decision. The unknown-unit check must apply to the entire literal value.
- Recommendation: restrict the prefix/suffix marker to actual supported currency codes/symbols and have the suffix grammar reject unknown punctuation such as `%`. Test the uppercase variants and the symbol case alongside the existing accepted lei, RON, EUR and time-unit examples. Any otherwise unsupported currency code will remain a flagged literal, consistent with the decision. No unit conversion should be guessed.

**F5. Important. A compact date range is miscounted as one full date and repaired.** Status: fixed in `f0a9955`.

- Reproduce with source/quote `Period: 1 March 2026-28 February 2027`, model value `01.03.2026`, date column Start date with DMY. The code returns a verified date `2026-03-01` with a correction. `Period: 2026-03-01-2027-02-28` and a table with label `Period` and the same compact range in its value cell also reproduce. Adding ` to ` between the dates correctly leaves the proposal flagged.
- Evidence: [`_DATE_IN_TEXT`](simplicitor/extraction/grounding.py#L23) excludes a date beginning immediately after a hyphen, so `_same_date_in_quote` misses the second date. The synthetic saved workbook proves the green correction passes without a review mark.
- Agreed behavior: the PRD Repairs paragraph permits repair only when the quote holds exactly one full date. The smallest fix is to count both full dates in adjacent ranges conservatively before allowing the repair, including compact ISO ranges. Keep tests for valid single dates and the existing partial-token guard. This only removes false assurances from ambiguous quotes and preserves the single-date repair.

**F6. Repeated quote locations can still point Evidence at the wrong table cell.** Status: fixed in `f0a9955`. Minor data impact, but an agreed evidence rule is broken.

- Synthetic rows: first row has two cells `Start date` and `1 March 2026`. Second row has the single cell `Start date 1 March 2026`. The model cites the first row's date cell, and quotes `Start date 1 March 2026`. With value `01.03.2026`, the corrected date is verified but the saved anchor moves to the second row's cell. The same happens for a literal `1 March 2026` proposal. Both places hold the same date, so the date itself is right. Two matching joined rows without the single-cell variant are correctly rejected.
- Evidence: [`_relocate`](simplicitor/extraction/grounding.py#L94) returns a single direct-unit match before checking other rows that contain the same quote across cells. This violates the PRD Repairs rule that repeated quotes are not moved.
- Recommendation: count direct-unit and genuinely cross-cell matches together when relocating, counting one location once. If more than one location proves the quote, keep it flagged. An anchor with a valid direct quote and a unique table-date repair remain supported.

**F7. Important, display-only. Accepting either number style suppresses warnings for real changes of amount.** Status: fixed in `f0a9955`, following the recommendation.

- `The fee is USD 2.65.` rewritten as `The fee is USD 2,650.` with instruction `Make it formal.` gives no warning. In English these amounts are 2.65 and 2,650. Original `The fee is USD 30.`, instruction `Set to 2.65 USD.`, output `The fee is USD 2,650.` also gives no warning. The first example produced the expected warning at `6de1b3e`; `b15ce26` introduces the false negative. The requested Romanian example `Taxa este 2.400 lei.` rewritten to `Taxa este 2.650 lei.` with instruction to raise to 2650 lei still works.
- Evidence: [`_amounts` and `_among`](simplicitor/editing/change_checks.py#L32) accept any overlapping interpretation. An ambiguous spelling can therefore stand for amounts 1,000 times apart.
- Agreed behavior: PRD Edit warnings should omit ordinary formatting differences and warn about new amounts nobody asked for. The accepted Romanian example must remain usable. I recommend being conservative where both interpretations are possible, using the existing English target convention unless the text gives a clear Romanian notation cue, and warning if equality is uncertain. This may add a warning for a legitimate formatting-only edit with ambiguous notation. The edit remains reviewable and saving is unchanged. Alex decides that tradeoff.

**F8. Important, display-only. Removing numeric suffixes and apparent list labels hides new amounts.** Status: fixed in `f0a9955`.

- `The fee is USD 45.` to `The fee is USD 45-thousand.` after `Make it formal.` gives no warning on the corrected version, but did warn at `6de1b3e`. `_NUMBER_ENDING` strips arbitrary hyphen words, so thousand disappears. The related new-branch issue is a paragraph beginning `2.5 million lei is due.` rewritten to `3.5 million lei is due.` with an unrelated instruction, which also gives no warning because `_LIST_LABEL` treats a decimal at the start as a dotted list number. Both are realistic monetary edits.
- Agreed behavior: PRD Edit warnings permits recognizing unchanged numbers such as `30-day` and `1st`, not removing significant numeric information. I recommend limiting the suffix normalization to the known formatting forms it was introduced for, and keeping a bare paragraph-initial decimal as a fact unless it is explicitly marked as a list label. This preserves the existing regular list labels and accepted period/ordinal examples. A changed bare dotted heading number could now warn, which is a conservative display-only result.

**F9. Important pre-existing data risk. A negative numeric amount can lose its sign without a mark.** Status: fixed in `1c361d4`, by Alex's decision of 2026-12-23.

- In a decimal Amount column, source/quote `-45 lei`, model value `45`, gives the positive number 45 with `flagged=False`. Confirmed both on `ad0a5be` and on `4090291`. This is a realistic credit or adjustment amount. The existing `_at_token_boundaries` checks letters/digits and decimal/grouping continuation but ignores an adjacent sign. The user can see the source text, but save is enabled automatically.
- Recommendation: for numeric fields, treat a directly attached sign as part of the numeric token, so omitting it leaves the value flagged. A focused regression should cover the negative amount and legitimate signed amounts. This is a narrow strengthening of the existing literal-boundary rule, outside the new whitelist alone. It does not need new model logic.

**Limits and decisions for Alex (no wider semantic engine proposed)**

- Are the so-called neutral words neutral? `5 lei net` in Gross salary and `30 business days` in Notice calendar days both convert and verify. The qualifier matters even though the number is literal. These are currently within the agreed limitation that a correctly quoted but wrong fact can pass. If Alex wants deterministic protection when the column explicitly names the opposite qualifier, flag just those explicit conflicts (gross/net and calendar/business). Otherwise keep this limit visible. Do not infer the meaning of arbitrary column descriptions.
- A bare model value `5` with a quote `5 mld lei` or `5 million USD` also verifies on both the base and the current branch. Fixing F4 catches the unknown unit in the proposal itself, but does not guarantee every model that strips a unit from its value is caught. The current literal-evidence contract has that limitation. Catching omitted scale/unit information in quote context would be a wider rule, with potential more review marks. Alex decides whether it is worth that change. Separately, a lone `7,850 lei` defaults to English separators and converts to 7850; three-decimal Romanian prices can be ambiguous. The explicit separator choice and full sentence remain available to the user. Do not change the approved separator policy without a decision.
- Minor: a corrected date from a sectioned file has `Corrected from` in Evidence, but the yellow review cell shows only its issue message. The current screen test deliberately expects the correction explanation only for verified cells. Alex's general decision says review shows the correction. If that wording is intended for all corrected dates, show the correction alongside the yellow reason, without changing its flag or acknowledgement. The original value is preserved in the saved workbook's Evidence, so no additional data-preservation problem.

**Not checked yet:** fixes to the above findings, any subsequent revision, native Windows qualification, or actual use on a 16 GB card. No further merge recommendation until the deterministic holes and Alex's decisions are resolved.

### Codex, 2026-12-23, version `641ce109cd4e57621b4b1a79842555def3197fe5`

**Result:** changes needed before merge. The exact cases in F4 to F9 are fixed. The remaining findings below are concrete gaps in the new or corrected rules. As this is the third review round, bring the remaining issues to Alex for a decision. I recommend one narrowly scoped fix for the four material findings F10 to F13, and accepting F14's minor evidence-location limit if Alex agrees. The existing known semantic and formatting limits can stay as agreed.

**Checked**

- Reviewed only the changes since `4090291`, including the two correction commits, new regression tests, UI correction disclosure, PRD and model reports.
- Full isolated suite on Python 3.12.14 and PySide6 6.11.2: **1,626 passed in 246.80 seconds**, with the existing pytest-cache permission warning. [Hosted run 51193875406](https://github.com/alexnosx/Simplicitor/actions/runs/51193875406) on `3f6405b` passed **1,626 tests in 415.22 seconds**, with build skipped. `3f6405b` changes only REVIEW.md from `641ce10`.
- Reproduced the exact earlier failures and checked the new tests. The literal `5 MLD`, bare `5` in `5 mld lei`, bare `45` in `-45 lei`, compact complete-date ranges, the duplicated quote across two different rows, the original USD/RON formatting differences, the `45-thousand` change and the paragraph-initial `2.5 million` change now behave as required. The flag explanation now includes the correction for yellow dates. The exact previous cases are closed, subject to the related concrete cases below.
- Ordinary context probes stayed unmarked: `30 (thirty) calendar days` in Delivery calendar days, `30 days of invoice date` in Payment days, `45 lei (gross), VAT separately` in Amount, `45, of which 5% is tax` in Amount, `40 ore/saptamana` in weekly hours, `5% per year` in annual interest, and `USD 500 due by 30 March 2026` in Amount. I found no needless marking in these ordinary invoice and contract examples.
- The old extraction separator patterns are carried into `separators_in` with equivalent input collection and the same mixed-style fallback. The earlier separator cases and normal requested Word formatting examples pass. The known ambiguity of a single comma followed by three digits in otherwise mixed text remains under the accepted separator rule. I have kept that and the other stated limits closed. Explicit opposite qualifiers now flag when included in the proposed literal, as the builder describes.
- Reopened a synthetic workbook through `write_candidate` and `read_candidate` for F10 to F12. The monthly interest, negative currency amount and spaced partial date range all came back as verified, with zero candidate issues. These can be saved without acknowledgement.
- The committed model reports retain the previous English and Word gate successes: Gemma 279/280 short and 40/40 long, Qwen 280/280 short and 35/40 long, zero unflagged wrong English values, both Word 11/12 and zero verification failures. No `number_context` marker occurs in the committed extraction reports. Romanian remains report-only, 27/27 and 26/27. The reported model runs are Claude's, and I did not rerun Ollama in this review.
- `main` and the Mac pilot still point to `ad0a5be` and `66a9f45`. No changes to LICENSE, prompts, English documents/labels, profiles, dependencies, packaging or workflows in this delta. The full suite includes the source capture checks. Native Windows qualification and a real 16 GB card remain untested.

**F10. Important. Recognizing an expected scale prevents checking the rest of the rate.** Status: fixed by the reversed rule, `e239ebb` and `0efb6af`.

- The ordinary contract `Interest is 5% per month.` with model value `5` and column `Annual interest (%)` saves verified number 5. The same happens for `Interest at 5% monthly.` and `Revenue of 5 mii lei per month.` in `Annual revenue (mii lei)`. At least the monthly-versus-annual rate must be flagged under Alex's approved adjacent-unit rule. By contrast `5% per year` in the annual-interest column correctly remains unmarked.
- Evidence: [`_unit_beside_differs`](simplicitor/extraction/grounding.py#L267) returns `False` immediately upon meeting a scale named by the column, so the subsequent conflicting time unit is never examined. It also recognizes only noun forms as source time units, although it knows `monthly` for the column. In independent probes `2` from `The notice period is 2 quarters.` and `2 fortnights.` in Notice days also verified. Those were specifically identified as incompatible units in the earlier F1 review. They fall through as ordinary words because the time-unit vocabulary does not recognize them.
- Recommendation: when the encountered scale is expected, continue checking the following words rather than returning success. Recognize the already-known time forms such as `monthly`, and the previously identified quarter/fortnight mismatch when the column explicitly names days. Test the examples above and `5% per year` and `40 ore/saptamana` as the good cases. This restores the [PRD adjacent-unit rule](PRD.md#260-help-for-smaller-models), without interpreting arbitrary prose or changing accepted unknown-column behavior.

**F11. Important. Residual F9: a minus attached to a currency symbol can still be lost.** Status: fixed by the reversed rule, `e239ebb`.

- Source `Credit: -$ 45.` and proposal `45` in Amount produce positive verified 45 in the saved workbook. `Credit: -USD 45.` and `Credit: -$45.` are correctly flagged, so this is a narrow spacing inconsistency, not the previously accepted `Suma - 45` dash separator. The analogous `-€ 45` reproduces. Also, `Value: usd 5 m.` with bare `5` verifies, while `Value: USD 5 m.` correctly flags the millions scale. The prefix currency check is case-sensitive despite unit words being compared case-insensitively.
- Evidence: [`_MINUS_BEFORE` and `_MONEY_BEFORE`](simplicitor/extraction/grounding.py#L72). The optional space in the sign expression applies to the currency-code alternative only. The money-context regex does not recognize lowercase currency codes.
- Recommendation: allow the same space after a symbol as after a supported currency code, and recognize currency codes case-insensitively in the context tests. This preserves Alex's explicit sign/scale protection, the positive dash-separator case and the accepted metres-versus-millions behavior. A small regression set suffices. No accounting-bracket or cross-cell rule is proposed.

**F12. Important. Residual F5: dates joined in ordinary abbreviated ranges still repair.** Status: fixed in `e239ebb`.

- Given `Period: 1 - 15 March 2026`, model `15.03.2026` and a date column, the saved result is verified `2026-03-15` with `Corrected from = 15.03.2026`. The same happens with spaces around an en dash, `Period: 1 March to 15 March 2026`, and `Period: 15 March 2026 to 20 March`. In all these cases the quote describes a range. A user asking for the start date can receive the ending date as a green correction. The exact compact `1-15 March 2026` and two-full-date cases from the earlier review are fixed.
- Evidence: [`_same_date_in_quote`](simplicitor/extraction/grounding.py#L165) checks the prefix with `endswith` without trimming trailing whitespace, and only checks an adjacent dash or slash followed by a digit on the right. It misses common abbreviated ranges separated by spaces or `to`.
- Recommendation: reject repair when a recognizable day/date fragment lies immediately across one of those range separators or `to`. Keep `Date - 15 March 2026` as a valid single date because the dash is a label separator, and preserve the ordinary full-date repair. Keep this limited to the explicit range syntax in the failing cases. It restores the PRD rule that the quote must hold one full date that is not part of a range.

**F13. Display-only, important for financial edits. Residual F8: a grouped amount at the start of a paragraph is stripped as a heading number.** Status: fixed in `e239ebb`.

- A rewrite from `2.500.000 lei sunt datorati.` to `3.500.000 lei sunt datorati.` with the description `Make it formal.` gives no warning. The shared style rule correctly selects Romanian separators. These are two different amounts, one million lei apart. This is the same problem as the former `2.5 million` case for a commonly formatted larger amount. The ordinary `2.5 million`, `45-thousand` and genuine `1.2.3` heading-number cases now work.
- Evidence: [`_LIST_LABEL`](simplicitor/editing/change_checks.py#L17) strips any bare dotted number with at least three parts, including valid grouped money amounts, before `_facts` sees it.
- Recommendation: retain grouped money amounts as numeric facts when their spelling and the chosen number style identify them as an amount. For the specific case the adjacent `lei` is also clear evidence. Preserve the accepted ordinary dotted heading labels. The fix only affects warnings and never changes the proposed or saved document.

**F14. Minor. Residual F6: repeated quote within one row can still relocate to a different cell.** Status: accepted by Alex on 2026-12-23.

- A single table row contains three cells `Start date 1 March 2026`, `Start date`, `1 March 2026`. The model cites the third cell and quotes `Start date 1 March 2026`, with value `01.03.2026`. It is verified and relocated to the first cell. [`_relocate`](simplicitor/extraction/grounding.py#L122) excludes a whole row from cross-cell matching when any direct match occurs in it. The two-row example in F6 is fixed. Here the exact same date and quote are still present in the cited alternative cell, so there is no wrong value or fabricated evidence.
- The PRD says repeated quotes are not moved. Fully enforcing that within one row would mean distinguishing the actual cross-cell quote interval from a direct-cell match, rather than counting a row as one place. Given the limited impact and the risk of adding more relocation complexity, I recommend accepting this case as the remaining evidence-location limit for 2.6.0. Alex decides. If he requires the strict rule, count distinct direct and genuinely cross-cell occurrences before relocation and keep the field flagged when both exist.

**Not checked yet:** any subsequent fix, actual 16 GB hardware, or native Windows qualification. No further application changes were made by the reviewer.

### Codex, 2026-12-23, version `153ea92cd50ec7d0cd9e234ec6e6d3b4de96c04d`

**Result:** two regressions against published 2.5.1 block the merge under Alex's final review rule. Both remove a previous review mark from an unsupported value. F10 to F13 are fixed for the previously reported cases. F14 remains accepted. I recommend only the two narrow corrections below and no further round for the other limits.

**Checked**

- Reviewed `641ce10..153ea92`, with branch head `211a53f1377ac740642e34fe1829c6c85d8fd09e` changing only REVIEW.md. Compared production grounding and the XLSX writing path against the published `v2.5.1` tag (`8a6310ed07cf8bcfb82dc565228835da46b5a28d`). The main base `ad0a5be` has no intervening changes in application code or tests since that tag.
- Full isolated local suite: **1,725 passed in 281.56 seconds**, with the existing pytest-cache permission warning and no timeout dump. [Hosted run 51288507656](https://github.com/alexnosx/Simplicitor/actions/runs/51288507656) on `211a53f` passed all **1,725 tests** in 444.18 seconds and skipped the build.
- Rechecked 5% per month in an annual-interest column, `-$ 45`, `usd 5 m`, quarters in a days column, and the reported ranges `1 - 15 March 2026` and `1 March to 15 March 2026`. They now stay marked. The single date `Date - 15 March 2026` still repairs correctly. The change from `2.500.000 lei sunt datorati.` to `3.500.000 lei sunt datorati.` now produces a warning. Ordinary dotted heading numbering stays quiet.
- Inspected the committed model evaluation results. Both required English extraction paths and both Word gates pass. English extraction reports Gemma 319/320 and Qwen 315/320 with zero unflagged wrong values. Both Word runs report 11/12 and zero verification failures. Romanian remains report-only, with Gemma 27/27 and Qwen 26/27 (one unflagged wrong value). These are the builder's recorded results. No new model run was performed for this review.
- Main and the Mac pilot remain at `ad0a5be` and `66a9f45`. No changes to LICENSE, prompts, English fixtures, dependencies, packaging or workflows in the reviewed delta. No additional regression was found in the changed workflows beyond F15 and F16. Native Windows qualification and a real 16 GB card remain untested.

**F15. Important, saved-value regression. Contradictory spelled-out numbers are silently stripped.** Status: fixed in `6e98168` by removing the code that stripped them.

- Trigger: an amount proposal `5 (five million) lei` from `Contract price: 5 (five million) lei.` in a decimal Price column, or `30 (thirty-five) days` from `Notice period: 30 (thirty-five) days.` in an integer Notice days column. Published 2.5.1 keeps each full literal marked. Current 2.6.0 converts them to verified numbers 5 and 30. A further direct grounding probe with `5 lei (five hundred)` also verifies 5.
- Evidence: [`_SPELLED_NUMBER` and `without_spelled_number`](simplicitor/extraction/number_context.py#L51) remove bracketed words whenever the expression recognizes a number word, without checking that the words mean the same amount. [`_without_unit`](simplicitor/extraction/grounding.py#L268) uses this removal when converting the proposal. The PRD's 2026-12-23 decision permits the text beside the number only when it is known to leave the amount unchanged. This distinction matters in contracts because amounts written in figures and words can disagree.
- Recommendation: remove bracketed number wording only for forms that are demonstrably equivalent to the written number. Preserve approved simple repeats such as `30 (thirty) days` if they can be proved by a small, explicit equivalence rule. Leave other forms marked and preserve their literal value. There is no need for a general number-word parser. This restores the agreed conservative rule at the accepted cost of some extra review marks.

**F16. Important, saved-value regression. A month-only endpoint in a date range can pass the single-date repair rule.** Status: accepted by Alex as a limit on 2026-12-23.

- Trigger: quote/source `Contract from March to 15 April 2026.`, model value `15.04.2026`, confirmed DMY Start date column. Published 2.5.1 keeps the literal marked. Current 2.6.0 verifies 2026-04-15 and records `Corrected from = 15.04.2026`. That date is the end of the range. The analogous `Period: 15 March 2026 to April` also passes the repair rule.
- Evidence: [`_only_date`](simplicitor/extraction/grounding.py#L149) detects joined digits and several partial-date patterns, but a standalone month connected to the full date by `to` satisfies none of them. The quote explicitly describes a date range. This conflicts with the approved [PRD Repairs rule](PRD.md#260-help-for-smaller-models), which permits a correction only when there is no other date or part of a date in the quote.
- Recommendation: keep the repair marked when a month-only endpoint is joined to a full date with a range connector, in either order. Include these two examples and keep `Date - 15 March 2026` and an ordinary sentence using modal `may` before a full date as passing cases. A small range check suffices. The correction need not classify every occurrence of a month word as a date.

**Saved-output evidence for F15 and F16**

I wrote identical synthetic proposals through the production paths from the published tag and the reviewed version, then reopened the resulting XLSX files. This is the observed content of the Data cells and the Evidence status:

| Column | Published 2.5.1 | Reviewed 2.6.0 |
| --- | --- | --- |
| Contract price | `5 (five million) lei`, text, flagged | `5`, number, verified |
| Notice days | `30 (thirty-five) days`, text, flagged | `30`, number, verified |
| Start date | `15.04.2026`, text, flagged | `2026-04-15`, date, verified |

The 2.5.1 candidate had three issues requiring acknowledgement. The 2.6.0 candidate had zero. Local synthetic workbooks are under `.venv/2.6.0-review-153ea92-probes/`. No review fixture or application file was changed.

**For later:** When the model proposes just `5` in a source that gives the contradictory number wording above, both versions can accept the bare number. That already existed in 2.5.1 and does not independently block this merge. Other accepted limits, including F14, needless marks on ordinary wording and the possibility of a correctly quoted but semantically wrong fact, remain closed for this release.

**Next step:** Alex decides on the two demonstrated regressions. Claude receives this review and awaits that decision. No code change, merge, milestone, tag or release was performed by the reviewer.

### Codex, 2026-12-23, version `30b452b582ec6cedbca0f91b091415585b769b0e`

**Result: ready for Alex's merge approval.** No open blocker under Alex's latest finish line. F15 is resolved, F16 is accepted, and the earlier limits remain closed. No new finding requires another round.

**Checked against published 2.5.1**

- Reviewed only `eb0ebb4..30b452b`. Verified that `b3d7aac3e0a727d574c4eaa05a00a28cae447b6c` changes only REVIEW.md from the reviewed version. Compared the number rule directly with the published `v2.5.1` tag (`8a6310ed07cf8bcfb82dc565228835da46b5a28d`). At an already valid source anchor, the literal grounding requirement is equivalent. `_number` uses the old conversion grammar with a narrower currency list and the extra ambiguous-separator mark. `_is_part_of_another_number` runs after successful conversion and can only add a mark. Apart from the approved quote relocation, there is no new route for a previously marked number to pass.
- Independently compared **70,560 numeric cases** through the two actual grounding implementations. Varied number formats, signs, currency markers, unit words, surrounding source text, integer and decimal columns, and confirmed separators. Published 2.5.1 marked 58,264 cases, and the reviewed version marked 65,148. No previously marked case lost its mark at a valid anchor, and each number accepted in both versions had the same typed value. This deliberately includes malformed inputs and is not a measure of normal-user review frequency.
- The date repair and relocation implementations did not change in this delta. An accepted repair still passes through the literal source check again using the quote's extracted date. All 96 additional missing-number/date cases stayed marked, including wrong anchors. The acceptance of an actual date that is the wrong one for its column remains Alex's recorded limit.
- Recreated the F15 proposals using the two production XLSX writers, then reopened the saved files through `read_candidate`. Both versions retain `5 (five million) lei` and `30 (thirty-five) days` as marked text. Both store `USD 120.50` as the verified numeric value 120.5. For a source with `15 April 2026`, 2.5.1 marks the rewritten `15.04.2026` literal, whereas 2.6.0 verifies the source's date and records the model's original spelling. An invented `16.04.2026` stays marked in both. The five-field candidates have four and three issues respectively, with the sole removed issue attributable to the approved date repair. Synthetic workbooks are local under `.venv/2.6.0-review-30b452b-probes/`.
- No remaining imports or calls refer to the removed `number_context.py`, `without_spelled_number`, `_without_unit` or `is_harmless`. The existing `number_context` issue is still recognized by the extraction pipeline and its revised review label. Other application workflows have no implementation change in this delta. The full source suite exercises generation, extraction, saved workbooks, UI review, cancellation and editing preservation.

**Verification**

- Full isolated local source suite: **1,642 passed in 318.38 seconds**, with the existing pytest-cache permission warning and no timeout dump. [Hosted run 51306238225](https://github.com/alexnosx/Simplicitor/actions/runs/51306238225) on `b3d7aac` passed **1,642 tests in 282.79 seconds** and skipped the build.
- Checked the updated committed English model report against the previous report. Gemma remains 319/320 and Qwen 315/320 with zero unflagged wrong values. The counts of unmarked values (311 and 271) and correctly marked values (0 and 36) are unchanged. Romanian remains report-only, 27/27 and 26/27 with one unflagged wrong value for Qwen. The Word model report is unchanged, with 11/12 each and zero verification failures. These are the builder's recorded results. The reviewer did not run Ollama again.
- Main and the Mac pilot remain at `ad0a5be` and `66a9f45`. No changes to LICENSE, prompts, fixtures, model gates, dependencies, packaging or workflows in this delta. Native Windows qualification and a real 16 GB card remain untested.

**For later:** no additional finding. The limitations of determining which value belongs in a column and the deliberately restricted currency-code list are documented behavior under the latest PRD decision. They do not require another review round.

**Next step:** Alex decides the merge. Claude receives this result. No app change, merge, milestone build, tag or release was performed by the reviewer.
