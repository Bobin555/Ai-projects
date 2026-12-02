"""Model connectors."""
from __future__ import annotations

import yaml

from goldthread.config import Pack, PackError
from goldthread.models.base import Connector
from goldthread.models.fake import FakeConnector


def get_connector(provider: str, pack: Pack | None = None, client: object | None = None) -> Connector:
    if provider == "fake":
        extractions = {}
        if pack is not None and (pack.root / "fake_extractions.yaml").is_file():
            extractions = yaml.safe_load((pack.root / "fake_extractions.yaml").read_text(encoding="utf-8")) or {}
        return FakeConnector(extractions=extractions)
    if provider == "session":
        from goldthread.models.session import SessionConnector
        if pack is None:
            raise PackError("the session provider needs a pack: its exchange folder lives in the pack's data folder")
        return SessionConnector(pack.data_dir / "exchange")
    if provider == "claude":
        from goldthread.models.claude import ClaudeConnector
        return ClaudeConnector(client)
    raise PackError(f"unknown provider '{provider}'")
