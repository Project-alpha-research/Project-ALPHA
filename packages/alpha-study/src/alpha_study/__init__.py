"""Governed research-study composition seam."""

from __future__ import annotations

from importlib.metadata import version

from alpha_study._contracts import canonical_study_sha256
from alpha_study.authority import (
    DetectorValidationV1,
    ExplorationMandateV1,
    OperatorRegistrationV1,
)
from alpha_study.values import FeatureInputRefV1, FeatureValueV1

__version__ = version("alpha-study")

__all__ = [
    "FeatureInputRefV1",
    "FeatureValueV1",
    "canonical_study_sha256",
    "DetectorValidationV1",
    "ExplorationMandateV1",
    "OperatorRegistrationV1",
    "__version__",
]
