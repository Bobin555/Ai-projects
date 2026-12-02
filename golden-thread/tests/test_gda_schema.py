"""GDA schema support: several codes per link field, several link types per coverage rule (phase 1b)."""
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
