# tts-audio Specification

## Purpose

Speaks English practice lines aloud inside the practice dialog with a bundled neural TTS engine (KittenTTS 2 mini) for natural-sounding voices, falling back to Anki's built-in TTS engine when the primary engine is unavailable — with content-keyed caching and background warm-up, entirely offline in a dedicated local runtime.

## Requirements

### Requirement: Line text playback
The system SHALL speak English line text from practice dialog lines and from review cards using the best available audio source: a persistent audio file stored in the note's `Audio` field when present, otherwise KittenTTS 2 mini (bundled with the add-on, offline, CPU) as the primary engine for practice lines, falling back to Anki's built-in TTS engine (system voices; SAPI on Windows) whenever synthesis is unavailable, with playback started from the per-line play button in Listening and Speaking modes or from the card template position on review cards.

#### Scenario: Play a line
- **WHEN** the user clicks the play button on a line in Listening or Speaking mode
- **THEN** the line's text is spoken aloud using the primary engine's configured voice

#### Scenario: Review card has a persistent audio file
- **WHEN** the user reviews a Listening or Speaking card whose note carries an `Audio` field (`[sound:xxxx.wav]`)
- **THEN** the stored audio file is played instead of synthesizing

#### Scenario: Review card without an audio file
- **WHEN** the user reviews a Listening or Speaking card whose note has no `Audio` field or an empty one
- **THEN** playback falls back to Anki's built-in TTS engine speaking `Back` (`{{tts en_US :Back}}`)

#### Scenario: Primary engine unavailable
- **WHEN** the primary engine fails to load or fails to produce audio for a practice line (missing bundled dependencies, missing or corrupt model weights, or a synthesis error)
- **THEN** playback falls back to Anki's built-in TTS engine for that line, without crashing the dialog

#### Scenario: Playback failure
- **WHEN** both the primary engine and the fallback engine fail to produce audio for a line
- **THEN** the failure is handled without crashing the dialog, and the user receives non-blocking feedback

### Requirement: Repeated text is not re-synthesized
The system SHALL cache synthesized audio keyed by the text content (and voice), so requesting the same line twice reuses the cached result rather than synthesizing again.

#### Scenario: Same line played twice
- **WHEN** the user plays the same line text twice in one session or across sessions
- **THEN** the second playback reuses the cached audio instead of re-synthesizing

### Requirement: Non-blocking playback during practice
TTS synthesis and playback SHALL NOT block the practice dialog's UI: line rendering, scrolling, selection, and extraction remain responsive while audio plays, and starting a new line's playback SHALL stop the current one.

#### Scenario: Play while scrolling
- **WHEN** audio is playing and the user scrolls or selects text
- **THEN** the dialog stays responsive and the interaction completes normally

#### Scenario: Rapid successive playback
- **WHEN** the user clicks play on a second line while the first is still playing
- **THEN** the first playback stops and the second line's audio starts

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

### Requirement: Persistent audio file preferred on review cards
The system SHALL play a persistent wav file referenced by a review card's `Audio` field before speaking via Anki's built-in TTS engine, so extracted lines keep a stable pronunciation across sessions and survive AnkiWeb sync.

#### Scenario: Audio file present
- **WHEN** the user reviews a card with `Audio` set to `[sound:xxxx.wav]`
- **THEN** the wav file from `collection.media` is played; no TTS synthesis occurs

#### Scenario: Audio file missing from media
- **WHEN** the user reviews a card with `Audio` set but the referenced wav is absent from `collection.media`
- **THEN** playback falls back to Anki's built-in TTS engine speaking `Back`, without crashing the dialog
