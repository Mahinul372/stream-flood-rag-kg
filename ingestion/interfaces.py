"""Source adapter interface for River Severn ingestion.

Concrete bounded clients live in ``ea_realtime``, ``ea_hydrology``
and ``nrfa``.  All three are keyless official APIs; access is not
gated, but every request is bounded and provenance-carrying, and the
NRFA client additionally enforces its licence guard.
"""

from __future__ import annotations

from typing import Iterable, Protocol, runtime_checkable

from common.events import EventEnvelope


class AccessNotConfigured(RuntimeError):
    """A source cannot be ingested yet; `blockers` lists exactly why."""

    def __init__(self, source: str, blockers: Iterable[str]) -> None:
        self.source = source
        self.blockers = tuple(blockers)
        joined = "; ".join(self.blockers)
        super().__init__(f"{source} access is not configured: {joined}")


@runtime_checkable
class SourceAdapter(Protocol):
    """Anything that can yield validated envelopes from one source."""

    source_name: str

    def fetch(self) -> Iterable[EventEnvelope]:
        ...
