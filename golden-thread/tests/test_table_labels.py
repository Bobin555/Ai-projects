"""Numbered table rows are labelled and searchable (phase 1b, G5)."""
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


def test_table_label_rules_load_and_are_validated(synthetic_pack_dir):
    import pytest

    from goldthread.config import PackError, load_pack
    meta = synthetic_pack_dir / "pack.yaml"
    base = meta.read_text()
    meta.write_text(base + "table_labels:\n  - {first_header: Criterion, label_from: '^(\\S+) Title and Content$'}\n")
    assert load_pack(synthetic_pack_dir).table_labels == (RULE,)
    meta.write_text(base + "table_labels:\n  - {first_header: Criterion, label_from: 'Title and Content'}\n")
    with pytest.raises(PackError, match="exactly one group"):
        load_pack(synthetic_pack_dir)
