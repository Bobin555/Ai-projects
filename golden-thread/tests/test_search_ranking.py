"""Ranking fixes found by checking the search on the real NRC documents (phase 1b, Task 10)."""
import sqlite3

from goldthread.aliases import AliasTable
from goldthread.core import DocumentEntry, Passage
from goldthread.search import named_documents, search
from goldthread.store import Store

NONE = AliasTable({})


def put(store, doc_id, items):
    """items: (heading, text) pairs."""
    store.upsert_document(DocumentEntry(doc_id, doc_id, "x", "r1", "", "issued", "", "", ""))
    store.replace_passages(doc_id, "r1", [Passage(f"{doc_id}@r1#p1.{n}", doc_id, "r1", 1, n, h, t, "text")
                                          for n, (h, t) in enumerate(items, 1)])


def test_word_forms_match(tmp_path):
    # q12: the question says "conclude", the safety evaluation "concludes"
    store = Store(tmp_path / "s.sqlite3")
    put(store, "SE", [("4.0 CONCLUSION", "The NRC staff concludes that the PDCs are acceptable.")])
    assert search(store, NONE, "What did they conclude?")


def test_stores_built_before_stemming_are_reindexed(tmp_path):
    path = tmp_path / "s.sqlite3"
    put(Store(path), "SE", [("", "The NRC staff concludes that the PDCs are acceptable.")])
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE passages_fts; "
                     "CREATE VIRTUAL TABLE passages_fts USING fts5 (address UNINDEXED, heading, text); "
                     "INSERT INTO passages_fts (rowid, address, heading, text) "
                     "SELECT rowid, address, heading, text FROM passages;")
    db.commit()
    db.close()
    assert search(Store(path), NONE, "What did they conclude?")


def test_evaluations_of_a_named_report_are_named_too():
    # q12, q17: the question names a topical report; the answer is in the NRC's evaluation of it
    aliases = AliasTable({"Widget Topical Report": ["TRW"], "Safety Evaluation of the Widget Topical Report": ["SEW"],
                          "Gadget Topical Report": ["TRG"]})
    assert named_documents("Which revision of the Widget Topical Report did the NRC evaluate?", aliases,
                           {"TRW", "SEW", "TRG"}) == {"TRW", "SEW"}


def test_a_cited_paragraph_leads_the_results(tmp_path):
    # q07: one-line bullets citing 10 CFR 50.34(a)(4) outscored the paragraph whose heading is that citation
    store = Store(tmp_path / "s.sqlite3")
    put(store, "SER", [("Overall Plant Risk", f"• 10 CFR 50.34(a)(4), item {n}.") for n in range(60)]
        + [("Other", f"Unrelated text number {n}.") for n in range(100)])
    put(store, "CFR", [("10 CFR 50.34(a)(4)", "(4) A preliminary analysis and evaluation of the design and "
                        "performance of structures, systems, and components of the facility with the objective of "
                        "assessing the risk to public health and safety resulting from operation of the facility.")])
    hits = search(store, NONE, "What does 10 CFR 50.34(a)(4) require?")
    assert hits[0].passage.doc_id == "CFR"


def test_a_labelled_row_leads_the_results(tmp_path):
    # MHTGR-DC 16: short rows that point to MHTGR-DC 16 outscored the row labelled MHTGR-DC 16
    aliases = AliasTable({"MHTGR-DC 16": ["MHTGR DC 16"]})
    store = Store(tmp_path / "s.sqlite3")
    put(store, "RG", [(f"Appendix C > MHTGR-DC {n}", f"{n} | Not applicable to MHTGR. | See MHTGR-DC 16.")
                      for n in range(38, 58)]
        + [("Appendix C > MHTGR-DC 16", "16 | Containment design. A reactor functional containment, consisting of "
            "multiple barriers internal and external to the reactor and its cooling system, shall be provided to "
            "control the release of radioactivity to the environment.")]
        + [("Other", f"Unrelated text number {n}.") for n in range(100)])
    hits = search(store, aliases, "What does MHTGR-DC 16 require?")
    assert hits[0].passage.text.startswith("16 | Containment design.")
