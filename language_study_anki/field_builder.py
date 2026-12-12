"""Extraction field construction.

Spec: practice-extract → Prefilled note content / Empty-answer refusal.
Port of the reference app's ``anki_field_builder.dart`` (context + <mark> +
hidden timestamp) plus the dual-form additions: a parenthesized answer line
with ``<mark>???</mark>`` on the Front, a marked answer line on the Back, and
Back-field resolution (translation line → empty; Reading's dictionary `Back`
was deliberately removed).
"""

from __future__ import annotations

import html
import time

CONTEXT_LINES = 3


def build_front(
    lines: list[str],
    line_number: int,
    start: int,
    end: int,
    *,
    highlight_replacement: str = "",
    timestamp_ms: int | None = None,
    mark_prefix: str = "",
    mark_suffix: str = "",
    context_source: list[str] | None = None,
    counterpart: tuple[str, int, int] | None = None,
) -> str:
    """Build the Front field for a selection on ``line_number`` (1-based).

    Layout: up to 3 context lines (each ``<br>``-terminated) + the selected
    line with ``[start:end]`` wrapped in ``<mark>`` (or replaced by
    ``highlight_replacement``), optionally decorated with ``mark_prefix`` /
    ``mark_suffix`` inside the mark (speaking's 🎤 cue; empty by default) +
    a hidden timestamp span keeping the field
    content unique (defeats duplicate detection).

    ``context_source`` supplies the context lines above the selected line
    when they come from a different text than the selected line (Writing:
    source-line context above the translation line); ``None`` (default)
    reads the context from ``lines`` itself. Context indices are clamped to
    ``context_source``'s length, so a shorter list yields fewer context
    lines instead of an error.

    ``counterpart=(answer_text, start, end)`` adds the dual-form answer
    line after the marked line and before the timestamp: ``<br>`` + literal
    ``(`` + the answer text with ``[start:end]`` replaced by
    ``<mark>???</mark>`` + ``)`` (spec: practice-extract → Dual form wraps
    the answer line in literal parentheses). ``None`` (default) keeps the
    single-line layout byte-identical to previous versions.
    """
    if not 1 <= line_number <= len(lines):
        raise IndexError(f"line {line_number} out of range ({len(lines)} lines)")
    line = lines[line_number - 1]
    if not 0 <= start <= end <= len(line):
        raise IndexError("selection offsets out of line bounds")

    current = line_number - 1
    context = lines if context_source is None else context_source
    context_start = max(0, current - CONTEXT_LINES)
    parts = [
        html.escape(context[i], quote=False) + "<br>"
        for i in range(context_start, min(current, len(context)))
    ]

    selected = line[start:end] if not highlight_replacement else highlight_replacement
    parts.append(
        html.escape(line[:start], quote=False)
        + "<mark>"
        + mark_prefix
        + html.escape(selected, quote=False)
        + mark_suffix
        + "</mark>"
        + html.escape(line[end:], quote=False)
    )

    if counterpart is not None:
        parts.append(_counterpart_html(counterpart))

    ts = int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms)
    parts.append(f'<span style="display:none">{ts}</span>')
    return "".join(parts)


def _counterpart_html(counterpart: tuple[str, int, int]) -> str:
    """Dual-form answer line: ``<br>(…<mark>???</mark>…)``.

    Validates the span against the answer text the same way the prompt-line
    offsets are validated, so a bad span raises instead of silently
    producing a wrong mask.
    """
    text, start, end = counterpart
    if not 0 <= start <= end <= len(text):
        raise IndexError("counterpart offsets out of line bounds")
    return (
        "<br>("
        + html.escape(text[:start], quote=False)
        + "<mark>???</mark>"
        + html.escape(text[end:], quote=False)
        + ")"
    )


def build_back_marked(line: str, start: int, end: int) -> str:
    """Dual-form Back: the answer line with ``[start:end]`` in ``<mark>``
    (spec: practice-extract → Dual form … ``Back`` = the answer line with
    the stage-2 selection wrapped in ``<mark>``).

    HTML-escapes the line like every other field part; raises IndexError on
    out-of-bounds spans (refusal of an empty answer happens upstream).
    """
    if not 0 <= start <= end <= len(line):
        raise IndexError("selection offsets out of line bounds")
    return (
        html.escape(line[:start], quote=False)
        + "<mark>"
        + html.escape(line[start:end], quote=False)
        + "</mark>"
        + html.escape(line[end:], quote=False)
    )


def format_back(entries) -> str:
    """Format dictionary entries as the Back field (``pos tran`` joined by ``<br>``)."""
    if not entries:
        return ""
    return "<br>".join(f"{e.pos} {e.tran}" for e in entries)


def resolve_back(translation_lines: list[str], line_number: int) -> str:
    """Same-index translation line, HTML-escaped → empty.

    Reading's dictionary `Back` is deliberately gone (spec:
    practice-extract → Prefilled note content); an empty result here means
    the answer line is missing/blank and the extract refuses upstream
    (spec: Empty-answer refusal).
    """
    idx = line_number - 1
    if 0 <= idx < len(translation_lines):
        # Plain text from the parser; escape so it renders safely as HTML.
        return html.escape(translation_lines[idx], quote=False)
    return ""
