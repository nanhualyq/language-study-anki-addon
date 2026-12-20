## ADDED Requirements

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
