"""Running page headers and footers are dropped (phase 1b, G4)."""
from reportlab.lib.pagesizes import A4, landscape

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


def test_footers_on_landscape_pages_are_dropped(tmp_path):
    # RG 1.232's table pages are landscape: the footer sits 48 pt above the bottom edge, beyond 7% of their height
    path = tmp_path / "d.pdf"
    make_pdf(path, [[Para(f"Row text on page {p}."), Footer(f"Appendix C to RG 1.232, Rev. 0, Page C-{p}", y=52)]
                    for p in range(1, 5)], pagesize=landscape(A4))
    ps = read_pdf(path, ENTRY)
    assert not [p for p in ps if "Appendix C to RG" in p.text]
    assert sum("Row text on page" in p.text for p in ps) == 4


def test_header_and_footer_blocks_deeper_than_the_band_are_dropped(tmp_path):
    # X-energy's reports print a three-line header whose lower lines lie below the band, joined to the first
    path = tmp_path / "d.pdf"
    make_pdf(path, [[Header("Doc ID No: 004799", y=48), Header("Xe-100 Licensing Topical Report Revision: 3", y=61),
                     Header(f"Date: {p}-Aug-2023", y=74), Para(f"Body text on page {p}."),
                     Footer("Layout: DLT-007 Rev 8", y=66), Footer(f"Revised 10/2022 Page {p}", y=53),
                     Footer("X Energy, LLC Security Classification: Unrestricted", y=40)] for p in range(1, 5)],
             top_margin=120)
    ps = read_pdf(path, ENTRY)
    seen = " ".join(p.text for p in ps)
    for printed in ("Doc ID", "Topical Report", "Aug-2023", "DLT-007", "Revised", "Security Classification"):
        assert printed not in seen
    assert sum("Body text on page" in p.text for p in ps) == 4
