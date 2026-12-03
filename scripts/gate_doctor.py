"""The harness doctor and the machine-readiness report, moved out of ``scripts/gate.py``.

``python3 scripts/gate.py doctor [--json]`` reaches this module through a lazy import. Top level
is stdlib-only (plus ``gate``, itself stdlib-only), because doctor must run before ``uv sync``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gate import (
    BASELINE_FILE,
    HARNESS_SCRIPTS,
    HOOK_NAMES,
    STATE_DIR,
    _now,
    _state_dir,
    lint_harness,
    read_json,
)

# ---------------------------------------------------------------------------
# doctor


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    fields: dict[str, str] = {}
    key = ""
    for line in parts[1].splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            key = key.strip()
            fields[key] = value.strip()
        elif key and line.lstrip().startswith("- "):  # YAML block list → inline "[a, b]"
            item = line.lstrip()[2:].strip()
            inner = fields[key].strip("[]")
            fields[key] = f"[{inner}, {item}]" if inner else f"[{item}]"
    return fields


def _bracket_list(value: str) -> list[str]:
    """A frontmatter inline list (``[a, b]``) as items, brackets and quotes stripped."""
    return [item.strip().strip("\"'") for item in value.strip("[]").split(",") if item.strip()]


def codex_probe() -> tuple[bool, str]:
    """Is the Codex CLI installed and logged in? Never calls the model."""
    binary = shutil.which("codex")
    if binary is None:
        return (False, "codex CLI not on PATH (second-model review unavailable; gates unaffected)")
    try:
        status = subprocess.run(
            ["codex", "login", "status"], capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return (False, f"codex login status failed: {exc!r}")
    text = (status.stdout + status.stderr).strip()
    if "logged in" in text.lower() and "not logged" not in text.lower():
        return (True, f"{binary}: {text.splitlines()[0][:80]}")
    return (False, f"codex present but not logged in: {text[:80]}")


# ADR-0032 default reserve and ADR-0043 owner-set override; mirrors alpha_cli.crypto_bulk_store
# with the standard library only, because doctor must run before `uv sync`.
_DEFAULT_RESERVE_FRACTION = 0.15
_DEFAULT_MINIMUM_FREE_BYTES = 100_000_000_000
_GB = 1_000_000_000


def storage_advisory(
    root: Path,
    environ: dict[str, str] | None = None,
    usage: Callable[[Path], Any] = shutil.disk_usage,
) -> tuple[bool, str]:
    """Machine-state disk report for the data root. Advisory only: never fails the doctor.

    Reads only ``ALPHA_DATA_DIR`` from the environment (never ``.env``) and the retained
    ``<data>/crypto/storage-config.json``. Refusals stay in the storage code itself.
    """
    env = os.environ if environ is None else environ
    data = Path(env.get("ALPHA_DATA_DIR") or (root / "data"))
    if not data.is_absolute():
        data = root / data
    config_path = data / "crypto" / "storage-config.json"
    config: dict[str, Any] = {}
    if config_path.is_file() and not config_path.is_symlink():
        try:
            loaded = json.loads(config_path.read_bytes()[:8192])
            config = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            return (True, f"storage settings unreadable at {config_path}; storage commands refuse")
    probe = Path(str(config.get("bulk_root") or data))
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    disk = usage(probe)
    free, total = int(disk.free), int(disk.total)
    owner = config.get("free_space_reserve")
    if isinstance(owner, dict) and isinstance(owner.get("minimum_free_bytes"), int):
        reserve = int(owner["minimum_free_bytes"])
        advisory = owner.get("advisory_free_bytes")
        threshold = int(advisory) if isinstance(advisory, int) else reserve
        source = f"owner-set ({owner.get('decided_by')}, {owner.get('decided_on')})"
    else:
        reserve = max(int(total * _DEFAULT_RESERVE_FRACTION), _DEFAULT_MINIMUM_FREE_BYTES)
        threshold = reserve
        source = "default 15%/100 GB" + ("" if config else "; no storage settings yet")
    detail = (
        f"{free / _GB:.1f} GB free at {probe}; reserve {reserve / _GB:.1f} GB ({source}); "
        f"advisory below {threshold / _GB:.1f} GB"
    )
    if free < reserve:
        detail = "LOW DISK SPACE: below the reserve; data-storage writes refuse. " + detail
    elif free < threshold:
        detail = "LOW DISK SPACE: below the owner's advisory threshold. " + detail
    return (True, detail)


# ---------------------------------------------------------------------------
# machine readiness: "can this machine do synthetic-data development?" (plain English, stdlib only)

MACHINE_QUESTION = "Can this machine do synthetic-data development?"
SETUP_COMMAND = "bash scripts/setup.sh"
RDAGENT_SETUP_SCRIPT = Path("scripts") / "setup_rdagent.sh"
_FRONTEND = Path("apps") / "alpha-web" / "frontend"
_WEB_BUNDLE = Path("apps") / "alpha-web" / "src" / "alpha_web" / "static" / "app" / "index.html"

ProbeRunner = Callable[[list[str], Path], tuple[int, str]]


def _run_probe(argv: list[str], cwd: Path) -> tuple[int, str]:
    """Run one short read-only command; (exit code, output). Never raises."""
    try:
        done = subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return (127, repr(exc))
    return (done.returncode, (done.stdout + done.stderr).strip())


def _item(name: str, required: bool, present: bool, detail: str, fix: str) -> dict[str, Any]:
    return {
        "name": name,
        "required": required,
        "status": "present" if present else "missing",
        "detail": detail,
        "fix": "" if present else fix,
    }


def _playwright_cache(root: Path, env: dict[str, str]) -> Path:
    explicit = env.get("PLAYWRIGHT_BROWSERS_PATH")
    if explicit == "0":  # Playwright's own spelling for "inside node_modules"
        return root / _FRONTEND / "node_modules" / "playwright-core" / ".local-browsers"
    if explicit:
        return Path(explicit)
    cache_home = env.get("XDG_CACHE_HOME") or str(Path(env.get("HOME") or Path.home()) / ".cache")
    return Path(cache_home) / "ms-playwright"


def _browser_item(root: Path, env: dict[str, str]) -> dict[str, Any]:
    name = "Browser for the web app's tests (Playwright Chromium)"
    fix = f"cd {_FRONTEND} && npm ci && npx --no-install playwright install chromium"
    cache = _playwright_cache(root, env)
    listing = read_json(root / _FRONTEND / "node_modules" / "playwright-core" / "browsers.json")
    revisions = {
        str(entry.get("name")): str(entry.get("revision"))
        for entry in (listing or {}).get("browsers", [])
        if isinstance(entry, dict)
    }
    if "chromium" not in revisions:
        return _item(
            name,
            True,
            False,
            "the web app's packages are not installed, so the browser version it needs is unknown",
            fix,
        )
    wanted = [f"chromium-{revisions['chromium']}"]
    if "chromium-headless-shell" in revisions:
        wanted.append(f"chromium_headless_shell-{revisions['chromium-headless-shell']}")
    absent = [folder for folder in wanted if not (cache / folder).is_dir()]
    if absent:
        return _item(name, True, False, f"not found in {cache}: {', '.join(absent)}", fix)
    return _item(name, True, True, f"{', '.join(wanted)} in {cache}", fix)


def _python_in(venv: Path) -> Path:
    return venv / "bin" / "python"


def _daily_image_pin(root: Path) -> tuple[str, str] | None:
    """The pinned daily-study image (repository digest, image id), read from its one home."""
    try:
        text = (root / RDAGENT_SETUP_SCRIPT).read_text()
    except OSError:
        return None
    digest = re.search(r"^daily_digest=(sha256:[0-9a-f]{64})$", text, re.MULTILINE)
    image = re.search(r"^daily_image=(sha256:[0-9a-f]{64})$", text, re.MULTILINE)
    return (digest.group(1), image.group(1)) if digest and image else None


def _rdagent_runtime_items(runtime: Path, env: dict[str, str]) -> list[dict[str, Any]]:
    """Doctor items for the Python 3.11 RD-Agent runtimes (stock loop; factor loop, ADR-0049)."""
    stock = Path(
        env.get("ALPHA_STOCK_PYTHON") or runtime / "rdagent-stock-py311" / "venv" / "bin" / "python"
    )
    factor_bundle = runtime / "rdagent-factor-py311"
    factor = Path(env.get("ALPHA_FACTOR_PYTHON") or factor_bundle / "venv" / "bin" / "python")
    factor_profile = factor_bundle / "factor-profile.json"
    factor_ok = factor.is_file() and factor_profile.is_file()
    if factor_ok:
        factor_detail = f"found at {factor}, profile recorded"
    elif factor.is_file():
        factor_detail = f"profile not recorded at {factor_profile}"
    else:
        factor_detail = f"not found at {factor}"
    return [
        _item(
            "RD-Agent stock runtime (Python 3.11)",
            False,
            stock.is_file(),
            f"found at {stock}" if stock.is_file() else f"not found at {stock}",
            f"{SETUP_COMMAND} --with-stock-runtime",
        ),
        _item(
            "RD-Agent factor-loop runtime (Python 3.11, ADR-0049)",
            False,
            factor_ok,
            factor_detail,
            f"{SETUP_COMMAND} --with-factor-runtime",
        ),
    ]


def _root_python_item(root: Path, run: ProbeRunner) -> dict[str, Any]:
    venv_python = _python_in(root / ".venv")
    importable = False
    if venv_python.is_file():
        code, _ = run(
            [
                str(venv_python),
                "-I",
                "-c",
                "import importlib.util, sys; "
                "sys.exit(0 if importlib.util.find_spec('alpha_cli') else 1)",
            ],
            root,
        )
        importable = code == 0
    return _item(
        "Root Python environment",
        True,
        importable,
        ".venv has the ALPHA packages installed" if importable else "no usable .venv here",
        "uv sync --locked",
    )


def _web_bundle_item(root: Path) -> dict[str, Any]:
    bundle = root / _WEB_BUNDLE
    built = bundle.is_file() and bundle.stat().st_size > 0
    return _item(
        "Built web app",
        True,
        built,
        f"{_WEB_BUNDLE} exists"
        if built
        else f"{_WEB_BUNDLE} is missing (the web app is not built)",
        f"cd {_FRONTEND} && npm ci && npm run build",
    )


def _worker_items(root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for worker, label in (("qlib", "Qlib"), ("literature", "Literature")):
        python = _python_in(root / "workers" / worker / ".venv")
        items.append(
            _item(
                f"{label} worker environment",
                True,
                python.is_file(),
                f"workers/{worker}/.venv exists"
                if python.is_file()
                else f"workers/{worker}/.venv is missing",
                f"cd workers/{worker} && uv sync --locked",
            )
        )
    return items


def _rdagent_build_items(root: Path, runtime: Path, env: dict[str, str]) -> list[dict[str, Any]]:
    """Doctor items for the pinned RD-Agent source and its rule and economics environments."""
    source = Path(env.get("ALPHA_RDAGENT_SOURCE") or runtime / "rdagent-source")
    has_source = (source / "rdagent").is_dir()
    source_item = _item(
        "RD-Agent source (pinned)",
        False,
        has_source,
        f"found at {source}" if has_source else f"not found at {source}",
        f"{SETUP_COMMAND} --with-rdagent",
    )
    profiles = [
        root / "workers" / "rdagent" / ".venv-rule-qualified",
        root / "workers" / "rdagent" / ".venv-economics-qualified",
    ]
    absent_profiles = [p.name for p in profiles if not _python_in(p).is_file()]
    profiles_item = _item(
        "RD-Agent rule and economics environments",
        False,
        not absent_profiles,
        "both built" if not absent_profiles else "not built: " + ", ".join(absent_profiles),
        f"{SETUP_COMMAND} --with-rdagent",
    )
    return [source_item, profiles_item]


def _docker_item(
    root: Path, run: ProbeRunner, which: Callable[[str], str | None]
) -> tuple[bool, dict[str, Any]]:
    """(is Docker answering, its doctor item); the daily-study image check needs the first."""
    docker_fix = "install Docker (https://docs.docker.com/engine/install/) and start it"
    if which("docker") is None:
        docker_ok, docker_detail = False, "the docker command is not installed"
    else:
        code, out = run(["docker", "version", "--format", "{{.Server.Version}}"], root)
        docker_ok = code == 0 and bool(out)
        docker_detail = (
            f"Docker engine {out.splitlines()[0]}"
            if docker_ok
            else "Docker is installed but not answering (not running, or no permission): "
            + out[:80]
        )
    return (docker_ok, _item("Docker", False, docker_ok, docker_detail, docker_fix))


def _daily_image_item(root: Path, run: ProbeRunner, docker_ok: bool) -> dict[str, Any]:
    pin = _daily_image_pin(root)
    image_fix = f"{SETUP_COMMAND} --with-daily-container"
    if pin is None:
        image_ok, image_detail = (
            False,
            f"the pinned image is not readable from {RDAGENT_SETUP_SCRIPT}",
        )
    elif not docker_ok:
        image_ok, image_detail = False, "needs Docker first"
    else:
        code, out = run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", f"python@{pin[0]}"], root
        )
        image_ok = code == 0 and out.strip() == pin[1]
        image_detail = (
            f"python@{pin[0][:19]}... present, image {pin[1][:19]}..."
            if image_ok
            else f"python@{pin[0][:19]}... is not pulled (or is a different image)"
        )
    return _item("Daily-study Docker image (pinned)", False, image_ok, image_detail, image_fix)


def _codex_item(codex: Callable[[], tuple[bool, str]] | None) -> dict[str, Any]:
    codex_ok, codex_detail = (codex or codex_probe)()
    return _item(
        "Codex CLI, signed in",
        False,
        codex_ok,
        codex_detail,
        "install the Codex CLI, then run: codex login"
        if "not on PATH" in codex_detail
        else "codex login",
    )


def _disk_item(root: Path, env: dict[str, str], usage: Callable[[Path], Any]) -> dict[str, Any]:
    try:
        _, disk_detail = storage_advisory(root, env, usage)
        disk_ok = not disk_detail.startswith("LOW DISK SPACE")
    except OSError as exc:
        disk_ok, disk_detail = False, f"could not read free disk space: {exc}"
    return _item(
        "Free disk space above the storage reserve",
        False,
        disk_ok,
        disk_detail,
        "free some disk space, or record your own reserve: "
        f"{SETUP_COMMAND} --data-dir /ABSOLUTE/DATA/FOLDER --storage-reserve-gb 10 "
        "(docs/operations/storage-settings.md)",
    )


def machine_readiness(
    root: Path,
    environ: dict[str, str] | None = None,
    run: ProbeRunner = _run_probe,
    which: Callable[[str], str | None] = shutil.which,
    usage: Callable[[Path], Any] = shutil.disk_usage,
    codex: Callable[[], tuple[bool, str]] | None = None,
) -> list[dict[str, Any]]:
    """Every item synthetic-data development needs, present or missing, with the fixing command.

    Reads only the repository tree, a few non-secret environment variables, ``codex login
    status`` and Docker's own status; never ``.env``, never ``~/.codex``. Standard library only.
    """
    env = dict(os.environ if environ is None else environ)
    items = [_root_python_item(root, run), _web_bundle_item(root), _browser_item(root, env)]
    items += _worker_items(root)
    runtime = root / STATE_DIR / "runtime"
    items += _rdagent_build_items(root, runtime, env)
    items += _rdagent_runtime_items(runtime, env)
    docker_ok, docker = _docker_item(root, run, which)
    items.append(docker)
    items.append(_daily_image_item(root, run, docker_ok))
    items.append(_codex_item(codex))
    items.append(_disk_item(root, env, usage))
    return items


def machine_summary(
    items: list[dict[str, Any]], environ: dict[str, str] | None = None
) -> dict[str, Any]:
    """The machine section of the report; hosted CI (``CI`` set) lists items but enforces none."""
    env = os.environ if environ is None else environ
    enforced = not env.get("CI")
    missing_required = [i["name"] for i in items if i["required"] and i["status"] == "missing"]
    missing_optional = [i["name"] for i in items if not i["required"] and i["status"] == "missing"]
    return {
        "question": MACHINE_QUESTION,
        "ready": not missing_required,
        "enforced": enforced,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "fix_everything_required": SETUP_COMMAND,
        "items": items,
    }


def format_machine_section(machine: dict[str, Any]) -> list[str]:
    lines = ["", f"{machine['question']}"]
    for item in machine["items"]:
        mark = "present" if item["status"] == "present" else "MISSING"
        need = "required" if item["required"] else "optional"
        lines.append(f"  [{mark}] {item['name']} ({need}): {item['detail']}")
        if item["fix"]:
            lines.append(f"            fix: {item['fix']}")
    if machine["ready"]:
        verdict = "Yes: everything required is in place."
    else:
        verdict = (
            "No: required items are missing ("
            + ", ".join(machine["missing_required"])
            + f"). One command fixes them all: {machine['fix_everything_required']}."
        )
    if machine["missing_optional"]:
        verdict += " Optional items missing: " + ", ".join(machine["missing_optional"]) + "."
    if not machine["enforced"]:
        verdict += " (Hosted CI runner: listed for information, not enforced.)"
    lines.append(verdict)
    return lines


def doctor(
    root: Path,
    readiness: Callable[[Path], list[dict[str, Any]]] | None = None,
) -> tuple[int, dict[str, Any]]:
    checks: list[tuple[str, bool, str]] = []

    settings_path = root / ".claude" / "settings.json"
    settings = read_json(settings_path)
    checks.append(("settings.json parses", settings is not None, str(settings_path)))

    wired = json.dumps(settings.get("hooks", {})) if settings else ""
    for name in HOOK_NAMES:
        checks.append((f"hook wired: {name}", name in wired, "settings.json hooks block"))

    for rel in HARNESS_SCRIPTS:
        checks.append((f"file present: {rel}", (root / rel).is_file(), rel))

    try:
        probe = _state_dir(root) / ".doctor-probe"
        probe.write_text("ok")
        probe.unlink()
        checks.append(("state dir writable", True, str(_state_dir(root))))
    except OSError as exc:
        checks.append(("state dir writable", False, str(exc)))

    skills_dir = root / ".claude" / "skills"
    if skills_dir.is_dir():
        for stub in sorted(skills_dir.iterdir()):
            if not stub.is_dir():
                continue
            canonical = root / ".agents" / "skills" / stub.name / "SKILL.md"
            checks.append(
                (
                    f"skill stub has canonical: {stub.name}",
                    canonical.is_file(),
                    str(canonical),
                )
            )

    agents_dir = root / ".claude" / "agents"
    if agents_dir.is_dir():
        for agent in sorted(agents_dir.glob("*.md")):
            fields = _frontmatter(agent.read_text())
            ok = bool(fields.get("name")) and bool(fields.get("description"))
            skills = _bracket_list(fields.get("skills", ""))
            missing = [s for s in skills if not (skills_dir / s).is_dir()]
            checks.append(
                (
                    f"agent frontmatter valid: {agent.stem}",
                    ok and not missing,
                    "missing skills: " + ", ".join(missing) if missing else "name+description",
                )
            )

    rules_dir = root / ".claude" / "rules"
    if rules_dir.is_dir():
        for rule in sorted(rules_dir.glob("*.md")):
            fields = _frontmatter(rule.read_text())
            paths_field = fields.get("paths", "")
            unmatched = [g for g in _bracket_list(paths_field) if not any(root.glob(g))]
            checks.append(
                (
                    f"rule paths resolve: {rule.stem}",
                    not unmatched,
                    "unmatched: " + ", ".join(unmatched)
                    if unmatched
                    else (paths_field or "unscoped"),
                )
            )

    baseline_ok = (root / BASELINE_FILE).is_file()
    checks.append(("harness baseline present", baseline_ok, str(BASELINE_FILE)))
    if baseline_ok:
        problems = lint_harness(root)
        checks.append(
            ("harness not weakened", not problems, "; ".join(problems) or "no regressions")
        )

    checks.append(("storage free-space advisory", *storage_advisory(root)))

    codex_ok, codex_detail = codex_probe()
    checks.append(("codex second model", True, ("available: " if codex_ok else "") + codex_detail))

    report: dict[str, Any] = {
        "created_at": _now(),
        "checks": [{"name": name, "ok": ok, "detail": detail} for name, ok, detail in checks],
        "ok": all(ok for _, ok, _ in checks),
    }
    try:
        from harness_models import DoctorReport

        DoctorReport.model_validate(report)
    except ImportError:
        pass  # doctor must still run pre-`uv sync`; validation is best-effort here
    machine = machine_summary((readiness or machine_readiness)(root))
    report["machine"] = machine
    if machine["enforced"] and not machine["ready"]:
        report["ok"] = False
    return (0 if report["ok"] else 1, report)
