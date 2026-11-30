"""RD-Agent extension class: ALPHA's runner measures each coded factor and records the verdicts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from rdagent.core.developer import Developer
from rdagent.core.exception import FactorEmptyError

from alpha_factor_coder import demote_in_file
from alpha_factor_data import check_prefix_invariance
from alpha_factor_judge import family_definitions

LEGACY_KEYS = ["IC"] + [
    f"1day.excess_return_{cost}_cost.{metric}"
    for cost in ("without", "with")
    for metric in ("annualized_return", "max_drawdown")
]
# RD-Agent's own log viewer (rdagent/log/ui/app.py, QLIB_SELECTED_METRICS) indexes these too;
# ALPHA does not compute an information ratio, so it is present as NaN, never invented.
VIEWER_KEYS = ["1day.excess_return_with_cost.information_ratio"]


def record_coder_verdicts(
    run: Path, iteration: int, rejected: list[tuple[Any, dict[str, Any]]]
) -> None:
    if not rejected:
        return
    try:
        _record_coder_verdicts(run, iteration, rejected)
    except Exception as error:  # noqa: BLE001 - a verdict record never stops the runner
        print(f"coder verdicts not recorded: {type(error).__name__}", file=sys.stderr)


def _record_coder_verdicts(
    run: Path, iteration: int, rejected: list[tuple[Any, dict[str, Any]]]
) -> None:
    informations = [task.get_task_information() for task, _ in rejected]
    demoted, note = demote_in_file(
        os.environ, informations, [factor["code_sha256"] for _, factor in rejected]
    )
    with (run / "coder-verdicts.jsonl").open("a") as stream:
        for (_, factor), information in zip(rejected, informations, strict=True):
            stream.write(
                json.dumps(
                    {
                        "schema": "AlphaCoderVerdictV1",
                        "iteration": iteration,
                        "name": factor["name"],
                        "code_sha256": factor["code_sha256"],
                        "status": factor["status"],
                        "task_information_sha256": hashlib.sha256(information.encode()).hexdigest(),
                        "demoted": information in demoted,
                        "note": note,
                    },
                    sort_keys=True,
                )
                + "\n"
            )


def record_code(run: Path, digest: str, code: bytes) -> None:
    folder = run / "code"
    folder.mkdir(exist_ok=True)
    path = folder / f"{digest}.py"
    if path.exists():
        if path.read_bytes() != code:
            raise ValueError(f"conflicting factor code archive: {digest}")
        return
    # Write a temporary file, then link it into place: a crash never leaves a partial copy.
    temporary = folder / f".{digest}.{os.getpid()}.tmp"
    with temporary.open("wb") as stream:
        stream.write(code)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    except FileExistsError:
        if path.read_bytes() != code:
            raise ValueError(f"conflicting factor code archive: {digest}") from None
    finally:
        temporary.unlink()


class AlphaFactorRunner(Developer):
    @staticmethod
    def critic_fields(feedback: Any) -> dict[str, str]:
        opinion = getattr(feedback, "code_feedback", None)
        status = getattr(feedback, "alpha_critic_status", None)
        if status in ("skipped", "unavailable"):
            return {"critic_status": status, "critic_reason": opinion}
        if not opinion:
            return {
                "critic_status": "unavailable",
                "critic_reason": "no code critic opinion recorded",
            }
        if opinion in (
            "Final decision is True and there are no code critics.",
            "This task has failed too many times, skip code evaluation.",
        ):
            return {"critic_status": "skipped", "critic_reason": opinion}
        if opinion.startswith("code critic unavailable (provider "):
            return {"critic_status": "unavailable", "critic_reason": opinion}
        return {"critic_status": "reviewed"}

    @staticmethod
    def text_reason(text: str) -> str | None:
        """cap_reached or exception when the text says so; otherwise None."""
        lowered = text.lower()
        if any(t in lowered for t in ("budget_exhausted", "budget exhausted", "call cap reached")):
            return "cap_reached"
        if "Traceback" in text or re.search(r"\b\w*(?:Error|Exception)\b", text):
            return "exception"
        return None

    @staticmethod
    def error_line(text: str) -> str:
        """The error's own first line: after a traceback, its final "SomeError: ..." line."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if "Traceback" in text:
            errors = [line for line in lines if re.match(r"[\w.]*(?:Error|Exception)\b", line)]
            if errors:
                return errors[-1]
        return lines[0] if lines else ""

    @staticmethod
    def execute_factor(workspace: Any, feedback: Any) -> tuple[Any, str | None, str]:
        """Separate execution, critic and output failures before they reach the ledger."""
        detail = str(getattr(feedback, "execution_feedback", "") or "")
        reason: str | None
        if not feedback:
            reason = AlphaFactorRunner.text_reason(detail) or "critic_rejected"
            line = AlphaFactorRunner.error_line(detail)
            return None, reason, line or "RD-Agent critic did not accept the code"
        try:
            execution, values = workspace.execute("All")
        except Exception as error:
            reason = AlphaFactorRunner.text_reason(f"{getattr(error, 'code', '')} {error}")
            return None, reason or "exception", f"{type(error).__name__}: {error}".split("\n")[0]
        if not isinstance(values, pd.DataFrame):
            text = str(execution)
            reason = AlphaFactorRunner.text_reason(text) or "bad_output"
            return (
                None,
                reason,
                AlphaFactorRunner.error_line(text) or "factor returned no data frame",
            )
        if (
            values.empty
            or len(values.columns) != 1
            or not isinstance(values.index, pd.MultiIndex)
            or values.index.nlevels != 2
        ):
            return (
                values,
                "bad_output",
                "one output column and a date/instrument index required per factor task",
            )
        try:
            dates = pd.to_datetime(values.index.get_level_values(0), utc=True, errors="raise")
            pd.to_numeric(values.iloc[:, 0], errors="raise")
            if dates.hasnans or any(
                not isinstance(name, str) or not name for name in values.index.get_level_values(1)
            ):
                raise ValueError("factor dates and instrument names must be present")
        except (ValueError, TypeError, OverflowError) as error:
            return values, "bad_output", f"{type(error).__name__}: {error}".split("\n")[0]
        return values, None, ""

    def develop(self, exp: Any) -> Any:
        if exp.based_experiments and exp.based_experiments[-1].result is None:
            self.develop(exp.based_experiments[-1])
        if not exp.sub_tasks:
            exp.result = pd.Series(dict.fromkeys(LEGACY_KEYS + VIEWER_KEYS, float("nan")))
            exp.stdout = "baseline: no factors; ALPHA evaluates factors standalone"
            return exp
        run = Path(os.environ["ALPHA_FACTOR_RUN_DIR"])
        # Number attempts by the folders already made, so a failed evaluation (no record line)
        # or a resumed checkpoint never collides with an earlier attempt's folder.
        (run / "evaluations").mkdir(exist_ok=True)
        iteration = len(list((run / "evaluations").glob("iter-*")))
        folder = run / "evaluations" / f"iter-{iteration}"
        folder.mkdir(exist_ok=False)
        factors, frames = [], []
        rejected = []
        if not (len(exp.sub_tasks) == len(exp.sub_workspace_list) == len(exp.prop_dev_feedback)):
            raise ValueError("factor tasks, workspaces and feedback lengths differ")
        for task, workspace, feedback in zip(
            exp.sub_tasks, exp.sub_workspace_list, exp.prop_dev_feedback, strict=True
        ):
            if workspace is None or "factor.py" not in (workspace.file_dict or {}):
                # No code: identify the trial by the proposed task itself, so distinct failed
                # proposals stay distinct trials and the same proposal failing twice is a repeat.
                code = b""
                identity = b"no factor.py\0" + task.get_task_information().encode()
            else:
                code = workspace.file_dict["factor.py"].encode()
                identity = code
            factor = {
                "name": task.factor_name,
                **getattr(task, "summary_fields", {}),
                **getattr(task, "discussion_fields", {}),
                # The family the tally counts this row under, stored once (no re-derivation).
                "family": family_definitions().task_family(task),
                **(
                    {"discussion_round": exp.discussion_round}
                    if hasattr(exp, "discussion_round")
                    else {}
                ),
                **self.critic_fields(feedback),
                **family_definitions().declaration(getattr(task, "description", "") or ""),
                "code_sha256": hashlib.sha256(identity).hexdigest(),
                "status": "FAILED",
                "lookahead": {"status": "NOT_RUN"},
                "description": getattr(task, "description", None),
                "formulation": getattr(task, "factor_formulation", None),
                # The feature names and meanings a composite is classified by (ADR-0055).
                "variables": getattr(task, "variables", None),
                # No code: the coder stopped (the call cap, an error) or produced no file.
                "failure_reason": self.text_reason(
                    str(getattr(feedback, "execution_feedback", "") or "")
                )
                or "bad_output",
                "failure_detail": "factor.py was not produced",
            }
            if code:
                record_code(run, str(factor["code_sha256"]), code)
            if code:
                values, failure, detail = self.execute_factor(workspace, feedback)
                factor.update(failure_reason=failure, failure_detail=detail)
                if values is not None and failure is None:
                    factor.pop("failure_reason")
                    factor.pop("failure_detail")
                    check = check_prefix_invariance(
                        code,
                        values,
                        run / "factor_data/cuts",
                        os.environ["ALPHA_FACTOR_CODE_PYTHON"],
                        120.0,
                    )
                    factor["lookahead"] = check
                    factor["status"] = {"PASS": "OK", "UNSTABLE": "UNSTABLE"}.get(
                        check["status"], "LOOKAHEAD"
                    )
                    if factor["status"] == "OK":
                        frame = values.copy()
                        frame.columns = [task.factor_name]
                        frame.index.names = ["date", "instrument"]
                        frames.append(frame)
                    elif check["status"] in {"LOOKAHEAD", "UNSTABLE"}:
                        # Only ALPHA's verdict on the code itself: a check that merely errored
                        # (timeout, subprocess failure) says nothing about the code.
                        rejected.append((task, factor))
                else:
                    if failure == "bad_output" and isinstance(values, pd.DataFrame):
                        rejected.append((task, factor))
            factors.append(factor)
        record_coder_verdicts(run, iteration, rejected)
        if frames:
            values_frame = pd.concat(frames, axis=1).sort_index().reset_index()
            values_frame["date"] = pd.to_datetime(values_frame.date, utc=True).dt.date
        else:
            values_frame = pd.DataFrame(
                {"date": pd.Series(dtype="datetime64[ns]"), "instrument": pd.Series(dtype="str")}
            )
        values_frame.to_parquet(folder / "factors.parquet", index=False)
        request = {
            "schema": "AlphaRdagentFactorRequestV1",
            "iteration": iteration,
            "hypothesis_sha256": hashlib.sha256(str(exp.hypothesis).encode()).hexdigest(),
            "factors": factors,
            "values_file": "factors.parquet",
        }
        (folder / "request.json").write_text(json.dumps(request, sort_keys=True) + "\n")
        command = [
            os.environ["ALPHA_FACTOR_EVAL_PYTHON"],
            "-I",
            "-m",
            "alpha_cli.rdagent_factor_eval",
            "evaluate",
            "--run-dir",
            str(run),
            "--request",
            str(folder / "request.json"),
            "--out",
            str(folder / "result.json"),
            "--ledger",
            os.environ["ALPHA_FACTOR_TRIAL_LEDGER"],
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800, check=False)
        if result.returncode:
            lines = result.stderr.strip().splitlines()
            raise FactorEmptyError(
                lines[-1] if lines else f"ALPHA evaluator exit {result.returncode}"
            )
        record = json.loads((folder / "result.json").read_bytes())
        # The evaluator writes the trial ledger and records shortlist/lineage diagnostics.
        # Preserve those fields in alpha_evaluation; only its existing decision judges the run.
        exp.result = pd.Series(
            {**dict.fromkeys(VIEWER_KEYS, float("nan")), **record["legacy_result"]}
        )
        exp.stdout = record["feedback_text"]
        exp.alpha_evaluation = record
        if all(f["status"] == "FAILED" for f in factors):
            raise FactorEmptyError("ALPHA recorded every factor as FAILED")
        return exp
