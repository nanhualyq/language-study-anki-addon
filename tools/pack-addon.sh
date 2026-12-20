#!/usr/bin/env bash
# Pack the add-on into dist/language_study_anki.ankiaddon — Anki's
# standard installable package (a zip with manifest.json at the root).
#
#   tools/pack-addon.sh            # → dist/language_study_anki.ankiaddon
#
# Install by double-clicking the file (Add-ons → Install from file), also
# the way to share the add-on with others. Anki's installer preserves the
# installed copy's meta.json (your Add-ons → Configure settings, e.g.
# ttsRuntimePath/ttsVoice) and user_files/ across upgrades, and moves the
# old version to the trash — verified against aqt/addons.py install().
#
# Excludes dev/runtime state only: __pycache__/, *.pyc, meta.json.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$REPO/language_study_anki"
OUT_DIR="$REPO/dist"
OUT="$OUT_DIR/language_study_anki.ankiaddon"
PY="${PYTHON:-python}"

[ -f "$SRC/manifest.json" ] || { echo "error: manifest.json not found in $SRC" >&2; exit 1; }
mkdir -p "$OUT_DIR"
rm -f "$OUT"

"$PY" - "$SRC" "$OUT" <<'PY'
import os
import sys
import zipfile

src, out = sys.argv[1], sys.argv[2]
skip_dirs = {"__pycache__"}
count = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for name in sorted(files):
            if name.endswith(".pyc") or name == "meta.json":
                continue
            path = os.path.join(root, name)
            arc = os.path.relpath(path, src).replace(os.sep, "/")
            z.write(path, arc)
            count += 1
    names = z.namelist()
    # Anki's readManifestFile() looks for manifest.json at the zip ROOT.
    assert "manifest.json" in names, "manifest.json must sit at the zip root"
    assert not any(n.endswith("meta.json") for n in names), "meta.json must not be packed"
print(f"packed {count} files")
PY

"$PY" -c "import os, sys; print('size: %.1f MB' % (os.path.getsize(sys.argv[1]) / 1048576))" "$OUT"
echo "wrote $OUT"
echo "install: double-click it (Add-ons → Install from file); Anki keeps your config on upgrade"
