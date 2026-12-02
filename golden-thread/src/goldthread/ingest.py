"""Load a pack's registered documents into the store, checking checksums first."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from goldthread.config import Pack
from goldthread.core import DocumentEntry, Passage, TableLabelRule
from goldthread.docx_reader import read_docx
from goldthread.reader import read_pdf
from goldthread.store import Store


@dataclass
class IngestReport:
    documents: int = 0
    passages: int = 0
    flagged: list[str] = field(default_factory=list)  # addresses of no_text and withheld passages
    skipped: list[str] = field(default_factory=list)  # "<doc_id>@<rev>: <reason>"


@dataclass(frozen=True)
class ReadSettings:
    """How the reader treats one document: the pack's withheld markers and the layout's own numbering."""
    withheld_patterns: tuple[str, ...] = ()
    structure: str = ""
    citation_prefix: str = ""
    table_labels: tuple[TableLabelRule, ...] = ()


def read_settings(pack: Pack, entry: DocumentEntry) -> ReadSettings:
    recipe = pack.layouts.get(entry.layout)
    return ReadSettings(tuple(pack.withheld_patterns), recipe.structure if recipe else "",
                        recipe.citation_prefix if recipe else "", tuple(pack.table_labels))


DOCUMENT_FORMATS = ("pdf", "docx")


def source_path(pack: Pack, entry: DocumentEntry, fmt: str = "pdf") -> Path:
    folder = pack.source_dir if pack.offline else pack.data_dir / "cache"
    if folder is None:
        raise ValueError(f"offline pack '{pack.name}' has no source_dir")
    return folder / f"{entry.key}.{fmt}"


def find_sources(pack: Pack, entry: DocumentEntry) -> list[Path]:
    """The document's files present: <key>.pdf and/or <key>.docx."""
    return [p for p in (source_path(pack, entry, fmt) for fmt in DOCUMENT_FORMATS) if p.is_file()]


def read_document(path: Path, entry: DocumentEntry, settings: ReadSettings) -> list[Passage]:
    if path.suffix == ".docx":
        return read_docx(path, entry, settings.withheld_patterns)
    return read_pdf(path, entry, settings.withheld_patterns, structure=settings.structure,
                    citation_prefix=settings.citation_prefix, table_labels=settings.table_labels)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ingest_pack(pack: Pack, store: Store) -> IngestReport:
    report = IngestReport()
    for entry in pack.register:
        sources = find_sources(pack, entry)
        if not sources:
            report.skipped.append(f"{entry.key}: file missing")
            continue
        if len(sources) > 1:
            report.skipped.append(f"{entry.key}: two files ({' and '.join(p.name for p in sources)}); keep one")
            continue
        path = sources[0]
        if not entry.sha256:
            report.skipped.append(f"{entry.key}: no checksum recorded; run fetch")
            continue
        if sha256_of(path) != entry.sha256:
            report.skipped.append(f"{entry.key}: checksum mismatch")
            continue
        try:
            passages = read_document(path, entry, read_settings(pack, entry))
        except Exception as exc:  # a damaged or non-PDF file must not stop the other documents
            report.skipped.append(f"{entry.key}: unreadable PDF ({type(exc).__name__}: {exc})")
            continue
        store.upsert_document(entry)
        store.replace_passages(entry.doc_id, entry.revision, passages)
        report.documents += 1
        report.passages += len(passages)
        report.flagged.extend(p.address for p in passages if p.kind in ("no_text", "withheld"))
    return report
