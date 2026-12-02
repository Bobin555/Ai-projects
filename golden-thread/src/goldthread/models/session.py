"""Model steps answered in a Claude Code session: requests and answers are exchanged as JSON files.

For each model call the connector writes `<call id>.request.json` into the pack's exchange folder and stops with
AwaitingResponse. The session reads the request and writes `<call id>.response.json` beside it. Running the same
command again (or resuming the run) finds the response and returns it, and the engine then parses, verifies, flags
and audits it exactly as it would an API reply. Call ids are hashed from the request, so the same request always
maps to the same files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from goldthread.core import ModelSpec, Usage
from goldthread.models.base import Prompt, RawAnswer, RawBlock, RawCitation, RawStructured

ANSWER_FORMAT = (
    'Write <call_id>.response.json beside this file: {"served_by": "<the model answering>", "stop_reason": '
    '"end_turn", "blocks": [{"text": "<one statement>", "citations": [{"address": "<a passage address>", '
    '"quote": "<words copied exactly from that passage>"}]}]}. Use only the passages. If they do not answer the '
    'question, reply with one block whose text is NOT_FOUND and no citations.'
)
STRUCTURED_FORMAT = (
    'Write <call_id>.response.json beside this file: {"served_by": "<the model answering>", "stop_reason": '
    '"end_turn", "data": <an object matching "schema">}. Quotes must be copied exactly from the passages.'
)


class AwaitingResponse(Exception):
    """A model call whose answer has not been written yet."""

    def __init__(self, request: Path):
        super().__init__(f"waiting for an answer to {request}")
        self.request = request


class SessionConnector:
    provider = "session"
    hosted = True  # the session runs in Anthropic's cloud, so offline packs refuse it
    billed = False  # no per-token cost: it counts against the user's Claude plan
    fallback = False

    def __init__(self, exchange_dir: Path | None):
        self.exchange_dir = Path(exchange_dir) if exchange_dir is not None else None

    def call_id(self, job: str, prompt: Prompt) -> str:
        key = json.dumps({"job": job, "system": prompt.system, "user_text": prompt.user_text,
                          "addresses": [p.address for p in prompt.passages], "schema": prompt.schema},
                         sort_keys=True, default=str)
        return f"{job}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"

    def estimate_input_tokens(self, spec: ModelSpec, prompt: Prompt) -> int:
        chars = (len(prompt.system) + len(prompt.user_text) + sum(len(p.text) for p in prompt.passages)
                 + len(json.dumps(prompt.schema or {})))
        return chars // 4

    def _exchange(self, job: str, prompt: Prompt) -> dict:
        """The parsed response ({} when it is malformed), or AwaitingResponse after writing the request."""
        call = self.call_id(job, prompt)
        request = self.exchange_dir / f"{call}.request.json"
        response = self.exchange_dir / f"{call}.response.json"
        if response.is_file():
            try:
                body = json.loads(response.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}
            return body if isinstance(body, dict) else {}
        self.exchange_dir.mkdir(parents=True, exist_ok=True)
        if not request.is_file():
            payload: dict = {"call_id": call, "job": job, "system": prompt.system, "user_text": prompt.user_text,
                             "respond_with": (ANSWER_FORMAT if job == "answer" else STRUCTURED_FORMAT)
                             .replace("<call_id>", call)}
            if job == "answer":
                payload["passages"] = [{"address": p.address, "title": prompt.titles.get(p.address, ""),
                                        "heading": p.heading, "text": p.text} for p in prompt.passages]
            if prompt.schema is not None:
                payload["schema"] = prompt.schema
            request.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        raise AwaitingResponse(request)

    def _usage(self, spec: ModelSpec, prompt: Prompt, body: dict) -> Usage:
        return Usage(self.estimate_input_tokens(spec, prompt), len(json.dumps(body, default=str)) // 4)

    def answer(self, spec: ModelSpec, prompt: Prompt) -> RawAnswer:
        body = self._exchange("answer", prompt)
        served_by, usage = str(body.get("served_by") or "session"), self._usage(spec, prompt, body)
        invalid = RawAnswer((), "invalid_response", served_by, False, usage)
        if not isinstance(body.get("blocks"), list):
            return invalid
        blocks = []
        for block in body["blocks"]:
            if not isinstance(block, dict) or not isinstance(block.get("text"), str):
                return invalid
            citations = []
            for c in block.get("citations") or []:
                if not isinstance(c, dict) or not isinstance(c.get("address"), str) or not isinstance(c.get("quote"), str):
                    return invalid
                citations.append(RawCitation(c["address"], c["quote"]))
            blocks.append(RawBlock(block["text"], tuple(citations)))
        return RawAnswer(tuple(blocks), str(body.get("stop_reason") or "end_turn"), served_by, False, usage)

    def structured(self, spec: ModelSpec, prompt: Prompt) -> RawStructured:
        job = "judge" if "verdict" in ((prompt.schema or {}).get("properties") or {}) else "extract"
        body = self._exchange(job, prompt)
        served_by, usage = str(body.get("served_by") or "session"), self._usage(spec, prompt, body)
        if not isinstance(body.get("data"), dict):
            return RawStructured({}, "invalid_response", served_by, False, usage)
        return RawStructured(body["data"], str(body.get("stop_reason") or "end_turn"), served_by, False, usage)
