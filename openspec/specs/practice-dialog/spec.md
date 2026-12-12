# practice-dialog Specification

## Purpose

Provides the in-Anki practice experience: the per-article practice view — rendered inside the practice-hub window — with four skill modes that render article lines, restore the last learned position, and track learned lines.

## Requirements

### Requirement: Mode-specific line rendering
The system SHALL render article content line by line in a web view, with per-mode presentation: Listening shows only a TTS play button per line until the user opens that line to reveal text; Speaking always shows source text plus a play button, with the matching translation line available for that line; Reading always shows source lines, with the matching translation line available for that line; Writing shows the translation line with the corresponding source line available for that line. In every mode, content that is hidden by default SHALL be shown or hidden only through an explicit per-line toggle control (see the "Per-line reveal control" requirement).

#### Scenario: Listening mode hides text by default
- **WHEN** the practice dialog opens in Listening mode
- **THEN** each line shows a play button without the source text until the user opens that line

#### Scenario: Reading mode shows translation on toggle
- **WHEN** the user activates a line's toggle control in Reading mode
- **THEN** that line displays its translation beneath the source text, all other lines are unchanged, and the toolbar provides no control that reveals all translations at once

#### Scenario: Reading mode shows one line's translation
- **WHEN** the user opens the toggle control of a single line in Reading mode
- **THEN** only that line displays its translation line beneath the source text and every other line is unchanged

#### Scenario: Writing mode line correspondence
- **WHEN** the user reveals the source line for a translation line in Writing mode
- **THEN** the system shows the source line at the same index, or indicates none exists when the source has fewer lines

#### Scenario: Speaking mode translation on demand
- **WHEN** the user opens the toggle control of a single line in Speaking mode
- **THEN** that line displays its translation line beneath the source text and every other line is unchanged

#### Scenario: Empty article content
- **WHEN** the dialog opens for an article whose `Content` is empty
- **THEN** the dialog displays an "Article content is empty" message instead of lines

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

### Requirement: Per-line reveal control
For every line that has content hidden in the current mode, the system SHALL provide an explicit toggle control that shows or hides that hidden content, and no other interaction with a line SHALL change its visibility. Clicking a line's text, padding, or background — including the click that starts or ends a text selection — SHALL leave the line's visibility unchanged.

#### Scenario: Row click never toggles
- **WHEN** the user clicks a line's text or its empty area in Listening, Speaking, Reading, or Writing mode
- **THEN** no content is shown or hidden, and the click only participates in text selection

#### Scenario: Toggle control reveals and hides that line
- **WHEN** the user activates a line's toggle control in Listening, Writing, Reading, or Speaking mode
- **THEN** that line reveals its hidden content (source text in Listening, source line in Writing, translation line in Reading and Speaking) and activating the same control again hides it

#### Scenario: Reading toolbar toggle stays consistent
- **WHEN** the user opens or closes individual lines in Reading mode
- **THEN** no toolbar control overrides those per-line states, and each line's toggle control continues to display an indicator matching that line's actual visibility

#### Scenario: Toggle control reports its state
- **WHEN** a line is open or closed
- **THEN** its toggle control displays a matching open/closed indicator and exposes the corresponding expanded/collapsed state to assistive technology

#### Scenario: Lines with nothing hidden
- **WHEN** a line has no hidden content in the current mode, such as a line with an empty translation or an empty source line
- **THEN** the line shows a non-interactive placeholder occupying the toggle control's width so that all lines keep the same text indent, and interacting with that placeholder changes nothing

### Requirement: Scroll position restore
The system SHALL restore the dialog's scroll position on open to the line stored in the current mode's progress field, and SHALL clamp a stored position that exceeds the article's current line count to the last line. Stored progress SHALL drive learned-line styling: lines at or below the stored position are marked as learned, and a learned line SHALL be rendered with a dark gray row background and light-colored text, visibly distinct from the unlearned rows' normal background, with no green or other colored highlight. A learned row SHALL render at the same opacity as any other row — learned styling SHALL NOT reduce opacity. Learned rows SHALL remain fully interactive (toggle, play, selection, and extraction behave as on any other row), and the learned marking SHALL remain observable as a distinct class/state for diagnostics.

#### Scenario: Restore with history
- **WHEN** the dialog opens in Reading mode and `ProgReading` holds line N within the current line count
- **THEN** the view scrolls to line N and lines 1..N are rendered with a dark gray row background

#### Scenario: No history
- **WHEN** the dialog opens and the current mode's progress field is 0 or unset
- **THEN** the view starts at the first line with no dark-tinted rows and every line renders at the normal background

#### Scenario: Stored position beyond content
- **WHEN** the stored progress line is greater than or equal to the current line count (for example, after the article was shortened)
- **THEN** the view scrolls to the last line without error

#### Scenario: Learned rows are faded, not green
- **WHEN** any line is marked as learned (on open with stored progress, or immediately after an extract updates progress)
- **THEN** that row is de-emphasized via a dark gray background distinct from an unlearned row's background and rendered with light-colored text, its computed opacity equals an unlearned row's, and its line number uses the normal line-number color

#### Scenario: Learned-row text stays legible
- **WHEN** a learned row displays its primary text and, when revealed, its secondary text (for example in Reading mode)
- **THEN** the primary text renders white and the secondary text renders a light gray, both legible against the dark learned-row background

#### Scenario: Learned rows stay interactive
- **WHEN** the user clicks the toggle control, play button, or selects text within a dark-tinted learned row
- **THEN** the control or selection behaves exactly as it does on an unlearned row

#### Scenario: Learned styling perceivable without row text
- **WHEN** the dialog opens in Listening mode where learned rows show no source text until expanded
- **THEN** the learned lines are still distinguishable from unlearned lines by the dark row background alone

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

### Requirement: Minimize and maximize controls
The Hub window's caption SHALL expose a minimize control and a maximize control, both operating on the window itself. Activating minimize SHALL hide the window to the platform's minimized state without closing it, and the minimized window SHALL be restorable to its previous size and position through the Hub window's own platform window entry (taskbar button or equivalent). Activating maximize SHALL expand the window to fill the screen and SHALL be reversible back to the previous size. Window management actions SHALL NOT write progress, close the window, or disturb the current page — including, on the practice view, the rendered article state (scroll position, revealed lines, current selection).

#### Scenario: Minimize button present and functional
- **WHEN** the user activates the minimize control in the Hub window's caption
- **THEN** the window is minimized rather than closed, no progress is written, and the Hub remains open on its current page

#### Scenario: Minimized dialog is restorable
- **WHEN** the Hub window has been minimized and the user invokes the restore affordance for the Hub's own platform window entry
- **THEN** the window reappears with its previous geometry and, when the practice view was showing, with the article scroll position, revealed lines, and selection unchanged

#### Scenario: Maximize and restore
- **WHEN** the user activates the maximize control and then restores the window
- **THEN** the window fills the screen and then returns to its previous size, with all in-window state unchanged

#### Scenario: Window management never writes progress
- **WHEN** the user minimizes, maximizes, or restores the Hub window at any point
- **THEN** the mode's progress field is unchanged, since progress is written only by an extract

### Requirement: Line cursor and keyboard movement
The system SHALL provide a vim-style cursor over the practice page's rendered lines: a visible line cursor marks the focused line, and a visible character cursor marks the focused position within that line's primary text. `j`/`k` move the line cursor down/up one line and scroll it into view, preserving the character position within the line; `gg`/`G` move to the first/last line; `PageUp`/`PageDown` move the line cursor by one screen at a time — the view scrolls one usable screen and the cursor follows onto the edge of the new screen it reads from next (the first visible line after `PageDown`, the last fully visible line after `PageUp`; vim `Ctrl-F`/`Ctrl-B` parity), and when the view cannot scroll further in that direction (the article's edge, or an article that fits on one screen) they scroll nothing and move no cursor; `h`/`l` move the character cursor one character left/right; `w`/`b`/`e` move the character cursor by words — ASCII word sequences extend as runs, every CJK character counts as its own word, and other non-space characters are single-character words. The in-line motions `h`/`l`/`w`/`b`/`e` accept a numeric count prefix: digits `1`–`9` begin a count, further digits (including `0`) extend it while a count is pending (`10l`), and the motion then repeats that many times; repetition SHALL stop at the line's boundaries so a count never moves the character cursor off the current line. Bare `0` (no count pending) moves the character cursor to the start of the line, and `$` moves it to the end of the line; both are absolute positions, take no count, and never leave the line. While a count is pending the practice view SHALL display it as a visible badge, and the pending count SHALL expire about one second after the last digit, clearing the badge without moving anything. Any key that is neither a digit nor one of `h`/`l`/`w`/`b`/`e` SHALL discard the pending count and then behave exactly as it does without one — in particular `j`/`k`/`gg`/`G`/`PageUp`/`PageDown` move by one step or one screen regardless of a pending count. The initial line cursor position is the first line after the learned progress, or the first line when no progress is stored. Cursor movement SHALL write no progress and SHALL not change line reveal state or the stored selection beyond the cursor's own rendering.

#### Scenario: Cursor movement follows the study position
- **WHEN** the user opens an article with 10 lines and progress 3, then presses `j`
- **THEN** the line cursor starts on line 4 and moves to line 5, scrolled into view, and the progress counter still reads 3/10

#### Scenario: Page keys scroll with the cursor
- **WHEN** the user opens an article longer than one screen and presses `PageDown`, then `PageUp`
- **THEN** the view advances one screen with the line cursor landing on the new screen's first visible line, `PageUp` brings the view back one screen with the cursor landing on that screen's last fully visible line, and at the article's top or bottom edge the keys scroll nothing and move no cursor

#### Scenario: Word motions cross word boundaries
- **WHEN** the character cursor is at the start of a line whose text is "The quick brown fox" and the user presses `w` three times and then `e`
- **THEN** the character cursor visits the starts of "quick", "brown", "fox" and then rests on the last character of "fox"

#### Scenario: Count repeats an in-line motion
- **WHEN** the character cursor is at the start of a line and the user presses `3w`
- **THEN** the character cursor lands where three successive `w` presses would land, in one keystroke, still on the same line

#### Scenario: Multi-digit count swallows the `0`
- **WHEN** the user presses `1`, then `0`, then `l`
- **THEN** the `0` extends the pending count instead of moving to the line start, and `l` moves the character cursor ten characters to the right (clamped at the line end)

#### Scenario: Count never leaves the line
- **WHEN** the character cursor is on a line shorter than the count and the user presses `99l` (or `99b`)
- **THEN** the character cursor stops at that line's end (or start) and remains on the same line

#### Scenario: Line-edge motions
- **WHEN** the character cursor sits mid-line and the user presses `$`, then `0`
- **THEN** the character cursor first jumps to the end of the line and then back to the start of the line, without changing lines or scrolling

#### Scenario: Pending count is visible and expires
- **WHEN** the user presses `3`, sees the pending-count badge, and then waits about a second without pressing another digit
- **THEN** the badge disappears without any movement, and the next `w` moves the character cursor one word rather than three

#### Scenario: Line-level keys discard a pending count
- **WHEN** a count is pending and the user presses `j`
- **THEN** the pending count is discarded, its badge clears, and the line cursor moves down exactly one line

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

### Requirement: Keyboard line reveal and playback
The system SHALL operate per-line reveal and TTS playback from the keyboard with Anki-reviewer parity, so the practice keys carry no extra memory burden. `Space` toggles the focused line's hidden content with the same effect as activating that line's toggle control, in every mode. `r` plays the focused line's text through the TTS engine in Listening and Speaking modes with the same effect as activating that line's play button, and has no effect in Reading and Writing modes. No other key SHALL toggle reveal or start playback — in particular `Enter` and `p` SHALL have no effect on reveal or playback. Reveal and playback keys SHALL write no progress.

#### Scenario: Keyboard reveal matches the toggle control
- **WHEN** the user focuses a closed line in Reading mode and presses `Space`
- **THEN** that line shows its translation exactly as if its toggle control had been clicked, and other lines are unchanged

#### Scenario: Keyboard playback in Listening mode
- **WHEN** the user focuses a line in Listening mode and presses `r`
- **THEN** that line's text is spoken by the TTS engine, interrupting any playback in progress, as with the line's play button

#### Scenario: Legacy keys are unbound
- **WHEN** the user focuses a closed line in Listening mode and presses `Enter`, then presses `p`
- **THEN** the line stays closed, no TTS playback starts, and no progress is written

### Requirement: Keyboard return and keymap help
The system SHALL provide keyboard shortcuts for returning to the list and for discovering the keymap. `q` returns to the article-list page with the same effect as the back control, writing no progress. `?` toggles a keymap overlay listing the practice page's shortcuts, including the count prefix and the `0`/`$` line-edge motions; the overlay SHALL not change lines, reveal state, selection, or progress, and pressing `?` again hides it. `Escape` SHALL NOT be bound by the page: Anki injects its own page-level Escape handler (bridge command `close` → `AnkiWebView.onEsc`) that closes the Hub window and cannot be blocked from page script, so every page action must be operable without Escape. The toolbar hint SHALL advertise the keyboard layer.

#### Scenario: Return to list from the keyboard
- **WHEN** the user presses `q` in practice
- **THEN** the article-list page is shown, percentages refresh as with the back control, and no progress was written by the keypress

#### Scenario: Keymap overlay is non-destructive
- **WHEN** the user presses `?` in practice with a visual selection active
- **THEN** the overlay appears, the selection and page state are unchanged, and pressing `?` again dismisses it, restoring the previous view

#### Scenario: Keymap lists count and line-edge motions
- **WHEN** the user presses `?`
- **THEN** the overlay lists the count prefix (digits before a motion) and the `0`/`$` line-edge keys alongside the existing shortcuts
