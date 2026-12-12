# Design: add-dual-selection-extract-and-direct-add

## Context

See proposal.md for motivation. Code facts that shape this design:

- **Selection pipeline**: `practice.html` `computeSel()` computes offsets relative to `row.querySelector('.sel-area')` only. In Writing mode `.sel-area` is the translation line and the source sits in `.secondary.source` (`display:none` until the twisty opens it); in Reading it is the reverse. A selection made in the revealed secondary area today falls through both `area.contains(...)` guards and is silently reinterpreted as a **whole-line prompt selection** (start=0, end=len) — a latent quirk the area tag must fix.
- **Bridge**: `lsa:sel:<json|null>` stores `dialog.selection` (hub.py), `lsa:extract` calls `extract.run_extract(self)` synchronously; the `a` key handler sends `lsa:extract` first, then clears the DOM selection ("a consumes the selection").
- **Extract**: `extract.py` — Writing skips the lookup synchronously; Reading/Listening/Speaking run `youdao.lookup` in a background task, then `_open_add_dialog` builds the note (`field_builder.build_front` / `resolve_back`), opens the Add dialog, writes progress, and calls `window.markLearnedUpTo`.
- **Keyboard layer**: `v`/`V` realize selections as DOM selections so the same `lsa:sel` pipeline serves mouse and keyboard; `revealForSelect()` auto-reveals only in Listening; line movement (`goto`) drops an active visual selection.
- **Self-test**: `selftest_dialog_checks.check_extract_all_modes` fires one synthetic `keydown a` per mode after selecting chars 0..7 of a `.sel-area`, and asserts a visible Add dialog, progress, and `extract_log` tokens from `EXTRACT_ROUNDS`.
- No production code path creates a note outside an Anki dialog today (`col.add_note` appears only in the self-test), so the direct-add commit and its undo entry are new territory.
- Project rules (AGENTS.md): targeted verification may run automatically; the full unit suite and the in-Anki self-test require user approval.

## Goals / Non-Goals

**Goals:**

- One shared staged-extract state machine serving mouse and keyboard selections in Reading/Writing, with Listening/Speaking untouched apart from the `a`/`A` commit split.
- Identical note content whether committed with `a` (direct) or `A` (dialog).
- Fix the secondary-area selection misread as part of area tagging.
- Keep the bridge surface small: no note-construction payloads cross the bridge.

**Non-Goals:**

- Migrating or re-rendering already-saved notes.
- Changing note types, decks, field names, or the Listening/Speaking note content.
- Removing `youdao.py` or the `Phone` phonetics path.
- Dictionary/definition cards for Reading (deliberately dropped).
- Fixing the pre-existing CapsLock quirk on `V` (`k==='V'` matches CapsLock-on `v`); out of scope, noted only because `A` must not inherit it.

## Decisions

### D1: Staging state lives Python-side; JS holds only a stage flag

`extract.run_extract` owns the stash (`dialog._stage = {line, prompt_sel, revealed_by_stage}`); JS holds only `window.lsaStage` (0/1) so `computeSel` knows which areas are capturable, set/cleared from Python via `runJavaScript` alongside the reveal and hint changes.

**Why**: note construction already lives in Python and `run_extract` already captures `dialog.selection` synchronously; a JS-side stash would need a new bridge command carrying both spans and would split field construction across the bridge. **Alternative considered**: `lsa:extract:<json>` with JS-composed payloads — rejected for the reason above and because the header-comment bridge contract would grow a note-shaped command.

### D2: Bridge gains one command variant

`lsa:extract` (commit directly) and `lsa:extract:dialog` (commit through the Add dialog), both dispatched to `extract.run_extract(self, via_dialog=...)`. The practice.html header comment documents both.

### D3: Area-aware capture with a stage flag

- `computeSel` gains an `area` result field (`'prompt' | 'counterpart'`) and reads `window.lsaStage`:
  - stage 0: only `.sel-area` is capturable; a selection in the revealed secondary area returns `null` (**deliberate behavior change**: today it is misread as a whole-line prompt selection).
  - stage 1: both areas are capturable and tagged, so a fresh prompt selection can replace the stash and a counterpart selection can commit.
- The keyboard layer's `selText`/`curArea`/`setVisual`/caret rendering switch to the counterpart element while staged, mirroring how `selText` already returns translations in Writing mode.

**Alternative considered**: infer the area from DOM containment in Python — impossible, Python never sees the range.

### D4: Stage state machine

Keys: `a` = direct commit, `A` = dialog commit (identical otherwise). `S0` = not staged, `S1` = staged.

| State | Selection | `a` / `A` result |
|---|---|---|
| S0 | none | no-op (unchanged) |
| S0 | whole line (any mode) | commit single-line form |
| S0 | partial, Listening/Speaking | commit single-line form |
| S0 | partial, Reading/Writing, counterpart line missing/blank | refuse: in-page message, nothing written |
| S0 | partial, Reading/Writing, counterpart exists | **stage**: stash, reveal counterpart (track `revealed_by_stage`), swap toolbar hint, consume selection |
| S1 | counterpart span, same line | commit dual form; clear stage; restore hint |
| S1 | prompt span, same line | replace stash, stay in S1 |
| S1 | any selection, different line | drop stage; the press stages afresh if the new selection is a stageable prompt selection, otherwise behaves as S0 |
| S1 | none | cancel: discard stash, re-hide counterpart iff `revealed_by_stage`, restore hint; nothing written |

- Line movement (`j/k/gg/G/PageUp/PageDown`) while staged drops the stage, mirroring the existing "line movement drops the selection" rule.
- `Space`/twisty still toggle freely (the reveal is user state); `v`/`V` while staged re-reveal the counterpart first (Listening precedent).
- Rapid double-`a` = stage then cancel — never a double-add (intended).

### D5: `A` detection is Shift-based, not case-based

In the keydown handler: `k` ∈ {`a`,`A`} → variant = `e.shiftKey ? dialog : direct`. Replaces today's `!e.shiftKey` guard. CapsLock-on `a` arrives as `k='A', shiftKey=false` → direct add (spec'd). `Ctrl/Meta/Alt` combos still return early. `e.key` stays the source (consistent with every other binding); `V`'s CapsLock quirk is untouched (Non-Goal).

**Risk**: whether Anki's WebView delivers Shift+A — mitigated by `V` (shift+v) being a working, spec'd binding today.

### D6: Field construction extends `build_front`, adds `build_back_marked`

- `build_front(..., counterpart: tuple[str, int, int] | None = None)` — when present, appends `<br>` + `(` + escaped answer line with `[start:end]` replaced by `<mark>???</mark>` + `)`, then the timestamp. The three simple modes pass `None` (byte-identical output to today).
- New `build_back_marked(line, start, end)` → escaped line with `[start:end]` in `<mark>`; the single-line `Back` path is unchanged.
- `resolve_back(entries, translations, line_no)` loses the `entries` argument (Reading has no dictionary); `format_back` becomes unused by extract and is left in place for now.

**Alternatives considered**: a separate `build_front_dual` (rejected: duplicates context/escape/timestamp logic); a generalized parts-list builder (rejected: only two layouts exist).

### D7: Direct add — spike result (Anki 26.11)

Commit path: `col.new_note(model)` → set fields (unchanged) → `col.add_note(note, prov["extract_deck_id"])` → `mw.reset()` (refresh after DB change) → in-page confirmation.

**Confirmed against the installed Anki 26.11 (`$LOCALAPPDATA/Programs/Anki/app_packages`, Python 3.13 bytecode inspected):**

- **Undo comes from the backend, no wrapper needed**: `Collection.add_note(self, note, deck_id)` takes no undo parameter — by design. Since the 2.1.45 undo overhaul, "most operations in the Rust backend record their changes into an undo log" (official add-on porting notes), and the signatures confirm it: `add_note(note, deck_id)` has no undo flag while `update_notes(skip_undo_entry=...)` and `set_config(undoable=...)` do. Anki's own Add dialog adds notes with no custom undo wrapper (`AddCards._add_current_note` → `aqt.operations.note.add_note` → `col.add_note`), and the backend carries the undo action name `actions-add-note = Add Note`.
- **`mw.checkpoint()` must NOT be used**: on 26.11 `AnkiQt.checkpoint` is an empty stub (no bytecode beyond pass; "checkpoints are no longer supported" in `aqt/main.pyc`) — it would silently create no undo entry.
- **UI refresh**: `mw.reset()` is the supported legacy method ("Legacy method of telling UI to refresh after changes made to DB" — runs `gui_hooks.state_did_reset` + `update_undo_actions`), so the direct-add path calls it after the note is added.

Also verified: creating custom undo entries (`add_custom_undo_entry`/`merge_undo_entries`) is unnecessary and risky here — PR ankitects/anki#2659 notes bare `col.add_note()` inside custom-undo contexts can trigger "target undo op not found"; we stay on the bare call, exactly like the Add dialog. `ensure_provisioned` (the setup confirmation) still runs before either commit path.

### D8: Feedback and stage hint in the practice page

- `window.lsaFlash(message, ms)` — a new page helper beside `window.markLearnedUpTo`: transient span in the toolbar (before the hint), auto-hiding. English copy (the UI is English): success `Added · line N`, refusal `No counterpart line`. Used by direct add and by refusal.
- The stage hint temporarily replaces the toolbar hint text (`select source span · a` + `A`), restored on commit/cancel — the persistent hint must not be permanently overwritten if the page swaps mid-stage (hub resets on `show_list`).

### D9: Extract flow simplification and log tokens

- Reading/Writing become fully synchronous (no lookup); only Listening/Speaking keep the background phonetics task.
- New `extract_log` tokens alongside the existing ones: `stage:1`, `stage:cancel`, `front:dual`, `back:marked`, `add:direct`, `add:dialog`, `refuse:empty-answer`. Existing tokens (`front:translation`, `back:source-line`, `lookup:skipped`, `front:source`, `highlight:*`) keep their meaning for the single-line forms so the self-test's subset assertions stay meaningful.

### D10: Stage lifecycle

The stage lives on the practice page object beside `selection` and is cleared wherever `selection` is cleared today (page swap in `hub.py`, dialog close), preventing a stale stash from leaking into another article.

## Risks / Trade-offs

- [Shift+A never reaches the page keydown] → `V` proves Shift+letter delivery; an in-Anki self-test round asserts `A` opens the dialog; if intercepted, the fallback is a plain unused key (spec would need a small amendment).
- [Undo API differs across Anki versions] → T1 spike before wiring; both candidate calls are standard API; spec requires undoability either way.
- [Self-test rework is the largest work item] → keep `EXTRACT_ROUNDS` structure, change assertions per mode (`a` → note in collection via `extract_log` + note lookup; `A` → visible dialog); add staged rounds for Reading/Writing. The in-Anki run needs user approval per AGENTS.md and is listed as its own task.
- [Muscle memory: partial Reading/Writing `a` no longer extracts immediately] → intended behavior; the stage hint states the next step and a second `a` cancels at zero cost (no dialog, no progress).
- [Latent quirk fix] → secondary-area selections at stage 0 change from "silently extracts whole line" to "no-op"; anyone relying on the old behavior loses a bug, not a feature.
- [Direct add bypasses the Add dialog's duplicate/empty checks] → the hidden timestamp already forces field uniqueness (duplicate detection never fired meaningfully); empty answers are refused before commit (spec: Empty-answer refusal).
- [Flash/hint text clobbering] → flash and stage hint restore the previous hint content on completion; page swap resets both (D8/D10).

## Migration Plan

No data migration: notes are constructed at extract time only, so the change affects new extractions immediately on addon update. Rollback = revert the code; notes created directly are ordinary `LSA-*` notes indistinguishable from dialog-created ones. Existing saved cards keep their current field layouts (they were always extract-time snapshots).

## Open Questions

- Exact in-page message copy for success/refusal (cosmetic; the spec fixes only that a transient in-page confirmation/refusal appears).
- Whether direct add should additionally refresh an open Browser window (spec-silent; decide during implementation from what `mw.reset()` covers).
