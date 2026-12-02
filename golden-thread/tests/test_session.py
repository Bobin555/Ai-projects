"""Session connector: model requests and answers exchanged as files (phase 1b, G10)."""
import json

import pytest
import yaml

import goldthread.cli as cli
from goldthread.aliases import AliasTable
from goldthread.answerer import ask
from goldthread.audit import AuditLog
from goldthread.budget import BudgetGuard, Ledger, PriceTable
from goldthread.config import PackError, load_pack
from goldthread.core import Budget
from goldthread.extractor import extract_pack
from goldthread.models.base import Prompt
from goldthread.models.session import AwaitingResponse, SessionConnector

Q = "What is the fuel temperature limit?"


@pytest.fixture
def session_pack(synthetic_pack_dir, synthetic_pack, tmp_path):
    p = synthetic_pack.root / "pack.yaml"
    p.write_text(p.read_text().replace("offline: true", "offline: false").replace("provider: fake", "provider: session"))
    return load_pack(synthetic_pack.root, data_root=tmp_path / "data")


def env(pack, store, tmp_path):
    guard = BudgetGuard(Budget(0, 0), Ledger(tmp_path / "l.sqlite3"), PriceTable.load(), "run-s")
    return SessionConnector(pack.data_dir / "exchange"), guard, AuditLog(tmp_path / "a.jsonl")


def respond(request, body):
    request.with_name(request.name.replace(".request.json", ".response.json")).write_text(json.dumps(body))


def test_extraction_waits_then_imports(session_pack, store, tmp_path):
    conn, guard, audit = env(session_pack, store, tmp_path)
    first = extract_pack(session_pack, store, conn, session_pack.models["extract"], guard, audit, "run-s")
    assert first.waiting and first.chunks_done == 0
    requests = {json.loads(p.read_text())["user_text"].splitlines()[0]: p for p in conn.exchange_dir.glob("*.request.json")}
    fake = yaml.safe_load((session_pack.root / "fake_extractions.yaml").read_text())
    respond(requests["CHUNK: SYN-SE@r1#0"], {"served_by": "claude-opus-5-5 (session)", "stop_reason": "end_turn",
                                             "data": {"records": fake["SYN-SE@r1#0"]}})
    second = extract_pack(session_pack, store, conn, session_pack.models["extract"], guard, audit, "run-s", resume=True)
    assert second.chunks_done == 1 and "SYN-SE@r1#0" not in second.waiting
    assert {r.type for r in store.records()} == {"Finding", "Condition"}
    assert store.records("Finding")[0].extracted_by == "claude-opus-5-5 (session)"


def test_ask_waits_then_imports(session_pack, store, tmp_path):
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    with pytest.raises(AwaitingResponse) as waiting:
        ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    request = json.loads(waiting.value.request.read_text())
    p = next(x for x in request["passages"] if "1650 C" in x["text"])
    respond(waiting.value.request, {"served_by": "claude-opus-5-5 (session)", "stop_reason": "end_turn", "blocks": [
        {"text": "The limit is 1650 C.", "citations": [{"address": p["address"], "quote": "The fuel temperature limit is 1650 C."}]}]})
    answer = ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    assert answer.kind == "answer" and answer.statements[0].status == "verified"


def test_malformed_response_is_incomplete_not_a_crash(session_pack, store, tmp_path):  # Review Focus 2
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    with pytest.raises(AwaitingResponse) as waiting:
        ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a")
    waiting.value.request.with_name(waiting.value.request.name.replace(".request", ".response")).write_text("{not json")
    assert ask(session_pack, store, aliases, conn, session_pack.models["answer"], guard, audit, Q, "run-a").kind == "incomplete"


def test_call_ids_are_stable():
    conn = SessionConnector(None)
    a, b = Prompt("S", "U"), Prompt("S", "U2")
    assert conn.call_id("answer", a) == conn.call_id("answer", Prompt("S", "U")) != conn.call_id("answer", b)


def test_offline_pack_refuses_session(synthetic_pack_dir):
    p = synthetic_pack_dir / "pack.yaml"
    p.write_text(p.read_text().replace("provider: fake", "provider: session"))
    with pytest.raises(PackError, match="offline pack cannot use hosted provider 'session'"):
        load_pack(synthetic_pack_dir)


def test_cli_extract_waiting_exits_4(session_pack, tmp_path, capsys):
    import shutil
    args = ["--pack", str(session_pack.root), "--data-root", str(tmp_path / "cli-data")]
    shutil.copytree(session_pack.root / "source", tmp_path / "cli-data" / "synthetic" / "cache")  # online packs read the cache
    cli.main(args + ["ingest"])
    code = cli.main(args + ["extract"])
    out = capsys.readouterr()
    assert code == 4 and "extract --resume" in out.out + out.err


def test_eval_skips_judge_in_session_runs(session_pack, store, tmp_path):
    from goldthread.evaluate import run_eval
    conn, guard, audit = env(session_pack, store, tmp_path)
    aliases = AliasTable.from_csv(session_pack.aliases_path)
    first = run_eval(session_pack, store, aliases, {"answer": conn, "judge": conn}, guard, audit, "run-e")
    assert first.stopped.startswith("waiting for") and first.remaining
    for request in conn.exchange_dir.glob("answer-*.request.json"):
        body = json.loads(request.read_text())
        p = next((x for x in body["passages"] if "1650 C" in x["text"]), None)
        blocks = ([{"text": "The limit is 1650 C.", "citations": [{"address": p["address"],
                                                                  "quote": "The fuel temperature limit is 1650 C."}]}]
                  if body["user_text"] == Q and p else [{"text": "NOT_FOUND", "citations": []}])
        respond(request, {"served_by": "s", "stop_reason": "end_turn", "blocks": blocks})
    second = run_eval(session_pack, store, aliases, {"answer": conn, "judge": conn}, guard, audit, "run-e", resume=True)
    assert second.stopped is None and next(r for r in second.results if r.id == "q1").judge == "not judged"
    assert not list(conn.exchange_dir.glob("judge-*.request.json"))
