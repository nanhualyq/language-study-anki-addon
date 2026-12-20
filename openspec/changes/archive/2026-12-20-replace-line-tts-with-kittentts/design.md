# Design: replace-line-tts-with-kittentts

## Context

Line playback today (`language_study_anki/tts.py`): `speak()` builds an Anki `TTSTag` and hands it to `av_player.play_tags()`, which routes through `aqt.tts.TTSProcessPlayer` — a **subprocess** running Windows SAPI. Anki handles voice selection, content-hash caching, queueing, and interrupt-on-new-click. `hub.py: PracticePage.play_line()` is the only caller (bridge cmd `lsa:play:N`); the selftest `check_tts` verifies synthesis by spying on SAPI subprocess launches.

Spike findings that shape this design (task 1.1, validated end-to-end in a throwaway venv with 3 real practice lines):

- KittenTTS 2 mini's English frontend needs: kittenml, numpy, onnxruntime, soundfile, **misaki + num2words**, **spacy + `en_core_web_sm`**, **huggingface_hub** (module-level import — cannot be avoided), and **torch CPU + transformers** (the BART G2P fallback is constructed unconditionally for OOV words). `espeakng_loader`/`phonemizer` are *not* imported on this path.
- Payload ≈ **1.3 GB installed** (torch alone 612 MB) + 91 MB weights — too heavy for the add-on folder (proposal Impact) and for `deploy-prod.sh`/`scratch-anki.sh`, which `rm -rf` + `cp -r` the whole add-on folder on every run.
- Latency: first synth 12.96 s (cold: frontend + BART + spacy + ONNX init), steady 1.3–1.6 s per 3–6 s line — faster than realtime once warm. Sidecar peak RSS ≈ 710 MB.
- All dependency wheels have cp313-compatible win_amd64 builds (abi3 where needed) — but under the sidecar decision the sidecar venv is built on the machine's **system Python** (3.12 present), so Anki's Python version stops mattering for dependencies.
- 11 English voices ship in mini: Eleanor, Martha, Serena, Iris, Grace, Edith, Diana, Otis, Vincent, Max, Danny.

Other constraints: `aqt.sound.av_player` exposes `play_file()` + `clear_queue_and_maybe_interrupt()` (confirmed in installed `sound.pyc`); spec `tts-audio` behaviors to preserve (cache reuse across sessions, non-blocking, interrupt-on-new-playback) — see specs/tts-audio/spec.md; motivation in proposal.md.

**User decisions recorded during apply**: synthesis runs in a sidecar (reversing the original D1 in-process choice); the re-downloadable runtime lives **inside the project** (`tts-runtime/`, git-ignored); the runtime path is **fixed in a config file** (add-on `config.json`), not an env var.

## Goals / Non-Goals

**Goals:**

- Noticeably better English voice quality via KittenTTS 2 mini, fully offline at runtime.
- Preserve all existing `tts-audio` behaviors (cache reuse, non-blocking, interrupt).
- Never regress below status quo: any sidecar/engine failure falls back to the current built-in path.
- First play after opening a practice page is typically instant (warm-up).
- Zero runtime network access; zero native TTS dependencies inside the Anki process.
- Heavy artifacts stay out of git and out of the copied add-on folder; one runtime shared by dev, scratch, and production.

**Non-Goals:**

- Review-card `{{tts en_US :Back}}` templates (stay on Anki's built-in engine).
- Voice picker UI (voice is a `config.json` value), voice cloning, expression control, non-English lines.
- Streaming synthesis (lines are short; whole-line wav is fine).
- Cross-machine runtime relocation (the venv is created in place and never moved; re-run the setup script instead).

## Decisions

### D1: Sidecar process, not in-process (user decision, reverses the original in-process choice)

A separate interpreter — `<runtime>/venv/Scripts/python.exe` running `tts_server.py` — owns all heavy dependencies. Rationale: the spike proved the payload is ~1.3 GB; keeping it out of the add-on folder means `deploy-prod.sh` and `scratch-anki.sh` keep copying only the small code folder, and Anki's process never loads torch/onnxruntime/spacy DLLs (the spike's biggest residual risk). Trade-off accepted: process lifecycle + IPC complexity, and a system Python is required to *build* the runtime (setup-time only). Alternative rejected (in-process vendoring) — see proposal; it would also violate the project's footprint sanity.

### D2: Model = kitten-tts-2-mini int8, voice from config

`KittenML/kitten-tts-2-mini` int8 (82.7 MB single model, 16 languages, proper English frontend). int8 over int4: default fidelity, no onnxruntime-version constraint. Voice is read from `config.json` key `ttsVoice` (default = spike-chosen voice, placeholder `"Eleanor"` until task 1.2 audition), `speed` fixed at 1.0; both are part of the cache key. The config value beats a code constant because the add-on gains a standard Anki Configure UI anyway (D8).

### D3: Playback through `av_player.play_file()`

The sidecar returns a wav path; the add-on does `av_player.clear_queue_and_maybe_interrupt()` then `av_player.play_file(path)` — identical interrupt semantics to today, one audio stack. Alternatives: Qt `QMediaPlayer` (re-implements queue/interrupt), `winsound` (no interruption model).

### D4: Add-on side: worker thread request/reply with a stale-result guard

`speak()` enqueues a request on a single worker thread that writes a JSON line to the sidecar's stdin and reads the reply from stdout. Each user-initiated play bumps a monotonic **play token**; a reply is played only if its token is still current — so rapid clicks supersede pending synthesis, and warm-up replies are *never* played (they only fill the cache). The UI thread never waits on the sidecar (spec: non-blocking). All state (spawn, tokens, latch) lives in `tts.py`; `hub.py` only asks for warm-up.

### D5: Sidecar IPC — line-delimited JSON over stdin/stdout

```
add-on -->  {"cmd":"synth","id":7,"text":"...","voice":"Eleanor","speed":1.0}
add-on <--  {"id":7,"ok":true,"wav":"C:\\...\\cache\\<sha>.wav"}
            {"id":7,"ok":false,"error":"..."}        (synthesis failure)
add-on -->  {"cmd":"ping"} / {"cmd":"shutdown"}
```

Line-buffered UTF-8, `-u` unbuffered child, `creationflags=CREATE_NO_WINDOW` (no console flash). One request in flight at a time from the single worker thread (serial = warm-up friendly, matches the old single-queue behavior). Per-request timeout; on timeout the line falls back to SAPI and the failure counter may trip the latch (D7). stderr is drained to a log file under `tts-runtime/` (a full pipe would deadlock the child). Alternative considered: local HTTP server — rejected: ports, auth surface, and lifecycle for no benefit when only two processes talk.

### D6: Runtime location = `<project>/tts-runtime/` (user decision), resolved via `config.json`

```
<repo>/language_study_anki/     add-on code (committed)
<repo>/tts-runtime/             git-ignored, re-downloadable via tools/ setup script
    venv/                       system-Python venv with the full dep set (~1.3 GB)
    models/kitten-tts-2-mini/   weights, laid out like the HF repo (91 MB)
    cache/                      synthesized wavs (capped, D7)
```

Resolution: `config.json` → `ttsRuntimePath` (default `"../tts-runtime"`, relative to the add-on folder; absolute paths accepted). Fallback order: config value → sibling `../tts-runtime` → **no LocalAppData probing** (config is the single source of truth, per user decision). Because the runtime is a *sibling* of the add-on folder, neither `deploy-prod.sh` nor `scratch-anki.sh` copies it (both `rm -rf`/`cp` only `language_study_anki/`); each gains one junction line so the copy finds the same runtime:

- `deploy-prod.sh`: after copy, junction `%APPDATA%\Anki2\addons21\tts-runtime` → `<repo>/tts-runtime` (macOS/Linux: `ln -s`).
- `scratch-anki.sh`: junction `.scratch-anki/addons21/tts-runtime` → `<repo>/tts-runtime`.

The venv is created in place and never moved, so no venv-relocatability concerns; production shares the dev runtime (one download).

### D7: Persistent wav cache inside the runtime, with a size cap

`sha256(text | voice | speed | model-revision)` → `tts-runtime/cache/<hash>.wav`. Outside `collection.media` (spec: never synced). Persists across sessions (spec: cross-session reuse). ~500 MB cap, oldest-file-first eviction (evicting costs only a re-synthesis). The sidecar's `synth` handler checks the cache before loading anything heavy; Anki's internal TTS cache continues to serve only the SAPI fallback path.

### D8: Setup script + `config.json` (user decision: path fixed in config)

- `tools/setup-tts-runtime.sh` (or `.py`): requires a system Python ≥3.10; creates `<repo>/tts-runtime/venv`, installs the spike-proven dependency set (kittenml --no-deps + the real list from the spike), downloads the mini weights (urllib, no hf_hub needed for downloading), then runs a **smoke synthesis inside the venv** as the success criterion. Idempotent: re-run upgrades/repairs.
- `language_study_anki/config.json`: `{"ttsRuntimePath": "../tts-runtime", "ttsVoice": "Eleanor"}` — read with `mw.addonManager.getConfig(__name__)` (user overrides land in the git-ignored `meta.json`; Anki's Add-ons → Configure UI comes for free). `tts.py` falls back to the sibling path when no `mw` is available (selftest/headless).

### D9: Fallback ladder with a per-session latch

```
speak(text) --> worker --> IPC synth --> cache hit? --> av_player.play_file
     |             |
     |             +-- spawn missing / crash / timeout / synth error
     |                    |-- latch after repeated hard failures (spawn/
     |                    |   protocol): stop talking to the sidecar
     |                    v
     +------------> Anki built-in path (today's TTSTag code, unchanged)
                          |
                          +-- also fails --> existing tooltip/beep feedback
```

Spawn is retried with backoff until the latch trips; a single bad synthesis falls back for that line only. Latch is per-session (restart re-tries). Every failure logs to the Anki console / `tts-runtime` log. Rollback: `LSA_TTS=anki` kill-switch env var (documented) or just clearing `ttsRuntimePath` → instant SAPI-only mode.

### D10: Warm-up on practice render

`hub.py` triggers warm-up after a practice page's payload is built (Listening/Speaking only): ensure sidecar running (spawn ~1 s, off the critical path), then enqueue the page's uncached lines in display order on the same serial worker. Page swap/window close bumps an **epoch token**; queued items from an old epoch are dropped before being sent (results already synthesized remain valid cache entries). Model load (≈13 s first synth) is thereby paid while the user reads.

## Risks / Trade-offs

- **[Sidecar hangs]** a stuck synth would block the serial worker → *Mitigation*: per-request timeout → line falls back to SAPI; failure counter latches the sidecar off; `ping` health check before warm-up bursts.
- **[Sidecar crash / spawn failure]** → *Mitigation*: restart with backoff, latch after repeated failures, fallback ladder (D9); spawn is tested in the scratch Anki (task 1.4/3.x).
- **[System Python missing / too old on a new machine]** → *Mitigation*: setup script checks and aborts with a clear message; add-on degrades to SAPI without a runtime (feature never breaks Anki).
- **[IPC encoding/flush bugs]** (Windows text-mode CRLF, buffering) → *Mitigation*: `encoding="utf-8", newline=""` on the parent side, `-u` + explicit flush on the child; round-trip covered by unit test with a fake server and by the scratch spike (task 1.4).
- **[Junction lines in deploy/scratch scripts]** platform-specific → *Mitigation*: `mklink /J` under `PLATFORM=windows`, `ln -s` elsewhere; both scripts already branch on `PLATFORM`. Scratch selftest must still pass with the junction absent (runtime optional → SAPI fallback).
- **[Voice/quality subjective]** → *Mitigation*: task 1.2 audition; voice is a config value, changing it needs no code change.
- **[License]** code Apache-2.0; KittenTTS 2 weights carry the Stellon Labs community license (personal use; verify once during setup).
- **[Spike measurement env]** numbers came from Python 3.12 venv on this machine; sidecar uses the same system Python → representative. RSS ≈ 710 MB is sidecar-only (separate process, doesn't inflate Anki).

## Migration Plan

1. Setup script builds `tts-runtime/` and proves a smoke synthesis (offline afterwards).
2. `tts_server.py` + sidecar client land behind the fallback ladder — the SAPI path remains the safety net throughout, no flag day.
3. Junction lines in `deploy-prod.sh`/`scratch-anki.sh`; `.gitignore` entry; reworked `check_tts`; README + spec archive.
4. **Rollback**: clear `ttsRuntimePath` (or `LSA_TTS=anki`) → instant status quo; delete `tts-runtime/` → disk reclaimed; no data migration either direction.

## Open Questions

- **Voice pick** — task 1.2 audition (user listens to the 11 English voices on real lines); default in `config.json` updated accordingly. No spec impact.
- **int8 vs int4** — default int8; revisit only if the 1.3 GB footprint ever becomes annoying (it is now outside the add-on folder, so pressure is low).
