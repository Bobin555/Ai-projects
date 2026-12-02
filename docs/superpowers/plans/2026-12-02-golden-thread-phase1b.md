# Golden Thread Phase 1b Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the search and reader shortfalls the NRC documents exposed, read Word documents, share one spend ledger,
run model steps through this Claude Code session, then build and run an `rrsmr-gda` pack for Rolls-Royce SMR
electrical power.

**Architecture:** Engine changes stay inside the existing modules (reader, search, store, fetch, ingest, linker,
checks, CLI). Two modules are new: `docx_reader.py` (a Word reader built on the standard library) and
`models/session.py` (a connector that exchanges files with the session). The GDA pack is configuration only.
Everything derived from documents stays under the git-ignored data folder.

**Tech Stack:** Python 3.13, pdfplumber, SQLite FTS5, PyYAML, `zipfile` + `xml.etree.ElementTree` (standard
library), pytest, reportlab (test PDFs).

**Spec:** `docs/superpowers/specs/2026-12-02-golden-thread-phase1b-design.md` (base:
`docs/superpowers/specs/2026-11-20-golden-thread-design.md`).

All commands run from `golden-thread/`. The test command is `.venv/bin/pytest -q`.

## Global Constraints

- Python 3.13 and the current dependencies. Word files are read with the standard library (zip and XML): no
  LibreOffice, no python-docx.
- The 201 existing tests stay green. The NRC pack still loads, fetches, ingests and searches.
- The quote verifier stays deterministic and works on stored passage text, as now.
- Addresses stay `doc_id@revision#locator`. PDF locators stay `p<page>.<n>`.
- Budget guard rules and defaults are unchanged apart from G8 (one shared ledger).
- The session runs in Anthropic's cloud, so offline and sensitive packs refuse the `session` provider exactly as they
  refuse the API. Session calls are logged at zero cost, and the budget limits don't apply to them.
- Documents and everything derived from them stay in the git-ignored data folder.
- ONR material may be quoted under the Open Government Licence v3.0 with the acknowledgement "Contains public sector
  information published by the Office for Nuclear Regulation and licensed under the Open Government Licence v3.0."
  No Rolls-Royce SMR text (E3S chapters, resolution plans) is committed.
- Anti-goals:
  - no citation the user cannot find in the source;
  - no link the documents don't print;
  - no open observation shown as closed;
  - no weakening of offline packs.

## Review Focus

1. **A Word document whose numbering restarts** (an appendix numbered from 1 again). Addresses must stay unique, and
   must never show a number Word doesn't. Test: Task 5, `test_restarted_numbering_falls_back_to_positions`.
2. **A malformed or hand-edited session response** (invalid JSON, a missing `data` or `blocks` key). The call becomes
   failed or incomplete rather than crashing, and quotes are still verified. Test: Task 8,
   `test_malformed_response_is_incomplete_not_a_crash`.
3. **Repeated body text** (a table cell such as "Not applicable to MHTGR." on every page). It must never be taken for
   a running header: only lines in the top and bottom bands are candidates. Test: Task 1,
   `test_repeated_body_text_is_kept`.
4. **A question naming one document and an identifier from another** ("What does RG 1.233 say about 10 CFR
   50.34(a)(4)?"). Scope widens; filters still apply to other documents. Test: Task 4,
   `test_named_document_and_foreign_identifier`.
5. **A Word redaction marker that never closes** (a lone `[[`). It must not mark the rest of the document withheld:
   matching is bounded by headings. Test: Task 5, `test_unclosed_withheld_marker_stops_at_the_next_heading`.

---

### Task 1: Running headers and footers (G4)

**Files:**
- Modify: `src/goldthread/reader.py`
- Modify: `tests/fixtures/pdfs.py` (add a `Header` block drawn at y = page height − 30)
- Test: `tests/test_running_lines.py`

**Interfaces:**
- Produces: `running_line_key(text: str) -> str` in `reader.py`; `read_pdf` drops running lines (signature unchanged).
- Constants in `reader.py`: `BAND_SHARE = 0.07`, `RUNNING_MIN_PAGES = 3`.

- [ ] **Step 1: Write the failing tests**

```python
from fixtures.pdfs import Footer, Header, Para, make_pdf
from goldthread.core import DocumentEntry
from goldthread.reader import read_pdf, running_line_key

ENTRY = DocumentEntry("DOC", "Doc", "x", "r1", "", "issued", "", "", "")


def doc(tmp_path, header, footer, n=4):
    path = tmp_path / "d.pdf"
    make_pdf(path, [[Header(header.format(p=p, s=50 + p)), Para(f"Body text on page {p}."),
                     Footer(footer.format(p=p))] for p in range(1, n + 1)])
    return read_pdf(path, ENTRY)


def test_running_line_key_masks_numbers_and_short_designators():
    assert running_line_key("10 CFR 50.33(i) (enhanced display) page 31 of 326") == \
        running_line_key("10 CFR 50.34(b)(2) (enhanced display) page 35 of 326")
    assert running_line_key("Page 3 of 49") != running_line_key("Public – Not Listed")


def test_repeated_header_and_footer_are_dropped(tmp_path):
    ps = doc(tmp_path, "10 CFR 50.{s}(a) (enhanced display) page {p} of 4", "SMR0004294 Revision 4 Page {p} of 4")
    seen = " ".join(p.heading + " " + p.text for p in ps)
    assert "enhanced display" not in seen and "SMR0004294" not in seen
    assert not [p for p in ps if p.kind == "heading"]
    assert sum("Body text on page" in p.text for p in ps) == 4


def test_short_documents_keep_their_footers(tmp_path):
    assert any("Page 1" in p.text for p in doc(tmp_path, "Running title", "Page {p}", n=2))


def test_repeated_body_text_is_kept(tmp_path):  # Review Focus 3
    path = tmp_path / "d.pdf"
    make_pdf(path, [[Para("Not applicable to MHTGR."), Para(f"Page {p} body.")] for p in range(1, 5)])
    assert sum("Not applicable to MHTGR." in p.text for p in read_pdf(path, ENTRY)) == 4
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_running_lines.py`
Expected: ImportError for `Header` and `running_line_key`.

- [ ] **Step 3: Implement `running_line_key(text: str) -> str` and the two-pass drop in `read_pdf`**

The key function:

```python
def running_line_key(text: str) -> str:
    """Digits masked and short parenthesised designators removed, so "page 31" and "50.34(b)(2)" vary freely."""
    masked = re.sub(r"\d+", "#", text.lower())
    masked = re.sub(r"\((?:[a-z]{1,4}|#)\)", "", masked)
    return " ".join(masked.split())
```

The drop works in two passes:
- **First pass:** for every page, take the lines whose `top < BAND_SHARE * page.height` or whose
  `bottom > (1 - BAND_SHARE) * page.height`, and count each key once per page.
- **Running keys:** a key seen on at least `RUNNING_MIN_PAGES` pages is running.
- **Second pass:** when building blocks, skip band lines whose key is running.

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_running_lines.py && .venv/bin/pytest -q`
Expected: 4 passed; then the whole suite passes (205).

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/reader.py tests/fixtures/pdfs.py tests/test_running_lines.py
git commit -m "fix: reader drops running page headers and footers"
```

---

### Task 2: Regulation paragraph citations (G3)

**Files:**
- Modify: `src/goldthread/core.py` (`LayoutRecipe` gains `structure: str = ""` and `citation_prefix: str = ""`)
- Modify: `src/goldthread/config.py` (`_parse_layouts` reads them; `structure` must be "" or "cfr"; "cfr" requires a
  `citation_prefix`)
- Modify: `src/goldthread/reader.py`
- Modify: `src/goldthread/ingest.py` (passes the layout's settings to the reader)
- Modify: `README.md` (layout settings `structure: cfr` and `citation_prefix`)
- Test: `tests/test_cfr_citations.py`

**Interfaces:**
- Produces:
  - `read_pdf(path, entry, withheld_patterns=(), *, structure: str = "", citation_prefix: str = "") -> list[Passage]`
  - `cfr_level(token: str, current_letter: str | None) -> int` in `reader.py`, returning 1 for a lower-case letter,
    2 for digits, 3 for a lower-case roman numeral and 4 for an upper-case letter.
  - `ReadSettings` (frozen dataclass in `ingest.py`) with fields `withheld_patterns: tuple[str, ...]`,
    `structure: str` and `citation_prefix: str`, built by `ingest.read_settings(pack, entry) -> ReadSettings`.
    Task 3 adds `table_labels`.

- [ ] **Step 1: Write the failing tests**

```python
from fixtures.pdfs import Para, make_pdf
from goldthread.aliases import AliasTable
from goldthread.core import DocumentEntry
from goldthread.reader import cfr_level, read_pdf
from goldthread.search import search
from goldthread.store import Store

ENTRY = DocumentEntry("CFR", "10 CFR Part 50", "cfr_section", "r1", "", "issued", "", "", "")
PAGE = [Para("§ 50.34 Contents of applications; technical information."),
        Para("(a) Preliminary safety analysis report. Each application for a construction permit shall include a "
             "preliminary safety analysis report."),
        Para("(1) A description and safety assessment of the site."),
        Para("(i) The boundary of the exclusion area."),
        Para("(4) A preliminary analysis and evaluation of the design and performance of structures, systems, and "
             "components."),
        Para("(b) Final safety analysis report."),
        Para("§ 50.35 Issuance of construction permits."),
        Para("(h) Eighth item."),
        Para("(i) Ninth item, a letter.")]


def read(tmp_path):
    path = tmp_path / "cfr.pdf"
    make_pdf(path, [PAGE])
    return read_pdf(path, ENTRY, structure="cfr", citation_prefix="10 CFR")


def heading_of(ps, start):
    return next(p.heading for p in ps if p.text.startswith(start))


def test_paragraphs_carry_their_full_citation(tmp_path):
    ps = read(tmp_path)
    assert heading_of(ps, "(4) A preliminary") == "10 CFR 50.34(a)(4)"
    assert heading_of(ps, "(i) The boundary") == "10 CFR 50.34(a)(1)(i)"
    assert heading_of(ps, "(b) Final") == "10 CFR 50.34(b)"
    assert heading_of(ps, "(i) Ninth") == "10 CFR 50.35(i)"
    assert any(p.kind == "heading" and p.heading == "10 CFR 50.34" for p in ps)


def test_letter_or_roman():
    assert cfr_level("i", "h") == 1 and cfr_level("i", "a") == 3 and cfr_level("ii", None) == 3
    assert cfr_level("4", "a") == 2 and cfr_level("A", "a") == 4 and cfr_level("v", "u") == 1


def test_citation_question_finds_the_paragraph(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    store.upsert_document(ENTRY)
    store.replace_passages("CFR", "r1", read(tmp_path))
    hits = search(store, AliasTable({}), "What does 10 CFR 50.34(a)(4) require?")
    assert hits and hits[0].passage.text.startswith("(4) A preliminary")
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_cfr_citations.py`
Expected: ImportError for `cfr_level`.

- [ ] **Step 3: Implement CFR tracking in `read_pdf` and `cfr_level`**

This applies only when `structure == "cfr"`; the numbered-heading logic is skipped then.
- **Section lines.** A block whose first line matches `^§\s*(\d+\.\d+)\s` starts a section. It becomes a heading
  passage, with heading `f"{citation_prefix} {section}"`, and the designators reset.
- **Designators.** A block whose first line starts with designators `^((?:\([A-Za-z0-9]{1,5}\))+)\s` updates the
  designator list. For each token, at `level = cfr_level(token, current_letter)`, keep the first `level - 1`
  designators and append the token.
- **Letter or roman.** A token that could be either (i, v, x) is a letter when it is the letter after
  `current_letter`, otherwise roman.
- **Every text block** gets heading `prefix + " " + section + "".join(f"({d})" for d in designators)`.

In `ingest.py`, `read_settings(pack, entry)` takes `structure` and `citation_prefix` from
`pack.layouts.get(entry.layout)`.

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_cfr_citations.py && .venv/bin/pytest -q`
Expected: 3 passed; then the whole suite passes.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/core.py src/goldthread/config.py src/goldthread/reader.py src/goldthread/ingest.py README.md tests/test_cfr_citations.py
git commit -m "feat: regulation paragraphs carry their full citation"
```

---

### Task 3: Labelled table rows (G5)

**Files:**
- Modify: `src/goldthread/core.py` (`TableLabelRule(first_header: str, label_from: str)`, frozen)
- Modify: `src/goldthread/config.py`:
  - `Pack.table_labels: tuple[TableLabelRule, ...]`, read from `pack.yaml` `table_labels`;
  - `label_from` must compile with exactly one group.
- Modify: `src/goldthread/reader.py` (`read_pdf(..., table_labels: Sequence[TableLabelRule] = ())`) and
  `src/goldthread/ingest.py` (`ReadSettings` gains `table_labels: tuple[TableLabelRule, ...] = ()`, filled from
  `pack.table_labels`)
- Modify: `README.md` (`table_labels` in `pack.yaml`)
- Test: `tests/test_table_labels.py`

**Interfaces:**
- Consumes: `ReadSettings` from Task 2.
- Produces: labelled row passages with kind `table`, text unchanged, and heading `<heading path> > <label>`.

- [ ] **Step 1: Write the failing tests**

```python
from pathlib import Path

from fixtures.pdfs import Table, make_pdf
from goldthread.aliases import AliasTable
from goldthread.core import DocumentEntry, TableLabelRule
from goldthread.reader import read_pdf
from goldthread.search import search
from goldthread.store import Store

ENTRY = DocumentEntry("RG", "RG", "regulatory_guide", "r1", "", "issued", "", "", "")
RULE = TableLabelRule("Criterion", r"^(\S+) Title and Content$")
HEAD = [["II. Multiple Barriers", "", ""], ["Criterion", "MHTGR-DC Title and Content", "NRC Rationale"]]
PAGES = [[Table(HEAD + [["16", "Containment design. A reactor functional containment shall be provided.", "Term."],
                        ["17", "Electric power systems.", "Same as ARDC"]])],
         [Table(HEAD + [["", "Continued text of criterion 17.", ""]])]]
NRC_ALIASES = Path(__file__).resolve().parents[1] / "packs" / "nrc-xenergy" / "aliases.csv"


def read(tmp_path, rules=(RULE,)):
    path = tmp_path / "rg.pdf"
    make_pdf(path, PAGES)
    return read_pdf(path, ENTRY, table_labels=rules)


def test_numbered_rows_get_their_label_and_keep_their_text(tmp_path):
    ps = read(tmp_path)
    row = next(p for p in ps if p.heading.endswith("> MHTGR-DC 16") or p.heading == "MHTGR-DC 16")
    assert row.kind == "table" and row.text.startswith("16 | Containment design.")


def test_continuation_row_on_next_page_keeps_the_label(tmp_path):
    ps = read(tmp_path)
    cont = next(p for p in ps if "Continued text of criterion 17." in p.text)
    assert cont.heading.split(" > ")[-1] == "MHTGR-DC 17"


def test_without_a_rule_tables_read_as_before(tmp_path):
    assert not any("MHTGR-DC 16" in p.heading for p in read(tmp_path, rules=()))


def test_label_reaches_the_row_by_search(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    store.upsert_document(ENTRY)
    store.replace_passages("RG", "r1", read(tmp_path))
    hits = search(store, AliasTable.from_csv(NRC_ALIASES), "What does MHTGR-DC 16 require?")
    assert hits and hits[0].passage.text.startswith("16 | Containment design.")
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_table_labels.py`
Expected: ImportError for `TableLabelRule`.

- [ ] **Step 3: Implement row labelling in `read_pdf`**

For each table:
- **Find the header row.** It is the first of the first three rows whose first cell, stripped, equals
  `rule.first_header` ignoring case, and whose second cell matches `rule.label_from`. The set name is
  `match.group(1)`.
- **Rows up to the header** form one `table` passage, as now.
- **A body row whose first cell is `^\d+$`** starts a group labelled `f"{set} {number}"`.
- **A row with an empty first cell** joins the current group. At the top of a page's table, it joins the label carried
  over from the same rule on the previous page.
- **Any other row** ends the group and is emitted unlabelled.
- **Each group** is one passage: rows joined as now, heading `heading_path() + " > " + label` (or just the label when
  the path is empty).

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_table_labels.py && .venv/bin/pytest -q`
Expected: 4 passed; then the whole suite passes.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/core.py src/goldthread/config.py src/goldthread/reader.py src/goldthread/ingest.py README.md tests/test_table_labels.py
git commit -m "feat: table rows numbered under a criteria header are labelled and searchable"
```

---

### Task 4: Named documents and filtering inside the query (G1, G2)

**Files:**
- Modify: `src/goldthread/search.py`
- Modify: `src/goldthread/store.py`
- Test: `tests/test_search_scope.py`

**Interfaces:**
- Produces:
  - `named_documents(question: str, aliases: AliasTable, doc_ids: Collection[str]) -> set[str]` in `search.py`;
  - `Store.fts_search(match_expr, include_superseded, limit, scope_docs: Collection[str] = (), filter_expr: str = "")`;
  - `search()`, with its signature unchanged;
  - `SCOPE_SHARE = 0.5` in `search.py`.

- [ ] **Step 1: Write the failing tests**

```python
from goldthread.aliases import AliasTable
from goldthread.core import DocumentEntry, Passage
from goldthread.search import named_documents, search
from goldthread.store import Store

ALIASES = AliasTable({"Regulatory Guide 1.233": ["RG 1.233", "ML20091L698"],
                      "Xe-100 Principal Design Criteria Topical Report": ["PDC Topical Report", "TOPREP1"]})


def put(store, doc_id, texts):
    store.upsert_document(DocumentEntry(doc_id, doc_id, "x", "r1", "", "issued", "", "", ""))
    store.replace_passages(doc_id, "r1", [Passage(f"{doc_id}@r1#p1.{n}", doc_id, "r1", 1, n, "", t, "text")
                                          for n, t in enumerate(texts, 1)])


def corpus(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    put(store, "ML20091L698", ["The staff takes no significant exceptions to the guidance."])
    put(store, "SE1", ["The staff reviewed exceptions under RG 1.233 for this applicant."] * 60
        + ["The staff conclude that Revision 3 is suitable for referencing.",
           "Under 10 CFR 50.34(a)(4) the applicant analysed staff exceptions."])
    put(store, "OTHER", ["The staff exceptions process applies generally."])
    return store


def test_named_documents():
    assert named_documents("What does RG 1.233 say?", ALIASES, {"ML20091L698", "SE1"}) == {"ML20091L698"}
    assert named_documents("See SE1 please", ALIASES, {"ML20091L698", "SE1"}) == {"SE1"}


def test_named_document_passages_are_found(tmp_path):
    hits = search(corpus(tmp_path), ALIASES, "Does the staff take exceptions in RG 1.233?")
    assert any(h.passage.doc_id == "ML20091L698" for h in hits)


def test_citing_passages_do_not_crowd_out_the_answer(tmp_path):
    hits = search(corpus(tmp_path), ALIASES, "Does the staff take exceptions in RG 1.233?", k=10)
    assert any(h.passage.doc_id == "ML20091L698" for h in hits) and len(hits) == 10


def test_title_groups_do_not_filter(tmp_path):
    hits = search(corpus(tmp_path), ALIASES, "What did the staff conclude about the Xe-100 Principal Design "
                                             "Criteria Topical Report?")
    assert any("suitable for referencing" in h.passage.text for h in hits)


def test_named_document_and_foreign_identifier(tmp_path):  # Review Focus 4
    hits = search(corpus(tmp_path), ALIASES, "What does RG 1.233 say about staff exceptions under 10 CFR 50.34(a)(4)?")
    docs = {h.passage.doc_id for h in hits}
    assert "ML20091L698" in docs and "OTHER" not in docs
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_search_scope.py`
Expected: ImportError for `named_documents`.

- [ ] **Step 3: Implement scope and filtering in the query**

- **`named_documents`** returns:
  - doc ids appearing in the question (whole token, ignoring case), plus
  - doc ids that are variants of any alias group `aliases.find(question)` returns.
- **`_filters`** counts a group as numbered only when its canonical name ends in a digit (`re.search(r"\d\s*$", canon)`).
- **`fts_search`**, when `scope_docs` or `filter_expr` is given, adds
  `AND (p.doc_id IN (<scope>) OR p.rowid IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH :filter_expr))`,
  using only the parts that are present.
- **`search`:**
  - passes the scope and `" OR ".join(_phrase(f) for f in filters)` to `fts_search`;
  - keeps the exact check (`_contains`) for passages outside scope;
  - skips `no_text` and `heading` passages, as now;
  - fetches `k * 5` candidates.
- **Reserved share.** When the question names documents and their passages match, at least
  `ceil(k * SCOPE_SHARE)` of the k results come from those documents (or all of them, if fewer match). The
  best-scoring scoped passages replace the lowest-scoring other hits, and the final list is in score order. Without
  this, passages that cite a document outrank its own text on keywords.

- [ ] **Step 4: Run the tests, the earlier search tests and the suite**

Run: `.venv/bin/pytest -q tests/test_search_scope.py tests/test_fix_search.py tests/test_search.py && .venv/bin/pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/search.py src/goldthread/store.py tests/test_search_scope.py
git commit -m "fix: questions naming a document search its own passages; filters apply inside the query"
```

---

### Task 5: Word reader (G6, reading)

**Files:**
- Create: `src/goldthread/docx_reader.py`
- Create: `tests/fixtures/docx.py`
- Test: `tests/test_docx_reader.py`

**Interfaces:**
- Produces: `read_docx(path: Path, entry: DocumentEntry, withheld_patterns: Sequence[str] = ()) -> list[Passage]`.
- Test fixture `make_docx(path, blocks)`, with block types:
  - `H(level, text, numbered=False)`
  - `P(text)`
  - `NP(text)`: style `Numberedparagraph`, decimal `%1.`, numId 4
  - `NPRestart(text)`: an `NP` with a paragraph-level `numPr` to numId 7, whose `startOverride` is 1 over the same
    abstract list
  - `B(text)`: bullet style `Bulletlist1`
  - `T(rows)`
  - `TOC(text)`: style `TOC1`

- [ ] **Step 1: Write the failing tests**

```python
from fixtures.docx import B, H, NP, NPRestart, P, T, TOC, make_docx
from goldthread.core import DocumentEntry
from goldthread.docx_reader import read_docx

ENTRY = DocumentEntry("ONR1", "ONR report", "onr_assessment_report", "1", "", "issued", "", "", "")


def read(tmp_path, blocks, patterns=()):
    path = tmp_path / "d.docx"
    make_docx(path, blocks)
    return read_docx(path, ENTRY, patterns)


def loc(p):
    return p.address.split("#", 1)[1]


def test_numbered_paragraphs_get_word_numbers(tmp_path):
    ps = [p for p in read(tmp_path, [H(1, "Introduction"), NP("First point."), NP("Second point."), B("A bullet."),
                                     NP("Third point.")]) if p.kind != "heading"]
    assert [(loc(p), p.text) for p in ps] == [("para1", "First point."), ("para2", "Second point."),
                                              ("para2.1", "A bullet."), ("para3", "Third point.")]
    assert all(p.heading == "Introduction" and p.page == 0 for p in ps)


def test_numbered_headings_show_their_numbers(tmp_path):
    ps = read(tmp_path, [H(1, "Introduction", True), H(2, "Scope", True), P("Text.")])
    assert next(p for p in ps if p.text == "Text.").heading == "1. Introduction > 1.1 Scope"


def test_tables_one_passage_per_row(tmp_path):
    ps = read(tmp_path, [T([["Related technical topic(s):", "Probabilistic Safety Analysis"]])])
    assert [(loc(p), p.kind, p.text) for p in ps] == [
        ("t1.r1", "table", "Related technical topic(s): | Probabilistic Safety Analysis")]


def test_restarted_numbering_falls_back_to_positions(tmp_path):  # Review Focus 1
    ps = read(tmp_path, [NP("One."), NP("Two."), H(1, "Appendix"), NPRestart("Again one.")])
    addresses = [p.address for p in ps]
    assert len(addresses) == len(set(addresses))
    assert loc(next(p for p in ps if p.text == "Again one.")).startswith("b")


def test_unclosed_withheld_marker_stops_at_the_next_heading(tmp_path):  # Review Focus 5
    ps = read(tmp_path, [H(1, "A"), P("Before [[ secret"), P("still secret ]]"), P("after"),
                         H(1, "B"), P("[[ opened here"), H(1, "C"), P("closed ]] here")], [r"\[\[.*?\]\]"])
    kinds = {p.text: p.kind for p in ps}
    assert kinds["Before [[ secret"] == kinds["still secret ]]"] == "withheld"
    assert kinds["after"] == kinds["closed ]] here"] == "text"


def test_table_of_contents_and_empty_paragraphs_are_skipped(tmp_path):
    ps = read(tmp_path, [TOC("Introduction 3"), P(""), H(1, "Introduction"), P("Body.")])
    assert [p.text for p in ps if p.kind == "text"] == ["Body."]
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_docx_reader.py`
Expected: ModuleNotFoundError for `fixtures.docx` and `goldthread.docx_reader`.

- [ ] **Step 3: Write `tests/fixtures/docx.py`**

A minimal .docx is a zip holding `[Content_Types].xml`, `_rels/.rels`, `word/document.xml`, `word/styles.xml` and
`word/numbering.xml`.
- **Styles:**
  - `Heading1`–`Heading3`, named "heading 1"…, numbered through numId 5 when `numbered=True`;
  - `Numberedparagraph`, with numPr numId 4, ilvl 0;
  - `Bulletlist1`, with numId 6, format bullet;
  - `TOC1`.
- **Numbering:**
  - abstractNum 0: decimal `%1.`, start 1;
  - abstractNum 1: decimal `%1.` / `%1.%2`;
  - abstractNum 2: bullet;
  - num 4 → abstract 0;
  - num 7 → abstract 0, with `startOverride` 1 at ilvl 0;
  - num 5 → abstract 1;
  - num 6 → abstract 2.

- [ ] **Step 4: Implement `read_docx`**

- **Content read:** body paragraphs and tables in order. Text is the `w:t` runs, including inside `w:hyperlink` and
  `w:ins`. `w:tab` becomes a space and `w:br` a line break. `w:del` is skipped. Paragraphs with empty text and
  paragraphs whose style id starts with `TOC` are skipped. Footnotes, headers and footers are not read.
- **Styles:** resolve `basedOn` chains up to 5 deep for `numPr` and heading level. A heading level comes from a style
  name `heading N`.
- **Numbering:**
  - counters are keyed by abstractNum id;
  - a num with `startOverride` restarts that level the first time the num is used;
  - numbering a level resets the deeper ones;
  - numbers render through `lvlText` with `%1`–`%9`, in decimal, lowerLetter, upperLetter, lowerRoman and upperRoman
    formats; bullets have no number.
- **Addresses:**
  - a non-heading paragraph numbered decimal at ilvl 0 with `lvlText` `%1.` or `%1` gets `para{N}`, unless that
    locator is already used in this document;
  - the blocks that follow it, until the next `para` or heading, get `para{N}.{i}`;
  - table rows get `t{j}.r{r}`;
  - everything else gets `b{k}`, where k is the block's position in the body, starting at 1;
  - `page` is 0 and `n` runs 1, 2, 3… in order.
- **Headings** are `heading` passages and update the path. Their text is prefixed with the rendered number when the
  heading style is numbered.
- **Withheld patterns** (`re.DOTALL`) match over the text of each run of passages between two headings, joined with
  blank lines. Every overlapped passage becomes `withheld`.

- [ ] **Step 5: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_docx_reader.py && .venv/bin/pytest -q`
Expected: 6 passed; then the whole suite passes.

- [ ] **Step 6: Check the numbers against Word's own rendering**

Install LibreOffice in the build environment only. Render the ONR electrical report to PDF, and compare 10
`para{N}` passages with the numbers printed on the rendered pages. Ledger the result as
`Task 5: Word numbering check: <n>/10 match`. If any differ, fix the numbering before continuing.

- [ ] **Step 7: Commit**

```bash
git add src/goldthread/docx_reader.py tests/fixtures/docx.py tests/test_docx_reader.py
git commit -m "feat: Word reader with heading styles, ONR paragraph numbers and table rows"
```

---

### Task 6: Fetch and ingest Word files (G6, files)

**Files:**
- Modify: `src/goldthread/fetch.py`
- Modify: `src/goldthread/ingest.py`
- Modify: `README.md` (Word documents section)
- Test: `tests/test_word_files.py`

**Interfaces:**
- Consumes: `read_docx` (Task 5), `ReadSettings` (Task 2).
- Produces:
  - `detect_format(data: bytes) -> str | None` in `fetch.py`: `"pdf"`, `"docx"` or `None`;
  - `source_path(pack, entry, fmt: str = "pdf") -> Path`;
  - `find_sources(pack, entry) -> list[Path]` (the existing `<key>.pdf` and `<key>.docx`);
  - `read_document(path: Path, entry: DocumentEntry, settings: ReadSettings) -> list[Passage]` in `ingest.py`.

- [ ] **Step 1: Write the failing tests**

```python
import hashlib

from fixtures.docx import NP, make_docx
from goldthread.fetch import detect_format, fetch_pack
from goldthread.ingest import ingest_pack
from goldthread.store import Store
from test_fetch import load, never, online_pack_dir, write_register  # noqa: F401


def docx_bytes(tmp_path):
    make_docx(tmp_path / "x.docx", [NP("First point.")])
    return (tmp_path / "x.docx").read_bytes()


def test_detect_format(tmp_path):
    assert detect_format(b"%PDF-1.7") == "pdf" and detect_format(docx_bytes(tmp_path)) == "docx"
    assert detect_format(b"<!DOCTYPE html>") is None and detect_format(b"PK\x03\x04junk") is None


def test_word_download_saved_and_pinned(online_pack_dir, tmp_path):
    data = docx_bytes(tmp_path)
    pack = load(online_pack_dir, tmp_path)
    report = fetch_pack(pack, opener=lambda url: data)
    assert report.downloaded == ["DOC-A@r1"] and (pack.data_dir / "cache" / "DOC-A@r1.docx").read_bytes() == data
    assert load(online_pack_dir, tmp_path).register[0].sha256 == hashlib.sha256(data).hexdigest()


def test_html_is_still_refused(online_pack_dir, tmp_path):
    report = fetch_pack(load(online_pack_dir, tmp_path), opener=lambda url: b"<!DOCTYPE html>")
    assert report.failed[0].startswith("DOC-A@r1: download is not a PDF or Word document")


def test_ingest_reads_word_documents(online_pack_dir, tmp_path):
    data = docx_bytes(tmp_path)
    write_register(online_pack_dir, sha=hashlib.sha256(data).hexdigest())
    pack = load(online_pack_dir, tmp_path)
    (pack.data_dir / "cache").mkdir(parents=True)
    (pack.data_dir / "cache" / "DOC-A@r1.docx").write_bytes(data)
    store = Store(tmp_path / "s.sqlite3")
    report = ingest_pack(pack, store)
    assert report.documents == 1 and [p.address for p in store.passages_of("DOC-A", "r1")] == ["DOC-A@r1#para1"]


def test_two_files_for_one_document_are_refused(online_pack_dir, tmp_path):
    write_register(online_pack_dir, sha="x" * 64)
    pack = load(online_pack_dir, tmp_path)
    (pack.data_dir / "cache").mkdir(parents=True)
    for suffix in ("pdf", "docx"):
        (pack.data_dir / "cache" / f"DOC-A@r1.{suffix}").write_bytes(b"x")
    assert ingest_pack(pack, Store(tmp_path / "s.sqlite3")).skipped[0].startswith("DOC-A@r1: two files")
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_word_files.py`
Expected: ImportError for `detect_format`.

- [ ] **Step 3: Implement**

- **`detect_format`:** `"pdf"` when the bytes start with `%PDF-`. `"docx"` when `zipfile.is_zipfile(BytesIO(data))`
  holds `word/document.xml`, with any zip error meaning `None`. Otherwise `None`.
- **`fetch_pack`:**
  - uses `detect_format` wherever it now uses `is_pdf`;
  - reads the cached file from `find_sources`;
  - writes downloads to `source_path(pack, entry, fmt)`;
  - quarantines as `<key>.<sha12>.<fmt or 'bin'>`;
  - the rejection text becomes "is not a PDF or Word document".
- **`ingest_pack`:**
  - uses `find_sources`: none means "file missing", and two means `"<key>: two files (….pdf and ….docx); keep one"`;
  - reads through `read_document`, which picks `read_docx` or `read_pdf` by suffix and passes the `ReadSettings`.
- **README:** a short "Word documents" section.

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_word_files.py && .venv/bin/pytest -q`
Expected: 5 passed; then the whole suite passes.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/fetch.py src/goldthread/ingest.py README.md tests/test_word_files.py
git commit -m "feat: fetch and ingest Word documents"
```

---

### Task 7: One spend ledger for all packs (G8)

**Files:**
- Modify: `src/goldthread/cli.py` (`Context.ledger = Ledger(pack.data_dir.parent / "ledger.sqlite3")`)
- Modify: `tests/test_cli.py`: `test_cli_pipeline_offline_under_no_network` now expects the ledger at
  `data.parent / "ledger.sqlite3"`.
- Modify: `README.md` (Budgets section)
- Test: `tests/test_shared_ledger.py`

**Interfaces:**
- Produces: the ledger path `<data root>/ledger.sqlite3`.

- [ ] **Step 1: Write the failing test**

```python
import shutil
import sqlite3

import goldthread.cli as cli


def test_packs_share_one_ledger(synthetic_pack, tmp_path, capsys):
    second = tmp_path / "packs" / "second"
    shutil.copytree(synthetic_pack.root, second)
    meta = second / "pack.yaml"
    meta.write_text(meta.read_text().replace("name: synthetic", "name: second"))
    data = tmp_path / "data"
    for root in (synthetic_pack.root, second):
        cli.main(["--pack", str(root), "--data-root", str(data), "ingest"])
        cli.main(["--pack", str(root), "--data-root", str(data), "ask", "What is the fuel temperature limit?"])
    capsys.readouterr()
    assert not (data / "synthetic" / "ledger.sqlite3").exists()
    rows = sqlite3.connect(data / "ledger.sqlite3").execute("SELECT COUNT(DISTINCT run_id) FROM spend").fetchone()
    assert rows[0] == 2
```

- [ ] **Step 2: Run it and check it fails**

Run: `.venv/bin/pytest -q tests/test_shared_ledger.py`
Expected: FAIL; `data/synthetic/ledger.sqlite3` exists.

- [ ] **Step 3: Implement the path change, update `test_cli.py`'s ledger path and the README's Budgets section**

The README line: "All packs under one data root share `ledger.sqlite3`; the running pack's monthly limit is checked
against the month's total across packs."

- [ ] **Step 4: Run the test and the suite**

Run: `.venv/bin/pytest -q tests/test_shared_ledger.py && .venv/bin/pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/cli.py tests/test_cli.py tests/test_shared_ledger.py README.md
git commit -m "feat: one spend ledger shared by all packs under a data root"
```

---

### Task 8: Session connector (G10)

**Files:**
- Create: `src/goldthread/models/session.py`
- Modify:
  - `src/goldthread/models/base.py` (`Connector.billed: bool`);
  - `src/goldthread/models/claude.py` (`billed = True`);
  - `src/goldthread/models/fake.py` (`billed` property returning `self.hosted`);
  - `src/goldthread/models/__init__.py` (`"session"` → `SessionConnector(pack.data_dir / "exchange")`).
- Modify: `src/goldthread/config.py`:
  - `HOSTED_PROVIDERS = {"claude", "session"}`;
  - `BILLED_PROVIDERS = {"claude"}`.
- Modify: `src/goldthread/budget.py` (`validate_prices` checks `BILLED_PROVIDERS` only)
- Modify: `src/goldthread/extractor.py`, `answerer.py`, `evaluate.py`:
  - pass `connector.billed` where `connector.hosted` is passed to the guard today;
  - handle waiting calls;
  - `evaluate.py` also skips the judge for `session`.
- Modify: `src/goldthread/cli.py` (`EXIT_WAITING = 4`; waiting messages for extract, ask and test)
- Modify: `README.md` (section "Running model steps in a Claude Code session")
- Test: `tests/test_session.py`

**Interfaces:**
- Produces:
  - `class AwaitingResponse(Exception)`, with attribute `request: Path`;
  - `class SessionConnector`, with `provider = "session"`, `hosted = True`, `billed = False`, `fallback = False`,
    `__init__(self, exchange_dir: Path)`, attribute `exchange_dir: Path`, `call_id(job: str, prompt: Prompt) -> str`,
    `estimate_input_tokens(spec, prompt) -> int` (characters ÷ 4), `answer(spec, prompt) -> RawAnswer` and
    `structured(spec, prompt) -> RawStructured`;
  - `ExtractReport.waiting: list[str]` (chunk ids);
  - `EvalReport.stopped == "waiting for N answers"`, with `remaining` holding the waiting case ids.
- Files:
  - Request: `<exchange>/<call_id>.request.json`, with keys `call_id`, `job`, `system`, `user_text`, `passages`
    (answers only: a list of `{address, title, heading, text}`), `schema` (structured jobs only) and `respond_with`
    (instructions).
  - Response for a structured job: `{"served_by": str, "stop_reason": "end_turn", "data": {...}}`.
  - Response for an answer: `{"served_by": str, "stop_reason": "end_turn", "blocks": [{"text": str, "citations":
    [{"address": str, "quote": str}]}]}`.
- `call_id` is `f"{job}-{sha256(json.dumps({...}, sort_keys=True))[:16]}"`, computed over the job, system text, user
  text, passage addresses and schema. The exchange folder is one per pack, so re-running a command finds its answers
  (see the deviation recorded in Step 4).

- [ ] **Step 1: Write the failing tests**

```python
import json

import pytest
import yaml

import goldthread.cli as cli
from goldthread.aliases import AliasTable
from goldthread.answerer import ask
from goldthread.audit import AuditLog
from goldthread.budget import BudgetGuard, Ledger, PriceTable
from goldthread.config import PackError, load_pack
from goldthread.core import Budget
from goldthread.extractor import extract_pack
from goldthread.models.base import Prompt
from goldthread.models.session import AwaitingResponse, SessionConnector

Q = "What is the fuel temperature limit?"


@pytest.fixture
def session_pack(synthetic_pack_dir, synthetic_pack, tmp_path):
    p = synthetic_pack.root / "pack.yaml"
    p.write_text(p.read_text().replace("offline: true", "offline: false").replace("provider: fake", "provider: session"))
    return load_pack(synthetic_pack.root, data_root=tmp_path / "data")


def env(pack, store, tmp_path):
    guard = BudgetGuard(Budget(0, 0), Ledger(tmp_path / "l.sqlite3"), PriceTable.load(), "run-s")
    return SessionConnector(pack.data_dir / "exchange"), guard, AuditLog(tmp_path / "a.jsonl")


def respond(request, body):
    request.with_name(request.name.replace(".request.json", ".response.json")).write_text(json.dumps(body))


def test_extraction_waits_then_imports(session_pack, store, tmp_path):
    conn, guard, audit = env(session_pack, store, tmp_path)
    first = extract_pack(session_pack, store, conn, session_pack.models["extract"], guard, audit, "run-s")
    assert first.waiting and first.chunks_done == 0
    requests = {json.loads(p.read_text())["user_text"].splitlines()[0]: p for p in conn.exchange_dir.glob("*.request.json")}
    fake = yaml.safe_load((session_pack.root / "fake_extractions.yaml").read_text())
    respond(requests["CHUNK: SYN-SE@r1#0"], {"served_by": "claude-opus-5-5 (session)", "stop_reason": "end_turn",
                                             "data": {"records": fake["SYN-SE@r1#0"]}})
    second = extract_pack(session_pack, store, conn, session_pack.models["extract"], guard, audit, "run-s", resume=True)
    assert second.chunks_done == 1 and "SYN-SE@r1#0" not in second.waiting
    assert {r.type for r in store.records()} == {"Finding", "Condition"}
    assert store.records("Finding")[0].extracted_by == "claude-opus-5-5 (session)"


def test_ask_waits_then_imports(session_pack, store, tmp_path):
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    with pytest.raises(AwaitingResponse) as waiting:
        ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    request = json.loads(waiting.value.request.read_text())
    p = next(x for x in request["passages"] if "1650 C" in x["text"])
    respond(waiting.value.request, {"served_by": "claude-opus-5-5 (session)", "stop_reason": "end_turn", "blocks": [
        {"text": "The limit is 1650 C.", "citations": [{"address": p["address"], "quote": "The fuel temperature limit is 1650 C."}]}]})
    answer = ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    assert answer.kind == "answer" and answer.statements[0].status == "verified"


def test_malformed_response_is_incomplete_not_a_crash(session_pack, store, tmp_path):  # Review Focus 2
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    with pytest.raises(AwaitingResponse) as waiting:
        ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    waiting.value.request.with_name(waiting.value.request.name.replace(".request", ".response")).write_text("{not json")
    assert ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a").kind == "incomplete"


def test_call_ids_are_stable():
    conn = SessionConnector(None)
    a, b = Prompt("S", "U"), Prompt("S", "U2")
    assert conn.call_id("answer", a) == conn.call_id("answer", Prompt("S", "U")) != conn.call_id("answer", b)


def test_offline_pack_refuses_session(synthetic_pack_dir):
    p = synthetic_pack_dir / "pack.yaml"
    p.write_text(p.read_text().replace("provider: fake", "provider: session"))
    with pytest.raises(PackError, match="offline pack cannot use hosted provider 'session'"):
        load_pack(synthetic_pack_dir)


def test_cli_extract_waiting_exits_4(session_pack, tmp_path, capsys):
    import shutil
    args = ["--pack", str(session_pack.root), "--data-root", str(tmp_path / "cli-data")]
    shutil.copytree(session_pack.root / "source", tmp_path / "cli-data" / "synthetic" / "cache")  # online packs read the cache
    cli.main(args + ["ingest"])
    code = cli.main(args + ["extract"])
    out = capsys.readouterr()
    assert code == 4 and "extract --resume" in out.out + out.err


def test_eval_skips_judge_in_session_runs(session_pack, store, tmp_path):
    from goldthread.evaluate import run_eval
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    first = run_eval(session_pack, store, aliases, {"answer": conn, "judge": conn}, guard, audit, "run-e")
    assert first.stopped.startswith("waiting for") and first.remaining
    for request in conn.exchange_dir.glob("answer-*.request.json"):
        body = json.loads(request.read_text())
        p = next((x for x in body["passages"] if "1650 C" in x["text"]), None)
        blocks = ([{"text": "The limit is 1650 C.", "citations": [{"address": p["address"],
                                                                  "quote": "The fuel temperature limit is 1650 C."}]}]
                  if body["user_text"] == Q and p else [{"text": "NOT_FOUND", "citations": []}])
        respond(request, {"served_by": "s", "stop_reason": "end_turn", "blocks": blocks})
    second = run_eval(session_pack, store, aliases, {"answer": conn, "judge": conn}, guard, audit, "run-e", resume=True)
    assert second.stopped is None and next(r for r in second.results if r.id == "q1").judge == "not judged"
    assert not list(conn.exchange_dir.glob("judge-*.request.json"))
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_session.py`
Expected: ModuleNotFoundError for `goldthread.models.session`.

- [ ] **Step 3: Implement, as listed under Interfaces**

- **No response yet:** `structured` and `answer` write the request file if absent, then raise `AwaitingResponse`.
- **Malformed response** (bad JSON, or `data`/`blocks` missing or of the wrong type): return an empty result with
  `stop_reason="invalid_response"`.
- **Usage:** estimated as characters ÷ 4.
- **`extract_pack`:** catches `AwaitingResponse` per chunk, appends to `waiting`, and carries on writing requests.
- **`run_eval`:** catches it per case, appends to `waiting` (without recording a result), and sets `stopped` and
  `remaining` at the end. When `connectors["judge"].provider == "session"`, the judge is `"not judged"` and no judge
  call is made.
- **`ask`:** lets it propagate. The CLI prints the request path and "Write <call id>.response.json beside it, then run
  the same ask again", and exits 4.
- **CLI `extract` and `test`:** after the cost summary, when anything is waiting, print the count, the exchange folder
  and `goldthread --pack <root> <command> --resume <run id>`, then exit 4. Budget stops keep exit 3; failed chunks
  exit 1 only when nothing is waiting.

- [ ] **Step 4: Run the tests and the suite; ledger the folder deviation**

Run: `.venv/bin/pytest -q tests/test_session.py && .venv/bin/pytest -q`
Expected: 7 passed; then the whole suite passes.

Ledger line: `Task 8: Ruling: one exchange folder per pack (not per run), with call ids hashed from the request, so a
repeated ask or a resumed run finds answers already written — the spec put a run folder in the path — cost if wrong:
an identical request in a later run reuses the earlier answer; delete the response file to get a fresh one`.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/models src/goldthread/config.py src/goldthread/budget.py src/goldthread/extractor.py src/goldthread/answerer.py src/goldthread/evaluate.py src/goldthread/cli.py README.md tests/test_session.py
git commit -m "feat: session connector exchanges model requests and answers as files; no API key needed"
```

---

### Task 9: GDA schema support: several codes per field, several link types per rule

**Files:**
- Modify: `src/goldthread/linker.py` (a link field value splits on ";")
- Modify: `src/goldthread/core.py`: `CoverageRule.missing_incoming: tuple[str, ...] = ()`, with the other fields
  unchanged.
- Modify: `src/goldthread/config.py`: `missing_incoming` accepts a string or a list, normalised to a tuple; every
  link type named must exist.
- Modify: `src/goldthread/checks.py` (a record is covered when any listed link type points in)
- Test: `tests/test_gda_schema.py`

**Interfaces:**
- Produces: `CoverageRule(name, type, missing_incoming: tuple[str, ...], has_incoming: str, has_outgoing: str)`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from goldthread.aliases import AliasTable
from goldthread.checks import run_checks
from goldthread.config import PackError, _parse_schema
from goldthread.core import Record
from goldthread.linker import link_records
from goldthread.store import Store

SCHEMA = _parse_schema({
    "record_types": {
        "Principle": {"prefix": "PRN", "fields": ["code", "text"], "required": ["code"]},
        "Observation": {"prefix": "OBS", "fields": ["code", "principle_codes"], "required": ["code"]},
        "Claim": {"prefix": "CLM", "fields": ["code", "parent_code"], "required": ["code"]},
        "Argument": {"prefix": "ARG", "fields": ["claim_code"], "required": ["claim_code"]}},
    "link_types": {
        "invokes": {"from": "Observation", "field": "principle_codes", "to": {"Principle": "code"}, "scope": "code"},
        "refines": {"from": "Claim", "field": "parent_code", "to": {"Claim": "code"}, "scope": "code"},
        "supports": {"from": "Argument", "field": "claim_code", "to": {"Claim": "code"}, "scope": "code"}},
    "coverage": [{"name": "Claims with no argument or sub-claim", "type": "Claim",
                  "missing_incoming": ["supports", "refines"]}]})


def rec(i, t, **fields):
    return Record(i, t, fields, "D@1#p1.1", "q", "draft")


def test_several_codes_in_one_field(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    for r in (rec("P1", "Principle", code="SC.4"), rec("P2", "Principle", code="EES.1"),
              rec("O1", "Observation", code="RO-1", principle_codes="SC.4; EES.1; XX.9")):
        store.upsert_record(r)
    report = link_records(store, SCHEMA, AliasTable({}))
    assert {l.dst for l in store.links(src="O1", link_type="invokes")} == {"P1", "P2"}
    assert report.unresolved == ["O1.principle_codes=XX.9"]


def test_coverage_rule_with_several_link_types(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    for r in (rec("C1", "Claim", code="8.1"), rec("C2", "Claim", code="8.1.1", parent_code="8.1"),
              rec("C3", "Claim", code="8.1.2", parent_code="8.1"), rec("A1", "Argument", claim_code="8.1.1")):
        store.upsert_record(r)
    link_records(store, SCHEMA, AliasTable({}))
    assert run_checks(store, SCHEMA).coverage["Claims with no argument or sub-claim"] == ["C3"]


def test_unknown_link_type_in_list_refused():
    with pytest.raises(PackError, match="needs known link types"):
        _parse_schema({"record_types": {"Claim": {"prefix": "C", "fields": ["code"]}},
                       "coverage": [{"name": "x", "type": "Claim", "missing_incoming": ["nope"]}]})
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_gda_schema.py`
Expected: failures. The linker treats "SC.4; EES.1; XX.9" as one code, and the coverage list is refused.

- [ ] **Step 3: Implement**

- **Linker:** `values = [v.strip() for v in value.split(";") if v.strip()]`. Each value is matched and unresolved
  separately, and unresolved values are reported as `f"{src.id}.{field}={value}"`.
- **Config:** the coverage error reads "coverage '<name>': needs known link types", and still requires exactly one of
  the three keys.

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_gda_schema.py && .venv/bin/pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/goldthread/linker.py src/goldthread/core.py src/goldthread/config.py src/goldthread/checks.py tests/test_gda_schema.py
git commit -m "feat: link fields hold several codes; coverage rules accept several link types"
```

---

### Task 10: Refresh the NRC pack and check the search fixes on it

**Files:**
- Modify: `packs/nrc-xenergy/pack.yaml`: `table_labels`:
  `[{first_header: Criterion, label_from: '^(\S+) Title and Content$'}]`
- Modify: `packs/nrc-xenergy/layouts/cfr_section.yaml`: `structure: cfr`, `citation_prefix: 10 CFR`
- Modify: `packs/nrc-xenergy/layouts/*.yaml`: example passage addresses, if re-ingest moves them
- Modify: `tests/test_nrc_pack.py`
- Test: `tests/test_nrc_acceptance.py` (skipped when `data/nrc-xenergy/store.sqlite3` is absent)

- [ ] **Step 1: Write the tests**

`test_nrc_pack.py` gains `test_nrc_pack_reader_settings`, asserting `pack.table_labels[0].first_header ==
"Criterion"` and `pack.layouts["cfr_section"].structure == "cfr"`.

`test_nrc_acceptance.py` uses the real store and asserts:
- q05's top 10 hits include `ML20091L698`;
- q17's include `ML22327A201`;
- the search for q07 returns a passage whose heading ends `10 CFR 50.34(a)(4)`;
- q12's hits include `ML24284A012` passage text containing "suitable for referencing";
- q13's include text containing "conditions the acceptance of PDC-RFDC 11";
- "What does MHTGR-DC 16 require?" returns an `ML17325A611` passage starting "16 | Containment design.";
- no heading in `10CFR50` contains "(enhanced display)".

Each question's text comes from `packs/nrc-xenergy/tests.csv`.

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/pytest -q tests/test_nrc_pack.py tests/test_nrc_acceptance.py`
Expected: `test_nrc_pack_reader_settings` fails (the settings are not in the pack yet). The acceptance tests fail on
the old store.

- [ ] **Step 3: Update the pack, re-ingest into a fresh store, re-verify the examples**

1. Move the old store aside.
2. Run `.venv/bin/goldthread --pack packs/nrc-xenergy ingest`. The expected output is `skipped: 0`, with no
   "(enhanced display)" headings.
3. Re-run the example-quote check from phase 1 Task 16 (every `quote:` against its `Passage <address>`). Move each
   example whose passage moved to its new address, then re-check until every one says ok.

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/pytest -q tests/test_nrc_pack.py tests/test_nrc_acceptance.py && .venv/bin/pytest -q`
Expected: all pass. Ledger each acceptance result.

- [ ] **Step 5: Commit**

```bash
git add packs/nrc-xenergy tests/test_nrc_pack.py tests/test_nrc_acceptance.py
git commit -m "feat: NRC pack uses CFR citations and RG 1.232 row labels; search fixes checked on real documents"
```

---

### Task 11: The rrsmr-gda pack (G7)

**Files:** everything under `packs/rrsmr-gda/`:
- `pack.yaml`, `register.csv`, `records.yaml`;
- `layouts/onr_principles.yaml`, `layouts/e3s_chapter.yaml`, `layouts/onr_assessment_report.yaml`,
  `layouts/onr_regulatory_observation.yaml`, `layouts/rr_resolution_plan.yaml`, `layouts/onr_closure_letter.yaml`;
- `aliases.csv`, `rules.md`, `answer_format.md`, `outside.md`, `tests.csv`.

Also `README.md` (section "The rrsmr-gda pack"). Test: `tests/test_rrsmr_pack.py`.

**Interfaces:**
- Consumes: the Word reader (Tasks 5–6), the session provider (Task 8), the schema support (Task 9).
- Values pinned by the spec, section 7.5:
  - the register's 10 rows;
  - the record types, link types and coverage rules (the tables there);
  - the layouts' `looks_for`;
  - the alias groups;
  - the rules.

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path

from goldthread.aliases import AliasTable
from goldthread.config import load_pack

PACK = Path(__file__).parents[1] / "packs" / "rrsmr-gda"
KEYS = {"ONR-SAPS-2014@rev1", "SMR0004294@rev4", "SMR0004010@issue1", "SMR0004010@rev4", "ONRW-2126615823-3090@1",
        "RO-RRSMR-004@1", "RO-RRSMR-004-RP@issue2", "ONRW-2019369590-30351@1", "RO-RRSMR-010@1",
        "RO-RRSMR-010-RP@issue2"}


def test_rrsmr_pack(tmp_path):
    pack = load_pack(PACK, data_root=tmp_path)
    assert pack.name == "rrsmr-gda" and pack.sensitivity == "public" and pack.offline is False
    assert {m.provider for m in pack.models.values()} == {"session"}
    assert {e.key for e in pack.register} == KEYS
    assert next(e for e in pack.register if e.key == "SMR0004010@rev4").supersedes == "SMR0004010@issue1"
    assert set(pack.schema.record_types) == {"Principle", "Claim", "Argument", "EvidenceRef", "Finding", "Observation",
                                             "Action", "Response", "Closure"}
    assert set(pack.schema.link_types) == {"refines", "supports", "cites", "judges", "invokes", "raises", "responds",
                                           "closes"}
    assert {r.name for r in pack.schema.coverage} == {"Observations not closed", "Actions with no response",
                                                      "Claims with no argument or sub-claim",
                                                      "Arguments citing evidence not loaded", "Principles judged by ONR"}
    assert set(pack.layouts) == {"onr_principles", "e3s_chapter", "onr_assessment_report",
                                 "onr_regulatory_observation", "rr_resolution_plan", "onr_closure_letter"}
    aliases = AliasTable.from_csv(pack.aliases_path)
    assert aliases.canonical("ONR SAP EES.1") == "EES.1" and aliases.canonical("Criterion 16") is None
    assert len(pack.tests) >= 18 and sum(t.expect_not_found for t in pack.tests) >= 5
    assert {t.status for t in pack.tests} == {"draft"}
    assert "Open Government Licence v3.0" in pack.outside
```

- [ ] **Step 2: Run it and check it fails**

Run: `.venv/bin/pytest -q tests/test_rrsmr_pack.py`
Expected: FAIL with "missing pack file: pack.yaml".

- [ ] **Step 3: Write the pack files except the example quotes, aliases for principles, and tests**

- **register.csv:** URLs are the ONR media links and the gda.rolls-royce-smr.com PDF links found on 2026-12-02 (listed
  in the spec's sources).
- **Layouts:** instructions per spec 7.5. The ONR layouts' examples are filled in Step 6. The `e3s_chapter` and
  `rr_resolution_plan` examples are structural and quote no Rolls-Royce SMR text.
- **outside.md:** the spec 7.5 items, plus the ONR acknowledgement and the Rolls-Royce SMR notice.

- [ ] **Step 4: Fetch and ingest**

Run: `.venv/bin/goldthread --pack packs/rrsmr-gda fetch`
Expected: 10 downloaded and checksums recorded.

Then confirm each revision token from the document itself (the issue or revision printed in it), and correct the
register where needed.

Run: `.venv/bin/goldthread --pack packs/rrsmr-gda ingest`
Expected: `skipped: 0`.

- [ ] **Step 5: Set withheld patterns and principle aliases from the ingested text**

- **Withheld patterns.** Inspect the redaction markers in all 10 documents and set `withheld_patterns` to those
  printed. Bracketed system codes such as `[BD_]` and `[MK]` must not match. Re-ingest.
- **Principle aliases.** For every principle id in the SAPs passages (`\b[A-Z]{2,4}\.\d{1,2}\b`), add rows
  `<id>,SAP <id>` and `<id>,ONR SAP <id>`.

- [ ] **Step 6: Write the ONR layout examples from real ONR passages and verify each quote**

Each `quote:` must say ok in the phase 1 example check against its `Passage <address>`.

- [ ] **Step 7: Draft about 20 test questions**

They span principles, claims, the ONR assessment, both observations and the closure, with at least 5 not-found. Each
is checked with `.venv/bin/goldthread --pack packs/rrsmr-gda search "<question>"`, and the expected source must appear
in the hits. All stay `draft`.

- [ ] **Step 8: Run the tests and the suite, then commit (no data)**

Run: `.venv/bin/pytest -q tests/test_rrsmr_pack.py && .venv/bin/pytest -q`
Expected: all pass.

```bash
git add packs/rrsmr-gda tests/test_rrsmr_pack.py README.md
git commit -m "feat: rrsmr-gda pack for Rolls-Royce SMR electrical power"
```

---

### Task 12: First model run through the session (G9)

**Files:** none committed except a run summary in the plan workspace ledger. Data stays in `data/`.

- [ ] **Step 1: Count the requests and tell the user**

Count the chunks for the pack with `make_chunks` over the stored passages. Tell the user the number and the rough
number of sessions it may take.

- [ ] **Step 2: Write the extraction requests**

Run: `.venv/bin/goldthread --pack packs/rrsmr-gda extract`
Expected: exit 4, "<n> requests waiting", and a `--resume <run id>` command.

- [ ] **Step 3: Answer the requests in the session, a document at a time**

For each `*.request.json`, read it and write `*.response.json`, with the records the layout asks for and quotes copied
exactly from the passages. After each document, run `extract --resume <run id>` to import, and read the flags it
reports.
Expected at the end: exit 0, no chunk waiting, no failed chunk.

- [ ] **Step 4: Review sheet, traces and checks**

Run:
- `.venv/bin/goldthread --pack packs/rrsmr-gda review-export`
- `trace EES.1`
- `trace RO-RRSMR-004`
- `check`

Expected:
- RO-RRSMR-004 has a closure in its trace and RO-RRSMR-010 doesn't;
- "Observations not closed" lists RO-RRSMR-010 and not RO-RRSMR-004;
- no trace shows a claim → principle link that no ONR record prints.

- [ ] **Step 5: Test questions**

Run `.venv/bin/goldthread --pack packs/rrsmr-gda test`, answer the waiting requests, then run `test --resume <run id>`.
Expected: a report with every question answered, "not judged", and the drafts listed.

- [ ] **Step 6: Report to the user**

Report:
- the record counts and flags;
- the two traces and the check output;
- a sample of the review sheet;
- the test report path;
- that the test questions are drafts awaiting their approval.
