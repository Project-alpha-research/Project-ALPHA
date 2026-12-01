"""Specialist reviews cannot substitute prose for empirical evidence or enlarge a search."""

import pytest
from pydantic import ValidationError

from alpha_cli.research_workflow_contract import ResearchWorkflowPlan, SpecialistReview


def test_plan_requires_baseline_before_variants_and_bounded_search() -> None:
    with pytest.raises(ValidationError):
        ResearchWorkflowPlan(question="test", target="next week", candidate_limit=0)
    with pytest.raises(ValidationError, match="baseline"):
        ResearchWorkflowPlan(
            question="test", target="next week", candidate_limit=3, candidates=("a", "b")
        )


def test_completed_review_requires_content_bound_evidence() -> None:
    with pytest.raises(ValidationError, match="evidence"):
        SpecialistReview(
            role="data", case_id="case", status="completed_evidence", conclusion="Looks good"
        )
    with pytest.raises(ValidationError, match="blocker"):
        SpecialistReview(
            role="overfitting", case_id="case", status="honest_block", conclusion="Unavailable"
        )
    review = SpecialistReview(
        role="economics_market_structure",
        case_id="case",
        status="honest_block",
        conclusion="Execution cannot be assessed",
        blocker="No quotes or fills supplied",
    )
    assert review.advisory_only
