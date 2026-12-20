"""Unit tests for the extract flow's Audio field handling.

Change: add-tts-audio-field-to-extract. ``extract`` imports aqt lazily, so
these tests inject a fake ``aqt`` module with a minimal ``mw`` (collection
+ taskman) and drive the pure-ish helpers directly.
"""

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from language_study_anki import extract, progress, tts, tts_server


class FakeMedia:
    """Mimics anki's MediaManager: dir() + add_file() with rename-on-collision."""

    def __init__(self, media_dir: Path):
        self._dir = media_dir
        self.added = []

    def dir(self):
        return str(self._dir)

    def add_file(self, path):
        name = Path(path).name
        dest = self._dir / name
        if dest.exists():
            stem, ext = os.path.splitext(name)
            i = 1
            while (self._dir / f"{stem}-{i}{ext}").exists():
                i += 1
            name = f"{stem}-{i}{ext}"
            dest = self._dir / name
        dest.write_bytes(Path(path).read_bytes())
        self.added.append(name)
        return name

    def write_data(self, desired_fname, data):
        """Anki MediaManager.write_data: name may be renamed on collision."""
        name = desired_fname
        dest = self._dir / name
        if dest.exists():
            stem, ext = os.path.splitext(name)
            i = 1
            while (self._dir / f"{stem}-{i}{ext}").exists():
                i += 1
            name = f"{stem}-{i}{ext}"
            dest = self._dir / name
        dest.write_bytes(data)
        self.added.append(name)
        return name


class FakeNote(dict):
    def __init__(self, model_name="LSA-Listen"):
        super().__init__()
        self._model_name = model_name
        self.flushed = 0

    def note_type(self):
        return {"name": self._model_name}

    def flush(self):
        self.flushed += 1


class FakeCol:
    def __init__(self, media_dir: Path):
        self.media = FakeMedia(media_dir)
        self.added = []
        self.notes_created = []

    def new_note(self, model):
        note = FakeNote(model.get("name", model) if isinstance(model, dict) else model)
        self.notes_created.append(note)
        return note

    def add_note(self, note, deck_id):
        self.added.append((note, deck_id))


class FakeTaskman:
    def __init__(self):
        self.background_calls = 0

    def run_in_background(self, task, done=None):
        self.background_calls += 1
        result = task()
        if done is not None:
            done(result)


class FakeMW:
    def __init__(self, col, taskman):
        self.col = col
        self.taskman = taskman
        self.resets = 0

    def reset(self):
        self.resets += 1


class FakeAqtCase(unittest.TestCase):
    """Injects a fake ``aqt`` module with ``mw`` for the duration of a test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media_dir = Path(self.tmp.name) / "collection.media"
        self.media_dir.mkdir()
        self.col = FakeCol(self.media_dir)
        self.taskman = FakeTaskman()
        self.mw = FakeMW(self.col, self.taskman)
        self._old_aqt = sys.modules.get("aqt")
        aqt = types.ModuleType("aqt")
        aqt.mw = self.mw
        sys.modules["aqt"] = aqt
        self.addCleanup(self._restore_aqt)

    def _restore_aqt(self):
        if self._old_aqt is None:
            sys.modules.pop("aqt", None)
        else:
            sys.modules["aqt"] = self._old_aqt


class AudioMediaNameTests(unittest.TestCase):
    def test_name_is_cache_key_wav(self):
        with mock.patch.object(tts, "_voice", lambda: "Eleanor"):
            name = extract._audio_media_name("Hello there.")
        self.assertEqual(
            name, tts_server.cache_key("Hello there.", "Eleanor", 1.0) + ".wav"
        )

    def test_name_is_deterministic(self):
        with mock.patch.object(tts, "_voice", lambda: None):
            a = extract._audio_media_name("Same line")
            b = extract._audio_media_name("Same line")
        self.assertEqual(a, b)

    def test_different_text_different_name(self):
        with mock.patch.object(tts, "_voice", lambda: None):
            self.assertNotEqual(
                extract._audio_media_name("one"), extract._audio_media_name("two")
            )


class ScheduleAudioSynthTests(FakeAqtCase):
    def setUp(self):
        super().setUp()
        self.finish_calls = []
        self._orig_finish = extract._finish
        extract._finish = lambda *a, **k: self.finish_calls.append((a, k))
        self.addCleanup(self._restore_finish)

    def _restore_finish(self):
        extract._finish = self._orig_finish

    def _dialog(self, mode="listening"):
        d = types.SimpleNamespace()
        d.mode = mode
        d._article = FakeNote("LSA-Article")
        d.extract_log = []
        return d

    def test_media_hit_skips_synthesis(self):
        # The wav already exists in collection.media (extracted before) —
        # no sidecar call, reference it directly (spec: duplicate text).
        with mock.patch.object(tts, "_voice", lambda: None):
            name = extract._audio_media_name("Same line")
        (self.media_dir / name).write_bytes(b"RIFF")

        extract._schedule_audio_synth(
            self._dialog(), "F", "Same line", "phon", False, 3
        )
        self.assertEqual(len(self.finish_calls), 1)
        args, kwargs = self.finish_calls[0]
        self.assertEqual(kwargs.get("audio"), f"[sound:{name}]")
        self.assertEqual(self.taskman.background_calls, 0)  # no synth scheduled

    def test_synth_success_copies_wav_into_media(self):
        src_wav = Path(self.tmp.name) / "src.wav"
        src_wav.write_bytes(b"RIFFdata")
        with mock.patch.object(tts, "_voice", lambda: None), mock.patch.object(
            tts, "synth_to_file", lambda text, **kw: str(src_wav)
        ):
            extract._schedule_audio_synth(
                self._dialog(), "F", "Fresh line", "phon", False, 3
            )
        self.assertEqual(len(self.finish_calls), 1)
        args, kwargs = self.finish_calls[0]
        audio = kwargs.get("audio")
        self.assertTrue(audio.startswith("[sound:") and audio.endswith("]"))
        fname = audio[len("[sound:"):-1]
        self.assertTrue((self.media_dir / fname).is_file())
        self.assertEqual((self.media_dir / fname).read_bytes(), b"RIFFdata")

    def test_synth_failure_leaves_audio_empty(self):
        with mock.patch.object(tts, "_voice", lambda: None), mock.patch.object(
            tts, "synth_to_file", lambda text, **kw: None
        ):
            extract._schedule_audio_synth(
                self._dialog(), "F", "Failing line", "phon", False, 3
            )
        self.assertEqual(len(self.finish_calls), 1)
        args, kwargs = self.finish_calls[0]
        self.assertEqual(kwargs.get("audio"), "")
        # nothing written to media
        self.assertEqual(list(self.media_dir.iterdir()), [])

    def test_sidecar_spawn_failure_leaves_audio_empty(self):
        # Real tts.synth_to_file: no runtime venv -> spawn unavailable -> None;
        # extraction must still commit (spec: Synthesis failure does not block).
        with mock.patch.object(tts, "_runtime_python", lambda r: None), mock.patch.object(
            tts, "_voice", lambda: None
        ):
            extract._schedule_audio_synth(
                self._dialog(), "F", "No sidecar line", "phon", False, 3
            )
        self.assertEqual(len(self.finish_calls), 1)
        args, kwargs = self.finish_calls[0]
        self.assertEqual(kwargs.get("audio"), "")
        # the commit still happened through the normal path
        self.assertEqual(args[2], "No sidecar line")  # back

    def test_kill_switch_disables_audio(self):
        os.environ["LSA_TTS"] = "anki"
        try:
            with mock.patch.object(tts, "_voice", lambda: None):
                extract._schedule_audio_synth(
                    self._dialog(), "F", "Kill switch line", "phon", False, 3
                )
        finally:
            os.environ.pop("LSA_TTS", None)
        self.assertEqual(len(self.finish_calls), 1)
        args, kwargs = self.finish_calls[0]
        self.assertEqual(kwargs.get("audio"), "")


class FinishFieldTests(FakeAqtCase):
    """_finish writes Audio only for audio modes and only when non-empty."""

    def setUp(self):
        super().setUp()
        self._orig_prov = extract.ensure_provisioned
        extract.ensure_provisioned = lambda col, dialog, scope, context: {
            "extract_notetypes": {
                "LSA-Listen": {"name": "LSA-Listen"},
                "LSA-Speak": {"name": "LSA-Speak"},
                "LSA-ReadWrite": {"name": "LSA-ReadWrite"},
            },
            "extract_deck_id": 1,
        }
        self.addCleanup(self._restore_prov)

    def _restore_prov(self):
        extract.ensure_provisioned = self._orig_prov

    def _dialog(self, mode):
        article = FakeNote("LSA-Article")
        article["Title"] = "T"
        article["Url"] = "u"
        article["Cover"] = ""
        d = types.SimpleNamespace()
        d.mode = mode
        d._article = article
        d.extract_log = []
        return d

    def test_audio_mode_with_audio_sets_field(self):
        extract._finish(
            self._dialog("listening"), "F", "B", "phon", False, 3,
            audio="[sound:abc.wav]",
        )
        note = self.col.notes_created[-1]
        self.assertEqual(note.get("Audio"), "[sound:abc.wav]")

    def test_audio_mode_without_audio_leaves_field_unset(self):
        extract._finish(self._dialog("listening"), "F", "B", "phon", False, 3)
        note = self.col.notes_created[-1]
        self.assertNotIn("Audio", note)

    def test_reading_mode_never_gets_audio(self):
        extract._finish(
            self._dialog("reading"), "F", "B", "", False, 3,
            audio="[sound:abc.wav]",
        )
        note = self.col.notes_created[-1]
        self.assertNotIn("Audio", note)


if __name__ == "__main__":
    unittest.main()
