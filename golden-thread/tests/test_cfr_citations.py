"""Regulation paragraphs carry their full citation (phase 1b, G3)."""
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


def test_doubled_letters_continue_the_letter_sequence():
    # 10 CFR 50 runs past (z) with (aa), (bb), ...: a roman (i) under (bb)(1) is not a letter, (cc) after (bb) is
    assert cfr_level("i", "bb") == 3 and cfr_level("cc", "bb") == 1 and cfr_level("ii", "hh") == 1
    assert cfr_level("aa", "z") == 1 and cfr_level("ii", "i") == 3


def test_doubled_letter_paragraphs_carry_their_citation(tmp_path):
    path = tmp_path / "cfr.pdf"
    make_pdf(path, [[Para("§ 50.36 Technical specifications."), Para("(z) The last single letter."),
                     Para("(aa) The first doubled letter."), Para("(bb) The second doubled letter."),
                     Para("(1) A numbered item."), Para("(i) A roman item."), Para("(cc) The third doubled letter.")]])
    ps = read_pdf(path, ENTRY, structure="cfr", citation_prefix="10 CFR")
    assert heading_of(ps, "(i) A roman") == "10 CFR 50.36(bb)(1)(i)"
    assert heading_of(ps, "(cc) The third") == "10 CFR 50.36(cc)"

def test_lettered_sections_and_lone_designators(tmp_path):
    # real 10 CFR 50: "§ 50.55a Codes and standards." is a section of its own, and "(cc)" can stand alone on a line
    path = tmp_path / "cfr.pdf"
    make_pdf(path, [[Para("§ 50.54 Conditions of licenses."), Para("(bb) For nuclear power reactors."), Para("(cc)"),
                     Para("(1) Each licensee shall notify the Regional Administrator."),
                     Para("§ 50.55a Codes and standards."),
                     Para("(a) Documents approved for incorporation by reference.")]])
    ps = read_pdf(path, ENTRY, structure="cfr", citation_prefix="10 CFR")
    assert heading_of(ps, "(1) Each licensee") == "10 CFR 50.54(cc)(1)"
    assert heading_of(ps, "(a) Documents") == "10 CFR 50.55a(a)"
    assert any(p.kind == "heading" and p.heading == "10 CFR 50.55a" for p in ps)

def test_citation_question_finds_the_paragraph(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    store.upsert_document(ENTRY)
    store.replace_passages("CFR", "r1", read(tmp_path))
    hits = search(store, AliasTable({}), "What does 10 CFR 50.34(a)(4) require?")
    assert hits and hits[0].passage.text.startswith("(4) A preliminary")


def test_layout_structure_is_validated(synthetic_pack_dir):
    import pytest

    from goldthread.config import PackError, load_pack
    layout = synthetic_pack_dir / "layouts" / "regulatory_guide.yaml"
    layout.write_text(layout.read_text() + "structure: cfr\n")
    with pytest.raises(PackError, match="citation_prefix"):
        load_pack(synthetic_pack_dir)
    layout.write_text(layout.read_text().replace("structure: cfr\n", "structure: chapters\n"))
    with pytest.raises(PackError, match="structure must be"):
        load_pack(synthetic_pack_dir)
