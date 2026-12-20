# Proposal: add-tts-audio-field-to-extract

## Why

Practice cards extracted in Listening/Speaking modes currently carry TTS only through Anki's built-in `{{tts en_US :Back}}` template tag — every review re-synthesizes through SAPI, with no persistent audio file and no way to play the extracted line's pronunciation offline. The sidecar TTS pipeline (KittenTTS 2 mini) already exists from the previous change; reusing it at extract time to bake a wav into the note's media gives review cards a stable, high-quality audio source that survives AnkiWeb sync and works independent of the live TTS engine.

## What Changes

- **Extract flow (Listening/Speaking only)**: `extract.py` synthesizes the `Back` text through the KittenTTS sidecar **synchronously** at commit time, writes the wav into the collection's `collection.media` folder, and fills a new note field `Audio` with `[sound:xxxx.wav]`. If synthesis fails, `Audio` is left empty and the note is still created — extraction never blocks on TTS.
- **Card templates (`provisioning.py`)**: Listening and Speaking card templates keep their existing positions (`{{tts en_US :Back}}` in `qfmt` for Listening, in `afmt` for Speaking) but gain an `{{#Audio}}` block **before** the `{{tts}}` fallback: play the persistent audio file when present, otherwise speak via the built-in engine.
- **Batch backfill (option 4)**: A new tool script scans existing `LSA-Listen`/`LSA-Speak` notes missing `Audio`, synthesizes each `Back`, writes the wav into `collection.media`, and updates the note — a one-time catch-up for cards extracted before this change.

### Non-goals

- Reading/Writing modes: they do not have `Phone`/audio modes and stay unchanged.
- Changing the position of `{{tts en_US :Back}}` inside templates (per user decision).
- Streaming synthesis or per-word audio — whole-line wav only.

### Breaking changes

None. Existing notes without the `Audio` field fall through to the `{{tts}}` fallback exactly as today.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `tts-audio`: review-card playback changes from "always Anki's built-in TTS engine" to "persistent audio file (`Audio` field) first, falling back to `{{tts en_US :Back}}` when no file exists". The failure scenario gains an explicit missing-file fallback clause.
- `practice-extract`: the prefilled-note-content requirement for Listening/Speaking gains a new `Audio` field containing the synthesized Back audio; synthesis is synchronous and failure does not block extraction.

## Impact

- **Code**: `language_study_anki/extract.py` (`_finish` / `_on_audio_entries` gain Audio field + sidecar synth + media copy), `language_study_anki/tts.py` (sidecar client reuse, no new logic), `language_study_anki/provisioning.py` (card templates + note-type field), new batch-backfill tool under `tools/`.
- **Media**: synthesized wavs live in `collection.media` (unlike the sidecar cache, which stays outside) — these **are** synced by AnkiWeb, which is intentional for review cards.
- **Runtime**: reuses the existing sidecar from `replace-line-tts-with-kittentts`; no new dependencies. Temp dir handling for torch/_dynamo (pinned to `tts-runtime/tmp` when OS temp is unavailable) carries over.
- **Spec**: `openspec/specs/tts-audio/spec.md` and `openspec/specs/practice-extract/spec.md` via deltas.
