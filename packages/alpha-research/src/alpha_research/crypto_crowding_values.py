"""Crypto crowding observation, event, estimate, diagnostic, evaluation and D0 acceptance values."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

from alpha_core import DataError

type CryptoEvidenceZone = Literal["D1", "D2"]
type CryptoCrowdingStatus = Literal["EVALUATED", "INCONCLUSIVE"]

_OBSERVATION_SCHEMA: Final = "CryptoCrowdingObservationV1"
_RESULT_SCHEMA: Final = "CryptoCrowdingEvaluationV1"


def _utc(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DataError(f"crypto crowding {label} must be timezone-aware")
    return value.astimezone(UTC)


def _finite(value: float, label: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise DataError(f"crypto crowding {label} must be finite")
    result = float(value)
    if positive and result <= 0:
        raise DataError(f"crypto crowding {label} must be positive")
    return result


@dataclass(frozen=True)
class CryptoCrowdingObservationV1:
    funding_time: datetime
    funding_available_at: datetime
    funding_rate: float
    open_interest: float
    open_interest_available_at: datetime
    premium: float
    premium_available_at: datetime
    entry_time: datetime
    entry_available_at: datetime
    entry_mark: float
    entry_index: float
    exit_time: datetime
    exit_available_at: datetime
    exit_mark: float
    exit_index: float
    long_short_ratio: float | None
    recent_trend: float
    recent_volatility: float
    regime: str
    diagnostics_available_at: datetime
    correction_lineage: tuple[str, ...] = ()
    schema: str = _OBSERVATION_SCHEMA
    schema_version: Literal[1] = 1

    def __post_init__(self) -> None:
        for field in (
            "funding_time",
            "funding_available_at",
            "open_interest_available_at",
            "premium_available_at",
            "entry_time",
            "entry_available_at",
            "exit_time",
            "exit_available_at",
            "diagnostics_available_at",
        ):
            object.__setattr__(self, field, _utc(getattr(self, field), field))
        for field in ("funding_rate", "premium", "recent_trend", "recent_volatility"):
            object.__setattr__(self, field, _finite(getattr(self, field), field))
        for field in ("open_interest", "entry_mark", "entry_index", "exit_mark", "exit_index"):
            object.__setattr__(self, field, _finite(getattr(self, field), field, positive=True))
        if self.long_short_ratio is not None:
            object.__setattr__(
                self,
                "long_short_ratio",
                _finite(self.long_short_ratio, "long_short_ratio", positive=True),
            )
        if not isinstance(self.regime, str) or not self.regime.strip():
            raise DataError("crypto crowding regime must be a non-empty string")
        if not isinstance(self.correction_lineage, tuple) or any(
            not isinstance(item, str) or not item.strip() for item in self.correction_lineage
        ):
            raise DataError("crypto crowding correction lineage is invalid")
        if self.schema != _OBSERVATION_SCHEMA or self.schema_version != 1:
            raise DataError("crypto crowding observation schema is invalid")
        if (
            max(
                self.funding_available_at,
                self.open_interest_available_at,
                self.premium_available_at,
                self.diagnostics_available_at,
            )
            > self.funding_time
        ):
            raise DataError("crypto crowding event input is not point-in-time available")
        if self.entry_time != self.funding_time + timedelta(hours=1):
            raise DataError("crypto crowding entry is not the first complete hourly bar")
        if self.entry_available_at > self.entry_time or self.exit_available_at > self.exit_time:
            raise DataError("crypto crowding price input is not point-in-time available")
        if self.exit_time <= self.entry_time:
            raise DataError("crypto crowding outcome boundary is invalid")


@dataclass(frozen=True)
class CryptoCrowdingEventV1:
    observation_index: int
    funding_time: datetime
    entry_time: datetime
    exit_time: datetime
    funding_rate: float
    funding_threshold: float
    percentile: float
    open_interest_change_24h: float
    premium: float
    mark_minus_index_return: float
    clears_practical_hurdle: bool


@dataclass(frozen=True)
class CryptoCrowdingEstimateV1:
    estimate: float
    ci_lower: float
    ci_upper: float
    p_value: float
    matched_pairs: int
    unmatched_events: int
    effective_week_clusters: int
    low_cluster_count: bool


@dataclass(frozen=True)
class CryptoCrowdingSensitivityV1:
    percentile: float
    event_count: int
    p_value: float | None
    adjusted_p_value: float | None
    rejected: bool | None


@dataclass(frozen=True)
class CryptoCrowdingShiftedPlaceboV1:
    shift_count: int
    observed_mean: float
    placebo_mean: float
    two_sided_p_value: float


@dataclass(frozen=True)
class CryptoCrowdingLongShortDiagnosticV1:
    event_mean: float
    non_event_mean: float
    event_count: int
    non_event_count: int
    missing_count: int


@dataclass(frozen=True)
class CryptoCrowdingRegimeDiagnosticV1:
    regime: str
    event_count: int
    mean_outcome: float


@dataclass(frozen=True)
class CryptoCrowdingEvaluationV1:
    evidence_zone: CryptoEvidenceZone
    plan_fingerprint: str
    status: CryptoCrowdingStatus
    primary_events: tuple[CryptoCrowdingEventV1, ...]
    sensitivity_event_counts: tuple[tuple[float, int], ...]
    blockers: tuple[str, ...]
    primary_estimate: CryptoCrowdingEstimateV1 | None = None
    sensitivity_results: tuple[CryptoCrowdingSensitivityV1, ...] = ()
    shifted_date_placebo: CryptoCrowdingShiftedPlaceboV1 | None = None
    long_short_diagnostic: CryptoCrowdingLongShortDiagnosticV1 | None = None
    regime_diagnostics: tuple[CryptoCrowdingRegimeDiagnosticV1, ...] = ()
    schema: str = _RESULT_SCHEMA
    schema_version: Literal[1] = 1

    @property
    def primary_event_count(self) -> int:
        return len(self.primary_events)


@dataclass(frozen=True)
class CryptoCrowdingD0AcceptanceV1:
    operator_fingerprint: str
    fixture_definition_sha256: str
    planted_event_count: int
    null_event_count: int
    confounded_event_count: int
    confounder_recorded: bool
    future_poison_rejected: bool
    missing_required_suppressed: bool
    correction_lineage_preserved: bool
    correction_changes_result: bool
    insufficient_sample_blocker: bool
    schema: str = "CryptoCrowdingD0AcceptanceV1"
    schema_version: Literal[1] = 1

    @property
    def passed(self) -> bool:
        return (
            self.planted_event_count == 1
            and self.null_event_count == 0
            and self.confounded_event_count == 1
            and self.confounder_recorded
            and self.future_poison_rejected
            and self.missing_required_suppressed
            and self.correction_lineage_preserved
            and self.correction_changes_result
            and self.insufficient_sample_blocker
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "schema_version": self.schema_version,
            "operator_fingerprint": self.operator_fingerprint,
            "fixture_definition_sha256": self.fixture_definition_sha256,
            "planted_event_count": self.planted_event_count,
            "null_event_count": self.null_event_count,
            "confounded_event_count": self.confounded_event_count,
            "confounder_recorded": self.confounder_recorded,
            "future_poison_rejected": self.future_poison_rejected,
            "missing_required_suppressed": self.missing_required_suppressed,
            "correction_lineage_preserved": self.correction_lineage_preserved,
            "correction_changes_result": self.correction_changes_result,
            "insufficient_sample_blocker": self.insufficient_sample_blocker,
            "passed": self.passed,
            "evidence_zone": "D0",
            "real_market_evidence": False,
            "eligible_for_holdout_or_execution": False,
        }
