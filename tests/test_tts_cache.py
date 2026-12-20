"""Cache-logic tests for the sidecar server (change: replace-line-tts-with-kittentts).

tts_server keeps module-level imports stdlib-only, so these run without the
sidecar venv: only the pure cache helpers are exercised here.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from language_study_anki import tts_server

ADDON_DIR = Path(tts_server.__file__).resolve().parent


class CacheKeyTests(unittest.TestCase):
    def test_same_inputs_same_key(self):
        a = tts_server.cache_key("hello world", "Eleanor", 1.0)
        b = tts_server.cache_key("hello world", "Eleanor", 1.0)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 64)  # sha256 hex

    def test_key_is_stable_across_processes(self):
        # No randomness / no pid / no path: regenerate via a fresh string build.
        key = tts_server.cache_key("GARED: We should head back.", None, 1.0)
        self.assertEqual(key, tts_server.cache_key("GARED: We should head back.", None, 1.0))

    def test_text_voice_speed_revision_all_change_the_key(self):
        base = tts_server.cache_key("line", "Eleanor", 1.0)
        self.assertNotEqual(base, tts_server.cache_key("line2", "Eleanor", 1.0))
        self.assertNotEqual(base, tts_server.cache_key("line", "Martha", 1.0))
        self.assertNotEqual(base, tts_server.cache_key("line", "Eleanor", 1.2))
        self.assertNotEqual(
            base, tts_server.cache_key("line", "Eleanor", 1.0, revision="other")
        )

    def test_none_voice_equals_empty_voice(self):
        self.assertEqual(
            tts_server.cache_key("line", None, 1.0),
            tts_server.cache_key("line", "", 1.0),
        )


class CacheLocationTests(unittest.TestCase):
    def test_default_cache_lives_in_tts_runtime_and_never_in_media(self):
        got = os.path.normpath(tts_server.default_cache_dir())
        self.assertTrue(got.endswith(os.path.join("tts-runtime", "cache")))
        self.assertNotIn("collection.media", got)
        # Sibling of the add-on folder, i.e. outside the copied package
        # (deploy/scratch only copy language_study_anki/).
        expected = os.path.normpath(ADDON_DIR / ".." / "tts-runtime" / "cache")
        self.assertEqual(got, expected)


class EvictionTests(unittest.TestCase):
    def test_oldest_wavs_evicted_until_under_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            now = time.time()
            sizes = {}
            for i, size in enumerate([400, 400, 400, 400]):  # 4 x 400 B
                p = cache / f"f{i}.wav"
                p.write_bytes(b"x" * size)
                os.utime(p, (now - (10 - i), now - (10 - i)))  # f0 oldest
                sizes[p.name] = size
            freed = tts_server.enforce_cache_limit(cache, limit=1000)
            remaining = sorted(p.name for p in cache.glob("*.wav"))
            # 1600 B total -> evict oldest two (800 freed) -> 800 <= 1000
            self.assertEqual(freed, 800)
            self.assertEqual(remaining, ["f2.wav", "f3.wav"])

    def test_under_limit_touches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            p = cache / "keep.wav"
            p.write_bytes(b"y" * 100)
            freed = tts_server.enforce_cache_limit(cache, limit=1000)
            self.assertEqual(freed, 0)
            self.assertTrue(p.exists())

    def test_missing_cache_dir_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope"
            self.assertEqual(tts_server.enforce_cache_limit(missing, limit=10), 0)


class ServerStartupTests(unittest.TestCase):
    """tts_server.main must survive an environment where tempfile.gettempdir()
    itself raises (the Anki-spawned sidecar case: handshake used to die)."""

    def test_main_survives_missing_os_temp_dir(self):
        import io

        tmp = tempfile.mkdtemp()
        orig_gettempdir = tempfile.gettempdir
        orig_in, orig_out = sys.stdin, sys.stdout
        orig_temp, orig_tmp = os.environ.get("TEMP"), os.environ.get("TMP")

        def boom():
            raise FileNotFoundError("No usable temporary directory found")

        tempfile.gettempdir = boom
        sys.stdin = io.TextIOWrapper(
            io.BytesIO(b'{"cmd":"ping","id":1}\n{"cmd":"shutdown","id":2}\n'),
            encoding="utf-8",
        )

        class _Out:
            def __init__(self):
                self.parts = []

            def write(self, s):
                self.parts.append(s)
                return len(s)

            def flush(self):
                pass

            def reconfigure(self, **kw):
                pass

        fake_out = _Out()
        sys.stdout = fake_out
        try:
            rc = tts_server.main(["--cache-dir", tmp])
        finally:
            sys.stdin, sys.stdout = orig_in, orig_out
            tempfile.gettempdir = orig_gettempdir
            for k, v in (("TEMP", orig_temp), ("TMP", orig_tmp)):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        out = "".join(fake_out.parts)
        self.assertEqual(rc, 0)
        self.assertIn('"event": "ready"', out)
        self.assertIn('"id": 1, "ok": true', out)
        # fell back to a temp dir inside the cache dir
        self.assertTrue(out.strip().endswith('"id": 2, "ok": true}'))

    def test_main_decodes_utf8_stdin_even_when_pipe_defaults_to_locale(self):
        """Windows pipes default to the locale codec (cp936 here): main() must
        reconfigure stdin to UTF-8, else non-ASCII text ('…') arrives as lone
        surrogates and cache_key's utf-8 encode raises UnicodeEncodeError."""
        import io

        tmp = tempfile.mkdtemp()
        orig_in, orig_out = sys.stdin, sys.stdout
        orig_load = tts_server._load_model

        def sentinel():
            raise RuntimeError("SENTINEL-model-load")

        tts_server._load_model = sentinel
        raw = json.dumps(
            {"cmd": "synth", "id": 7, "text": "deserter \u2026", "speed": 1.0},
            ensure_ascii=False,
        ).encode("utf-8") + b'\n{"cmd":"shutdown","id":8}\n'
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="cp936")

        class _Out:
            def __init__(self):
                self.parts = []

            def write(self, s):
                self.parts.append(s)
                return len(s)

            def flush(self):
                pass

            def reconfigure(self, **kw):
                pass

        fake_out = _Out()
        sys.stdout = fake_out
        try:
            rc = tts_server.main(["--cache-dir", tmp])
        finally:
            sys.stdin, sys.stdout = orig_in, orig_out
            tts_server._load_model = orig_load
        out = "".join(fake_out.parts)
        self.assertEqual(rc, 0)
        self.assertNotIn("UnicodeEncodeError", out)
        # got past cache_key's UTF-8 encode and reached the model load
        self.assertIn("SENTINEL", out)


if __name__ == "__main__":
    unittest.main()
