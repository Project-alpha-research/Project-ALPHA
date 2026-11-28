"""Response contracts for the ML evaluation, diagnostic and replay tear sheets."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, JsonValue

from alpha_web.api.models import StrictModel

type JsonObject = dict[str, JsonValue]

OpaqueId = Annotated[str, Field(pattern=r"^[0-9a-f]{16,64}$")]


class MlCosts(StrictModel):
    fee_bps: float = Field(ge=0)
    slippage_bps: float = Field(ge=0)


class MlFold(StrictModel):
    fold: int = Field(ge=0)
    train_start: str
    train_end: str
    validation_start: str
    validation_end: str
    test_start: str
    test_end: str


class MlEvaluationScore(StrictModel):
    min: float
    max: float
    mean: float
    std: float


class MlEvaluation(StrictModel):
    # `ml evaluate` keeps the request's version; see ml_contract.SUPPORTED_CONTRACT_SCHEMA_VERSIONS.
    schema_version: Literal[1, 2, 3]
    authority: Literal["diagnostic_only"]
    membership_status: Literal["current_membership_warning", "declared_unverified"]
    rows: int
    symbols: int
    targets: int
    folds: list[int]
    score: MlEvaluationScore
    config_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    worker_lock_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    counterfactual_refit: Literal[False]
    label: str
    diagnostics: JsonObject
    next_required_step: str


class MlDiagnosticVersions(StrictModel):
    worker: str
    pyqlib: str
    lightgbm: str


class MlFeatureCorrection(StrictModel):
    name: Literal["alpha158"]
    version: Literal[2]
    scope: str
    full_alpha158_parity: Literal[False]
    corrected_columns: list[str]
    inherited_v1_columns: list[str]
    warmup: str
    nonfinite: str
    input: str
    upstream: JsonObject
    source_sha256: dict[str, str]
    compatibility_key: str


class MlUpstreamAlpha158(StrictModel):
    """Feature recipe v3: every column and the fold processors come from upstream Qlib."""

    name: Literal["alpha158"]
    version: Literal[3]
    scope: Literal["upstream_alpha158_all_158_columns"]
    upstream_columns: Literal[158]
    legacy_columns: Literal[0]
    feature_config: str
    expression_engine: str
    precision: str
    calendar: str
    vwap: JsonObject
    processors: JsonObject
    warmup: str
    nonfinite: str
    input: str
    upstream: JsonObject
    source_sha256: dict[str, str]
    compatibility_key: str


class MlDiagnosticFeatureRecipe(StrictModel):
    name: Literal[
        "Alpha158-style",
        "Alpha158-style v2 (40 upstream columns; 118 legacy columns)",
        "Alpha158 v3 (upstream Qlib expressions and processors)",
    ]
    feature_count: int
    names: list[str]
    vwap_source: str
    versioned_correction: MlFeatureCorrection | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    upstream_alpha158: MlUpstreamAlpha158 | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class MlDiagnosticLabelRecipe(StrictModel):
    name: Literal["next_session_open_to_open"]
    definition: str
    decision: Literal["close_t"]
    entry: Literal["open_t_plus_1"]


class MlScoreDistribution(MlEvaluationScore):
    q05: float
    q25: float
    q50: float
    q75: float
    q95: float


class MlIcPoint(StrictModel):
    target_ts: str
    ic: float | None
    rank_ic: float | None
    sample_count: int = Field(ge=1)


class MlIcDiagnostics(StrictModel):
    mean: float | None
    rank_mean: float | None
    by_target: list[MlIcPoint]


class MlQuantileReturn(StrictModel):
    quantile: int = Field(ge=1, le=5)
    mean_return: float | None
    observations: int = Field(ge=0)


class MlPortfolioPoint(StrictModel):
    target_ts: str
    gross_return: float
    costed_return: float
    benchmark_return: float
    excess_return: float
    turnover: float
    gross_equity: float
    costed_equity: float
    benchmark_equity: float


class MlDiagnosticPortfolio(StrictModel):
    selection: Literal["long_only_top_quintile_equal_weight"]
    declared_costs: MlCosts
    periods: int = Field(ge=0)
    gross_total_return: float
    costed_total_return: float
    benchmark_total_return: float
    costed_excess_total_return: float
    mean_turnover: float | None
    timeline: list[MlPortfolioPoint]


class MlFeatureImportance(StrictModel):
    feature: str
    mean_gain: float
    mean_split_count: float


class MlFoldNormalization(StrictModel):
    method: Literal["train_only_median_then_zscore", "qlib_processors_v3"]
    statistics_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    all_missing_train_features: int = Field(ge=0)


class MlFoldBoundaries(StrictModel):
    train_start: str
    train_end: str
    validation_start: str
    validation_end: str
    test_start: str
    test_end: str


class MlFoldDiagnostic(StrictModel):
    model_backend: str | None = None
    resolved_parameters: dict[str, JsonValue] | None = None
    backend_versions: dict[str, str] | None = None
    importance_kind: str | None = None
    fold: int
    fit_count: Literal[1, 2, 3, 4, 5, 6]
    train_rows: int
    validation_rows: int
    test_rows: int
    best_iteration: int
    model_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    normalization: MlFoldNormalization
    training_history: dict[str, dict[str, list[float]]]
    boundaries: MlFoldBoundaries


class MlDiagnosticState(StrictModel):
    score_status: Literal["degenerate", "ties_present", "nondegenerate"]
    reason: str
    degenerate_cross_sections: int = Field(ge=0)
    tied_cross_sections: int = Field(ge=0)
    quantile_cross_sections: int = Field(ge=0)


class MlTearSheet(StrictModel):
    diagnostic_state: MlDiagnosticState | None = None
    model_backend: str | None = None
    model_parameters: dict[str, JsonValue] | None = None
    backend_versions: dict[str, str] | None = None
    adapter_source_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    available: bool
    exchange_id: OpaqueId
    authority: str
    label: str
    membership_status: Literal["current_membership_warning", "declared_unverified"] | None
    counterfactual_refit: bool
    versions: MlDiagnosticVersions | None
    feature_recipe: MlDiagnosticFeatureRecipe | None
    label_recipe: MlDiagnosticLabelRecipe | None
    score_distribution: MlScoreDistribution | None
    ic: MlIcDiagnostics | None
    quantile_returns: list[MlQuantileReturn]
    portfolio: MlDiagnosticPortfolio | None
    feature_importance: list[MlFeatureImportance]
    feature_importance_truncated: bool
    folds: list[MlFoldDiagnostic]
    timeline_total: int
    timeline_offset: int
    timeline_limit: int
    timeline_has_more: bool


class MlReplayPeriod(StrictModel):
    fold: int
    target_ts: str
    exit_ts: str
    gross_return: float
    net_return: float
    benchmark_return: float
    excess_return: float
    turnover: float
    fees: float
    slippage_cost: float


class MlReplayTearSheet(StrictModel):
    run_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    authority: Literal["alpha_canonical_execution_and_validation"]
    label: str
    config_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    worker_lock_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    universe: list[str]
    universe_membership: Literal["point_in_time", "current_membership"]
    survivorship_warning: str | None
    metrics: dict[str, float | None]
    validation: JsonObject
    promotion_eligible: bool
    counterfactual_refit: bool
    prediction_rows: int
    signal_rows: int
    selected_signals: int
    folds: list[MlFold]
    periods: list[MlReplayPeriod]
    periods_total: int
    periods_limit: int
    periods_offset: int
    periods_has_more: bool
    artifact_provenance: dict[str, str]
