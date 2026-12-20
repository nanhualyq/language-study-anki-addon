# Design: add-tts-audio-field-to-extract

## Context

The previous change (`replace-line-tts-with-kittentts`) added a sidecar TTS backend (KittenTTS 2 mini in `tts-runtime/`) used for practice-dialog line playback. This change reuses that same sidecar at extract time to bake a persistent wav into extracted Listening/Speaking notes.

Current state (verified from code):

- `language_study_anki/extract.py:_finish()` builds the note fields (`Front`, `Back`, `Title`, `Url`, `Cover`, plus `Phone` for audio modes) and commits via direct add or Add dialog. There is no `Audio` field today.
- `language_study_anki/provisioning.py`: card templates put `{{tts en_US :Back}}` in `qfmt` for `LSA-Listen` and in `afmt` for `LSA-Speak`; positions are fixed per user decision.
- `language_study_anki/tts.py`: sidecar client with `speak()` (play-only) and a worker thread; there is no public "synthesize to file and return path" entry point yet. `tts_server.py` has a `synth` command returning a wav path and a server-side wav cache.
- Spec `practice-extract` already describes per-mode field content ("Audio types additionally carry `Phone`"); `Audio` is new.

Constraints from the proposal:

- Synchronous synthesis at commit time (user decision 1): the commit blocks until the wav exists, so the note is never created without its audio (or with an explicit empty `Audio` on failure).
- Template positions unchanged (user decision 2): `{{tts en_US :Back}}` stays where it is; an `{{#Audio}}` block is added immediately before it as the preferred playback source.
- Field name `Audio` (user decision 3).
- Batch backfill for existing notes (user decision 4): a separate tool, not part of the extract commit path.
- Audio files live in `collection.media` (unlike the sidecar's `tts-runtime/cache`) because review cards must sync via AnkiWeb.

## Goals / Non-Goals

**Goals:**

- Extracted Listening/Speaking notes carry a persistent wav of `Back` in the `Audio` field, stored in `collection.media`.
- Review playback prefers the file; missing/empty `Audio` falls back to `{{tts en_US :Back}}` exactly as today.
- Extraction never fails because of TTS: synthesis errors leave `Audio` empty and the note is still created.
- Duplicate text reuses an existing wav (no re-synthesis).
- A batch tool backfills notes extracted before this change.

**Non-Goals:**

- Reading/Writing modes (no audio modes, unchanged).
- Changing template positions of `{{tts en_US :Back}}`.
- Streaming synthesis, per-word audio, or voice selection UI.
- Any change to practice-dialog per-line play-button behavior (that path already uses the sidecar).

## Decisions

### D1: Synchronous synthesis at commit time (user decision)

`_finish()` calls the sidecar `synth` command for `Back`, waits for the wav path, copies the wav into `collection.media`, then sets `note["Audio"] = "[sound:xxxx.wav]"` before committing. Rationale: simplest mental model — commit equals audio ready; no stale-notes-without-audio state. Alternative (async backfill at extract time) rejected: it would leave review cards silently silent until a background job finishes, and complicate the commit path.

### D2: Audio file naming and dedup

`sha256(Back text | voice | speed | model-revision)` + `.wav`, stored in `collection.media`. Before synthesizing, check whether that file already exists in media; if so, reference it directly. Voice/speed/model-revision are part of the key so a voice change produces a new file.

### D3: Template uses Mustache sections, positions unchanged

`qfmt`/`afmt` gain `{{#Audio}}{{Audio}}{{/Audio}}{{^Audio}}{{tts en_US :Back}}{{/Audio}}` at the same position `{{tts en_US :Back}}` currently occupies. `{{Audio}}` is the raw `[sound:xxxx.wav]` string; Anki's card renderer parses `[sound:...]` as an AV tag (same pipeline as `{{tts}}`: `av_player.play_tags`), so the persistent file auto-plays exactly like the built-in TTS tag did, with no visible player widget. An HTML `<audio src="{{Audio}}">` was considered and rejected: `[sound:...]` is a text-level AV tag, not a URL — inside `src=` it would be a broken attribute. Old notes without the field fall through to `{{tts}}` automatically (Mustache inverted section), satisfying the no-migration requirement.

### D4: Reuse existing sidecar client

`tts.py` gains a `synth_to_file(text)` returning the wav path (or `None` on failure), built on the existing worker thread + play-token machinery but routing the result to `collection.media` instead of `av_player`. No new process, no new dependency. The sidecar's `synth` command already returns a wav path; the client copies it into media.

### D5: Batch backfill was a one-off tool (removed after the migration)

Scans all `LSA-Listen`/`LSA-Speak` notes with empty/missing `Audio`, synthesizes each `Back`, writes the wav into media, updates the note. Runs outside Anki's commit path (can be invoked manually). Respects the same dedup and failure-does-not-block rules. Ran once against production (2026-12-20, 320 notes, all filled); the script and its module were then removed at the user's request — the one-time migration is complete.

### D6: `LSA-TTS=anki` kill-switch carries over

If the user sets the kill-switch env var, extraction skips synthesis and leaves `Audio` empty — instant rollback to pure SAPI behavior without code changes.

## Risks / Trade-offs

- **[Synthesis latency blocks the commit UI]** ~0.5-1s per line on steady state, longer on cold start. *Mitigation*: acceptable for an extract action (user already waits for the Add dialog); no UI freeze beyond the commit itself.
- **[collection.media growth]** each unique line adds a wav (~10-30 KB per second of audio). *Mitigation*: dedup by content hash means repeated lines share one file; lines are short (3-6 s audio).
- **[Sidecar unavailable at extract time]** spawn failure/timeout → `Audio` empty, note still created, `{{tts}}` fallback on review. *Mitigation*: same failure ladder as the previous change, plus the kill-switch.
- **[Media sync doubles audio storage on AnkiWeb]** wavs in `collection.media` sync to AnkiWeb. *Mitigation*: intentional per proposal (review cards need the audio); files are small and deduped.
- **[Anki note field adoption]** adopted foreign note types may lack the new `Audio` field until provisioning repairs them; `_finish()` already guards field writes with try/except `KeyError`.

## Migration Plan

1. Provisioning: add `Audio` field to `LSA-Listen`/`LSA-Speak` note types on next provisioning run (existing types are adopted by name; provisioning repairs missing fields — verified: `ensure_extract_notetype` adds missing fields additively, scratch-run confirmed).
2. **Existing template update — manual, by user decision**: provisioning never overwrites adopted note types' templates (established policy), so an existing collection's `LSA-Listen` qfmt and `LSA-Speak` afmt still contain the bare `{{tts en_US :Back}}`. One-time edit in Anki's template editor: replace `{{tts en_US :Back}}` with `{{#Audio}}{{Audio}}{{/Audio}}{{^Audio}}{{tts en_US :Back}}{{/Audio}}` in both. Fresh collections get the new templates automatically.
3. Deploy extract change; new extractions carry `Audio` automatically.
4. Run `tools/backfill-tts-audio.py` once (Anki debug console) to catch up existing notes. — **done** (2026-12-20: 320 notes filled); the one-off script was removed afterwards.
5. **Rollback**: set `LSA_TTS=anki` — extraction leaves `Audio` empty, templates fall back to `{{tts}}`, behavior identical to before this change. No data migration needed in either direction.

## Open Questions

- **Tool name/path for backfill**: `tools/backfill-tts-audio.py` vs `tools/tts_audio_backfill.py`. Decide at implementation (cosmetic, no spec impact).
- **Whether `Audio` should also appear on Reading/Writing notes**: explicitly out of scope; user confirmed listening/speaking only.
