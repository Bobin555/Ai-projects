"""Questions naming a document search its own passages; filters apply inside the query (phase 1b, G1, G2)."""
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
