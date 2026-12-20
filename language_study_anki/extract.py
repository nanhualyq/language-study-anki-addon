"""Extraction flow: selection → staged/direct commit (spec: practice-extract).

Modes and note forms:

  reading   LSA-ReadWrite  single (whole line): Front = src ctx + <mark>
                           Back = translation line; no lookup.
                           dual (staged): + parenthesized answer line with
                           <mark>???</mark> on Front, Back = answer line
                           with <mark>.
  writing   LSA-ReadWrite  single: Front = src ctx + TRANSLATION<mark>,
                           Back = source line; no lookup.
                           dual:   + parenthesized masked source line,
                           Back = source line with <mark>.
  listening LSA-Listen     Front = src ctx, sel→???   Back = selected
                           Phone = Youdao phonetics (the only lookup left)
  speaking  LSA-Speak      Front = src ctx + <mark>🎤sel🎤</mark>
                           Back = selected            Phone = phonetics

Commit paths (spec: Extraction commit handoff):
  `a`  → direct add: col.add_note(...) + mw.reset() + in-page flash
         (the backend records the undo entry itself — design D7; do NOT
         use mw.checkpoint, it is a dead stub on Anki 26.x)
  `A`  → Anki's Add dialog, prefilled; the note exists only on confirm

Staging (spec: Two-stage counterpart selection): a partial Reading/Writing
selection stages on the first press (stash + page-side reveal/hint); the
counterpart selection commits the dual form; a press with no selection
cancels the stage. An empty answer line refuses the extraction entirely
(spec: Empty-answer refusal). Whole-line selections commit immediately in
the single-line form; Listening/Speaking never stage.

Every extract also carries the article's Title, Url, and Cover (empty when
the article carries no Cover value).

The extract-time progress write is the ONLY progress write path (D8).
"""

from __future__ import annotations

import json
import traceback
from pathlib import Path

from .field_builder import build_back_marked, build_front, resolve_back
from .progress import set_progress_at_least
from .provisioning import MODE_NOTETYPE
from .provisioning_ui import ensure_provisioned

_AUDIO_MODES = ("listening", "speaking")

# Speaking's Front decorates the <mark>ed selection with a mic cue so
# speaking cards are recognizable in the browser and during review
# (spec: practice-extract, "Prefilled note content" / Speaking).
_SPEAKING_MARK_PREFIX = "🎤"
_SPEAKING_MARK_SUFFIX = "🎤"


def _article_value(article, name: str) -> str:
    """Defensive article field read — empty string when the field is absent.

    ``Cover`` is user-maintained on ``LSA-Article`` and does not exist on a
    freshly provisioned collection, so a missing field must yield ``""``
    rather than raise (spec: practice-extract → "Article without a Cover
    value").
    """
    try:
        return article[name] or ""
    except KeyError:
        return ""


def _log(dialog, msg: str) -> None:
    log = getattr(dialog, "extract_log", None)
    if log is None:
        log = dialog.extract_log = []
    log.append(msg)


def _run_js(dialog, script: str) -> None:
    try:
        dialog.web.page().runJavaScript(script)
    except Exception:
        pass  # page feedback must never break an extraction


def _flash(dialog, msg: str, kind: str = "ok", ms: int = 2200) -> None:
    """Transient in-page feedback (spec: Extraction commit handoff /
    Empty-answer refusal): success is green, refusal is red."""
    _run_js(
        dialog,
        "window.lsaFlash && window.lsaFlash("
        + json.dumps(msg)
        + f", {ms}, {json.dumps(kind)})",
    )


def _stage_start(dialog, line_no: int) -> None:
    _run_js(dialog, f"window.lsaStageStart && window.lsaStageStart({line_no})")


def _stage_end(dialog) -> None:
    # Idempotent page-side: clears the flag, rolls back the reveal the stage
    # performed, restores the toolbar hint (spec: Second shortcut press with
    # no selection cancels the stage).
    _run_js(dialog, "window.lsaStageEnd && window.lsaStageEnd()")


def _sel_desc(sel) -> str:
    if not sel:
        return "-"
    return (
        f"line={sel.get('line')} area={sel.get('area') or 'prompt'} "
        f"text={str(sel.get('text'))[:30]!r}"
    )


def _prompt_and_answer(mode: str, lines: list[str], translations: list[str]):
    """(prompt list, answer list) for the mode — mirrors the page's areas.

    The prompt is the line the selection is made on (`.sel-area`): the
    translation in Writing-with-translations, the source otherwise (Reading
    and degenerate Writing). The answer is the counterpart line that becomes
    `Back` (and the masked line on a dual Front).
    """
    if mode == "writing" and translations:
        return translations, lines
    return lines, translations


def run_extract(dialog, via_dialog: bool = False) -> None:
    """`a` (direct) / Shift+`A` (Add dialog) shortcut handler.

    Entry for both commit paths; the stage state machine decides between
    staging, cancelling, refusing, and committing (spec: practice-extract →
    Keyboard shortcut triggers extraction / Two-stage counterpart selection).
    """
    sel = dialog.selection
    stage = getattr(dialog, "stage", None)
    if stage is None and not sel:
        _log(dialog, "noop:no-selection")
        return
    # `start:line=N` stays stable for the in-Anki self-test's subset
    # assertions; via/area/stage are new diagnostic fields.
    _log(
        dialog,
        f"start:line={sel.get('line') if sel else '-'} "
        f"via={'dialog' if via_dialog else 'direct'} "
        f"area={(sel.get('area') or 'prompt') if sel else '-'} "
        f"stage={stage.get('line') if stage else '-'} "
        f"text={str(sel.get('text'))[:30] if sel else ''!r}",
    )
    try:
        _route(dialog, sel, stage, via_dialog)
    except Exception:
        _log(dialog, "ERR:_route " + traceback.format_exc())
        print("language_study_anki: extract failed:\n" + traceback.format_exc())


def _route(dialog, sel: dict | None, stage: dict | None, via_dialog: bool) -> None:
    mode = dialog.mode
    lines = dialog._lines
    translations = dialog._translations

    if stage is not None:
        step = _stage_step(dialog, sel, stage, via_dialog)
        if step == "handled":
            return
        # "dropped": another line's selection discarded the stage — the
        # press now behaves as a fresh stage-0 with this selection.
        stage = None

    if not sel:
        _log(dialog, "noop:no-selection")
        return
    if (sel.get("area") or "prompt") == "counterpart":
        # Stage-0 counterpart-only selection: nothing to pair with (the old
        # whole-line misread of this case is gone — spec: Selection capture).
        _log(dialog, "noop:counterpart-unstaged")
        return

    line_no = int(sel["line"])
    start = int(sel["start"])
    end = int(sel["end"])

    if mode in _AUDIO_MODES:
        # Notes unchanged; never stage; Back is the selection itself, so the
        # empty-answer refusal does not apply (spec: Empty-answer refusal).
        _start_audio_extract(dialog, sel, via_dialog)
        return

    # Reading/Writing: no Youdao lookup at extract time (spec: Dictionary
    # lookup failure tolerance → Reading extraction performs no lookup).
    _log(dialog, f"lookup:skipped({mode})")

    prompt_list, answer_list = _prompt_and_answer(mode, lines, translations)
    if not 1 <= line_no <= len(prompt_list):
        raise ValueError(f"prompt line {line_no} out of range")
    prompt_line = prompt_list[line_no - 1]
    answer = answer_list[line_no - 1] if line_no <= len(answer_list) else ""

    if not answer.strip():
        _refuse(dialog)
        return

    if start == 0 and end == len(prompt_line):
        # spec: Whole-line selection extracts — immediate single-line form.
        _commit_line_single(dialog, sel, via_dialog)
        return

    # spec: Partial selection stages instead of committing.
    dialog.stage = {"line": line_no, "sel": sel}
    _log(dialog, "stage:1")
    _stage_start(dialog, line_no)


def _stage_step(dialog, sel, stage: dict, via_dialog: bool) -> str:
    """One press while staged (design D4). Returns 'handled' or 'dropped'."""
    if not sel:
        # spec: Second shortcut press with no selection cancels the stage.
        _cancel_stage(dialog)
        return "handled"
    if int(sel["line"]) != stage["line"]:
        # spec: Selection on another line discards the stage; fall through
        # and treat this selection as a fresh stage-0.
        _cancel_stage(dialog)
        return "dropped"
    if (sel.get("area") or "prompt") == "prompt":
        # spec: Re-selecting the prompt line replaces the staged selection.
        dialog.stage = dict(stage, sel=sel)
        _log(dialog, "stage:replace")
        return "handled"
    # spec: Counterpart selection commits the dual form.
    _commit_dual(dialog, stage, sel, via_dialog)
    return "handled"


def _cancel_stage(dialog) -> None:
    dialog.stage = None
    _log(dialog, "stage:cancel")
    _stage_end(dialog)


def _refuse(dialog) -> None:
    # spec: Empty-answer refusal — nothing constructed, no dialog, no
    # progress, transient in-page message.
    dialog.stage = None
    _log(dialog, "refuse:empty-answer")
    _stage_end(dialog)
    _flash(dialog, "No counterpart line", kind="warn", ms=2600)


def _commit_line_single(dialog, sel: dict, via_dialog: bool) -> None:
    """Single-line form for Reading/Writing whole-line selections."""
    mode = dialog.mode
    lines = dialog._lines
    translations = dialog._translations
    line_no = int(sel["line"])
    start = int(sel["start"])
    end = int(sel["end"])

    if mode == "writing":
        front = build_front(
            translations, line_no, start, end, context_source=lines
        )
        back = lines[line_no - 1] if 1 <= line_no <= len(lines) else ""
        kinds = "front:translation back:source-line highlight:mark"
    else:
        front = build_front(lines, line_no, start, end)
        back = resolve_back(translations, line_no)
        kinds = "front:source highlight:mark back:translation-line"
    _log(dialog, f"fields {kinds}")
    _finish(dialog, front, back, "", via_dialog, line_no)


def _commit_dual(dialog, stage: dict, sel: dict, via_dialog: bool) -> None:
    """Dual form: staged prompt span + counterpart span (spec: Prefilled
    note content → Dual form)."""
    mode = dialog.mode
    lines = dialog._lines
    translations = dialog._translations
    line_no = int(stage["line"])
    p_sel = stage["sel"]
    p_start, p_end = int(p_sel["start"]), int(p_sel["end"])
    c_start, c_end = int(sel["start"]), int(sel["end"])

    _prompt_list, answer_list = _prompt_and_answer(mode, lines, translations)
    answer = answer_list[line_no - 1] if line_no <= len(answer_list) else ""
    if not answer.strip():
        # The answer line vanished between staging and committing.
        _refuse(dialog)
        return

    counterpart = (answer, c_start, c_end)
    if mode == "writing":
        front = build_front(
            translations,
            line_no,
            p_start,
            p_end,
            context_source=lines,
            counterpart=counterpart,
        )
    else:
        front = build_front(
            lines, line_no, p_start, p_end, counterpart=counterpart
        )
    back = build_back_marked(answer, c_start, c_end)
    _log(dialog, f"fields front:dual back:marked lookup:skipped({mode})")

    # The stage is over before the commit: page visuals (flag, hint, the
    # reveal the stage performed) return to pre-stage state.
    dialog.stage = None
    _stage_end(dialog)
    _finish(dialog, front, back, "", via_dialog, line_no)


def _start_audio_extract(dialog, sel: dict, via_dialog: bool) -> None:
    """Listening/Speaking: phonetics lookup in the background; the note
    itself needs no lookup (the only Youdao use left — spec: Dictionary
    lookup failure tolerance)."""
    from aqt import mw

    _log(dialog, f"lookup:start {_sel_desc(sel)}")
    mw.taskman.run_in_background(
        lambda: _lookup(sel["text"]),
        lambda result: _on_audio_entries(dialog, sel, result, via_dialog),
    )


def _lookup(text: str):
    from . import youdao

    try:
        return youdao.lookup(text)
    except Exception:
        return youdao.LookupResult((), ())  # never interrupt extraction


def _on_audio_entries(dialog, sel: dict, result_or_future, via_dialog: bool) -> None:
    try:
        from . import youdao

        result = result_or_future
        if hasattr(result, "result"):
            result = result.result()
        if not isinstance(result, youdao.LookupResult):
            result = youdao.LookupResult((), ())
        reason = getattr(youdao, "last_error", "")
        _log(
            dialog,
            f"lookup:{len(result.entries)} entries phon:{len(result.phonetics)}"
            + (f" err:{reason}" if reason else ""),
        )

        mode = dialog.mode
        line_no = int(sel["line"])
        start = int(sel["start"])
        end = int(sel["end"])
        highlight = "???" if mode == "listening" else ""
        mic = mode == "speaking"
        front = build_front(
            dialog._lines,
            line_no,
            start,
            end,
            highlight_replacement=highlight,
            mark_prefix=_SPEAKING_MARK_PREFIX if mic else "",
            mark_suffix=_SPEAKING_MARK_SUFFIX if mic else "",
        )
        back = sel["text"]
        phone = youdao.format_phonetics(result.phonetics)
        kinds = (
            "front:source highlight:"
            + ("???" if mode == "listening" else "mark")
            + (" mark:mic" if mic else "")
            + " back:selection"
        )
        _log(dialog, f"fields {kinds} phone:{len(phone)}")
        _schedule_audio_synth(dialog, front, back, phone, via_dialog, line_no)
    except Exception:
        _log(dialog, "ERR:finalize " + traceback.format_exc())
        print("language_study_anki: extract finalize failed:\n" + traceback.format_exc())


def _audio_media_name(text: str) -> str:
    """Deterministic media filename for a synthesized line (design D2):
    sha256(text | voice | speed | model-revision) + '.wav'."""
    from . import tts
    from .tts_server import cache_key

    return cache_key(text, tts._voice(), 1.0) + ".wav"


def _media_has_audio(col, name: str) -> bool:
    try:
        return (Path(col.media.dir()) / name).is_file()
    except Exception:
        return False


def _schedule_audio_synth(dialog, front, back, phone, via_dialog, line_no) -> None:
    """Audio modes: bake a persistent wav of Back into collection.media.

    Spec: Extract carries synthesized audio for audio modes. A wav already
    in collection.media is reused without synthesis (dedup, design D2).
    The sidecar call runs on a background thread so the UI stays responsive;
    the commit happens only after it returns — synchronous from the user's
    point of view (design D1). Any failure leaves Audio empty and never
    blocks the extraction.
    """
    from aqt import mw

    col = mw.col
    name = _audio_media_name(back)
    if _media_has_audio(col, name):
        _log(dialog, "audio:media-hit")
        _finish(dialog, front, back, phone, via_dialog, line_no,
                audio=f"[sound:{name}]")
        return

    def synth():
        try:
            from . import tts

            return tts.synth_to_file(back)
        except Exception:
            return None

    mw.taskman.run_in_background(
        synth,
        lambda result: _on_audio_synth(
            dialog, front, back, phone, via_dialog, line_no, result
        ),
    )


def _media_audio_from_wav(col, back: str, wav: str) -> str:
    """Copy a sidecar-produced wav into collection.media -> '[sound:name]'.

    The media filename is always the content hash from ``_audio_media_name``
    (design D2), not the sidecar cache file's basename; a media file of that
    name is reused (dedup). Returns '' on failure — never raises.
    """
    try:
        name = _audio_media_name(back)
        if not _media_has_audio(col, name):
            data = Path(str(wav)).read_bytes()
            added = col.media.write_data(name, data)
            if added:
                name = added
        if _media_has_audio(col, name):
            return f"[sound:{name}]"
    except Exception:
        print("language_study_anki: audio media copy failed:\n" + traceback.format_exc())
    return ""


def _on_audio_synth(dialog, front, back, phone, via_dialog, line_no, result_or_future) -> None:
    """Main thread: copy the sidecar wav into collection.media, then commit."""
    try:
        audio = ""
        try:
            wav = result_or_future
            if hasattr(wav, "result"):
                wav = wav.result()
            if wav:
                from aqt import mw

                audio = _media_audio_from_wav(mw.col, back, str(wav))
        except Exception:
            _log(dialog, "ERR:audio-media " + traceback.format_exc())
            audio = ""
        _log(dialog, f"audio:{'ok' if audio else 'none'}")
        _finish(dialog, front, back, phone, via_dialog, line_no, audio=audio)
    except Exception:
        _log(dialog, "ERR:finalize " + traceback.format_exc())
        print("language_study_anki: extract finalize failed:\n" + traceback.format_exc())


def _finish(dialog, front: str, back: str, phone: str, via_dialog: bool, line_no: int,
            audio: str = "") -> None:
    """Provision → build the note → commit (direct or dialog) → progress."""
    from aqt import mw

    col = mw.col
    article = dialog._article
    mode = dialog.mode

    prov = ensure_provisioned(
        col,
        dialog,
        scope="extract",
        context=(
            "Extraction needs the following missing items before it can "
            "continue:"
        ),
    )
    if prov is None:
        # Spec: declining cancels the extraction — no note, no dialog.
        _log(dialog, "provision:declined")
        from aqt.qt import QMessageBox

        QMessageBox.information(
            dialog,
            "Language Study",
            "Extraction cancelled: the required note types and deck were "
            "not created.",
        )
        return
    model = prov["extract_notetypes"][MODE_NOTETYPE[mode]]
    note = col.new_note(model)
    _log(dialog, f"note_type:{note.note_type()['name']}")

    field_values = [
        ("Front", front),
        ("Back", back),
        ("Title", article["Title"]),
        ("Url", article["Url"] or ""),
        ("Cover", _article_value(article, "Cover")),
    ]
    if mode in _AUDIO_MODES:
        field_values.append(("Phone", phone))
        if audio:
            field_values.append(("Audio", audio))
    # Set only fields that exist (adopted foreign types may still lack one —
    # provisioning repairs them, this is the belt-and-braces layer).
    for fname, value in field_values:
        try:
            note[fname] = value
        except KeyError:
            _log(dialog, f"WARN:field-missing:{fname}")

    if via_dialog:
        from aqt import dialogs

        add_dlg = dialogs.open("AddCards", mw)
        try:
            add_dlg.set_note(note, deck_id=prov["extract_deck_id"])
        except TypeError:
            add_dlg.set_note(note, prov["extract_deck_id"])
        _log(dialog, "add:dialog")
    else:
        # Direct add (spec: Extraction commit handoff). The backend records
        # the undo entry itself on Anki 26.x (design D7 — spike result);
        # mw.checkpoint is a dead stub there and must not be used.
        col.add_note(note, prov["extract_deck_id"])
        mw.reset()
        _log(dialog, "add:direct")
        _flash(dialog, f"Added · line {line_no}", kind="ok")

    # Progress: extract-time write — the only write path (D8 / spec).
    set_progress_at_least(article, mode, line_no)
    _log(dialog, f"progress:{mode}>={line_no}")
    # Reflect the new progress immediately in the open practice dialog.
    _run_js(dialog, f"window.markLearnedUpTo && window.markLearnedUpTo({line_no})")
