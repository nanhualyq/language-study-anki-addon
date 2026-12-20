# language-study-anki-addon

A native Anki addon that runs the four-skill English study workflow (listening /
speaking / reading / writing) **inside Anki**. Articles live as notes in the
collection — no AnkiConnect, no sidecar app.

Ported from the reference implementation `../my_english_ankier_flutter`; see
`openspec/` for the full change history, specs, and design decisions.

## Features

- **Articles as notes** — `Article` note type (Title / Content / Translation /
  Url + four progress fields), cards auto-suspended so articles never enter
  the review queue. Note types are created on demand after a one-time
  confirmation — the `LSA-Article` type at profile open, the extract types
  (`LSA-ReadWrite`/`LSA-Listen`/`LSA-Speak`) and deck `English` on first extraction —
  and existing types/decks are adopted by name when they already exist.
- **Article-list Hub** — Tools > `Language Study: Article List` opens one
  window that lists every article with its four per-skill progress
  percentages (newest first); clicking a skill entry switches to that
  practice view, and the back control at the toolbar's left end returns to
  the list (percentages refresh on return). The window is a singleton —
  repeated menu clicks raise it.
- **Practice view, four modes** — line-based rendering, scroll restore to
  the last extracted line, learned-line styling that updates live after an
  extract, per-line TTS (listening/speaking only).
- **Extract with `a`** — builds a prefilled note in Anki's native Add
  dialog (deck `English`), per the reference behavior:

  | Mode | Note type | Front | Back | Phone |
  |---|---|---|---|---|
  | Reading | `LSA-ReadWrite` | source + `<mark>` | Youdao definition (fallback: translation line) | — |
  | Writing | `LSA-ReadWrite` | **translation** + `<mark>` | source line at same index | — |
  | Listening | `LSA-Listen` | source, selection masked as `???` | selected text | phonetics |
  | Speaking | `LSA-Speak` | source + `<mark>🎤…🎤</mark>` (mic marks the selection) | selected text | phonetics |

  Every extract also carries the source article's `Title`, `Url`, and `Cover`
  values (`Cover` is empty when the article carries none).
  Listening/Speaking extracts additionally carry an `Audio` field with a
  synthesized wav of `Back` (`[sound:<hash>.wav]` in `collection.media`, dedup
  by content hash; synthesis failure leaves it empty so the card keeps the
  `{{tts en_US :Back}}` fallback). Cards review-play that file when present,
  built-in TTS otherwise.

- **Progress = extract-only** — four separate fields, monotonic, written only
  when an extract opens the Add dialog (never on scroll or dialog close).
- **TTS** — per-line playback is synthesized by **KittenTTS 2 mini** in a
  dedicated sidecar process: a local venv + model weights live in the
  git-ignored `tts-runtime/` (built once by `tools/setup-tts-runtime.sh`,
  ~1.4 GB, fully re-downloadable), the add-on talks to it over stdin/stdout
  JSON, and wavs are cached outside `collection.media` (capped, 500 MB) —
  only the `Audio` field's review wavs live in `collection.media` (sync).
  Warm-up pre-synthesizes a practice page's lines in the background;
  anything that goes wrong (no runtime, crash, timeout) falls back to
  Anki's built-in engine — `LSA_TTS=anki` forces that path. Measured on
  this machine: first synthesis ≈ 13 s (absorbed by warm-up), then
  1.3–1.6 s per line, sidecar peak RSS ≈ 710 MB. Review-card `{{tts}}`
  templates keep using Anki's built-in engine.

## Requirements

- Anki 26.8.1 or later (developed and verified against 26.8.1).

## Install

Copy (or symlink) the `language_study_anki/` directory into your Anki add-on
folder and restart Anki:

```
%APPDATA%\Anki2\addons21\language_study_anki
```

Or run the deploy script, which copies the add-on into the default base,
backs up any previous install, and carries over its `meta.json`:

```
tools/deploy-prod.sh          # add --dry-run to preview, --force if Anki is running
```

Build the TTS sidecar runtime once (needs a system Python ≥ 3.10; network
is used only here — pip follows your system proxy if one is set):

```
tools/setup-tts-runtime.sh    # idempotent; re-run to repair/upgrade
```

It fills `tts-runtime/` (venv ≈ 1.3 GB + 91 MB weights) in the project —
git-ignored and never copied by deploy/scratch. The add-on finds it via
`config.json` → `ttsRuntimePath`: default `../tts-runtime` (sibling of the
add-on folder), or an absolute path set per install under Add-ons →
Configure (together with the `ttsVoice` key). Nothing is auto-linked, so
an install without a configured path simply falls back to Anki's built-in
engine — nothing else is affected.

To reinstall by hand or share the add-on, pack Anki's standard package
(config and `user_files/` are preserved by Anki on upgrade):

```
tools/pack-addon.sh        # → dist/language_study_anki.ankiaddon (git-ignored)
```

No configuration needed — the addon asks once before creating its note
types, and adopts any note types or decks you already have by name.

## Development

### Run a scratch instance (never touches your real collection)

```bash
# isolated base inside the repo (.scratch-anki/, gitignored)
tools/scratch-anki.sh            # leaves Anki running; close its window when done
tools/scratch-anki.sh --fresh     # wipe the base first (profile is re-created automatically, see below)
```

`--fresh` restores a pristine `prefs21.db` snapshot (`tools/scratch-prefs21.db`):
a base with prefs but no profile directory makes Anki re-create the `dev`
profile silently on the next launch — no first-run dialog, no manual setup.

Note: launch Anki with `ANKI_SINGLE_INSTANCE_KEY` set (the script does this) —
otherwise a running production Anki swallows the launch with
"Already running; reusing existing instance."

### Self-test suite (17 checks, runs inside the addon)

```bash
LSA_SELFTEST=1 LSA_SELFTEST_KEEP=1 tools/scratch-anki.sh
# results → .scratch-anki/selftest-results.json (each check: {"ok": bool, "detail": ...})
```

Covers provisioning/adoption, card suspension, Add-dialog `set_note`,
database hygiene, Hub list rows/percentages/navigation, mode rendering,
scroll restore,
selection capture, TTS, keyboard navigation plus the Anki-parity
reveal (`Space`) / replay (`r`) keys, and four-mode extraction (note types,
field kinds, progress writes). `LSA_SELFTEST_KEEP=1` keeps Anki open
afterwards for a manual pass.

### Unit tests (zero dependencies)

```bash
python -m unittest discover -s tests -t .
```

53 tests cover line storage round-trips, progress monotonicity, Front/Back
construction, and the Youdao client (entries + phonetics, all failure paths).

## Repository layout

```
language_study_anki/   addon package (entry: __init__.py)
tests/                 unit tests (stdlib unittest)
tools/                 dev launchers & helpers
openspec/              specs, design, and change history
```
