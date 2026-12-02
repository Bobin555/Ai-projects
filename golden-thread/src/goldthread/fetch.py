"""Download registered documents into the pack's cache, recording or verifying checksums."""
from __future__ import annotations

import hashlib
import io
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from goldthread.config import Pack, update_register_checksum
from goldthread.ingest import find_sources, source_path

USER_AGENT = "golden-thread/0.1"


class OfflineError(Exception):
    """Raised when a network operation is attempted for an offline pack."""


@dataclass
class FetchReport:
    downloaded: list[str] = field(default_factory=list)
    recorded_checksums: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    already_present: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)  # "<doc_id>@<rev>: <reason>"
    quarantined: list[str] = field(default_factory=list)  # cached files moved aside, never deleted: "<key>: <why>"


NOT_A_DOCUMENT = "is not a PDF or Word document"


def detect_format(data: bytes) -> str | None:
    """"pdf", "docx" or None, from the content itself, never from a file name or a server's say-so."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return "docx" if "word/document.xml" in z.namelist() else None
        except (zipfile.BadZipFile, EOFError, ValueError, OSError):
            return None
    return None


def _quarantine(cache: Path, key: str, data: bytes) -> Path:
    """Keep bytes aside under a name that includes their checksum, so nothing quarantined is ever overwritten."""
    folder = cache / "quarantine"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{key}.{hashlib.sha256(data).hexdigest()[:12]}.{detect_format(data) or 'bin'}"
    path.write_bytes(data)
    return path


def http_get(url: str, timeout: float = 60.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_pack(pack: Pack, opener: Callable[[str], bytes] = http_get) -> FetchReport:
    if pack.offline:
        raise OfflineError("offline pack: fetch is disabled")
    report = FetchReport()
    cache = pack.data_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    for entry in pack.register:
        key = entry.key
        sources = find_sources(pack, entry)
        if len(sources) > 1:
            report.failed.append(f"{key}: two files ({' and '.join(p.name for p in sources)}); keep one")
            continue
        current = sources[0] if sources else None
        cached = current.read_bytes() if current else None
        problem = ""  # what is wrong with the cached file; it is replaced only by a good download
        if cached is not None:
            present = hashlib.sha256(cached).hexdigest()
            known = detect_format(cached) is not None
            if known and entry.sha256 == present:
                report.already_present.append(key)
                continue
            if known and not entry.sha256:
                update_register_checksum(pack, entry.doc_id, entry.revision, present)
                report.recorded_checksums.append(key)
                report.already_present.append(key)
                continue
            if entry.sha256 == present:  # the register pinned something that is not a document
                report.failed.append(f"{key}: cached file matches the register checksum but {NOT_A_DOCUMENT}; "
                                     "the register checksum is wrong: clear it and run fetch again")
                continue
            problem = "does not match the register checksum" if known else NOT_A_DOCUMENT
        kept = f"{key}: cached file {problem}; left in place" if problem else ""
        if not entry.url:
            report.failed += [f"{key}: no url in register"] + ([kept] if kept else [])
            continue
        try:
            data = opener(entry.url)
        except (urllib.error.URLError, OSError) as exc:
            report.failed += [f"{key}: download failed: {exc}"] + ([kept] if kept else [])
            continue
        fmt = detect_format(data)
        if fmt is None:
            report.failed += [f"{key}: download {NOT_A_DOCUMENT} (starts {data[:20]!r}); not saved"] + ([kept] if kept else [])
            continue
        digest = hashlib.sha256(data).hexdigest()
        if entry.sha256 and digest != entry.sha256:
            _quarantine(cache, key, data)
            report.mismatched.append(key)
            if kept:
                report.failed.append(kept)
            continue
        target = source_path(pack, entry, fmt)
        if cached is not None:
            moved = _quarantine(cache, key, cached)
            report.quarantined.append(f"{key}: cached file {problem}; moved to {moved}")
            if current != target:  # kept in quarantine; a second file for one document would block ingest
                current.unlink()
        partial = target.with_name(target.name + ".part")
        partial.write_bytes(data)
        partial.replace(target)
        report.downloaded.append(key)
        if not entry.sha256:
            update_register_checksum(pack, entry.doc_id, entry.revision, digest)
            report.recorded_checksums.append(key)
    return report
