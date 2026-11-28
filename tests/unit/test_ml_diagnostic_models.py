"""The ML diagnostic response contracts live in api/ml_diagnostic_models.py."""

from __future__ import annotations

import importlib
from pathlib import Path

from fastapi.routing import APIRoute

from alpha_web.api import ml

NEW_MODULE = "alpha_web.api.ml_diagnostic_models"
REPO = Path(__file__).resolve().parents[2]
API_DIR = REPO / "apps" / "alpha-web" / "src" / "alpha_web" / "api"

MOVED = (
    "OpaqueId",
    "MlCosts",
    "MlFold",
    "MlEvaluationScore",
    "MlEvaluation",
    "MlDiagnosticVersions",
    "MlFeatureCorrection",
    "MlUpstreamAlpha158",
    "MlDiagnosticFeatureRecipe",
    "MlDiagnosticLabelRecipe",
    "MlScoreDistribution",
    "MlIcPoint",
    "MlIcDiagnostics",
    "MlQuantileReturn",
    "MlPortfolioPoint",
    "MlDiagnosticPortfolio",
    "MlFeatureImportance",
    "MlFoldNormalization",
    "MlFoldBoundaries",
    "MlFoldDiagnostic",
    "MlDiagnosticState",
    "MlTearSheet",
    "MlReplayPeriod",
    "MlReplayTearSheet",
)


def test_moved_names_are_defined_in_new_module() -> None:
    module = importlib.import_module(NEW_MODULE)
    for name in MOVED:
        assert hasattr(module, name), name
        value: object = getattr(module, name)
        if isinstance(value, type):
            assert value.__module__ == NEW_MODULE, name


def test_new_module_does_not_import_ml_router() -> None:
    text = (API_DIR / "ml_diagnostic_models.py").read_text(encoding="utf-8")
    assert "from alpha_web.api.ml import" not in text
    assert "import alpha_web.api.ml\n" not in text
    assert "from alpha_web.api import ml\n" not in text
    assert "from . import ml\n" not in text
    assert "from .ml import" not in text


def test_ml_router_module_shrinks_below_800_lines() -> None:
    lines = (API_DIR / "ml.py").read_text(encoding="utf-8").splitlines()
    assert len(lines) < 800, len(lines)


def test_tear_sheet_routes_keep_their_response_contracts() -> None:
    found: dict[str, str] = {}
    for route in ml.router.routes:
        if isinstance(route, APIRoute) and route.path.endswith("/tear-sheet"):
            model: object = route.response_model
            found[route.path.split("/")[-3]] = getattr(model, "__name__", "")
    assert found.get("exchanges") == "MlTearSheet"
    assert found.get("runs") == "MlReplayTearSheet"
