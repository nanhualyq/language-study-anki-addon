"""Line-level TTS: KittenTTS sidecar first, Anki built-in engine as fallback
(spec: tts-audio; design D1-D10 of change replace-line-tts-with-kittentts).

The heavy engine runs in a sidecar process (``tts_server.py`` under
``<runtime>/venv``) so the Anki process never loads torch/onnxruntime.
This module owns:

* the sidecar lifecycle (lazy spawn, ready handshake, atexit shutdown),
* a serial worker thread with two queues — play jobs (priority) and
  warm-up jobs (droppable by epoch),
* the play-token stale-result guard: only the newest speak() may play,
  warm-up replies only fill the cache and never play,
* the fallback ladder: sidecar failure -> today's built-in TTSTag path
  (unchanged behavior) -> non-blocking feedback (raised to the caller),
  with a per-session latch after repeated hard failures.

Anki specifics stay lazy (imports inside functions) so the pure logic is
unit-testable without Anki; playback hooks are module functions the tests
monkeypatch. ``LSA_TTS=anki`` is a kill-switch for the built-in path.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import threading
import time
import traceback
from pathlib import Path

DEFAULT_LANG = "en_US"

# Default sidecar runtime location, relative to the add-on folder (the
# runtime sits BESIDE the add-on so deploy/scratch never copy it — see
# design D6). Overridable per install via config.json -> ttsRuntimePath
# (Anki: Add-ons -> Configure); the resolved path is the single source of
# truth, there is no env-var probing.
DEFAULT_TTS_RUNTIME = "../tts-runtime"

KILL_SWITCH_ENV = "LSA_TTS"  # LSA_TTS=anki -> built-in engine only
LATCH_THRESHOLD = 3  # consecutive hard failures disable the sidecar (D9)

_REPLY_TIMEOUT = 60.0  # seconds to wait for one synth reply
_SPAWN_TIMEOUT = 20.0  # seconds to wait for the ready handshake
_CREATE_NO_WINDOW = 0x08000000  # Windows subprocess flag

# --- shared state (guarded by _state_lock; every critical section is short
# so the UI thread can never block on a spawn or a synthesis) --------------
_state_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_stderr_file = None
_pending: dict[int, tuple] = {}  # id -> (Event, result-slot)
_next_id = 0
_failures = 0
_latched = False
_play_token = 0  # newest speak() wins; stale replies are dropped
_epoch = 0  # warm-up generation; stale jobs are dropped at dequeue
_worker: threading.Thread | None = None
_play_q: "queue.Queue" = queue.Queue()
_warm_q: "queue.Queue" = queue.Queue()
_closing = False  # set by _shutdown: no new spawns after teardown begins


# --------------------------------------------------------------------------
# config / paths
# --------------------------------------------------------------------------
def _config() -> dict:
    try:
        from aqt import mw

        if mw is not None:
            cfg = mw.addonManager.getConfig(__name__)
            if isinstance(cfg, dict):
                return cfg
    except Exception:
        pass
    return {}


def _resolve_runtime(path_value: str | None) -> Path:
    """Turn a config value into a runtime dir Path.

    Relative values resolve against the add-on folder; empty/missing falls
    back to the sibling default. Pure so it is unit-testable without Anki.
    """
    if not path_value:
        path_value = DEFAULT_TTS_RUNTIME
    p = Path(path_value).expanduser()
    if not p.is_absolute():
        p = Path(__file__).resolve().parent / p
    return p


def runtime_dir() -> Path:
    """Where the sidecar runtime lives (config.json, else sibling default)."""
    return _resolve_runtime(_config().get("ttsRuntimePath"))


def _voice() -> str | None:
    v = _config().get("ttsVoice")
    if v is None:
        return None
    return str(v).strip() or None


def _cache_dir() -> Path:
    return runtime_dir() / "cache"


def _cached_wav(text: str) -> Path | None:
    from .tts_server import cache_key

    p = _cache_dir() / (cache_key(text, _voice(), 1.0) + ".wav")
    try:
        return p if p.is_file() and p.stat().st_size > 0 else None
    except OSError:
        return None


def _kill_switch() -> bool:
    return os.environ.get(KILL_SWITCH_ENV, "").strip().lower() == "anki"


# --------------------------------------------------------------------------
# playback + built-in fallback hooks (patched by tests)
# --------------------------------------------------------------------------
def _play_wav(path: str) -> None:
    """Play a sidecar-produced wav through Anki's player (design D3)."""
    from aqt.sound import av_player

    try:
        av_player.clear_queue_and_maybe_interrupt()
    except Exception:
        try:
            av_player.stop_and_clear_queue()
        except Exception:
            pass
    av_player.play_file(path)


def _interrupt_for_new_playback() -> None:
    from aqt.sound import av_player

    try:
        av_player.clear_queue_and_maybe_interrupt()
    except Exception:
        try:
            av_player.stop_and_clear_queue()
        except Exception:
            pass


def _stop_playback() -> None:
    from aqt.sound import av_player

    try:
        av_player.stop_and_clear_queue()
    except Exception:
        print("language_study_anki: tts stop failed:\n" + traceback.format_exc())


def _speak_builtin(text: str, lang: str = DEFAULT_LANG) -> None:
    """Today's original path: Anki's built-in engine (SAPI), unchanged."""
    from aqt.sound import av_player
    from aqt.tts import TTSTag

    try:
        tag = TTSTag(text, lang, [], 1.0, [])
    except TypeError:
        tag = TTSTag(text=text, lang=lang)
    _interrupt_for_new_playback()
    av_player.play_tags([tag])


def _run_on_main(fn) -> None:
    """Qt/av_player work must happen on the GUI thread (design D4)."""
    try:
        from aqt import mw

        if mw is not None and getattr(mw, "taskman", None) is not None:
            mw.taskman.run_on_main(fn)
            return
    except Exception:
        pass
    fn()


def _log(msg: str) -> None:
    print("language_study_anki: " + msg)


# --------------------------------------------------------------------------
# sidecar process management
# --------------------------------------------------------------------------
def _runtime_python(runtime: Path) -> Path | None:
    for rel in ("Scripts/python.exe", "bin/python"):
        p = runtime / "venv" / rel
        if p.is_file():
            return p
    return None


def _server_script() -> Path:
    return Path(__file__).resolve().parent / "tts_server.py"


def _server_cmd(runtime: Path) -> list[str]:
    """Sidecar command line carrying the config-resolved runtime paths.

    The server must never guess paths from its own file location: the
    runtime may live anywhere ``config.json → ttsRuntimePath`` points
    (design D6 — the old sibling assumption broke the first production
    deploy once the auto-link was removed).
    """
    py = _runtime_python(runtime)
    if py is None:
        return []
    return [
        str(py),
        "-u",
        str(_server_script()),
        "--cache-dir",
        str(runtime / "cache"),
        "--model-dir",
        str(runtime / "models" / "kitten-tts-2-mini"),
    ]


def _reader_loop(proc: "subprocess.Popen", ready_event: threading.Event, ready_slot: dict) -> None:
    """Drain sidecar stdout; route replies to waiting workers (design D5)."""
    try:
        first = proc.stdout.readline()
        if not first:
            raise EOFError("no handshake")
        try:
            hand = json.loads(first)
            ready_slot["ok"] = bool(hand.get("event") == "ready")
        except Exception:
            ready_slot["ok"] = False
        ready_event.set()
        if not ready_slot["ok"]:
            return
        for raw in proc.stdout:
            raw = raw.strip()
            if not raw:
                continue
            try:
                reply = json.loads(raw)
            except Exception:
                continue
            rid = reply.get("id")
            with _state_lock:
                entry = _pending.pop(rid, None)
            if entry is not None:
                ev, slot = entry
                slot["reply"] = reply
                ev.set()
    except Exception:
        pass
    finally:
        ready_event.set()
        with _state_lock:
            waiting = list(_pending.items())
            _pending.clear()
        for _rid, (ev, slot) in waiting:
            slot["reply"] = {"__dead__": True}
            ev.set()
        _note_server_death(proc)


def _note_server_death(proc: "subprocess.Popen") -> None:
    global _proc, _failures, _latched, _stderr_file
    died = False
    with _state_lock:
        if _proc is proc:
            _proc = None
            died = True
            if _stderr_file is not None:
                try:
                    _stderr_file.close()
                except Exception:
                    pass
                _stderr_file = None
            _failures += 1
            if _failures >= LATCH_THRESHOLD and not _latched:
                _latched = True
                _log(f"TTS sidecar died {_failures}x; falling back to the built-in engine for this session")
    if died:
        _log("TTS sidecar process ended")


def _spawn_locked() -> tuple[bool, threading.Event, dict]:
    """Start the sidecar. Caller holds _state_lock for the bookkeeping only;
    the ready wait happens outside the lock (never block the UI)."""
    global _proc, _stderr_file
    ready_event = threading.Event()
    ready_slot = {"ok": False}
    if _closing:
        return False, ready_event, ready_slot
    runtime = runtime_dir()
    cmd = _server_cmd(runtime)
    if not cmd:
        return False, ready_event, ready_slot
    try:
        runtime.mkdir(parents=True, exist_ok=True)
        _stderr_file = open(runtime / "server.log", "a", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=_stderr_file,
            text=True,
            encoding="utf-8",
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as e:
        _log(f"TTS sidecar spawn failed: {e!r}")
        return False, ready_event, ready_slot
    _proc = proc
    threading.Thread(
        target=_reader_loop, args=(proc, ready_event, ready_slot),
        name="lsa-tts-reader", daemon=True,
    ).start()
    return True, ready_event, ready_slot


def _ensure_running() -> bool:
    """Return True when the sidecar is up (spawn + handshake if needed)."""
    global _proc
    with _state_lock:
        if _closing:
            return False
        proc = _proc
        if proc is not None and proc.poll() is None:
            return True
        started, ready_event, ready_slot = _spawn_locked()
    if not started:
        return False
    if not ready_event.wait(_SPAWN_TIMEOUT) or not ready_slot.get("ok"):
        _log("TTS sidecar handshake failed/timeout")
        with _state_lock:
            p = _proc
            _proc = None
        try:
            if p is not None:
                p.kill()
        except Exception:
            pass
        _note_hard_failure("handshake")
        return False
    return True


def _alloc_id() -> int:
    global _next_id
    with _state_lock:
        _next_id += 1
        return _next_id


def _send_and_wait(req: dict, timeout: float) -> dict | None:
    """Write one request, block for its reply. Worker-thread only (serial)."""
    with _state_lock:
        proc = _proc
    if proc is None or proc.poll() is not None:
        return None
    rid = req.get("id")
    ev = threading.Event()
    slot: dict = {}
    with _state_lock:
        _pending[rid] = (ev, slot)
    try:
        with _state_lock:
            proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            proc.stdin.flush()
    except Exception:
        with _state_lock:
            _pending.pop(rid, None)
        return None
    if not ev.wait(timeout):
        with _state_lock:
            _pending.pop(rid, None)
        return {"__timeout__": True}
    return slot.get("reply")


def _note_hard_failure(reason: str) -> None:
    global _failures, _latched
    with _state_lock:
        _failures += 1
        n = _failures
        if n >= LATCH_THRESHOLD and not _latched:
            _latched = True
            _log(f"TTS sidecar disabled after {n} failures ({reason}); built-in engine only until restart")


def _note_success() -> None:
    global _failures
    with _state_lock:
        _failures = 0


# --------------------------------------------------------------------------
# worker (serial: one synth in flight, play jobs win over warm-up)
# --------------------------------------------------------------------------
def _start_worker_locked() -> None:
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_worker_loop, name="lsa-tts-worker", daemon=True)
        _worker.start()


def _worker_loop() -> None:
    while True:
        job = None
        try:
            job = _play_q.get(timeout=0.05)
        except queue.Empty:
            try:
                job = _warm_q.get(timeout=0.2)
            except queue.Empty:
                continue
        try:
            if job.get("kind") == "play":
                _process_play(job)
            else:
                _process_warm(job)
        except Exception:
            _log("tts worker error:\n" + traceback.format_exc())


def _synth(job: dict) -> dict | None:
    """Ensure sidecar + run one synth; returns reply, timeout or None."""
    with _state_lock:
        if _latched:
            return {"__latched__": True}  # stop touching the sidecar (D9)
    if not _ensure_running():
        return None
    req = {
        "cmd": "synth",
        "id": _alloc_id(),
        "text": job["text"],
        "speed": 1.0,
    }
    voice = _voice()
    if voice:
        req["voice"] = voice
    return _send_and_wait(req, _REPLY_TIMEOUT)


def _process_play(job: dict) -> None:
    with _state_lock:
        if job["token"] != _play_token:
            return  # superseded before we even started
        latched = _latched
    if latched:
        text, lang = job["text"], job.get("lang", DEFAULT_LANG)
        _run_on_main(lambda: _speak_builtin(text, lang))
        return
    reply = _synth(job)
    if reply is not None and reply.get("__latched__"):
        text, lang = job["text"], job.get("lang", DEFAULT_LANG)
        _run_on_main(lambda: _speak_builtin(text, lang))
        return
    hard = reply is None or reply.get("__timeout__") or reply.get("__dead__")
    if hard:
        _note_hard_failure("synth/transport")
        text, lang = job["text"], job.get("lang", DEFAULT_LANG)
        _run_on_main(lambda: _speak_builtin(text, lang))
        return
    if not reply.get("ok"):
        _log(f"TTS synth failed for line: {reply.get('error')!r}")
        text, lang = job["text"], job.get("lang", DEFAULT_LANG)
        _run_on_main(lambda: _speak_builtin(text, lang))
        return
    _note_success()
    wav = reply.get("wav")
    with _state_lock:
        current = job["token"] == _play_token
    if current and wav:
        _run_on_main(lambda: _play_wav(wav))
    # stale token: the wav is cached anyway; just don't play it


def _process_warm(job: dict) -> None:
    with _state_lock:
        if job["epoch"] != _epoch:
            return  # page was left; drop before spending CPU
    reply = _synth(job)
    if reply is not None and reply.get("__latched__"):
        return
    if reply is None or reply.get("__timeout__") or reply.get("__dead__"):
        _note_hard_failure("warmup/transport")
    elif reply.get("ok"):
        _note_success()
    # warm-up NEVER plays (spec: "Warm-up never hijacks playback")


# --------------------------------------------------------------------------
# public API (hub.py / selftest)
# --------------------------------------------------------------------------
def speak(text: str, lang: str = DEFAULT_LANG) -> None:
    """Speak ``text`` asynchronously; a new speak supersedes pending ones."""
    if not text or not text.strip():
        return
    global _play_token
    with _state_lock:
        _play_token += 1
        token = _play_token
        latched = _latched

    _interrupt_for_new_playback()  # new playback stops the current one (spec)

    if _kill_switch() or latched:
        _speak_builtin(text, lang)
        return

    cached = _cached_wav(text)
    if cached is not None:
        # Fast path: warm-up already produced it — no queue wait behind
        # in-flight warm-up jobs (spec: instant first play).
        wav = str(cached)
        _run_on_main(lambda: _play_wav(wav))
        return

    with _state_lock:
        _start_worker_locked()
    _play_q.put({"kind": "play", "text": text, "lang": lang, "token": token})


def warmup(lines) -> None:
    """Pre-synthesize a practice page's uncached lines (design D10).

    Replies only fill the cache; nothing is ever played from here.
    """
    if _kill_switch():
        return
    with _state_lock:
        if _latched:
            return
        epoch = _epoch
        _start_worker_locked()
    for line in lines:
        if not line or not line.strip():
            continue
        if _cached_wav(line) is not None:
            continue
        _warm_q.put({"kind": "warm", "text": line, "epoch": epoch})


def bump_warmup_epoch() -> None:
    """Drop warm-up jobs queued for a page the user has left (design D10)."""
    global _epoch
    with _state_lock:
        _epoch += 1


def synth_to_file(text: str, voice: str | None = None, speed: float = 1.0) -> str | None:
    """Synthesize ``text`` via the sidecar and return the wav path.

    Synchronous: blocks the calling thread until the reply arrives (the
    extract flow calls this from its background lookup thread, design D1 of
    change add-tts-audio-field-to-extract). Returns None on any failure
    (kill-switch, latch, spawn/handshake failure, timeout, synth error) —
    never raises to the caller (spec: synthesis failure does not block
    extraction).
    """
    if not text or not text.strip():
        return None
    if _kill_switch():
        return None
    with _state_lock:
        if _latched:
            return None
    try:
        if not _ensure_running():
            return None
        req = {
            "cmd": "synth",
            "id": _alloc_id(),
            "text": text,
            "speed": float(speed),
        }
        v = voice if voice is not None else _voice()
        if v:
            req["voice"] = v
        reply = _send_and_wait(req, _REPLY_TIMEOUT)
    except Exception:
        _log("synth_to_file error:\n" + traceback.format_exc())
        return None
    if (
        reply is None
        or reply.get("__timeout__")
        or reply.get("__dead__")
        or reply.get("__latched__")
    ):
        _note_hard_failure("synth_to_file/transport")
        return None
    if not reply.get("ok"):
        _log(f"TTS synth_to_file failed: {reply.get('error')!r}")
        return None
    _note_success()
    wav = reply.get("wav")
    return str(wav) if wav else None


def stop() -> None:
    """Interrupt current playback and invalidate any pending reply."""
    global _play_token
    with _state_lock:
        _play_token += 1
    _stop_playback()


def _shutdown() -> None:
    global _proc, _stderr_file, _closing
    with _state_lock:
        _closing = True  # from here on, _spawn_locked refuses to start anything
        proc = _proc
        _proc = None
        errf, _stderr_file = _stderr_file, None
    if proc is not None and proc.poll() is None:
        try:
            proc.stdin.write(json.dumps({"cmd": "shutdown", "id": 0}) + "\n")
            proc.stdin.flush()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                # Reap the killed child so it releases its handles (the
                # redirected server.log stays locked until it is gone).
                proc.wait(timeout=5)
            except Exception:
                pass
    if errf is not None:
        try:
            errf.close()
        except Exception:
            pass


atexit.register(_shutdown)
