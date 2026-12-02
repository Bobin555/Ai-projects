"""Word reader: heading styles, ONR paragraph numbers, tables, bounded withheld markers (phase 1b, G6)."""
from fixtures.docx import B, H, NP, NPBreak, NPRestart, P, T, TOC, make_docx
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


def test_empty_numbered_paragraph_still_counts(tmp_path):  # Word shows "2." on an empty numbered paragraph
    ps = read(tmp_path, [NP("One."), NP(""), NP("Three.")])
    assert [loc(p) for p in ps] == ["para1", "para3"]


def test_section_break_paragraph_is_not_numbered(tmp_path):  # as rendered by LibreOffice from ONR's report
    ps = read(tmp_path, [NP("One."), NPBreak(), NP("Two.")])
    assert [loc(p) for p in ps] == ["para1", "para2"]
