"""Protect reStructuredText markup while leaving prose at its original offsets."""

from __future__ import annotations

import csv
import re
import string
from collections.abc import Iterator
from contextlib import suppress
from itertools import accumulate
from typing import NamedTuple
from unicodedata import category, combining, east_asian_width

from ..models import Finding, Span
from .common import gaps, url_and_email_spans

_ENUM = r"(?:[0-9]+|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+|#)"
_MARKER = re.compile(rf"[ \t]*(?:(?:[-+*•‣⁃]|\({_ENUM}\)|{_ENUM}[.)]|\.\.[ \t]+\[[0-9]+\])(?:[ \t]+|$))+")
_EXPLICIT = re.compile(r"\.\.(?:[ \t]|$)")
_DIRECTIVE = re.compile(r"\.\.[ \t]+(?:\|[^|]+\|[ \t]+)?[\w.+:-]+::(?:[ \t]|$)")
_GRID = re.compile(
    r"(?m)^(?P<indent>[ \t]*)(?P<border>\+(?:-+\+)+)[ \t]*\r?\n"
    r"(?:(?P=indent)(?:\|[^\n]*\||\+(?:[=-]+\+)+)[ \t]*\r?\n)+"
    r"(?P=indent)(?P=border)[ \t]*(?:\r?\n|\Z)"
)
_GRID_ROW = re.compile(r"^[ \t]*\|", re.MULTILINE)
_DOCTEST = re.compile(r">>>(?:[ \t]|$)")
_TEXT_DIRECTIVE = re.compile(
    r"[ \t]*\.\.[ \t]+(attention|caution|danger|error|hint|important|note|tip|warning|"
    r"admonition|topic|sidebar|container|compound|epigraph|highlights|pull-quote|"
    r"figure|table|list-table|csv-table|line-block|parsed-literal|rubric)::(?=\s|$)",
    re.I,
)
_TARGET = re.compile(r"(?:\.\.[ \t]+_\S.*?:|__)(?:[ \t]|$)")
_ADORNMENT = re.compile(rf"([{re.escape(string.punctuation)}])\1*")
_PARAGRAPH = re.compile(r"(?:^[ \t]*\S[^\n]*(?:\n|\Z))+", re.MULTILINE)
_ROLE = r":[\w.+-]+(?::[\w.+-]+)*:"
# Simple names allow isolated internal punctuation and one or two trailing underscores.
_REFERENCE = r"\b[^\W_]+(?:[-_.:+][^\W_]+)*__?\b|\[[0-9]+\]_"
_OPEN = re.compile(rf"``(?=\S)|(?:{_ROLE}|_)?`(?=[^\s`])|(?P<reference>{_REFERENCE})")
_PAIRS = {"()", "[]", "{}", "<>", "''", '""', "«»", "»«", "“”", "‘’"}
_LITERAL_END = re.compile(r"(?<!\s)``")
_ROLE_END = re.compile(rf"(?<![\\\s`])(?:\\\\)*`(?:{_ROLE}|__?)?")
_EMPHASIS = re.compile(r"(?<![\w\\*])(\*\*?)(?=\S)([^*]+)(?<![\s\\])\1(?![\w*])")


def _boundary(char: str, *, opening: bool) -> bool:
    """Use the default reStructuredText punctuation boundaries around inline markup."""
    if char.isascii():
        return char.isspace() or char in ("-:/'\"<([{" if opening else "-.,:;!?\\/'\")]}>")
    return char.isspace() or category(char) in {"Ps" if opening else "Pe", "Pi", "Pf", "Pd", "Po"}


def _inline_spans(text: str, start: int, end: int) -> Iterator[Span]:
    pos = start
    exhausted: set[re.Pattern[str]] = set()
    while opener := _OPEN.search(text, pos, end):
        pos = opener.end()
        left = text[opener.start() - 1] if opener.start() > start else ""
        if left and not _boundary(left, opening=True):
            continue
        if opener.lastgroup == "reference":
            if pos == end or _boundary(text[pos], opening=False):
                yield opener.span()
            continue
        if left + text[pos] in _PAIRS:
            continue
        # Backslashes are literal inside double backquotes, but can escape a role's end.
        terminator = _LITERAL_END if opener[0] == "``" else _ROLE_END
        if terminator in exhausted:
            continue
        scan = pos + 1
        while closer := terminator.search(text, scan, end):
            if closer.end() == end or _boundary(text[closer.end()], opening=False):
                pos = closer.end()
                yield opener.start(), pos
                break
            # An embedded delimiter before a letter is still part of the content.
            scan = closer.start() + 1
        else:
            # Do not re-scan the paragraph for further unmatched openers of this kind.
            exhausted.add(terminator)


def _indent(line: str) -> int:
    """Measure indentation in columns without changing source offsets."""
    return len(line[: len(line) - len(line.lstrip(" \t"))].expandtabs())


class _Title(NamedTuple):
    line: int
    span: Span
    overline: bool


def grid_rows(text: str) -> set[int]:
    """Start offsets of fixed-width table rows, for both lint and fix."""
    if "|" not in text:
        return set()
    return {row.start() for grid in _GRID.finditer(text) for row in _GRID_ROW.finditer(text, *grid.span())}


def fits_cell(text: str, finding: Finding) -> bool:
    """Skip an edit that could move a grid line, but allow other edits in the same cell."""
    replacement = finding.replacement
    if replacement is None:
        return True
    original = text[finding.start : finding.end]
    if len(original) != len(replacement) or any(c in original + replacement for c in "|\t\r\n"):
        return False
    return _width(original) == _width(replacement)


def _width(text: str) -> int:
    return sum(2 if east_asian_width(c) in {"W", "F"} else 1 for c in text if not combining(c))


def _title_width(line: str) -> int:
    return _width(line.rstrip().expandtabs())


def _title_underline(text: str, lines: list[str], offsets: list[int], start: int) -> int | None:
    """Recognize a section title only at the start of an unindented block."""
    first = lines[start].rstrip()
    if _EXPLICIT.match(first) or _TARGET.match(first) or _DOCTEST.match(first):
        return None
    overline = _ADORNMENT.fullmatch(first)
    end = start + (2 if overline else 1)
    if end >= len(lines):
        return None
    rule = lines[end].rstrip()
    if not _ADORNMENT.fullmatch(rule) or (overline and first != rule):
        return None
    title = lines[end - 1]
    if not 0 < _title_width(title) <= len(rule):
        return None
    # An apparent underline can itself be part of a wrapped literal or role.
    if "`" in title:
        paragraph = _PARAGRAPH.match(text, offsets[end - 1])
        if paragraph and any(a < offsets[end] < b for a, b in _inline_spans(text, *paragraph.span())):
            return None
    return end


def _block_spans(text: str, lines: list[str]) -> tuple[list[Span], list[Span], list[_Title]]:
    offsets = list(accumulate(map(len, lines), initial=0))
    markers: list[Span] = []
    blocks: list[Span] = []
    titles: list[_Title] = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        start = offsets[i]
        i += 1
        if not line:
            continue
        # A section title can start with what looks like a list marker.
        if not _indent(line) and (underline := _title_underline(text, lines, offsets, i - 1)) is not None:
            span = (offsets[underline - 1], offsets[underline])
            titles.append(_Title(underline - 1, span, underline > i))
            if prefix := _MARKER.match(lines[underline - 1]):
                markers.append((span[0], span[0] + prefix.end()))
            if underline > i:
                blocks.append((start, offsets[i]))
            blocks.append((offsets[underline], offsets[underline + 1]))
            i = underline + 1
            continue
        item = _MARKER.match(line)
        # Continuations align with the content after all nested list markers.
        indent = len(item[0].expandtabs()) if item else _indent(line)
        if item:
            # A marker alone must not split a wrapped inline literal.
            markers.append((start, start + item.end()))
            start += item.end()
            line = line[item.end() :]
        content = line.lstrip()
        if content.startswith("+") and (grid := _GRID.match(text, start)):
            # Only the columns marked by the top border separate cells. A pipe
            # inside an inline literal is ordinary data.
            columns = [len(grid["indent"]) + j for j, c in enumerate(grid["border"]) if c == "+"]
            blocks.append((start, offsets[i]))
            while i < len(lines) and offsets[i] < grid.end():
                row = lines[i].rstrip()
                single_line = row.lstrip().startswith("|") and all(
                    lines[j].lstrip().startswith("+") for j in (i - 1, i + 1)
                )
                if single_line and len(row) == columns[-1] + 1 and all(row[j] == "|" for j in columns):
                    blocks.extend((offsets[i] + j, offsets[i] + j + 1) for j in columns)
                else:
                    # Keep borders, spanning cells and multiline rows verbatim.
                    blocks.append((offsets[i], offsets[i + 1]))
                i += 1
            continue
        if _DOCTEST.match(content):
            # A doctest includes its continuation prompts and expected output.
            while i < len(lines) and lines[i].strip() and _indent(lines[i]) >= indent:
                i += 1
            blocks.append((start, offsets[i]))
            continue
        if _TARGET.match(content):
            # A wrapped target must continue immediately, without a blank line.
            while i < len(lines) and lines[i].strip() and _indent(lines[i]) > indent:
                i += 1
            blocks.append((start, offsets[i]))
            continue
        directive = _DIRECTIVE.match(content)
        if not directive:
            # Same-column lines continue a paragraph, but consecutive explicit
            # blocks (e.g. a comment followed by a directive) need no blank line.
            if not _EXPLICIT.match(content):
                while i < len(lines) and lines[i].strip() and _indent(lines[i]) == indent:
                    i += 1
            line = lines[i - 1].rstrip()
            if not line.endswith("::") or line.endswith("\\::") or i == len(lines) or lines[i].strip():
                continue
            # Leave the introducing paragraph available to the prose rules.
            start = offsets[i - 1] + len(line) - 2

        while i < len(lines) and not lines[i].strip():
            i += 1
        if (
            not directive
            and i < len(lines)
            and _indent(lines[i]) == indent
            and lines[i].lstrip()[0] in string.punctuation
        ):
            # Quoted literal blocks have a common prefix and end at a blank line.
            quote = lines[i].lstrip()[0]
            while i < len(lines) and _indent(lines[i]) == indent and lines[i].lstrip().startswith(quote):
                i += 1
        else:
            # Blank lines can separate parts of the same indented block.
            while i < len(lines) and (not lines[i].strip() or _indent(lines[i]) > indent):
                i += 1
        blocks.append((start, offsets[i]))
    return markers, blocks, titles


def extend_title_rules(original: str, fixed: str) -> str:
    """Keep section boundaries valid before the next pass scans the corrected text."""
    lines = original.splitlines(keepends=True)
    _, _, titles = _block_spans(original, lines)
    if not titles:
        return fixed
    result = fixed.splitlines(keepends=True)
    if len(result) != len(lines):
        # A custom replacement changed line numbers. Do not guess which lines to extend.
        return original
    for title in titles:
        i = title.line
        rule = lines[i + 1].rstrip()
        extra = _title_width(result[i]) - len(rule)
        if extra > 0:
            result[i + 1] = rule[0] * extra + result[i + 1]
            if title.overline:
                result[i - 1] = rule[0] * extra + result[i - 1]
    return "".join(result)


def _name(text: str) -> str:
    return " ".join(text.lower().split())


def _title_name(line: str) -> str:
    """Match the visible title, keeping asterisks inside literals and roles intact."""
    parts = []
    pos = 0
    for start, end in _inline_spans(line, 0, len(line)):
        token = line[start:end]
        if "`" not in token:
            continue
        parts.append(_EMPHASIS.sub(r"\2", line[pos:start]))
        ticks = "``" if token.startswith("``") else "`"
        parts.append(token.partition(ticks)[2].rpartition(ticks)[0])
        pos = end
    parts.append(_EMPHASIS.sub(r"\2", line[pos:]))
    return _name("".join(parts))


def _protect_inline(text: str, code: list[Span]) -> set[str]:
    """Add inline spans to the block spans and return named section references."""
    references: set[str] = set()
    for start, end in gaps(len(text), code):
        # A gap between two protected grid dividers is a cell, even without padding.
        if text[start - 1 : start] == "|" and text[end : end + 1] == "|":
            regions = [(start, end)]
        else:
            regions = [p.span() for p in _PARAGRAPH.finditer(text, start, end)]
        for region in regions:
            for a, b in _inline_spans(text, *region):
                code.append((a, b))
                if text[b - 1] == "_" and text[b - 2] != "_" and text[a] != "[":
                    references.add(_name(text[a : b - 1].strip("`")))
    return references


def _directive_text(text: str, start: int, end: int) -> str:
    """Extract text for link discovery only. The entire directive stays protected."""
    match = _TEXT_DIRECTIVE.match(text, start, end)
    if not match:
        return ""
    # The first paragraph can contain a title or inline body followed by options.
    # A figure URI and container classes are metadata, not titles.
    head, *body = re.split(r"\r?\n[ \t]*\r?\n", text[match.end() : end].lstrip(" \t"), maxsplit=1)
    if match[1].lower() in {"figure", "container"}:
        head = ""
    else:
        head = re.split(r"(?m)^[ \t]*:[\w-]+:(?=[ \t]|\r?$)", head, maxsplit=1)[0]
    if match[1].lower() == "csv-table" and body:
        # Give each local field its own inline boundaries. Never fetch file or URL options.
        with suppress(csv.Error):  # Fall back to the original text if the reader rejects a field.
            body = [cell for row in csv.reader(body[0].splitlines(), skipinitialspace=True) for cell in row]
    return "\n\n".join([head, *body])


def rst_spans(text: str) -> tuple[list[Span], list[Span]]:
    """Return protected spans and verbatim regions, including explicit and default roles."""
    lines = text.splitlines(keepends=True)
    markers, code, titles = _block_spans(text, lines)
    references: set[str] = set()
    if titles:
        # Apply the same exclusions to examples inside text-bearing directives.
        for start, end in code:
            if body := _directive_text(text, start, end):
                _, nested, _ = _block_spans(body, body.splitlines(keepends=True))
                references.update(_protect_inline(body, nested))
    references.update(_protect_inline(text, code))
    # A section can be the implicit target of a named reference in either direction.
    if references:
        code.extend(title.span for title in titles if _title_name(lines[title.line]) in references)
    return url_and_email_spans(text) + markers, code
