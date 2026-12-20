## MODIFIED Requirements

### Requirement: Line text playback
The system SHALL speak arbitrary English line text from the practice dialog using KittenTTS 2 mini (synthesized by a dedicated local runtime process on this machine, offline, CPU) as the primary engine, falling back to Anki's built-in TTS engine (system voices; SAPI on Windows) whenever the primary engine cannot load or synthesize, with playback started from the per-line play button in Listening and Speaking modes.

#### Scenario: Play a line
- **WHEN** the user clicks the play button on a line in Listening or Speaking mode
- **THEN** the line's text is spoken aloud using the primary engine's configured voice

#### Scenario: Primary engine unavailable
- **WHEN** the primary engine fails to load or fails to produce audio for a line (missing bundled dependencies, missing or corrupt model weights, or a synthesis error)
- **THEN** playback falls back to Anki's built-in TTS engine for that line, without crashing the dialog

#### Scenario: Playback failure
- **WHEN** both the primary engine and the fallback engine fail to produce audio for a line
- **THEN** the failure is handled without crashing the dialog, and the user receives non-blocking feedback

## ADDED Requirements

### Requirement: Warm-up pre-synthesis
When a practice page renders in Listening or Speaking mode, the system SHALL pre-synthesize the page's not-yet-cached lines in the background, so that a subsequent play request is typically served from cache without waiting for synthesis.

#### Scenario: First play after render
- **WHEN** the user clicks play on a line shortly after the practice page renders and warm-up has finished that line
- **THEN** playback starts from the pre-synthesized audio without a perceptible synthesis wait

#### Scenario: Warm-up never hijacks playback
- **WHEN** warm-up synthesis completes after the user has started playback of another line, or after the practice page has been left
- **THEN** no audio is played automatically and the in-progress playback is unaffected

#### Scenario: Warm-up does not block the UI
- **WHEN** warm-up synthesis is running for a practice page
- **THEN** line rendering, scrolling, selection, and extraction remain responsive

### Requirement: Synthesized audio stays local
The system SHALL store cached synthesized audio outside the collection's media folder, so cached audio is never uploaded by AnkiWeb sync and never appears as note media.

#### Scenario: Sync does not upload cached audio
- **WHEN** the user syncs their collection after playing lines
- **THEN** no synthesized line audio is uploaded to AnkiWeb
