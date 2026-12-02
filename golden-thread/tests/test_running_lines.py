"""Running page headers and footers are dropped (phase 1b, G4)."""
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
