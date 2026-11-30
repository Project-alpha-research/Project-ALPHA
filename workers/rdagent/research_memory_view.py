"""Read-only view of RD-Agent's research memory and its command line; ALPHA's ledger rules."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from contextlib import redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import research_memory_store as store
else:
    # Run as a script under ``python -I`` (the memory view), the worker folder is not on sys.path.
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    store = importlib.import_module(
        f"{__package__}.research_memory_store" if __package__ else "research_memory_store"
    )

KNOWLEDGE = store.KNOWLEDGE
_json = store._json
_load_knowledge = store._load_knowledge
_lock = store._lock
_read = store._read

WORKER = Path(__file__).resolve().parent


def _knowledge_view(knowledge: Any) -> dict[str, Any]:
    nodes = list(knowledge.graph.nodes.values())
    errors = {
        str(getattr(error, "content", error))
        for attempts in knowledge.working_trace_error_analysis.values()
        for analysis in attempts
        for error in analysis
    }
    errors.update(node.content for node in nodes if node.label == "error")
    return {
        "working_factors": sorted(knowledge.success_task_to_knowledge_dict),
        "alpha_rejected": sorted(
            {
                knowledge.node_to_implementation_knowledge_dict[node_id].target_task.factor_name
                for node_id, node in knowledge.graph.nodes.items()
                if node.label == "alpha_rejected_implement"
            }
        ),
        "attempts_per_task": {
            task: len(attempts) for task, attempts in knowledge.working_trace_knowledge.items()
        },
        "error_kinds": sorted(errors),
        "nodes_by_label": dict(Counter(node.label for node in nodes)),
        "nodes_with_embeddings": sum(node.embedding is not None for node in nodes),
    }


def _runtime_view(source: Path, root: Path) -> dict[str, Any]:
    # Install the same verified source finder as the entry; no RD-Agent imports in the launcher.
    if str(WORKER) not in sys.path:
        sys.path.insert(0, str(WORKER))
    entry = importlib.import_module("factor_loop_entry")
    entry.install_source(source)
    serialization = importlib.import_module("rdagent.core.serialization")

    manifest = _read(root)
    result: dict[str, Any] = {"schema": "AlphaRdagentMemoryViewV1", "rounds": [], "knowledge": None}
    if (root / KNOWLEDGE).exists():
        result["knowledge"] = _knowledge_view(_load_knowledge(root / KNOWLEDGE))
    latest = manifest["latest_session"]
    if latest:
        files = [
            p
            for p in Path(latest["session_dir"]).glob("*/*_*")
            if p.is_file() and p.parent.name.isdecimal() and p.name.split("_")[0].isdecimal()
        ]
        if files:
            newest = max(files, key=lambda p: (int(p.parent.name), int(p.name.split("_")[0])))
            with newest.open("rb") as stream:
                loop = serialization.load(stream)
            for experiment, feedback in loop.trace.hist:
                result["rounds"].append(
                    {
                        "hypothesis": experiment.hypothesis.hypothesis,
                        "factor_names": [task.factor_name for task in experiment.sub_tasks],
                        "decision": feedback.decision,
                        "reason": str(feedback.reason or "")[:300],
                        "observation": str(getattr(feedback, "observations", "") or ""),
                        "refused_before_coding": getattr(
                            experiment, "alpha_refused_before_coding", []
                        ),
                    }
                )
    return result


def _inspect_runtime(root: Path, environ: Mapping[str, str]) -> dict[str, Any]:
    if not environ.get("ALPHA_FACTOR_PYTHON") or not environ.get("ALPHA_RDAGENT_SOURCE"):
        return {
            "message": "The factor runtime is unavailable; set ALPHA_FACTOR_PYTHON and "
            "ALPHA_RDAGENT_SOURCE to inspect coding knowledge and research rounds."
        }
    with tempfile.TemporaryDirectory(prefix="alpha-memory-view-") as temporary:
        home = Path(temporary)
        key = root / "signing/artifact_signing.key"
        if key.exists():
            shutil.copyfile(key, home / "artifact_signing.key")
            (home / "artifact_signing.key").chmod(0o600)
        environment = {k: environ[k] for k in ("PATH", "LANG") if k in environ}
        environment.update(
            HOME=temporary,
            ARTIFACT_SIGNING_KEY_PATH=str(home / "artifact_signing.key"),
            LOG_TRACE_PATH=str(home / "log"),
            LITELLM_LOCAL_MODEL_COST_MAP="True",
        )
        process = subprocess.run(
            [
                environ["ALPHA_FACTOR_PYTHON"],
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "view",
                environ["ALPHA_RDAGENT_SOURCE"],
                str(root),
            ],
            cwd=home,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
            timeout=60,
        )
        if process.returncode:
            return {
                "message": f"The factor runtime could not read memory (exit {process.returncode})."
            }
        return dict(json.loads(process.stdout))


def show(root: Path, *, ledger: Path | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema": "AlphaRdagentMemoryViewV1",
        "memory_dir": str(root),
        "manifest": None,
        "rounds": [],
        "knowledge": None,
    }
    with _lock(root, shared=True):
        if not (root / "memory.json").exists():
            return {**result, "message": "RD-Agent has no memory yet."}
        try:
            result["manifest"] = _read(root)
            result.update(_inspect_runtime(root, os.environ))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            result["message"] = f"Memory could not be inspected ({type(error).__name__})."
    if ledger:
        rows = []
        try:
            raw = ledger.read_bytes()
        except OSError:
            raw = b""
            result["message"] = "The trial ledger could not be read."
        # Only complete lines: a run may be appending right now.
        skipped = 0
        for line in raw[: raw.rfind(b"\n") + 1].splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if isinstance(row, dict):
                rows.append(row)
            elif line.strip():
                skipped += 1
        if skipped:
            result["ledger_warning"] = (
                f"{skipped} trial ledger line(s) could not be read; their verdicts are not shown."
            )
        for round_ in result["rounds"]:
            round_["alpha_verdicts"] = {
                name: [
                    {key: row.get(key) for key in ("status", "q", "run_id")}
                    for row in rows
                    if row.get("name") == name
                ]
                for name in round_["factor_names"]
            }
    return result


def _plain(view: dict[str, Any]) -> str:
    manifest = view["manifest"]
    if manifest is None:
        return str(view["message"])
    rounds = view["rounds"]
    knowledge = view["knowledge"]
    lines = [
        f"RD-Agent remembers {len(rounds)} research rounds from {len(manifest['runs'])} runs.",
        f"Memory lives at {view['memory_dir']}.",
    ]
    if knowledge is not None:
        lines.append(
            f"It has {len(knowledge['working_factors'])} working factor programs it can reuse."
        )
        lines.append("Working programs: " + ", ".join(knowledge["working_factors"]))
        lines.append("ALPHA rejected the code of: " + ", ".join(knowledge["alpha_rejected"]))
        lines.append("Coding attempts per task: " + _json(knowledge["attempts_per_task"]))
        lines.append("Past coding errors: " + ", ".join(knowledge["error_kinds"]))
        lines.append("Knowledge links by kind: " + _json(knowledge["nodes_by_label"]))
        lines.append(
            f"{knowledge['nodes_with_embeddings']} knowledge entries can be found by similarity."
        )
    for index, round_ in enumerate(rounds, 1):
        lines.append(
            f"Round {index}: {round_['hypothesis']}\n"
            f"Factors: {', '.join(round_['factor_names'])}\n"
            f"RD-Agent decision: {round_['decision']}; {round_['reason']}"
        )
        lines.extend(round_.get("refused_before_coding", []))
        if round_.get("observation"):
            lines.append(round_["observation"])
        if "alpha_verdicts" in round_:
            lines.append("ALPHA's verdicts: " + _json(round_["alpha_verdicts"]))
    if "message" in view:
        lines.append(view["message"])
    if "ledger_warning" in view:
        lines.append(view["ledger_warning"])
    lines.append("ALPHA's trial ledger is the evidence authority.")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="RD-Agent's own persistent knowledge and sessions; ALPHA's ledger is the record"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("show")
    inspect.add_argument("--memory-dir", type=Path, required=True)
    inspect.add_argument("--json", action="store_true")
    inspect.add_argument("--trial-ledger", type=Path)
    view = sub.add_parser("view")
    view.add_argument("source", type=Path)
    view.add_argument("memory_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "view":
        with redirect_stdout(sys.stderr):
            result = _runtime_view(args.source, args.memory_dir)
        print(_json(result))
    else:
        result = show(args.memory_dir.resolve(), ledger=args.trial_ledger)
        print(_json(result) if args.json else _plain(result))


if __name__ == "__main__":
    main()
