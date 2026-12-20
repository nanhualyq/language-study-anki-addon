## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Persistent audio file preferred on review cards
The system SHALL play a persistent wav file referenced by a review card's `Audio` field before speaking via Anki's built-in TTS engine, so extracted lines keep a stable pronunciation across sessions and survive AnkiWeb sync.

#### Scenario: Audio file present
- **WHEN** the user reviews a card with `Audio` set to `[sound:xxxx.wav]`
- **THEN** the wav file from `collection.media` is played; no TTS synthesis occurs

#### Scenario: Audio file missing from media
- **WHEN** the user reviews a card with `Audio` set but the referenced wav is absent from `collection.media`
- **THEN** playback falls back to Anki's built-in TTS engine speaking `Back`, without crashing the dialog
