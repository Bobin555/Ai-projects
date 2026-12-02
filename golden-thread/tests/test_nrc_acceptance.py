"""Search and reader fixes checked on the real NRC documents (phase 1b, Task 10).

Skipped wherever the NRC documents have not been ingested (the data folder is git-ignored)."""
import csv
from pathlib import Path

import pytest

from goldthread.aliases import AliasTable
from goldthread.config import load_pack
from goldthread.search import search
from goldthread.store import Store

ROOT = Path(__file__).parents[1]
PACK = ROOT / "packs" / "nrc-xenergy"
STORE = ROOT / "data" / "nrc-xenergy" / "store.sqlite3"
pytestmark = pytest.mark.skipif(not STORE.is_file(), reason="NRC documents not ingested here")


@pytest.fixture(scope="module")
def nrc():
    pack = load_pack(PACK, data_root=ROOT / "data")
    with (PACK / "tests.csv").open(encoding="utf-8", newline="") as fh:
        questions = {row["id"]: row["question"] for row in csv.DictReader(fh)}
    return Store(STORE), AliasTable.from_csv(pack.aliases_path), questions


def hits(nrc, question):
    store, aliases, _ = nrc
    return search(store, aliases, question, k=10)


def flat(text):
    return " ".join(text.split())


def test_q05_named_guide_is_searched(nrc):
    assert any(h.passage.doc_id == "ML20091L698" for h in hits(nrc, nrc[2]["q05"]))


def test_q17_named_report_does_not_filter(nrc):
    assert any(h.passage.doc_id == "ML22327A201" for h in hits(nrc, nrc[2]["q17"]))


def test_q07_paragraph_found_by_citation(nrc):
    assert any(h.passage.heading.endswith("10 CFR 50.34(a)(4)") for h in hits(nrc, nrc[2]["q07"]))


def test_q12_conclusion_found(nrc):
    assert any(h.passage.doc_id == "ML24284A012" and "suitable for referencing" in flat(h.passage.text)
               for h in hits(nrc, nrc[2]["q12"]))


def test_q13_condition_found(nrc):
    assert any("conditions the acceptance of PDC-RFDC 11" in flat(h.passage.text) for h in hits(nrc, nrc[2]["q13"]))


def test_mhtgr_dc_16_row_found(nrc):
    assert any(h.passage.doc_id == "ML17325A611" and h.passage.text.startswith("16 | Containment design.")
               for h in hits(nrc, "What does MHTGR-DC 16 require?"))


def test_no_running_headers_left(nrc):
    assert not [p for p in nrc[0].passages_of("10CFR50", "2026-11-19") if "(enhanced display)" in p.heading]
