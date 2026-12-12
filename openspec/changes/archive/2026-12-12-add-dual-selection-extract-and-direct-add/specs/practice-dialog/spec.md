## MODIFIED Requirements

### Requirement: Selection capture
The system SHALL capture text selections within the practice view, recording the selected text, its line number (1-based), the full text of the line area the selection lies in, and which area of that line it lies in — the **prompt area** (the line's primary text) or the **counterpart area** (the line's revealed secondary text) — and SHALL expose the selection together with its area to the extract command. A selection whose endpoints lie outside the line's areas SHALL NOT be recorded as a selection of those areas; in particular, a selection made in a revealed counterpart area SHALL NOT be recorded as a whole-line prompt selection. Deselecting or selecting across nothing SHALL clear the current selection.

#### Scenario: Selection within one line
- **WHEN** the user selects a substring of line 7's primary text
- **THEN** the current selection records the selected substring, line number 7, the full primary-line text, and the prompt area

#### Scenario: Selection in the revealed counterpart area
- **WHEN** the user reveals line 7's secondary text and selects a substring of it
- **THEN** the current selection records that substring with line number 7, the secondary line's full text, and the counterpart area — not a whole-line prompt selection

#### Scenario: No selection
- **WHEN** the user triggers extraction with no active selection and nothing staged
- **THEN** no extraction occurs and no dialog is opened

### Requirement: Toolbar progress counter and selection hint
The practice view SHALL show a toolbar pinned to the top of the view that remains visible while the article scrolls, displaying at its left end a back control that returns the Hub window to the article list, followed by the current mode, a learned-progress counter for the mode, and a text-selection hint. The progress counter SHALL be formatted as `<learned>/<total>`, where `<total>` is the number of lines in the article's content and `<learned>` is the mode's stored progress clamped to that count, so the counter never exceeds the total. The hint SHALL state the selection-to-extract action and render the shortcut keys (`a` for direct add, `A` for the Add-dialog commit) in a visually distinct keycap treatment, distinguishable from the surrounding plain text, and SHALL sit at the toolbar's right end so that no hint element overlaps the article body. When an extraction advances the mode's progress, the counter SHALL update immediately without leaving the practice view. No toolbar control SHALL reveal hidden per-line content in bulk.

#### Scenario: Back control sits at the toolbar's left end
- **WHEN** the practice view renders
- **THEN** the back control is visible at the toolbar's left end, before the mode label, and remains visible while the article scrolls

#### Scenario: Counter shows learned over total
- **WHEN** the practice view opens in a mode whose stored progress is line 12 and the article's content has 50 lines
- **THEN** the toolbar progress counter displays `12/50`

#### Scenario: Stored progress beyond content is clamped
- **WHEN** the practice view opens in a mode whose stored progress is 60 and the article's content has 50 lines
- **THEN** the toolbar progress counter displays `50/50`

#### Scenario: Counter updates immediately after extraction
- **WHEN** an extraction advances the current mode's stored progress from line 12 to line 13
- **THEN** the toolbar progress counter immediately displays `13/<total>` without leaving the practice view

#### Scenario: Empty article content
- **WHEN** the practice view opens for an article whose content has no lines
- **THEN** the toolbar progress counter displays `0/0`

#### Scenario: Hint sits in the toolbar, not over the article
- **WHEN** the practice view renders
- **THEN** the selection hint is visible within the toolbar at its right end, and no hint element covers any part of the article body

#### Scenario: Shortcut key is visually distinct
- **WHEN** the user looks at the selection hint in the toolbar
- **THEN** the shortcut keys (`a` and `A`) are each rendered in a keycap treatment — visually separated from the adjacent hint words, for example by a border and background — rather than as plain inline text

#### Scenario: No bulk reveal control in the toolbar
- **WHEN** the practice view is open in any mode
- **THEN** the toolbar provides no control that shows or hides hidden content for all lines at once

### Requirement: Keyboard text selection and extract
The system SHALL support selecting text without the mouse. `v` starts a character-wise visual selection at the character under the character cursor — one character wide initially, matching vim, with NO automatic word selection; the motion keys (`w`/`b`/`e`/`h`/`l`) extend it from there. While a visual selection is active, a second `v` cancels it and clears the selection. `V` starts a line-wise visual selection covering the whole focused line. While a visual selection is active, the in-line movement keys (`w`/`b`/`e`/`h`/`l`) extend the selection from its anchor through the character cursor, while line movement (`j`/`k`/`gg`/`G`/`PageUp`/`PageDown`) cancels an active visual selection and clears it — the selection is confined to a single line, and moving to another line drops it rather than re-selecting the new line. A count prefix applies to those extensions exactly as it does to plain cursor movement — `v` then `3w` extends through three word motions in one keystroke — and `0`/`$` extend the selection to the line's start/end; the pending-count badge, its expiry, and the discard rules are identical while a selection is active. A keyboard-made selection SHALL be indistinguishable from a mouse-made one to every downstream consumer: pressing the extract shortcut on it produces the same note as extracting the same span with the mouse, and the selection participates in the same live-selection updates. The extract shortcuts are `a` (commit directly) and `A`, i.e. Shift+a (commit through the Add dialog); they perform identical key handling and differ only in the commit path, and Caps Lock SHALL NOT select the `A` variant. `a`/`A` CONSUME the selection: the extract is triggered first and the selection is then cleared — once an extraction has committed, a second `a` without re-selecting is a no-op; while staged (Reading/Writing partial selection, see practice-extract → Two-stage counterpart selection) a second `a`/`A` with no selection instead cancels the stage. With nothing staged, `a`/`A` with no selection remain a no-op. While staged, the character cursor and `v`/`V` operate on the staged line's counterpart text: `v`/`V` first reveal the counterpart if it is hidden, the in-line motions move within the counterpart text, and line movement (`j`/`k`/`gg`/`G`/`PageUp`/`PageDown`) cancels the stage as well as any selection. `Escape` SHALL NOT be bound by the page (Anki's injected Escape handler closes the Hub window and cannot be blocked from page script); selection cancellation is the second `v`. In Listening mode, where the primary text is hidden by default, `v`/`V` first reveal the focused line so the selection is visible. Mouse drag-selection participates in the same staging and commit rules as keyboard selection.

#### Scenario: Whole-line extract from the keyboard
- **WHEN** the user presses `V` then `a` on a line in Reading mode
- **THEN** the note is created directly with that entire line marked as the selection in the single-line form — the same result as drag-selecting the whole line with the mouse and pressing `a`

#### Scenario: `A` opens the Add dialog from the keyboard
- **WHEN** the user presses `V` then `A` on a line in Reading mode
- **THEN** Anki's Add dialog opens with the prefilled note — the same note `a` would have created directly

#### Scenario: Partial-line extract with word motions
- **WHEN** the user presses `v` with the cursor inside a word of a Reading or Writing line, extends the selection with `e`, and presses `a`
- **THEN** the selection stages instead of committing: no note is constructed yet, the staged selection matches a mouse selection of the same span (including the character the cursor rests on), and the line's counterpart is revealed for the second stage

#### Scenario: `v` starts on the cursor character, not a word
- **WHEN** the user presses `v` with the cursor inside a word of a Chinese or English line
- **THEN** exactly the one character under the cursor becomes the selection — the surrounding word is NOT auto-selected — and a following `e` extends it through the end of that word

#### Scenario: Line movement cancels a visual selection
- **WHEN** the user presses `V` (or `v` with extensions) and then `j`
- **THEN** the selection is cleared, the line cursor moves to the next line keeping its character position, and pressing `a` performs no extraction

#### Scenario: Line movement cancels a stage
- **WHEN** the user stages a partial selection on line 7 and then presses `j` (or `k`, `gg`, `G`, `PageUp`, `PageDown`)
- **THEN** the stage is discarded along with any selection, and a subsequent `a` performs no extraction

#### Scenario: Staged keyboard selection targets the counterpart
- **WHEN** the user stages line 7 in Reading or Writing mode and then presses `v`
- **THEN** the counterpart line is revealed if hidden, and the visual selection starts and extends within the counterpart text while the in-line motions move the cursor there

#### Scenario: Extract consumes the selection
- **WHEN** the user presses `V` then `a`, then presses `a` again without re-selecting
- **THEN** the first `a` creates the note directly for the selected line and clears the selection, and the second `a` performs no extraction and writes no progress

#### Scenario: Canceling a visual selection
- **WHEN** the user presses `v` and then `v` again
- **THEN** the visual highlight disappears and pressing `a` performs no extraction (with nothing staged)

#### Scenario: Listening mode auto-reveals for selection
- **WHEN** the user presses `V` on an unopened line in Listening mode
- **THEN** that line reveals its source text and the whole line becomes the active selection

#### Scenario: Count extends a visual selection
- **WHEN** the user presses `v` with the cursor inside a word and then `3w`
- **THEN** the selection spans from the anchor through the character cursor exactly as three separate `w` presses would, in one keystroke

#### Scenario: Line-edge keys extend a visual selection
- **WHEN** the user presses `v` mid-line and then `$`
- **THEN** the selection grows from its anchor through the end of the line; when the anchor lies after the cursor, pressing `0` instead grows it back to the start of the line, always covering the anchor through the cursor character
