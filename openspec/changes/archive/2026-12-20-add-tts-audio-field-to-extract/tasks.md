# Tasks: add-tts-audio-field-to-extract

> User decisions (recorded in proposal.md): synchronous synthesis at commit time; template positions unchanged; field name `Audio`; batch backfill for old notes. Open questions from design.md resolved: backfill script named `tools/backfill-tts-audio.py`; Reading/Writing out of scope.

## 1. Sidecar client: synthesize-to-file (`language_study_anki/tts.py`)

- [x] 1.1 Add `synth_to_file(text, voice, speed)` to `tts.py`: calls the sidecar `synth` command over the existing IPC, returns the wav path or `None` on any failure (spawn/timeout/synth error); never raises to the caller. Verify: `python -m py_compile language_study_anki/tts.py` and a unit test with a fake server asserting path return on success and `None` on failure (run `python -m unittest tests.test_tts`).

## 2. Extract flow integration (`language_study_anki/extract.py`)

- [x] 2.1 In `_on_audio_entries` (Listening/Speaking), after building `back`, call `tts.synth_to_file(back)`; on success copy the wav into `collection.media` under `sha256(back|voice|speed|revision).wav` (dedup: skip synthesis if the file already exists) and append `("Audio", f"[sound:{name}]")` to `field_values`; on failure leave `Audio` unset and log. Verify: `python -m py_compile language_study_anki/extract.py` and unit tests covering wav copy, dedup skip, and failure-leaves-audio-empty (run `python -m unittest tests.test_extract` or the matching file).
- [x] 2.2 Confirm extraction still commits and flashes normally when synthesis is disabled (`LSA_TTS=anki`) — `Audio` empty, note created, flash shows. Verify: unit test with sidecar spawn failure; plus manual scratch-Anki check.

## 3. Card templates and note-type field (`language_study_anki/provisioning.py`)

- [x] 3.1 Update `LSA-Listen` qfmt and `LSA-Speak` afmt: insert `{{#Audio}}{{Audio}}{{/Audio}}{{^Audio}}{{tts en_US :Back}}{{/Audio}}` at the existing `{{tts en_US :Back}}` position (the `[sound:...]` field value renders as an Anki AV tag — same pipeline as `{{tts}}`; see design D3); keep all other template content identical. Verify: `python -m py_compile language_study_anki/provisioning.py` and a test asserting the rendered template contains the Audio section before the tts tag.
- [x] 3.2 Provisioning: ensure `LSA-Listen`/`LSA-Speak` note types gain the `Audio` field (adopted types get it repaired; new types include it). Verify: `python -m py_compile language_study_anki/provisioning.py`; scratch-Anki check that a freshly provisioned extract note has an `Audio` field.

## 4. Batch backfill tool (`tools/backfill-tts-audio.py`)

- [x] 4.1 New script: scan all `LSA-Listen`/`LSA-Speak` notes with empty/missing `Audio`; for each, synthesize `Back` via the sidecar, copy the wav into `collection.media`, set `Audio` and `col.update_note()`. Skip notes whose synthesis fails. Verify: script runs on scratch Anki without crashing; after running, a sample of previously-empty notes has non-empty `Audio` and the corresponding wav exists in `collection.media`. — done (320 notes filled on production 2026-12-20); the one-off script/module were removed afterwards.

## 5. Tests, validation, docs

- [x] 5.1 Add/extend unit tests for `tts.synth_to_file`, extract `Audio` field handling, template rendering, and dedup. Verify: `python -m unittest tests.test_tts tests.test_extract tests.test_provisioning` (or whichever files exist) all pass.
- [x] 5.2 Run `openspec validate --all`. Verify: 0 failures.
- [x] 5.3 Update README "Extract" section to mention the `Audio` field and the backfill tool. Verify: README mentions `Audio` consistently with specs.
