"""Read a Word (.docx) document into addressed passages, using only the standard library.

Headings come from Word's heading styles. Paragraphs Word numbers with a plain decimal list (ONR's "Numberedparagraph"
style) are addressed by the number Word shows ("#para42"); the blocks that follow one ("#para42.1") belong to it;
table rows are "#t<table>.r<row>"; anything else is "#b<k>", its position in the document body. Word documents have
no pages, so every passage has page 0 and n in document order.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from goldthread.core import DocumentEntry, Passage

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HEADING_NAME = re.compile(r"^heading (\d)$", re.IGNORECASE)
_PLAIN_DECIMAL = {"%1.", "%1"}


@dataclass(frozen=True)
class _Style:
    name: str
    based_on: str | None
    num_id: str | None
    ilvl: int | None


def _val(el, path: str) -> str | None:
    node = el.find(path)
    return node.get(W + "val") if node is not None else None


def _read_xml(z: zipfile.ZipFile, name: str):
    try:
        return ET.fromstring(z.read(name))
    except KeyError:
        return None


def _styles(root) -> dict[str, _Style]:
    styles: dict[str, _Style] = {}
    if root is None:
        return styles
    for st in root.iter(W + "style"):
        sid = st.get(W + "styleId")
        if not sid:
            continue
        ilvl = _val(st, f"{W}pPr/{W}numPr/{W}ilvl")
        styles[sid] = _Style(_val(st, f"{W}name") or sid, _val(st, f"{W}basedOn"),
                             _val(st, f"{W}pPr/{W}numPr/{W}numId"), int(ilvl) if ilvl is not None else None)
    return styles


class _Numbering:
    """Word list numbering: counters per abstract list, restarts by startOverride, deeper levels reset."""

    def __init__(self, root):
        self.nums: dict[str, tuple[str, dict[int, int]]] = {}
        self.abstracts: dict[str, dict[int, tuple[int, str, str]]] = {}
        self.counters: dict[str, list[int | None]] = {}
        self.used: set[str] = set()
        if root is None:
            return
        for absn in root.iter(W + "abstractNum"):
            levels = {}
            for lvl in absn.findall(W + "lvl"):
                levels[int(lvl.get(W + "ilvl", "0"))] = (int(_val(lvl, W + "start") or 1),
                                                         _val(lvl, W + "numFmt") or "decimal",
                                                         _val(lvl, W + "lvlText") or "")
            self.abstracts[absn.get(W + "abstractNumId")] = levels
        for num in root.iter(W + "num"):
            overrides = {int(o.get(W + "ilvl", "0")): int(_val(o, W + "startOverride"))
                         for o in num.findall(W + "lvlOverride") if _val(o, W + "startOverride") is not None}
            self.nums[num.get(W + "numId")] = (_val(num, W + "abstractNumId"), overrides)

    def next(self, num_id: str | None, ilvl: int) -> tuple[str, str, str] | None:
        """Advance the list; return (format, level text, rendered number) or None when not numbered."""
        if not num_id or num_id == "0" or num_id not in self.nums:
            return None
        abstract_id, overrides = self.nums[num_id]
        levels = self.abstracts.get(abstract_id, {})
        start, fmt, text = levels.get(ilvl, (1, "decimal", f"%{ilvl + 1}."))
        counters = self.counters.setdefault(abstract_id, [None] * 9)
        restart = num_id not in self.used and ilvl in overrides
        self.used.add(num_id)
        if counters[ilvl] is None or restart:
            counters[ilvl] = overrides[ilvl] if restart else start
        else:
            counters[ilvl] += 1
        for deeper in range(ilvl + 1, 9):
            counters[deeper] = None
        if fmt in ("bullet", "none"):
            return fmt, text, ""

        def level_value(m: re.Match) -> str:
            level = int(m.group(1)) - 1
            value = counters[level] if counters[level] is not None else levels.get(level, (1,))[0]
            return _format(value, levels.get(level, (1, "decimal", ""))[1])

        return fmt, text, re.sub(r"%(\d)", level_value, text)


def _format(value: int, fmt: str) -> str:
    if fmt in ("lowerLetter", "upperLetter"):
        s = ""
        while value > 0:
            value, rem = divmod(value - 1, 26)
            s = chr(97 + rem) + s
        return s.upper() if fmt == "upperLetter" else s
    if fmt in ("lowerRoman", "upperRoman"):
        out, n = "", value
        for arabic, roman in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                              (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            while n >= arabic:
                out, n = out + roman, n - arabic
        return out.upper() if fmt == "upperRoman" else out
    return str(value)


def _text(el) -> str:
    parts: list[str] = []
    for node in el.iter():
        if node.tag == W + "t" and node.text:
            parts.append(node.text)
        elif node.tag == W + "tab":
            parts.append(" ")
        elif node.tag == W + "br":
            parts.append("\n")
    return "".join(parts).strip()


def _body_blocks(container):
    """Paragraphs and tables in order, looking inside content controls (w:sdt), as Word shows them."""
    for child in container:
        if child.tag == W + "sdt":
            content = child.find(W + "sdtContent")
            if content is not None:
                yield from _body_blocks(content)
        elif child.tag in (W + "p", W + "tbl"):
            yield child


def read_docx(path: Path, entry: DocumentEntry, withheld_patterns: Sequence[str] = ()) -> list[Passage]:
    with zipfile.ZipFile(path) as z:
        document = _read_xml(z, "word/document.xml")
        styles = _styles(_read_xml(z, "word/styles.xml"))
        numbering = _Numbering(_read_xml(z, "word/numbering.xml"))
    body = document.find(W + "body") if document is not None else None
    if body is None:
        return []

    def style_chain(sid: str | None):
        seen = 0
        while sid and sid in styles and seen < 6:
            yield styles[sid]
            sid, seen = styles[sid].based_on, seen + 1

    def heading_level(sid: str | None) -> int | None:
        for st in style_chain(sid):
            m = _HEADING_NAME.match(st.name.strip())
            if m:
                return int(m.group(1))
        return None

    def num_props(p, sid: str | None) -> tuple[str | None, int]:
        own_id, own_lvl = _val(p, f"{W}pPr/{W}numPr/{W}numId"), _val(p, f"{W}pPr/{W}numPr/{W}ilvl")
        if own_id is not None:
            return own_id, int(own_lvl or 0)
        for st in style_chain(sid):
            if st.num_id is not None:
                return st.num_id, st.ilvl or 0
        return None, 0

    items: list[list[str]] = []  # [locator, kind, heading, text]
    stack: list[tuple[int, str]] = []
    used: set[str] = set()
    current_para: int | None = None
    sub = tables = 0

    def heading_path() -> str:
        return " > ".join(text for _, text in stack)

    for k, block in enumerate(_body_blocks(body), start=1):
        if block.tag == W + "tbl":
            tables += 1
            for r, row in enumerate(block.findall(W + "tr"), start=1):
                cells = [" ".join(_text(p) for p in tc.iter(W + "p") if _text(p)) for tc in row.findall(W + "tc")]
                if any(cells):
                    items.append([f"t{tables}.r{r}", "table", heading_path(), " | ".join(cells)])
            continue
        sid = _val(block, f"{W}pPr/{W}pStyle")
        text = _text(block)
        if sid and sid.upper().startswith("TOC"):
            continue
        num_id, ilvl = num_props(block, sid)
        carries_break = block.find(f"{W}pPr/{W}sectPr") is not None
        # Word numbers empty list paragraphs too, so count them; but not an empty one that only carries a section break
        number = None if (carries_break and not text) else numbering.next(num_id, ilvl)
        level = heading_level(sid)
        if not text:
            continue
        if level is not None:
            label = f"{number[2]} {text}" if number and number[2] else text
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, label))
            current_para = None
            items.append([f"b{k}", "heading", heading_path(), label])
            continue
        if number and number[0] == "decimal" and ilvl == 0 and number[1] in _PLAIN_DECIMAL:
            locator = f"para{number[2].rstrip('.')}"
            if locator in used:  # a restarted list would repeat a number Word shows elsewhere
                current_para, locator = None, f"b{k}"
            else:
                current_para, sub = int(number[2].rstrip(".")), 0
        elif current_para is not None:
            sub += 1
            locator = f"para{current_para}.{sub}"
        else:
            locator = f"b{k}"
        used.add(locator)
        items.append([locator, "text", heading_path(), text])

    _mark_withheld(items, withheld_patterns)
    return [Passage(f"{entry.doc_id}@{entry.revision}#{loc}", entry.doc_id, entry.revision, 0, n, heading, text, kind)
            for n, (loc, kind, heading, text) in enumerate(items, start=1)]


def _mark_withheld(items: list[list[str]], withheld_patterns: Sequence[str]) -> None:
    """Withheld markers match across the passages between two headings (a Word document has no pages to bound
    them), so an unclosed marker never reaches past the next heading."""
    patterns = [re.compile(p, re.DOTALL) for p in withheld_patterns]
    if not patterns:
        return
    runs: list[list[int]] = [[]]
    for i, item in enumerate(items):
        if item[1] == "heading":
            runs.append([])
        else:
            runs[-1].append(i)
    for run in runs:
        joined, spans = "", []
        for i in run:
            spans.append((i, len(joined), len(joined) + len(items[i][3])))
            joined += items[i][3] + "\n\n"
        for pattern in patterns:
            for m in pattern.finditer(joined):
                for i, start, end in spans:
                    if start < m.end() and m.start() < end:
                        items[i][1] = "withheld"
