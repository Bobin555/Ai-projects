"""All packs under one data root share one spend ledger (phase 1b, G8)."""
import shutil
import sqlite3

import goldthread.cli as cli


def test_packs_share_one_ledger(synthetic_pack, tmp_path, capsys):
    second = tmp_path / "packs" / "second"
    shutil.copytree(synthetic_pack.root, second)
    meta = second / "pack.yaml"
    meta.write_text(meta.read_text().replace("name: synthetic", "name: second"))
    data = tmp_path / "data"
    for root in (synthetic_pack.root, second):
        cli.main(["--pack", str(root), "--data-root", str(data), "ingest"])
        cli.main(["--pack", str(root), "--data-root", str(data), "ask", "What is the fuel temperature limit?"])
    capsys.readouterr()
    assert not (data / "synthetic" / "ledger.sqlite3").exists()
    rows = sqlite3.connect(data / "ledger.sqlite3").execute("SELECT COUNT(DISTINCT run_id) FROM spend").fetchone()
    assert rows[0] == 2
