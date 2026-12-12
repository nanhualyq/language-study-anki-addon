# Proposal: add-dual-selection-extract-and-direct-add

## Why

Writing-mode extraction produces cards whose `Back` has no highlight matching the `Front` mark and whose `Front` omits the 原文 line entirely, so the reviewer must hand-edit the note in Anki's Add dialog and recall the whole sentence to locate the answer; Reading-mode extraction has the same hand-edit gap on its `Back` (an unmarked translation line), and Reading's dictionary-based `Back` competes with any attempt to mark the counterpart span. In addition, every extraction pops Anki's Add dialog, which interrupts rapid multi-word extraction sessions.

## What Changes

- **Two-stage (dual) selection extraction** for partial selections in Writing and Reading: the first `a` commits the selection on the prompt line (Writing: the translation line; Reading: the source line), auto-reveals the counterpart line, and stages; selecting the corresponding span on the counterpart line and pressing `a` again builds a dual-form note. Whole-line selections keep the current single-line form.
- **Dual-form note fields** (a shared construction; prompt/answer roles swapped per mode): `Front` = source context (up to 3 lines) + prompt line with the stage-1 span in `<mark>` + `<br>` + the counterpart line with the stage-2 span replaced by `<mark>???</mark>` wrapped in **literal parentheses**; `Back` = the counterpart line with the stage-2 span in `<mark>`.
- **Silent direct add / dialog commit (`a` / `A`)**: in all four modes `a` now creates the note directly with no Add dialog; `A` (Shift+A) mirrors `a` exactly — same staging, same cancel — but commits by opening the prefilled Add dialog. In-page transient feedback in the practice view reports a successful direct add.
- **Stage-1 cancel**: pressing `a`/`A` at stage 2 with no counterpart selection cancels stage 1 (stash discarded, auto-reveal rolled back), writing nothing.
- **BREAKING — Reading loses the dictionary `Back`**: Reading extraction performs no Youdao definition lookup; `Back` is the translation line (marked in the dual form). Youdao remains in use for Listening/Speaking `Phone` phonetics only.
- **Empty-answer refusal**: when the counterpart line is missing so `Back` would be empty (e.g. a line without a translation in Reading/Writing), extraction is refused with an in-page hint instead of adding a card.
- Listening and Speaking notes are unchanged; they adopt only the `a`/`A` commit split (no staging — they have no counterpart line to capture).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `practice-extract`: shortcut requirement gains `A` (Shift) alongside bare `a` and now specifies silent direct add vs. Add-dialog commit; Prefilled note content gains the dual-form Reading/Writing layouts, drops Reading's dictionary `Back`, and adds the empty-answer refusal; the Add-dialog handoff requirement becomes a direct-add/dialog split; dictionary-lookup tolerance narrows to phonetics lookups.
- `practice-dialog`: selection capture must distinguish the prompt-line area from the counterpart area (area-tagged payloads); the keyboard extract requirement gains the two-stage flow (stage, commit, cancel) and the `A` key; the toolbar hint / keymap overlay must advertise `A` and the staged flow.

## Impact

- `language_study_anki/web/practice.html` — area-aware selection capture, staged-extract state machine (stage/commit/cancel), auto-reveal of the counterpart line, `A` key handling (Shift vs CapsLock), in-page feedback, hint/`?` overlay text.
- `language_study_anki/extract.py` — stage stash + two-stage commit, direct-add path (with undo entry) vs. Add-dialog path, Reading lookup removal, empty-answer refusal, extract-log tokens.
- `language_study_anki/field_builder.py` — dual-form Front construction (prompt line + parenthesized `<mark>???</mark>` counterpart line) and marked-`Back` construction.
- `language_study_anki/hub.py` — bridge handling for staged extract (payload area tags), no command additions expected.
- `language_study_anki/youdao.py` — entries path no longer used by Reading (phonetics path unchanged).
- `language_study_anki/selftest_dialog_checks.py` — all four extract rounds reworked: `a` asserts a new note in the collection, `A` asserts the Add dialog, Reading/Writing rounds perform the two-stage selection dance.
- `tests/test_field_builder.py` — unit coverage for dual-form fronts/backs and refusal paths.
- Specs: `openspec/specs/practice-extract/spec.md` and `openspec/specs/practice-dialog/spec.md` synced from this change's deltas.
- No note-type, deck, or field-name changes; already-saved notes are not migrated (extract-time construction only).
