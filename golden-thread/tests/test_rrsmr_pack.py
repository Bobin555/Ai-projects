"""The rrsmr-gda pack: Rolls-Royce SMR electrical power (phase 1b, G7)."""
from pathlib import Path

from goldthread.aliases import AliasTable
from goldthread.config import load_pack

PACK = Path(__file__).parents[1] / "packs" / "rrsmr-gda"
KEYS = {"ONR-SAPS-2014@rev1", "SMR0004294@rev4", "SMR0004010@issue1", "SMR0004010@rev4", "ONRW-2126615823-3090@issue2",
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


def test_withheld_patterns_spare_system_codes(tmp_path):
    import re
    patterns = [re.compile(p) for p in load_pack(PACK, data_root=tmp_path).withheld_patterns]
    for printed in ("Authored by: [Redacted]", "| See Teamcenter | {REDACTED} |"):  # ONR and Rolls-Royce SMR markers
        assert any(p.search(printed) for p in patterns)
    for code in ("[BD_]", "[MK]", "[JN1]", "[BM_ BP_ BQ_]", "[Document No]"):  # the E3S chapters' system codes
        assert not any(p.search(code) for p in patterns)
