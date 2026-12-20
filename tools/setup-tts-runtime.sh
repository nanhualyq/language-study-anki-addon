#!/usr/bin/env bash
# Build <repo>/tts-runtime — the KittenTTS sidecar runtime (spec: tts-audio,
# design D6/D8). Everything here is re-downloadable and git-ignored; this
# script is the only way it is created, and running it twice is a no-op
# (missing pieces are repaired, existing ones are kept).
#
# Usage: tools/setup-tts-runtime.sh
#
# Needs: a system Python >= 3.10 on PATH and network access (setup only —
# the add-on itself never touches the network). Produces:
#
#   tts-runtime/venv/                    sidecar interpreter + deps (~1.3 GB)
#   tts-runtime/models/kitten-tts-2-mini/  weights, HF-repo layout (~91 MB)
#   tts-runtime/cache/                   synthesized wavs (created on demand)
#
# Ends with a smoke synthesis INSIDE the venv — that is the success gate.
set -euo pipefail

echo "setup-tts-runtime: building the KittenTTS sidecar runtime"

# --- proxy -----------------------------------------------------------------
# Honor an explicit proxy env; otherwise adopt the Windows system proxy
# (user setting), so pip / spacy download / urllib all share one route.
# Note: query the whole key — `reg query /v X` gets its slash arg mangled by
# MSYS path conversion, and a bare reg failure must not kill us (set -e).
if [ -z "${HTTPS_PROXY:-}${https_proxy:-}${HTTP_PROXY:-}${http_proxy:-}" ]; then
  if command -v reg >/dev/null 2>&1; then
    _isv=$(reg query 'HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings' 2>/dev/null || true)
    _en=$(printf '%s\n' "$_isv" | awk '/ProxyEnable/{print $NF}')
    _sv=$(printf '%s\n' "$_isv" | awk '/ProxyServer/{ $1=""; $2=""; sub(/^ +/, ""); print }')
    if [ "$_en" = "0x1" ] && [ -n "$_sv" ]; then
      # ProxyServer is either "host:port" or "http=...;https=...;socks=..."
      _first=${_sv%%;*}
      _hostport=${_first#*=}
      case "$_hostport" in
        *:*) export HTTPS_PROXY="http://$_hostport" HTTP_PROXY="http://$_hostport"
             echo "proxy : using system proxy $_hostport (unset HTTPS_PROXY to override)" ;;
      esac
    fi
  fi
fi

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="$REPO/tts-runtime"
VENV="$RUNTIME/venv"
MODEL="$RUNTIME/models/kitten-tts-2-mini"

# --- interpreter -----------------------------------------------------------
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for cand in python3 python py; do
    if command -v "$cand" >/dev/null 2>&1; then PY="$cand"; break; fi
  done
fi
[ -n "$PY" ] || { echo "error: no system Python on PATH (need >= 3.10)" >&2; exit 1; }
"$PY" - <<'PY' || { echo "error: need Python >= 3.10, found: $($PY --version)" >&2; exit 1; }
import sys
sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
echo "python : $("$PY" --version) ($PY)"
echo "runtime: $RUNTIME"

# --- venv ------------------------------------------------------------------
if [ ! -x "$VENV/Scripts/python" ] && [ ! -x "$VENV/bin/python" ]; then
  echo "--- creating venv"
  "$PY" -m venv "$VENV"
fi
VPY="$VENV/Scripts/python"
[ -x "$VPY" ] || VPY="$VENV/bin/python"

# --- dependencies (spike-proven set; see change replace-line-tts-with-kittentts) ---
# Each step is bounded: a pip that hangs *after* "Successfully installed"
# (observed once on this machine) must not wedge the whole setup.
# Also: pip writes its scratch dirs (pip-install-*, pip-ephem-wheel-cache-*)
# into the CWD — run from the runtime dir so a killed pip can only ever
# leak into the ignored tree, never the repo root.
cd "$RUNTIME"
echo "--- installing dependencies (kittenml --no-deps + ONNX English path)"
timeout 900 "$VPY" -m pip install --quiet --disable-pip-version-check kittenml --no-deps
timeout 900 "$VPY" -m pip install --quiet --disable-pip-version-check \
  numpy onnxruntime soundfile misaki num2words spacy huggingface_hub transformers
timeout 900 "$VPY" -m pip install --quiet --disable-pip-version-check \
  torch --index-url https://download.pytorch.org/whl/cpu
if ! "$VPY" -c "import en_core_web_sm" >/dev/null 2>&1; then
  timeout 600 "$VPY" -m spacy download en_core_web_sm
fi

# --- model weights (HF repo layout, downloaded once) ------------------------
echo "--- model weights"
LSA_RUNTIME="$RUNTIME" "$VPY" - <<'PY'
import os, sys, urllib.request, time, shutil
model_dir = os.path.join(os.environ["LSA_RUNTIME"], "models", "kitten-tts-2-mini")
base = "https://huggingface.co/KittenML/kitten-tts-2-mini/resolve/main/"
files = [
    "config.json", "vocab.json", "kitten_tts_2_mini.onnx", "voices_en.npz",
    "g2p/cmu_misaki_us.json",
    "g2p/g2p_bart_en_us/config.json",
    "g2p/g2p_bart_en_us/generation_config.json",
    "g2p/g2p_bart_en_us/model.safetensors",
]
t0 = time.time()
for rel in files:
    dest = os.path.join(model_dir, *rel.split("/"))
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        continue
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(base + rel, headers={"User-Agent": "lsa-tts-runtime-setup"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            os.replace(tmp, dest)
            print(f"  got {rel} ({os.path.getsize(dest)//1024} KB)")
            break
        except Exception as e:
            print(f"  retry {attempt}/5 {rel}: {e}")
            time.sleep(2 * attempt)
    else:
        sys.exit(f"FAILED to download {rel} (network?) — re-run this script")
print(f"  model ready in {time.time()-t0:.0f}s -> {model_dir}")
PY

# --- smoke synthesis (the success gate) -------------------------------------
echo "--- smoke synthesis"
LSA_RUNTIME="$RUNTIME" "$VPY" - <<'PY'
import os, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
model_dir = os.path.join(os.environ["LSA_RUNTIME"], "models", "kitten-tts-2-mini")
t0 = time.time()
from kittenml import KittenTTS2Tiny
m = KittenTTS2Tiny(model_dir)
t1 = time.time()
audio = m.generate("The sidecar runtime is ready.")
t2 = time.time()
print(f"  load {t1-t0:.2f}s, synth {t2-t1:.2f}s, {len(audio)/m.sample_rate:.1f}s audio @ {m.sample_rate} Hz")
print("  voices (en):", ", ".join(m.available_voices.get("en", [])))
print("SMOKE OK")
PY

echo "done: $RUNTIME"
