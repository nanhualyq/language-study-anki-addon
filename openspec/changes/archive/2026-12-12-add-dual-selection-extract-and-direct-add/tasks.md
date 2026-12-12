# Tasks: add-dual-selection-extract-and-direct-add

## 1. Spike: undoable direct add

- [x] 1.1 Determine the supported way to add a note with an undo entry on the installed Anki (26.x): inspect the bundled `anki`/`aqt` source (or a scratch instance) to confirm whether `col.add_note(...)` is undoable as called, needs an argument, or whether `mw.checkpoint(...)` must wrap it; record the confirmed call in design.md D7. Verify: the chosen call is documented in D7 with the evidence (source reference or a scratch-instance add + Ctrl+Z undo).

## 2. Field builder

- [x] 2.1 Extend `build_front` with an optional `counterpart=(line, start, end)` that appends `<br>` + literal `(` + the answer line with `[start:end]` replaced by `<mark>???</mark>` + `)` before the hidden timestamp, and add `build_back_marked(line, start, end)`; simplify `resolve_back` to the translation-line path (drop the `youdao_entries` argument). Verify: `python -m py_compile language_study_anki/field_builder.py` and the existing `tests/test_field_builder.py` cases still pass with `counterpart=None` producing byte-identical output (`python -m unittest tests.test_field_builder`).

## 3. Practice page (web/practice.html)

- [x] 3.1 Make `computeSel` area-aware: read a page-side `window.lsaStage` flag, capture only `.sel-area` at stage 0 (a revealed-secondary selection returns `null` instead of the current whole-line misread), capture and tag both areas at stage 1 (`area: 'prompt' | 'counterpart'`), and include the area in the `lsa:sel` payload. Verify: extract the `<script>` content and run `node --check`; walk the three capture paths against the D3 table.
- [x] 3.2 Add the `A` key path: `k` ∈ {`a`,`A`} selects the variant by `e.shiftKey` (CapsLock-safe), dispatching `pycmd('lsa:extract')` vs `pycmd('lsa:extract:dialog')`; update the header-comment bridge contract for both commands. Verify: `node --check` on the extracted script; confirm `Ctrl/Meta/Alt` combos still return early before the branch.
- [x] 3.3 Add the stage visuals: reveal/rollback of the counterpart row via the existing `setOpen` (tracking whether the stage opened it), temporary swap of the toolbar hint text during a stage with restore on commit/cancel, a `window.lsaFlash(message, ms)` helper rendering a transient toolbar message, and updated toolbar hint + `?` overlay copy advertising `a`/`A`. Verify: `node --check`; confirm the hint text is restored by both the commit and cancel paths by code walk.
- [x] 3.4 Make the keyboard layer stage-aware: `selText`/`curArea`/`setVisual`/caret rendering operate on the counterpart element while staged, `v`/`V` re-reveal a hidden counterpart first, and line movement (`goto`) discards the stage alongside the selection. Verify: `node --check`; walk the staged `v` → motions → `a` sequence against spec scenarios "Staged keyboard selection targets the counterpart" and "Line movement cancels a stage".

## 4. Extract flow (extract.py, hub.py)

- [x] 4.1 Implement the stage state machine in `run_extract` per design D4 (stage/commit/cancel/replace/drop, `via_dialog` parameter, same-line checks) including the empty-answer refusal before staging and before whole-line commits. Verify: `python -m py_compile language_study_anki/extract.py`; walk each row of the D4 table against the code.
- [x] 4.2 Rewire note construction: Reading/Writing become synchronous with no Youdao lookup; single-line form keeps today's fields; dual form passes the counterpart to `build_front` and uses `build_back_marked`; Listening/Speaking keep the background phonetics task; emit the new `extract_log` tokens (`stage:1`, `stage:cancel`, `front:dual`, `back:marked`, `add:direct`, `add:dialog`, `refuse:empty-answer`) while preserving the existing single-line tokens. Verify: `python -m py_compile language_study_anki/extract.py`; confirm by code walk that Reading issues no `youdao.lookup` call.
- [x] 4.3 Implement the direct-add commit using the API confirmed in 1.1 (note added to `prov["extract_deck_id"]`, undo entry, `window.lsaFlash` confirmation) and keep the Add-dialog path for `A`; both paths run `ensure_provisioned` first and write progress identically. Verify: `python -m py_compile language_study_anki/extract.py`; both commit paths set the same field values by code walk.
- [x] 4.4 Update `hub.py`: dispatch `lsa:extract:dialog` to `extract.run_extract(self, via_dialog=True)`, keep `lsa:extract` as the direct path, and clear any stage wherever `selection` is cleared on page swap. Verify: `python -m py_compile language_study_anki/hub.py` and `python -m unittest tests.test_hub` still pass.

## 5. Tests

- [x] 5.1 Extend `tests/test_field_builder.py` with dual-form coverage: parenthesized `<mark>???</mark>` answer line, marked back, HTML escaping of both lines, context clamping near the top, first-line dual front, and `counterpart=None` byte-parity with today's output. Verify: `python -m unittest tests.test_field_builder`.
- [x] 5.2 Rework `check_extract_all_modes` in `selftest_dialog_checks.py`: per mode assert `a` creates a note in the collection (via `extract_log` tokens + note lookup) with no Add dialog, and `A` opens a visible Add dialog; add a two-stage Reading round and a two-stage Writing round (prompt selection → `a` → counterpart selection → `a`) asserting the dual-form fields, and an empty-answer refusal round asserting no note and no progress. Verify: the check module compiles (`python -m py_compile language_study_anki/selftest_dialog_checks.py`) and its assertions match the spec scenarios by review; the in-Anki run is task 6.3.
- [x] 5.3 Update any other self-test assertions touched by the flow change (extract-log token subsets, toolbar-hint probes) so no check still expects a single-press Add dialog for Reading/Writing partial selections. Verify: `python -m py_compile language_study_anki/selftest_dialog_checks.py language_study_anki/selftest_checks.py` plus a review pass over every `EXTRACT_ROUNDS` token list.

## 6. Validation

- [x] 6.1 Syntax gate: `python -m py_compile` on all changed Python files; extract `<script>` from `language_study_anki/web/practice.html` and run `node --check`; `openspec validate --all`. Verify: all three commands exit clean.
- [x] 6.2 Targeted unit tests for everything touched: `python -m unittest tests.test_field_builder tests.test_hub` (extend with any new test module added). Verify: command exits clean.
- [x] 6.3 **Requires user approval per AGENTS.md**: in-Anki full self-test `LSA_SELFTEST=1 tools/scratch-anki.sh [--fresh]` — the only end-to-end verification of the staged flow, `A` key delivery, direct add, and undo. Verify: all 17 checks green.
- [x] 6.4 **Requires user approval per AGENTS.md**: full unit suite `python -m unittest discover -s tests` before considering the change complete. Verify: command exits clean.
