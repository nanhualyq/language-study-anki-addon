# Proposal: replace-line-tts-with-kittentts

## Why

Practice-dialog line playback (Listening/Speaking modes) goes through Anki's built-in TTS engine — SAPI on Windows — whose built-in voices are the quality ceiling and sound poor for English study. KittenTTS 2 mini (82M, ONNX, CPU, proper English G2P) offers markedly better naturalness, runs entirely offline. The spike showed its English runtime needs ~1.3 GB of dependencies (torch for the BART G2P fallback alone is ~770 MB), which is far too heavy to vendor into the add-on folder — so synthesis runs in a **dedicated sidecar process** whose environment lives in a git-ignored `tts-runtime/` directory inside the project.

## What Changes

- `tts.speak()` gains a primary synthesis backend: **KittenTTS 2 mini** (ONNX int8, ~91 MB weights), synthesized by a **sidecar process** — a small standalone server (`tts_server.py`, shipped as add-on code) running in a pre-built local venv; the add-on talks to it over line-delimited JSON on stdin/stdout. No network at runtime.
- The heavy environment (torch, spacy, misaki, onnxruntime, …, ~1.3 GB) lives in **`<project>/tts-runtime/`** (venv + model weights + wav cache), **git-ignored — never committed, fully re-downloadable** via a setup script.
- A new add-on **`config.json`** (Anki-standard, Edit → Add-ons → Config) fixes the runtime path; default `"../tts-runtime"` resolved against the add-on folder, overridable per install.
- Synthesis request/reply happens off the UI thread with a stale-result guard; the reply's wav plays through Anki's `av_player.play_file()` so interrupt-on-new-click and queue-clearing behavior are unchanged.
- A **persistent wav cache** keyed by `hash(text + voice + speed)` inside `tts-runtime/cache/` (outside `collection.media` — nothing syncs to AnkiWeb).
- **Warm-up**: when a practice page renders, the sidecar is started if needed and the page's known lines are pre-synthesized in the background so the first play is typically instant.
- **Graceful fallback**: sidecar spawn failure, crash, timeout, or synthesis error → silent fallback to today's Anki built-in engine (per-session latch) — the feature can never regress below status quo.
- Tooling: setup script (`tools/`) builds the runtime; `tools/deploy-prod.sh` and `tools/scratch-anki.sh` gain a one-line directory junction so production and scratch Anki reuse the project's runtime instead of copying it; `.gitignore` gains `tts-runtime/`.
- Self-test `check_tts` is reworked: it currently detects synthesis by spying on SAPI subprocess launches, which will no longer occur on the primary path.
- README TTS bullet and the `tts-audio` spec are updated to match.

### Non-goals

- Review-card `{{tts en_US :Back}}` templates stay on Anki's built-in engine (template tags cannot invoke our engine; replacing them is a separate, larger work item).
- No voice picker UI (the voice is a `config.json` value, defaulting to the spike-chosen voice).
- No voice cloning, expression control, or non-English lines (the practice lines are English).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `tts-audio`: the line-playback requirement changes from "Anki's built-in TTS engine (system voices; SAPI)" to "KittenTTS 2 mini running in a dedicated local runtime, with fallback to the built-in engine on failure"; the failure scenario gains an explicit fallback clause; a new requirement covers background warm-up pre-synthesis of a practice page's lines; a new requirement keeps synthesized audio out of the collection media (no AnkiWeb sync).

## Impact

- **Code**: `language_study_anki/tts.py` (sidecar client, worker thread, wav cache, warm-up), `language_study_anki/tts_server.py` (**new**, standalone sidecar entry point — no add-on imports), `language_study_anki/hub.py` (trigger/cancel warm-up on practice render/page swap), `language_study_anki/config.json` (**new**), `language_study_anki/selftest_dialog_checks.py` (`check_tts` rework).
- **Tooling**: `tools/` setup script (**new**); `tools/deploy-prod.sh`, `tools/scratch-anki.sh` (one-line junction each); `.gitignore`.
- **Footprint**: `tts-runtime/` ≈ 1.3 GB (venv) + 91 MB (weights) + wav cache (capped), all inside the project but git-ignored; deploy/scratch copy cost unchanged (the runtime is a sibling of the add-on dir, not inside it).
- **Runtime**: sidecar runs on the machine's system Python (3.10+; venv built by the setup script). Anki's embedded Python 3.13 never loads any native TTS dependency — it only spawns the sidecar and plays wavs, so the in-process DLL risk from the spike disappears.
- **Risk surface**: subprocess lifecycle (spawn/crash/timeout) and IPC correctness — mitigated by the fallback latch; measured spike numbers carry over (first synth ≈ 13 s absorbed by warm-up, steady 1.3–1.6 s/line, sidecar peak RSS ≈ 710 MB).
- **Docs/spec**: `openspec/specs/tts-audio/spec.md` (via delta), README "TTS" bullet.
