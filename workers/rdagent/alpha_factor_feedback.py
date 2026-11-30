"""RD-Agent extension class: ALPHA's feedback keeps ALPHA's decision and records each round."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from rdagent.core.proposal import Experiment2Feedback, HypothesisFeedback
from rdagent.oai.llm_utils import APIBackend
from rdagent.scenarios.qlib.experiment.quant_experiment import QlibQuantScenario
from rdagent.utils import convert2bool
from rdagent.utils.agent.tpl import T

from alpha_factor_data import current_universe
from alpha_factor_judge import FamilyGuard, closed_families, family_permissions


def record_round(run: Path, exp: Any, feedback: Any, row: dict[str, Any]) -> None:
    factors = {f["name"]: f for f in exp.alpha_evaluation.get("factors", [])}
    record = {
        "schema": "AlphaRdagentRoundV1",
        **row,
        "hypothesis": {
            key: getattr(exp.hypothesis, key, None)
            for key in (
                "hypothesis",
                "reason",
                "concise_reason",
                "concise_observation",
                "concise_justification",
                "concise_knowledge",
            )
        },
        **({"discussion": exp.discussion} if hasattr(exp, "discussion") else {}),
        "tasks": [
            {
                "name": task.factor_name,
                **getattr(task, "summary_fields", {}),
                **getattr(task, "discussion_fields", {}),
                **{key: getattr(task, key, None) for key in ("description", "variables")},
                "formulation": getattr(task, "factor_formulation", None),
                "code_sha256": factors.get(task.factor_name, {}).get("code_sha256"),
                **{
                    k: v
                    for k, v in factors.get(task.factor_name, {}).items()
                    if k in {"critic_status", "critic_reason", "family"}
                },
            }
            for task in exp.sub_tasks
        ],
        "refused_before_coding": getattr(exp, "alpha_refused_before_coding", []),
        "feedback": {
            key: getattr(feedback, key)
            for key in ("observations", "hypothesis_evaluation", "new_hypothesis", "reason")
        },
    }
    with (run / "rounds.jsonl").open("a") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")


class AlphaFactorFeedback(Experiment2Feedback):
    def generate_feedback(self, exp: Any, trace: Any, exception: Exception | None = None) -> Any:
        refusal = getattr(exp, "alpha_family_refusal", None)
        if refusal:
            return HypothesisFeedback(
                observations=refusal["message"],
                hypothesis_evaluation="refused_closed_family",
                new_hypothesis=(
                    "A mechanism that belongs to none of the closed families is allowed."
                ),
                reason="no_admissible_idea; no data read and no trial created",
                decision=False,
            )
        scenario = (
            self.scen.get_scenario_all_desc(action="factor")
            if isinstance(self.scen, QlibQuantScenario)
            else self.scen.get_scenario_all_desc()
        )
        scenario += (
            f"\nCurrent universe: {current_universe()}; "
            "earlier text saying otherwise is out of date"
        )
        scenario += "\n" + family_permissions(closed_families(), include_counts=True)
        system = T("scenarios.qlib.prompts:factor_feedback_generation.system").r(scenario=scenario)
        user = T("scenarios.qlib.prompts:factor_feedback_generation.user").r(
            hypothesis_text=exp.hypothesis.hypothesis,
            task_details=[
                task.get_task_information_and_implementation_result() for task in exp.sub_tasks
            ],
            combined_result=exp.stdout,
        )
        if os.environ.get("ALPHA_FACTOR_DISCUSS") == "1":
            user += FamilyGuard.discussion_prompts().feedback_block(
                Path(os.environ["ALPHA_FACTOR_RUN_DIR"])
            )
        reply = APIBackend().build_messages_and_create_chat_completion(
            user_prompt=user,
            system_prompt=system,
            json_mode=True,
            json_target_type=dict[str, str | bool | int],
        )
        response = json.loads(reply)
        feedback = HypothesisFeedback(
            observations=response.get("Observations", "No observations provided"),
            hypothesis_evaluation=response.get("Feedback for Hypothesis", "No feedback provided"),
            new_hypothesis=response.get("New Hypothesis", "No new hypothesis provided"),
            reason=response.get("Reasoning", "No reasoning provided"),
            decision=convert2bool(response.get("Replace Best Result", "no")),
        )
        record = exp.alpha_evaluation
        feedback.decision = record["decision"]
        identity = record.get("disclosures", {}).get("identity_breaks")
        if identity is not None:
            # Keep ALPHA's count in the next proposer's trace even if the model omits it.
            feedback.observations += "\n" + identity["message"]
        feedback.observations += "\n" + record.get("feedback_text", "")
        for refusal in getattr(exp, "alpha_refused_before_coding", []):
            feedback.observations += "\n" + refusal
        for factor in record.get("factors", []):
            if factor.get("writeoff_message"):
                feedback.observations += "\n" + factor["writeoff_message"]
        row = {
            "iteration": record["iteration"],
            "model_decision": response.get("Replace Best Result", "no"),
            "alpha_decision": feedback.decision,
            "reply_sha256": hashlib.sha256(reply.encode()).hexdigest(),
        }
        with (Path(os.environ["ALPHA_FACTOR_RUN_DIR"]) / "feedback.jsonl").open("a") as stream:
            stream.write(json.dumps(row, sort_keys=True) + "\n")
        try:
            record_round(Path(os.environ["ALPHA_FACTOR_RUN_DIR"]), exp, feedback, row)
        except Exception as error:  # noqa: BLE001 - evidence must never abort RD-Agent's step
            with (Path(os.environ["ALPHA_FACTOR_RUN_DIR"]) / "rounds-errors.jsonl").open(
                "a"
            ) as out:
                out.write(
                    json.dumps({"iteration": row.get("iteration"), "error": repr(error)[:500]})
                    + "\n"
                )
        return feedback
