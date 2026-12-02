"""Read a PDF into addressed passages."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Sequence

import pdfplumber

from goldthread.core import DocumentEntry, Passage, TableLabelRule

HEADING_RE = re.compile(r"^(\d{1,3}(?:\.\d+)*)\.?\s+(\S)")  # a 4-digit number is a year, not a section
MAX_HEADING_CHARS = 100
GAP_FACTOR = 0.6  # a gap larger than this many median line heights starts a new block
SCANNED_MAX_CHARS = 200  # a page this short that is mostly image is treated as scanned
SCANNED_MIN_IMAGE_SHARE = 0.5
BAND_SHARE = 0.07  # running headers and footers sit within 7% of the page's longer side from its top or bottom
RUNNING_MIN_PAGES = 3  # a band line repeated on this many pages is a running header or footer
HEADER_BLOCK_SHARE = 0.15  # a header or footer block joined to a band line ends within this share of the longer side


def address_of(doc_id: str, revision: str, page: int, n: int) -> str:
    return f"{doc_id}@{revision}#p{page}.{n}"


def running_line_key(text: str) -> str:
    """Digits masked and short parenthesised designators removed, so "page 31" and "50.34(b)(2)" vary freely."""
    masked = re.sub(r"\d+", "#", text.lower())
    masked = re.sub(r"\((?:[a-z]{1,4}|#)\)", "", masked)
    return " ".join(masked.split())


def _edge_lines(lines: list["_Line"], page) -> list["_Line"]:
    """Lines that may be running headers or footers: those in the band at the top or bottom of the page, and the
    lines joined to them with no block gap (a header several lines deep, as in X-energy's reports), down to
    HEADER_BLOCK_SHARE. Margins are set in absolute terms, so both depths are shares of the longer side: the same on
    a portrait page and on a landscape one (RG 1.232's table pages)."""
    if not lines:
        return []
    longer = max(page.width, page.height)
    band, depth = BAND_SHARE * longer, HEADER_BLOCK_SHARE * longer
    gap = GAP_FACTOR * median(ln.bottom - ln.top for ln in lines)
    ordered = sorted(lines, key=lambda ln: ln.top)
    chosen: set[int] = set()

    def walk(indexes, in_band, joined) -> None:
        prev = None
        for i in indexes:
            if not (in_band(ordered[i]) or (prev is not None and joined(prev, ordered[i]))):
                return
            chosen.add(i)
            prev = ordered[i]

    walk(range(len(ordered)), lambda ln: ln.top < band,
         lambda prev, ln: ln.top - prev.bottom <= gap and ln.bottom <= depth)
    walk(reversed(range(len(ordered))), lambda ln: ln.bottom > page.height - band,
         lambda prev, ln: prev.top - ln.bottom <= gap and ln.top >= page.height - depth)
    return [ordered[i] for i in sorted(chosen)]


def _running_keys(pdf) -> set[str]:
    """Keys of edge lines that repeat on at least RUNNING_MIN_PAGES pages: running headers and footers."""
    pages_with: dict[str, int] = {}
    for page in pdf.pages:
        keys = {running_line_key(ln.text) for ln in _edge_lines(_lines(page), page)}
        for key in keys - {""}:
            pages_with[key] = pages_with.get(key, 0) + 1
    return {key for key, n in pages_with.items() if n >= RUNNING_MIN_PAGES}


CFR_SECTION_RE = re.compile(r"^§\s*(\d+\.\d+[a-z]?)\s")
CFR_DESIGNATORS_RE = re.compile(r"^((?:\([A-Za-z0-9]{1,5}\))+)(?:\s|$)")
_ROMAN_RE = re.compile(r"^(?=[ivxlc]+$)c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$")


def _next_letter(letter: str | None) -> str | None:
    """The letter after this one in the CFR's sequence a … z, aa, bb … zz; None for anything else."""
    if not letter or not (letter.isalpha() and letter.islower()) or len(set(letter)) != 1:
        return None
    if letter[0] == "z":
        return "a" * (len(letter) + 1)
    return chr(ord(letter[0]) + 1) * len(letter)


def cfr_level(token: str, current_letter: str | None) -> int:
    """Level of a CFR paragraph designator: (a) 1, (1) 2, (i) 3, (A) 4.

    A token that is also a roman numeral (i, v, x, cc, ii …) is a letter when it is the next letter after the
    current one (the letters run a … z, then aa, bb …), or, for a single letter, when there is no current letter
    yet; otherwise it is a roman numeral.
    """
    if token.isdigit():
        return 2
    if token.isupper():
        return 4
    if _ROMAN_RE.match(token):
        if (current_letter is None and len(token) == 1) or token == _next_letter(current_letter):
            return 1
        return 3
    return 1


def _cells(row) -> list[str]:
    return [(cell or "").strip() for cell in row]


def _row_text(rows) -> str:
    return "\n".join(" | ".join(_cells(row)) for row in rows)


def table_groups(rows, rules: Sequence[TableLabelRule], carry: dict[int, str]) -> list[tuple[str | None, list]]:
    """Split a table into (label, rows) groups. Rows numbered only by a bare first cell under a matching header get
    a label such as "MHTGR-DC 16"; rows with an empty first cell continue the labelled row above them, including the
    last labelled row of the previous page (kept in `carry` per rule)."""
    for index, rule in enumerate(rules):
        for h, row in enumerate(rows[:3]):
            cells = _cells(row)
            if len(cells) < 2 or cells[0].lower() != rule.first_header.strip().lower():
                continue
            match = re.match(rule.label_from, " ".join(cells[1].split()))
            if not match:
                continue
            set_name = match.group(1)
            groups: list[tuple[str | None, list]] = [(None, list(rows[:h + 1]))]
            current: tuple[str, list] | None = None
            for body in rows[h + 1:]:
                first = _cells(body)[0] if body else ""
                if re.fullmatch(r"\d+", first):
                    if current:
                        groups.append(current)
                    current = (f"{set_name} {first}", [body])
                elif not first and (current or carry.get(index)):
                    current = current or (carry[index], [])
                    current[1].append(body)
                else:
                    if current:
                        groups.append(current)
                        current = None
                    groups.append((None, [body]))
            if current:
                groups.append(current)
            labelled = [label for label, _ in groups if label]
            if labelled:
                carry[index] = labelled[-1]
            return groups
    return [(None, list(rows))]


def heading_depth(line: str) -> int | None:
    """Depth of a line that looks like a numbered heading, or None.

    The word after the number must start with a capital letter, and the line must not end like a sentence or a
    clause, so continuation lines ("1600 degrees C ...") and footers ("3 of 20") are not headings.
    """
    s = line.strip()
    match = HEADING_RE.match(s)
    if not match or len(s) > MAX_HEADING_CHARS or s[-1] in ".,;:" or not match.group(2).isupper():
        return None
    return len(match.group(1).split("."))


@dataclass
class _Line:
    top: float
    bottom: float
    text: str
    size: float
    bold: bool


def _lines(page) -> list[_Line]:
    out = []
    for ln in page.extract_text_lines(return_chars=True):
        chars = ln.get("chars") or []
        sizes = [c.get("size", 0) for c in chars] or [0]
        bold = sum("bold" in str(c.get("fontname", "")).lower() for c in chars) > len(chars) / 2 if chars else False
        out.append(_Line(ln["top"], ln["bottom"], ln["text"], median(sizes), bold))
    return out


def _is_scanned(page) -> bool:
    if len(page.chars) >= SCANNED_MAX_CHARS or not page.images:
        return False
    area = sum(max(0.0, (im["x1"] - im["x0"])) * max(0.0, (im["bottom"] - im["top"])) for im in page.images)
    return area >= SCANNED_MIN_IMAGE_SHARE * page.width * page.height


def read_pdf(path: Path, entry: DocumentEntry, withheld_patterns: Sequence[str] = (), *, structure: str = "",
             citation_prefix: str = "", table_labels: Sequence[TableLabelRule] = ()) -> list[Passage]:
    """Passages of a PDF. With structure "cfr", each paragraph's heading is its full citation, e.g.
    "10 CFR 50.34(a)(4)", instead of a numbered-heading path."""
    patterns = [re.compile(p, re.DOTALL) for p in withheld_patterns]
    stack: list[tuple[int, str]] = []  # heading path as (depth, text)
    passages: list[Passage] = []
    cfr = {"section": "", "designators": [], "letter": None}
    carry: dict[int, str] = {}  # last row label per table-label rule, for rows continuing on the next page

    def heading_path() -> str:
        if structure == "cfr":
            if not cfr["section"]:
                return ""
            return f"{citation_prefix} {cfr['section']}" + "".join(f"({d})" for d in cfr["designators"])
        return " > ".join(text for _, text in stack)

    def follow_cfr(line: str) -> bool:
        """Update the CFR position from a block's first line; True when the line is a section heading."""
        s = line.strip()
        section = CFR_SECTION_RE.match(s)
        if section:
            cfr.update(section=section.group(1), designators=[], letter=None)
            return True
        designators = CFR_DESIGNATORS_RE.match(s)
        if designators and cfr["section"]:
            for token in re.findall(r"\(([A-Za-z0-9]{1,5})\)", designators.group(1)):
                level = cfr_level(token, cfr["letter"])
                cfr["designators"] = cfr["designators"][:level - 1] + [token]
                if level == 1:
                    cfr["letter"] = token
        return False

    with pdfplumber.open(path) as pdf:
        running = _running_keys(pdf)
        for page_no, page in enumerate(pdf.pages, start=1):
            if not page.chars:
                passages.append(Passage(address_of(entry.doc_id, entry.revision, page_no, 1),
                                        entry.doc_id, entry.revision, page_no, 1, "", "", "no_text"))
                continue

            events: list[tuple[float, str, object]] = []  # (top, kind, payload)
            text_page = page
            for table in page.find_tables():
                for label, rows in table_groups(table.extract(), table_labels, carry):
                    if rows:
                        events.append((table.bbox[1], "table", (label, _row_text(rows))))
                text_page = text_page.outside_bbox(table.bbox)
            page_lines = _lines(text_page)
            edge = {id(ln) for ln in _edge_lines(page_lines, page)}
            lines = [ln for ln in page_lines if not (id(ln) in edge and running_line_key(ln.text) in running)]
            heights = [ln.bottom - ln.top for ln in lines]
            gap_limit = GAP_FACTOR * (median(heights) if heights else 10.0)
            body_size = median([ln.size for ln in lines]) if lines else 0.0

            # group consecutive lines into blocks separated by vertical gaps
            blocks: list[list[_Line]] = []
            for ln in sorted(lines, key=lambda x: x.top):
                if blocks and ln.top - blocks[-1][-1].bottom <= gap_limit:
                    blocks[-1].append(ln)
                else:
                    blocks.append([ln])
            events.extend((block[0].top, "block", block) for block in blocks)
            events.sort(key=lambda e: e[0])

            items: list[list[str]] = []  # [kind, heading, text]
            for _, kind, payload in events:
                if kind == "table":
                    label, text = payload
                    path_now = heading_path()
                    heading = (f"{path_now} > {label}" if path_now else label) if label else path_now
                    items.append(["table", heading, text])
                    continue
                block: list[_Line] = payload
                first = block[0]
                if structure == "cfr":
                    rest = block
                    if follow_cfr(first.text):
                        items.append(["heading", heading_path(), first.text])
                        rest = block[1:]
                    if rest:
                        items.append(["text", heading_path(), "\n".join(ln.text for ln in rest)])
                    continue
                depth = heading_depth(first.text)
                stands_out = len(block) == 1 or first.bold or first.size > body_size + 0.5
                rest = block
                if depth is not None and stands_out:
                    while stack and stack[-1][0] >= depth:
                        stack.pop()
                    stack.append((depth, first.text.strip()))
                    items.append(["heading", heading_path(), first.text])
                    rest = block[1:]
                if rest:
                    items.append(["text", heading_path(), "\n".join(ln.text for ln in rest)])

            # withheld markers: match across the whole page so wrapped or split redactions are caught
            if patterns:
                joined, spans = "", []
                for i, (kind, _, text) in enumerate(items):
                    if kind in ("text", "table"):
                        spans.append((i, len(joined), len(joined) + len(text)))
                        joined += text + "\n\n"
                for pattern in patterns:
                    for m in pattern.finditer(joined):
                        for i, start, end in spans:
                            if start < m.end() and m.start() < end:
                                items[i][0] = "withheld"
            if _is_scanned(page):
                items.append(["no_text", "", ""])

            for n, (kind, heading, text) in enumerate(items, start=1):
                passages.append(Passage(address_of(entry.doc_id, entry.revision, page_no, n),
                                        entry.doc_id, entry.revision, page_no, n, heading, text, kind))
    return passages
