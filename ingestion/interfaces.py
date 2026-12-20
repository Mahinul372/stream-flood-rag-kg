"""Source adapter interfaces — gated, with no endpoint construction.

Phase 1 audit (DATA_AUDIT.md) status: FFWC developer documentation is
registration-gated, NASA numeric access needs Earthdata Login + GES DISC
authorization, and ReliefWeb needs a pre-approved API `appname`.
Until those gates pass, every adapter here raises AccessNotConfigured
carrying the exact audit blockers. No endpoint, auth scheme, or response
schema is guessed anywhere in this module.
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


class _GatedAdapter:
    """Base for adapters whose access gate has not passed."""

    source_name: str = ""
    blockers: tuple[str, ...] = ()

    def fetch(self) -> Iterable[EventEnvelope]:
        raise AccessNotConfigured(self.source_name, self.blockers)


class FFWCAdapter(_GatedAdapter):
    """FFWC/BWDB river observations. Gated on registration (audit §1)."""

    source_name = "FFWC/BWDB"
    blockers = (
        "developer documentation is provided only upon registration",
        "endpoint paths and HTTP methods unverified",
        "authentication mechanism unverified",
        "response schema unverified",
        "historical depth and granularity unverified",
        "station coordinates unverified for 9 of 10 Jamuna stations "
        "(conflicting values for the tenth)",
        "timezone convention unverified",
        "warning message/severity schema unverified",
        "update cadence and rate limits unverified",
        "danger-level history and datum consistency unverified",
        "licence, attribution, and redistribution terms unverified",
    )


class NASAIMERGAdapter(_GatedAdapter):
    """NASA GPM IMERG rainfall. Gated on Earthdata access (audit section 2)."""

    source_name = "NASA GPM IMERG"
    blockers = (
        "Earthdata Login required for numeric granule download",
        "NASA GESDISC DATA ARCHIVE authorization required",
        "no numeric IMERG sample downloaded or schema/unit-validated yet",
        "exact request syntax to be taken from current GES DISC guidance "
        "after authorization, not guessed",
        "station coordinates and FFWC timezone unverified, so rainfall "
        "matching cannot be implemented defensibly yet",
    )


class ReliefWebAdapter(_GatedAdapter):
    """ReliefWeb flood reports. Gated on approved appname (audit section 3)."""

    source_name = "ReliefWeb"
    blockers = (
        "pre-approved API appname required for every API call",
        "no ReliefWeb corpus or verified Bangladesh/Jamuna report count "
        "obtained yet",
        "Jamuna relevance is not an official geographic tag and must be "
        "derived from text with provenance",
        "reuse/redistribution restricted; rights review required before "
        "publishing report text",
    )


# Backwards-friendly aliases naming the audit sources plainly.
NASAAdapter = NASAIMERGAdapter

GATED_ADAPTERS = (FFWCAdapter, NASAIMERGAdapter, ReliefWebAdapter)
