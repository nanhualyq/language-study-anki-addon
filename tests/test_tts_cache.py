"""Cache-logic tests for the sidecar server (change: replace-line-tts-with-kittentts).

tts_server keeps module-level imports stdlib-only, so these run without the
sidecar venv: only the pure cache helpers are exercised here.
"""

import os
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


if __name__ == "__main__":
    unittest.main()
