# Review: 2.6.0 Help for smaller models

**Reviewer, start here**
1. Pull first. Read this file, then the code.
2. Continue from "Not checked yet" and the open findings. If the code changed since the last review, check the changes too. A pass covers only the version it names.
3. Add your review below under your own name. Number new findings after the last one.
4. Commit and push only this file, after each part you finish. Have no other unpushed commits. If the push is refused, pull and try again. Never force.
5. Do not change the code. No client data in this file.

Version to review: `641ce109cd4e57621b4b1a79842555def3197fe5`, compared with `ad0a5be` on main. Changes since the last reviewed version: `git diff 4090291 641ce10`.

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

## Please check now

Check only the changes since `4090291`, unless one of them affects something else.

1. `_unit_beside_differs` and `_changed_by_its_context`: does common contract or invoice wording get a needless mark, and does any scale, sign or unit directly beside a number still get through?
2. `_relocate` and `_same_date_in_quote` after F5 and F6.
3. `separators_in` as the shared rule: did extraction keep its earlier behavior?
4. `check_change` with one number style.

Use the known limits above as accepted unless you find a concrete case that is worse than described.

## First review request, kept for the record

Start with the plan's five Review Focus cases, the builder corrections above and saved-output gate behavior. Check the original and modified patch against the approved rules, particularly table-cell quote proof, separator and unit interpretation, window fallback, loaded-model notice after selection and cancellation, and Word review warnings without changes to the saved document bytes. Verify the four captures, report-only Romanian distinction, and version/notes. Review the existing public release and Mac pilot boundaries by diff against the base. Source checks are the only hosted checks authorized for this branch. Alex owns the merge and any milestone, tag or publication decision.

## Reviews

Not checked yet: version `4090291`, by Codex. A real 16 GB card and the native Windows build remain untested.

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
