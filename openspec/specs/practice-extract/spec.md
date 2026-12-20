# practice-extract Specification

## Purpose

Turns selected text from a practice session into a vocabulary note prefilled in Anki's Add dialog, with dictionary-backed definitions and article context, replacing the external AnkiConnect hop with direct in-process note construction.

## Requirements

### Requirement: Keyboard shortcut triggers extraction
The system SHALL provide two extract shortcuts in the practice dialog that both operate on the current selection and on any staged first selection: a bare `a` key that commits by creating the note directly with no dialog, and `A` (Shift+a) that commits by opening Anki's Add dialog with the note prefilled. The two shortcuts SHALL behave identically up to the commit step — same staging, same cancellation, same constructed note — differing only in whether the note is created directly or handed to the Add dialog. The shortcuts SHALL trigger only on the `a`/`A` key with no Ctrl, Meta, or Alt held; modified combinations such as `Ctrl+E` or `Ctrl+A` SHALL NOT trigger extraction. Holding Shift SHALL select the Add-dialog commit; Caps Lock SHALL NOT — with Caps Lock on and no Shift held, the `a` key SHALL commit directly. At the start of an extraction (no staged first selection) the shortcuts SHALL have no effect when no selection exists. When a required note type or deck is missing, the shortcuts SHALL first obtain the user's confirmation to create it; declining cancels the extraction.

#### Scenario: Shortcut with active selection
- **WHEN** the user has a whole-line selection in the practice view and presses `a`
- **THEN** the note is created directly in the target deck with no dialog opening, and the practice view shows a transient in-page confirmation

#### Scenario: `A` opens the prefilled Add dialog
- **WHEN** the user has a whole-line selection and presses `A`
- **THEN** Anki's Add dialog opens with the prefilled note, and no note exists until the user confirms

#### Scenario: Shortcut without selection
- **WHEN** the user presses `a` (or `A`) with no active selection and nothing staged
- **THEN** nothing happens: no note is constructed and no dialog opens

#### Scenario: Missing note types declined during extraction
- **WHEN** the user presses `a` while required note types or decks are missing and declines the creation confirmation
- **THEN** extraction is cancelled: no note is constructed and no Add dialog opens

#### Scenario: Old chord no longer extracts
- **WHEN** the user presses `Ctrl+E` (or `Ctrl+A`) in the practice dialog
- **THEN** extraction is not triggered: no note is constructed and no dialog opens

#### Scenario: Caps Lock does not select the dialog variant
- **WHEN** Caps Lock is on and the user presses the `a` key, which the browser reports as `A` without Shift held
- **THEN** the note is created directly rather than opening the Add dialog

### Requirement: Prefilled note content
For an extracted selection, the system SHALL construct a note targeting deck `English` with per-mode field content (a port of the reference app's behavior for Listening and Speaking, plus the Speaking mic decoration; Reading's dictionary `Back` is deliberately dropped in favor of the translation line, Writing's context lines come from the source text, and Reading/Writing gain a dual form):
- **Reading** → note type `LSA-ReadWrite`: `Front` = source context (up to 3 lines above, `<br>`-terminated) with the selection wrapped in `<mark>` + hidden timestamp; `Back` = the translation line at the same index. No dictionary lookup is performed in Reading.
- **Writing** → note type `LSA-ReadWrite`: selection is made on the **translation** text; `Front` = **source-line context** (up to 3 source lines above the same index, `<br>`-terminated) with the **current line unchanged — the translation line**, its selection wrapped in `<mark>` + hidden timestamp; `Back` = **the source line at the same index**. No dictionary lookup.
- **Listening** → note type `LSA-Listen`: `Front` = source context with the selection **replaced by `???`** + hidden timestamp; `Back` = **the selected text itself**; `Phone` = Youdao phonetics with **one phonetic per line**, `<br>`-separated (i.e. `UK /…/<br>US /…/`; empty on lookup failure).
- **Speaking** → note type `LSA-Speak`: `Front` = source context with the selection wrapped in `<mark>` **with 🎤 as prefix and suffix of the selected text inside the mark** (i.e. `<mark>🎤selected🎤</mark>`) + hidden timestamp; `Back` = **the selected text itself, undecorated** (no 🎤); `Phone` = Youdao phonetics per-line as above.
- **Dual form (Reading and Writing, committed after staging)** → same note types as the mode's single-line form: `Front` = the source context (as above) + the **prompt line** with the stage-1 selection wrapped in `<mark>` + `<br>` + the **answer line** (the counterpart line) with the stage-2 selection **replaced by `<mark>???</mark>`**, the entire answer line wrapped in **literal parentheses** — e.g. `(I <mark>???</mark> you.)` — + the hidden timestamp at the very end; `Back` = the answer line with the stage-2 selection wrapped in `<mark>` instead of being bare. All line content stays HTML-escaped and `<br>`-separated as in the single-line form.
- All types also carry `Title` (article title), `Url` (article URL or empty), and `Cover` (the source article's `Cover` value, or empty when the article carries no `Cover` value). Audio types additionally carry `Phone`.
All inter-line separators in field values SHALL be `<br>` tags, never raw newlines.

#### Scenario: Reading extraction with dictionary result
- **WHEN** the user extracts a whole-line selection in Reading mode from a line that has a translation
- **THEN** `Front` contains the 3-line source context with the entire source line wrapped in `<mark>` plus the hidden timestamp, `Back` contains that line's translation line unmarked, and no Youdao lookup is performed

#### Scenario: Reading dictionary returns nothing
- **WHEN** the user extracts a Reading selection on a line with no translation — the case the dictionary `Back` used to cover
- **THEN** extraction is refused with a transient in-page message: no note is constructed, no dialog opens, and no progress is written

#### Scenario: Reading dual form masks the translation and marks the back
- **WHEN** the user stages a partial source selection on line 7 in Reading mode, selects the corresponding translation span, and commits
- **THEN** `Front` contains the source context, line 7's source line with the source span in `<mark>`, a `<br>`, and `(…<mark>???</mark>…)` for line 7's translation with the translation span masked, followed by the hidden timestamp; `Back` contains line 7's translation line with the translation span wrapped in `<mark>`

#### Scenario: Writing extracts the translation
- **WHEN** the user extracts a whole-line selection on a translation line in Writing mode
- **THEN** `Front`'s current line is the translation line with the selection wrapped in `<mark>`, `Front`'s context lines are the source lines above the same index, `Back` contains the source line at the same index unmarked, and no dictionary lookup is performed

#### Scenario: Writing dual form masks the source and marks the back
- **WHEN** the user stages a partial translation selection on line 7 in Writing mode, selects the corresponding source span, and commits
- **THEN** `Front` contains the source context, line 7's translation line with the translation span in `<mark>`, a `<br>`, and `(I <mark>???</mark> you.)` for line 7's source line with the source span masked, followed by the hidden timestamp; `Back` contains line 7's source line with the source span wrapped in `<mark>`

#### Scenario: Dual form wraps the answer line in literal parentheses
- **WHEN** any dual-form note is constructed
- **THEN** the answer line appears on `Front` between literal `(` and `)` characters, with only the staged span replaced by `<mark>???</mark>` and the rest of the answer line's text verbatim and unmarked

#### Scenario: Listening masks the selection
- **WHEN** the user extracts a selection in Listening mode
- **THEN** `Front` contains the context lines with the selection replaced by `???`, `Back` equals the selected text, and `Phone` contains the phonetics, one per line, `<br>`-separated (or is empty when the lookup fails)

#### Scenario: Speaking shows the selection
- **WHEN** the user extracts a selection in Speaking mode
- **THEN** `Front` wraps the selection in `<mark>` with 🎤 immediately before and after the selected text inside the mark, `Back` equals the selected text without any 🎤, and `Phone` contains the phonetics in the same per-line format

#### Scenario: Phonetics one per line
- **WHEN** an audio-mode extraction's Youdao lookup returns both UK and US phonetics
- **THEN** `Phone` is `UK /…/<br>US /…/` — one phonetic per line, never a space-joined single line

#### Scenario: Single-region phonetics stay single-line
- **WHEN** an audio-mode extraction's Youdao lookup returns only one region's phonetics (e.g. UK only)
- **THEN** `Phone` is that single phonetic with no separator

#### Scenario: Mic decoration is speaking-only
- **WHEN** the user extracts in Reading, Writing, or Listening mode
- **THEN** `Front` contains no 🎤 anywhere in its field value

#### Scenario: Writing front context comes from the source lines
- **WHEN** the user extracts on line 7 in Writing mode from an article that has both source and translation lines
- **THEN** `Front` contains source lines 4, 5, and 6 (each `<br>`-terminated) above the marked translation line 7, and contains no translation context lines

#### Scenario: Selection on the first line
- **WHEN** the user extracts a selection on line 1
- **THEN** `Front` contains no context lines above it, only the marked/masked selected line (and, in the dual form, the parenthesized answer line) and the hidden timestamp

#### Scenario: Extraction near the top of the article
- **WHEN** the selected line's index is less than 3 lines from the start
- **THEN** only the available context lines (down to line 1) are included above it

#### Scenario: Whole-line selection extracts
- **WHEN** the user selects an entire line (selection endpoints at the line's boundaries) and presses `a`
- **THEN** extraction proceeds immediately in the single-line form with start=0 and end=line length, without staging

#### Scenario: Cover copied from the article
- **WHEN** the user extracts a selection from an article whose `Cover` field holds a value
- **THEN** the constructed note's `Cover` field equals the article's `Cover` value, in every mode, alongside `Title` and `Url`

#### Scenario: Article without a Cover value
- **WHEN** the user extracts a selection from an article that carries no `Cover` field or an empty one
- **THEN** the constructed note's `Cover` field is empty and extraction proceeds normally

### Requirement: Dictionary lookup failure tolerance
The system SHALL treat Youdao phonetics lookup network failures and timeouts as empty results and SHALL NOT surface errors that interrupt extraction. Reading and Writing extraction SHALL NOT perform any Youdao lookup, so those modes have no network dependency at extract time.

#### Scenario: Network unavailable
- **WHEN** the Youdao request fails or times out during a Listening or Speaking extraction
- **THEN** extraction continues and commits with `Phone` empty, and no error is surfaced

#### Scenario: Reading extraction performs no lookup
- **WHEN** the user extracts in Reading mode with the network unavailable
- **THEN** the note is constructed and committed from the article's lines alone, with no Youdao request made

### Requirement: Extraction commit handoff
Extraction SHALL commit through one of two paths selected by the shortcut, without requiring AnkiConnect or any external process, and the two paths SHALL construct the same note (identical visible field content; only the hidden uniqueness timestamp may differ): `a` SHALL create the note directly in the target deck with the mode's note type — no dialog — SHALL make the creation undoable through Anki's standard undo, and SHALL show a transient in-page confirmation in the practice view; `A` SHALL open Anki's native Add dialog with the constructed note prefilled, without creating the note until the user confirms.

#### Scenario: Direct add creates the note
- **WHEN** the user commits an extraction with `a`
- **THEN** a note of the mode's note type exists in deck `English` without any dialog having opened, the practice view shows a transient confirmation, and Anki's undo reverts the addition

#### Scenario: User confirms
- **WHEN** the user commits an extraction with `A` and confirms in the Add dialog
- **THEN** the note is added to deck `English` with the mode's note type

#### Scenario: User cancels
- **WHEN** the user commits an extraction with `A` and cancels the Add dialog
- **THEN** no note is created

#### Scenario: Both paths construct the same note
- **WHEN** the same selection (staged or single-line) is committed once with `a` and once with `A`
- **THEN** both constructed notes have identical visible field content, note type, and deck

### Requirement: Extraction updates skill progress
After an extraction commits from line N — the note created directly by `a`, or the Add dialog opened by `A` — the system SHALL set the current mode's progress field to at least N. Staging a first selection, cancelling a stage, and refusing an empty-answer extraction SHALL write no progress.

#### Scenario: Progress advances on extract
- **WHEN** the user commits an extraction from line N (directly with `a`, or by opening the Add dialog with `A`) and the mode's progress field holds a value below N
- **THEN** the progress field is set to N after the extraction flow completes

#### Scenario: Progress advances when the dialog opens
- **WHEN** the user commits an extraction from line N by pressing `A` and the Add dialog opens
- **THEN** the mode's progress field is set to N whether or not the user confirms the note

#### Scenario: Staging and refusal write no progress
- **WHEN** the user stages a partial selection and cancels it with a second `a`, or triggers an empty-answer refusal
- **THEN** the mode's progress field is unchanged

### Requirement: Two-stage counterpart selection
In Reading and Writing, an extract on a **partial** selection of the prompt line (the line the selection was made on: the translation line in Writing, the source line in Reading) SHALL stage instead of committing: the first `a`/`A` stores the prompt selection, reveals the counterpart line — the same-index line on the other side (the source line in Writing, the translation line in Reading) — with the same effect as activating that line's toggle control, and shows an in-page hint that the counterpart span is now expected. A subsequent selection of a span on the counterpart line of the same line number, followed by `a`/`A`, SHALL commit the dual-form note specified by "Prefilled note content". Committing with no active selection SHALL cancel the staged extraction: the stored selection is discarded, the reveal performed by staging is rolled back to its prior state, no note is constructed, no dialog opens, and no progress is written. A selection on a different line SHALL discard the stage, so the next `a`/`A` stages afresh from that line's selection. While staged, a new prompt-line selection on the same line SHALL replace the stored selection and keep the stage. Whole-line selections SHALL commit immediately in the single-line form without staging. Listening and Speaking SHALL never stage — their notes are unchanged and any selection commits immediately. Staging SHALL construct no note, open no dialog, and write no progress.

#### Scenario: Partial selection stages instead of committing
- **WHEN** the user selects a partial span of line 7's translation in Writing mode and presses `a`
- **THEN** no note is constructed and no dialog opens; the stage stores the selection, line 7's source line is revealed as if its toggle were activated, and the practice view hints that the counterpart span is expected

#### Scenario: Counterpart selection commits the dual form
- **WHEN** the user, while staged on line 7, selects the corresponding span of line 7's source line and presses `a`
- **THEN** the dual-form note for line 7 is created directly, and the stage is cleared

#### Scenario: `A` commits the staged dual form through the dialog
- **WHEN** the user, while staged on line 7, selects the counterpart span and presses `A`
- **THEN** Anki's Add dialog opens with the dual-form note prefilled, and no note exists until confirmed

#### Scenario: Second shortcut press with no selection cancels the stage
- **WHEN** the user stages line 7 and then presses `a` (or `A`) again without making a counterpart selection
- **THEN** the stage is discarded, the auto-revealed counterpart line returns to its pre-stage visibility, no note is constructed, no dialog opens, and no progress is written

#### Scenario: Whole-line selection skips staging
- **WHEN** the user selects an entire line (endpoints at the line's boundaries) and presses `a`
- **THEN** extraction commits immediately in the single-line form with no stage and no counterpart reveal

#### Scenario: Listening and Speaking never stage
- **WHEN** the user selects a partial span in Listening or Speaking mode and presses `a`
- **THEN** the note commits immediately with that mode's existing note content, with no staging

#### Scenario: Selection on another line discards the stage
- **WHEN** the user stages line 7 and then makes a selection on line 9
- **THEN** the stage for line 7 is discarded, and pressing `a` afterwards stages line 9's selection instead of committing line 7's

#### Scenario: Re-selecting the prompt line replaces the staged selection
- **WHEN** the user stages a span of line 7's translation, then selects a different span of the same translation line, and presses `a`
- **THEN** the stage now stores the new span, still staged on line 7, with no note yet constructed

#### Scenario: Mouse and keyboard selections stage alike
- **WHEN** the user stages with a mouse-made prompt selection and then makes the counterpart selection with `v` and the motion keys (or the reverse combination)
- **THEN** the staged flow and the committed note are identical to a flow made entirely with the mouse

### Requirement: Empty-answer refusal
When the counterpart line for the selected line is missing or blank — so the note's `Back` would be empty (for example a Reading line without a translation, or a Writing line without a source line) — extraction SHALL be refused for both `a` and `A`: staging SHALL NOT begin, no note SHALL be constructed, no Add dialog SHALL open, no progress SHALL be written, and the practice view SHALL show a transient in-page message indicating that the line has no counterpart text. This applies to whole-line and partial selections alike; Listening and Speaking are unaffected because their `Back` is the selection itself.

#### Scenario: Reading line without a translation is refused
- **WHEN** the user selects any span of a Reading line whose translation line is missing or empty and presses `a`
- **THEN** no note is constructed, no dialog opens, no progress is written, and the practice view shows the refusal message

#### Scenario: Writing line without a source line is refused
- **WHEN** the user presses `A` on a Writing selection whose source line is missing or empty
- **THEN** no Add dialog opens, no note is constructed, and no progress is written

#### Scenario: Refusal precedes staging
- **WHEN** the counterpart line is absent, the user makes a partial selection, and presses `a`
- **THEN** no stage is entered — there is nothing to reveal — and the refusal message is shown instead

### Requirement: Extract carries synthesized audio for audio modes
The system SHALL include an `Audio` field on notes created in Listening and Speaking modes, containing a reference to a synthesized wav file of the `Back` text produced by the bundled KittenTTS engine at extract time, so the card can play a persistent pronunciation on review.

#### Scenario: Listening extract creates Audio field
- **WHEN** the user extracts a selection in Listening mode and extraction commits
- **THEN** the resulting note's `Audio` field contains `[sound:xxxx.wav]` where `xxxx.wav` is a synthesized rendering of the selected text

#### Scenario: Speaking extract creates Audio field
- **WHEN** the user extracts a selection in Speaking mode and extraction commits
- **THEN** the resulting note's `Audio` field contains `[sound:xxxx.wav]` where `xxxx.wav` is a synthesized rendering of the selected text

#### Scenario: Synthesis failure does not block extraction
- **WHEN** the bundled TTS engine cannot produce audio for a Listening or Speaking selection
- **THEN** the note is still created, `Audio` is left empty, and review playback falls back to Anki's built-in TTS engine

#### Scenario: Duplicate text reuses existing audio
- **WHEN** the user extracts text identical to a previously extracted line whose wav already exists in `collection.media`
- **THEN** the existing wav file is referenced rather than re-synthesized
