"""Fetch and ingest Word documents (phase 1b, G6)."""
import hashlib

from fixtures.docx import NP, make_docx
from goldthread.fetch import detect_format, fetch_pack
from goldthread.ingest import ingest_pack
from goldthread.store import Store
from test_fetch import load, never, online_pack_dir, write_register  # noqa: F401


def docx_bytes(tmp_path):
    make_docx(tmp_path / "x.docx", [NP("First point.")])
    return (tmp_path / "x.docx").read_bytes()


def test_detect_format(tmp_path):
    assert detect_format(b"%PDF-1.7") == "pdf" and detect_format(docx_bytes(tmp_path)) == "docx"
    assert detect_format(b"<!DOCTYPE html>") is None and detect_format(b"PK\x03\x04junk") is None


def test_word_download_saved_and_pinned(online_pack_dir, tmp_path):
    data = docx_bytes(tmp_path)
    pack = load(online_pack_dir, tmp_path)
    report = fetch_pack(pack, opener=lambda url: data)
    assert report.downloaded == ["DOC-A@r1"] and (pack.data_dir / "cache" / "DOC-A@r1.docx").read_bytes() == data
    assert load(online_pack_dir, tmp_path).register[0].sha256 == hashlib.sha256(data).hexdigest()


def test_html_is_still_refused(online_pack_dir, tmp_path):
    report = fetch_pack(load(online_pack_dir, tmp_path), opener=lambda url: b"<!DOCTYPE html>")
    assert report.failed[0].startswith("DOC-A@r1: download is not a PDF or Word document")


def test_ingest_reads_word_documents(online_pack_dir, tmp_path):
    data = docx_bytes(tmp_path)
    write_register(online_pack_dir, sha=hashlib.sha256(data).hexdigest())
    pack = load(online_pack_dir, tmp_path)
    (pack.data_dir / "cache").mkdir(parents=True)
    (pack.data_dir / "cache" / "DOC-A@r1.docx").write_bytes(data)
    store = Store(tmp_path / "s.sqlite3")
    report = ingest_pack(pack, store)
    assert report.documents == 1 and [p.address for p in store.passages_of("DOC-A", "r1")] == ["DOC-A@r1#para1"]


def test_two_files_for_one_document_are_refused(online_pack_dir, tmp_path):
    write_register(online_pack_dir, sha="x" * 64)
    pack = load(online_pack_dir, tmp_path)
    (pack.data_dir / "cache").mkdir(parents=True)
    for suffix in ("pdf", "docx"):
        (pack.data_dir / "cache" / f"DOC-A@r1.{suffix}").write_bytes(b"x")
    assert ingest_pack(pack, Store(tmp_path / "s.sqlite3")).skipped[0].startswith("DOC-A@r1: two files")


def test_replacing_a_cached_file_of_the_other_format_leaves_one_file(online_pack_dir, tmp_path):
    data = docx_bytes(tmp_path)
    pack = load(online_pack_dir, tmp_path)
    cache = pack.data_dir / "cache"
    cache.mkdir(parents=True)
    (cache / "DOC-A@r1.pdf").write_bytes(b"<!DOCTYPE html>")
    report = fetch_pack(pack, opener=lambda url: data)
    assert report.downloaded == ["DOC-A@r1"] and sorted(p.name for p in cache.glob("DOC-A@r1.*")) == ["DOC-A@r1.docx"]
    assert [p.read_bytes() for p in (cache / "quarantine").iterdir()] == [b"<!DOCTYPE html>"]


def test_fetch_refuses_two_files_for_one_document(online_pack_dir, tmp_path):
    pack = load(online_pack_dir, tmp_path)
    (pack.data_dir / "cache").mkdir(parents=True)
    for suffix in ("pdf", "docx"):
        (pack.data_dir / "cache" / f"DOC-A@r1.{suffix}").write_bytes(b"x")
    assert fetch_pack(pack, opener=never).failed == ["DOC-A@r1: two files (DOC-A@r1.pdf and DOC-A@r1.docx); keep one"]
