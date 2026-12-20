"""Unit tests for the sidecar TTS backend (change: replace-line-tts-with-kittentts).

Runs without Anki: ``language_study_anki.tts`` keeps all aqt imports inside
functions and exposes the playback as patchable module hooks. The client
tests drive the real worker/reader/spawn machinery against a throwaway
fake sidecar (a stdlib script), with timeouts shrunk to keep the suite fast.
"""

import importlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from language_study_anki import tts
from language_study_anki import tts_server

ADDON_DIR = Path(tts.__file__).resolve().parent

# Strict fake sidecar: validates request framing the way the real one reads
# it, and answers by text: FAIL -> soft error, HANG -> no reply, SLOW ->
# delayed reply. Replies carry the text in the wav path so tests can tell
# which request a play came from.
FAKE_SERVER_SRC = r'''
import json, os, sys, time
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
print(json.dumps({"event": "ready", "pid": os.getpid()}), flush=True)
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    try:
        req = json.loads(raw)
    except Exception:
        continue
    rid = req.get("id")
    cmd = req.get("cmd")
    if cmd == "ping":
        print(json.dumps({"id": rid, "ok": True}), flush=True)
    elif cmd == "shutdown":
        print(json.dumps({"id": rid, "ok": True}), flush=True)
        break
    elif cmd == "synth":
        text = req.get("text")
        if not isinstance(text, str) or req.get("speed") != 1.0 or rid is None:
            print(json.dumps({"id": rid, "ok": False, "error": "bad request framing"}), flush=True)
            continue
        if text == "HANG":
            time.sleep(5)
            print(json.dumps({"id": rid, "ok": True, "wav": "C:/fake/hang.wav"}), flush=True)
        elif text == "FAIL":
            print(json.dumps({"id": rid, "ok": False, "error": "boom"}), flush=True)
        else:
            if text == "SLOW":
                time.sleep(0.4)
            print(json.dumps({"id": rid, "ok": True, "wav": "C:/fake/%s.wav" % text}), flush=True)
    else:
        print(json.dumps({"id": rid, "ok": False, "error": "unknown cmd"}), flush=True)
'''


def wait_until(cond, timeout=5.0, interval=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(interval)
    return cond()


class RuntimeResolutionTests(unittest.TestCase):
    def test_default_is_sibling_of_addon_folder(self):
        got = tts._resolve_runtime(None)
        self.assertEqual(
            os.path.normpath(got), os.path.normpath(ADDON_DIR / ".." / "tts-runtime")
        )

    def test_empty_string_falls_back_to_default(self):
        got = tts._resolve_runtime("")
        self.assertEqual(
            os.path.normpath(got), os.path.normpath(ADDON_DIR / ".." / "tts-runtime")
        )

    def test_relative_value_resolves_against_addon_folder(self):
        got = tts._resolve_runtime("../elsewhere")
        self.assertEqual(
            os.path.normpath(got), os.path.normpath(ADDON_DIR / ".." / "elsewhere")
        )

    def test_absolute_value_is_kept(self):
        abs_value = "C:/ somewhere/with spaces/tts-runtime"
        self.assertEqual(tts._resolve_runtime(abs_value), Path(abs_value))

    def test_runtime_dir_never_raises_without_anki(self):
        # No aqt in the test env -> getConfig is skipped, default applies.
        self.assertTrue(str(tts.runtime_dir()).lower().endswith("tts-runtime"))


class ClientTestBase(unittest.TestCase):
    """Fresh module state + recorded hooks + fake sidecar per test."""

    def setUp(self):
        importlib.reload(tts)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(importlib.reload, tts)  # un-patch for later tests

        self.played, self.interrupted, self.stopped, self.builtin = [], [], [], []
        tts._play_wav = self.played.append
        tts._interrupt_for_new_playback = lambda: self.interrupted.append(True)
        tts._stop_playback = lambda: self.stopped.append(True)
        tts._speak_builtin = lambda text, lang=tts.DEFAULT_LANG: self.builtin.append(text)

        tts._REPLY_TIMEOUT = 0.8
        tts._SPAWN_TIMEOUT = 3.0

        self.runtime = Path(self.tmp.name) / "tts-runtime"
        (self.runtime / "cache").mkdir(parents=True)
        tts.runtime_dir = lambda: self.runtime

        self.fake = Path(self.tmp.name) / "fake_server.py"
        self.fake.write_text(FAKE_SERVER_SRC, encoding="utf-8")
        tts._server_script = lambda: self.fake
        tts._runtime_python = lambda runtime: Path(sys.executable)

        self.addCleanup(tts._shutdown)

        self._old_kill = os.environ.pop("LSA_TTS", None)
        self.addCleanup(self._restore_kill)

    def _restore_kill(self):
        if self._old_kill is not None:
            os.environ["LSA_TTS"] = self._old_kill
        else:
            os.environ.pop("LSA_TTS", None)

    def make_cached(self, text, voice=None, speed=1.0):
        key = tts_server.cache_key(text, voice, speed)
        wav = self.runtime / "cache" / (key + ".wav")
        wav.write_bytes(b"RIFF....WAVE")
        return wav


class ServerCmdTests(unittest.TestCase):
    def test_cmd_carries_config_resolved_dirs(self):
        # The sidecar must receive the runtime's cache/model dirs as args —
        # it cannot derive them from its own location (production config
        # may point anywhere; see design D6).
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp) / "rt"
            old_py = tts._runtime_python
            tts._runtime_python = lambda r: r / "venv" / "Scripts" / "python.exe"
            try:
                cmd = tts._server_cmd(runtime)
            finally:
                tts._runtime_python = old_py
        self.assertTrue(cmd and cmd[0].endswith("python.exe"))
        self.assertEqual(cmd[cmd.index("--cache-dir") + 1], str(runtime / "cache"))
        self.assertEqual(
            cmd[cmd.index("--model-dir") + 1],
            str(runtime / "models" / "kitten-tts-2-mini"),
        )
        self.assertIn("tts_server.py", cmd[2])

    def test_no_venv_means_no_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_py = tts._runtime_python
            tts._runtime_python = lambda r: None
            try:
                cmd = tts._server_cmd(Path(tmp))
            finally:
                tts._runtime_python = old_py
        self.assertEqual(cmd, [])


class CacheFastPathTests(ClientTestBase):
    def test_cache_hit_plays_without_sidecar(self):
        wav = self.make_cached("already warm")
        tts.speak("already warm")
        self.assertEqual(self.played, [str(wav)])
        self.assertEqual(self.builtin, [])
        self.assertIsNone(tts._proc)  # never spawned
        self.assertTrue(self.interrupted)  # new playback interrupted the old

    def test_empty_text_is_ignored(self):
        tts.speak("   ")
        tts.speak("")
        self.assertEqual(self.played, [])
        self.assertEqual(self.builtin, [])
        self.assertEqual(tts._play_q.qsize(), 0)


class FallbackLadderTests(ClientTestBase):
    def test_spawn_failure_falls_back_and_latches(self):
        tts._runtime_python = lambda runtime: None  # no venv -> spawn impossible
        for i in range(1, tts.LATCH_THRESHOLD + 1):
            tts.speak("line %d" % time.monotonic_ns())
            self.assertTrue(wait_until(lambda n=i: len(self.builtin) >= n))
        self.assertTrue(wait_until(lambda: tts._latched))
        self.assertEqual(self.played, [])

        # Latched: the next speak goes straight to the built-in path,
        # without queueing another sidecar attempt (design D9).
        tts.speak("after latch")
        self.assertEqual(self.builtin[-1], "after latch")
        self.assertEqual(tts._play_q.qsize(), 0)

    def test_soft_synth_error_falls_back_without_latching(self):
        tts.speak("FAIL")
        self.assertTrue(wait_until(lambda: self.builtin == ["FAIL"]))
        self.assertFalse(tts._latched)
        self.assertEqual(tts._failures, 0)  # server answered -> healthy

        tts.speak("good line")
        self.assertTrue(wait_until(lambda: self.played == ["C:/fake/good line.wav"]))
        self.assertEqual(self.builtin, ["FAIL"])

    def test_timeout_falls_back_for_that_line(self):
        tts.speak("HANG")  # no reply within _REPLY_TIMEOUT (0.8s)
        self.assertTrue(wait_until(lambda: self.builtin == ["HANG"], timeout=4))
        self.assertEqual(self.played, [])

    def test_kill_switch_uses_builtin_only(self):
        os.environ["LSA_TTS"] = "anki"
        tts.speak("anything at all")
        self.assertEqual(self.builtin, ["anything at all"])
        self.assertEqual(self.played, [])
        self.assertIsNone(tts._proc)


class StaleTokenTests(ClientTestBase):
    def test_newer_speak_supersedes_pending_synthesis(self):
        tts.speak("SLOW")  # 0.4s synth; reply arrives after the next speak
        tts.speak("fast")  # bumps the play token immediately
        self.assertTrue(
            wait_until(lambda: self.played == ["C:/fake/fast.wav"]), self.played
        )
        time.sleep(0.5)  # give the stale SLOW reply every chance to misbehave
        self.assertEqual(self.played, ["C:/fake/fast.wav"])  # SLOW never played
        self.assertEqual(self.builtin, [])

    def test_stop_interrupts_and_invalidates_pending(self):
        wav = self.make_cached("line one")
        tts.speak("line one")
        self.assertEqual(self.played, [str(wav)])

        tts.speak("SLOW")  # pending synth in flight
        tts.stop()
        self.assertTrue(self.stopped)

        time.sleep(0.6)  # let the SLOW reply arrive
        self.assertEqual(self.played, [str(wav)])  # stale reply dropped
        self.assertEqual(self.builtin, [])


class WarmupTests(ClientTestBase):
    def test_warmup_never_plays(self):
        tts.warmup(["warm a", "warm b"])
        self.assertTrue(
            wait_until(lambda: tts._warm_q.qsize() == 0 and tts._play_q.qsize() == 0)
        )
        time.sleep(0.3)
        self.assertEqual(self.played, [])  # never auto-plays (spec)
        self.assertEqual(self.builtin, [])

    def test_stale_epoch_jobs_are_dropped_before_sending(self):
        sent = []
        tts._start_worker_locked = lambda: None  # no worker; drive jobs by hand
        tts._synth = lambda job: sent.append(job["text"]) or {"ok": True}

        tts.warmup(["kept line"])
        job = tts._warm_q.get_nowait()
        tts._process_warm(job)
        self.assertEqual(sent, ["kept line"])

        tts.warmup(["dropped line"])
        stale_job = tts._warm_q.get_nowait()
        tts.bump_warmup_epoch()  # page swapped away before the worker ran
        tts._process_warm(stale_job)
        self.assertEqual(sent, ["kept line"])  # stale epoch never synthesized

    def test_cached_lines_are_not_requeued(self):
        self.make_cached("already warm")
        tts.warmup(["already warm", "needs synth"])
        self.assertEqual(tts._warm_q.qsize(), 1)


class SynthToFileTests(ClientTestBase):
    """synth_to_file: synchronous sidecar synth returning a wav path."""

    def test_success_returns_wav_path(self):
        wav = tts.synth_to_file("hello world")
        self.assertEqual(wav, "C:/fake/hello world.wav")
        self.assertEqual(self.played, [])  # never plays (extract uses it)

    def test_soft_error_returns_none(self):
        self.assertIsNone(tts.synth_to_file("FAIL"))
        self.assertFalse(tts._latched)  # server answered -> healthy

    def test_spawn_failure_returns_none_without_raising(self):
        tts._runtime_python = lambda runtime: None  # no venv -> spawn impossible
        self.assertIsNone(tts.synth_to_file("anything"))

    def test_kill_switch_returns_none_without_spawning(self):
        os.environ["LSA_TTS"] = "anki"
        self.assertIsNone(tts.synth_to_file("anything"))
        self.assertIsNone(tts._proc)

    def test_empty_text_returns_none_without_spawning(self):
        self.assertIsNone(tts.synth_to_file("   "))
        self.assertIsNone(tts._proc)

    def test_timeout_returns_none(self):
        self.assertIsNone(tts.synth_to_file("HANG"))  # no reply within timeout


if __name__ == "__main__":
    unittest.main()
