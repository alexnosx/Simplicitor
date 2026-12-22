# Review: 2.6.0 Help for smaller models

**Reviewer, start here**
1. Pull first. Read this file, then the code.
2. Continue from "Not checked yet" and the open findings. If the code changed since the last review, check the changes too. A pass covers only the version it names.
3. Add your review below under your own name. Number new findings after the last one.
4. Commit and push only this file, after each part you finish. Have no other unpushed commits. If the push is refused, pull and try again. Never force.
5. Do not change the code. No client data in this file.

Version to review: `40902914c28f9d10de328babdcbd8afb90616221`, compared with `ad0a5be` on main. Changes since the last reviewed version: `git diff 6de1b3e 4090291`.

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

## Please check now

1. `_without_unit` in `simplicitor/extraction/grounding.py`: can any value still be stored as a different amount without a mark? Try words and columns the tests do not use.
2. The neutral words: could one of them change a value's meaning?
3. `validate_field` and `_check_in_its_place`: can a table date be taken from the wrong cell?
4. `check_change`: did accepting both number styles hide a real change that should warn?
5. The parts Claude wrote and only Codex has read independently: everything else on the branch.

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
