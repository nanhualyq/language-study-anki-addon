"""KittenTTS sidecar server — the process that owns all heavy TTS deps.

Standalone entry point: run by the add-on as::

    <runtime>/venv/Scripts/python.exe -u tts_server.py --cache-dir <dir>

It deliberately imports NOTHING from the add-on package (that would drag
aqt in) and keeps module-level imports to the stdlib so ``tests.
test_tts_cache`` can exercise the cache logic without the venv. kittenml /
soundfile are imported lazily inside the first synthesis.

Protocol (design D5): line-delimited JSON on stdin/stdout —
one request per line, one reply per line, plus a single ``{"event":
"ready"}`` handshake after startup. Both streams are reconfigured to
UTF-8 because on Windows piped streams default to the locale codec.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

# Bump when the model/weights change so stale wavs are not reused.
MODEL_REVISION = "kitten-tts-2-mini-int8"

# Oldest-first eviction keeps the cache from growing without bound;
# evicting only costs a re-synthesis (design D7).
CACHE_LIMIT_BYTES = 500 * 1024 * 1024

_model = None  # lazy KittenTTS2Tiny singleton
_model_dir: str | None = None  # set by main() from --model-dir / env / default


def log(msg: str) -> None:
    """Diagnostics to stderr (server.log); stdout stays JSON-protocol only."""
    print(f"tts_server[{os.getpid()}]: {msg}", file=sys.stderr, flush=True)


def cache_key(text: str, voice: str | None, speed: float, revision: str = MODEL_REVISION) -> str:
    """sha256(text|voice|speed|model-revision) — stable across sessions."""
    payload = "|".join(
        [text, voice or "", f"{float(speed):.3f}", revision]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def default_cache_dir() -> Path:
    """Sibling default: <addon>/../tts-runtime/cache (design D6)."""
    return Path(__file__).resolve().parent / ".." / "tts-runtime" / "cache"


def enforce_cache_limit(cache_dir: Path, limit: int = CACHE_LIMIT_BYTES) -> int:
    """Delete oldest wavs until the cache fits `limit`; returns freed bytes."""
    try:
        files = sorted(
            (p for p in Path(cache_dir).glob("*.wav") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
        )
    except OSError:
        return 0
    total = sum(p.stat().st_size for p in files)
    freed = 0
    i = 0
    while total - freed > limit and i < len(files):
        try:
            freed += files[i].stat().st_size
            files[i].unlink()
        except OSError:
            pass
        i += 1
    return freed


def _load_model():
    global _model
    if _model is None:
        from kittenml import KittenTTS2Tiny  # lazy: needs the sidecar venv

        # The client passes the config-resolved runtime's model dir
        # (--model-dir); env and the sibling default are fallbacks only.
        model_dir = (
            _model_dir
            or os.environ.get("LSA_TTS_MODEL_DIR")
            or str(Path(__file__).resolve().parent / ".." / "tts-runtime" / "models" / "kitten-tts-2-mini")
        )
        _model = KittenTTS2Tiny(model_dir)
    return _model


def synth(req: dict, cache_dir: Path) -> dict:
    text = (req.get("text") or "").strip()
    rid = req.get("id")
    if not text:
        return {"id": rid, "ok": False, "error": "empty text"}
    voice = (req.get("voice") or "").strip() or None
    try:
        speed = float(req.get("speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0

    log(f"synth id={rid} text_len={len(text)} voice={voice} speed={speed}")
    dest = Path(cache_dir) / (cache_key(text, voice, speed) + ".wav")
    hit = dest.is_file() and dest.stat().st_size > 0
    if not hit:
        log(f"cache miss -> {dest}")
        t0 = time.monotonic()
        m = _load_model()
        kwargs = {"speed": speed}
        if voice:
            kwargs["voice"] = voice
        log("generating")
        audio = m.generate(text, **kwargs)
        import soundfile as sf  # lazy, same reason as kittenml

        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".wav.part")
        log("writing wav")
        sf.write(str(tmp), audio, m.sample_rate, format="WAV")
        os.replace(tmp, dest)
        enforce_cache_limit(cache_dir)
        log(f"done in {time.monotonic() - t0:.3f}s")
        return {
            "id": rid,
            "ok": True,
            "wav": str(dest),
            "synth_s": round(time.monotonic() - t0, 3),
        }
    log(f"cache hit -> {dest}")
    return {"id": rid, "ok": True, "wav": str(dest), "cached": True}


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    global _model_dir
    parser = argparse.ArgumentParser(description="KittenTTS sidecar (language-study-anki)")
    parser.add_argument("--cache-dir", default=None, help="wav cache directory")
    parser.add_argument("--model-dir", default=None, help="KittenTTS model directory")
    args = parser.parse_args(argv)

    cache_dir = Path(args.cache_dir) if args.cache_dir else default_cache_dir()
    _model_dir = args.model_dir

    # torch._dynamo (pulled in by transformers/BART) calls
    # tempfile.gettempdir() at import time.  Anki-launched sidecar
    # processes sometimes have no usable default temp dir — there
    # gettempdir() itself RAISES FileNotFoundError, so probe inside
    # try/except: prefer the OS temp dir when it works, fall back to a
    # directory inside the runtime otherwise.
    _tmp_ok = False
    _os_temp = None
    try:
        _os_temp = Path(tempfile.gettempdir())
        _tmp_ok = _os_temp.exists() and os.access(_os_temp, os.W_OK)
    except Exception:
        _tmp_ok = False
    if not _tmp_ok:
        tmp_dir = cache_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        os.environ["TEMP"] = str(tmp_dir)
        os.environ["TMP"] = str(tmp_dir)
        log(f"OS temp dir {_os_temp} unusable; using {tmp_dir}")
    else:
        log(f"using OS temp dir {_os_temp}")
    # Windows pipes default to the locale codec; both ends speak UTF-8.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8")

    log(f"start cache_dir={cache_dir} model_dir={_model_dir}")
    emit({"event": "ready", "pid": os.getpid(), "cache_dir": str(cache_dir)})

    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        rid = None
        try:
            req = json.loads(raw)
            if not isinstance(req, dict):
                raise ValueError("request must be an object")
            rid = req.get("id")
            cmd = req.get("cmd")
            if cmd == "ping":
                emit({"id": rid, "ok": True, "pid": os.getpid()})
            elif cmd == "synth":
                emit(synth(req, cache_dir))
            elif cmd == "shutdown":
                emit({"id": rid, "ok": True})
                break
            else:
                emit({"id": rid, "ok": False, "error": f"unknown cmd: {cmd!r}"})
        except SystemExit:
            raise
        except Exception as e:  # one bad line must not kill the sidecar
            log(f"error handling request: {traceback.format_exc()}")
            emit({"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"})
    log("shutdown")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
