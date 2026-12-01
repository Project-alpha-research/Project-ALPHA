"""Fail-loud extraction validation and path checks of the owner PDF read."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from alpha_cli import literature_call
from alpha_core import DataError
from tests.unit.test_research_local_pdf import PDF_BYTES, _extraction_artifact

DIGEST = hashlib.sha256(PDF_BYTES).hexdigest()


def _reidentified(artifact: dict[str, object]) -> dict[str, object]:
    """Recompute the content identity so only the field under test is inconsistent."""
    core = {k: v for k, v in artifact.items() if k not in {"extraction_id", "artifact_sha256"}}
    raw = json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return {"extraction_id": "rx_" + hashlib.sha256(raw).hexdigest(), **core}


def _with(**changes: object) -> dict[str, object]:
    return _reidentified({**_extraction_artifact(DIGEST), **changes})


def _page(text: str, number: int = 1) -> dict[str, object]:
    return {
        "page": number,
        "text": text,
        "character_count": len(text),
        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
    }


def test_valid_fixture_extraction_is_returned_unchanged() -> None:
    artifact = _extraction_artifact(DIGEST)
    assert literature_call._validated_extraction(artifact, source_sha256=DIGEST) is artifact


@pytest.mark.parametrize(
    ("artifact", "message"),
    [
        (_with(schema="ResearchDocumentTextV2"), "unsupported PDF extraction"),
        (_with(trust_label="TRUSTED"), "untrusted-source label"),
        (_with(warnings=["page 1 truncated"]), "metadata is incomplete or inconsistent"),
        (_with(page_count=True), "metadata is incomplete or inconsistent"),
        (_with(page_count=201), "metadata is incomplete or inconsistent"),
        (_with(config_hash="not-a-hash"), "metadata is incomplete or inconsistent"),
        (_with(parser_version=""), "metadata is incomplete or inconsistent"),
        (_with(character_count=-1), "metadata is incomplete or inconsistent"),
        (_with(pages=["page one"]), "contains an invalid page"),
        (_with(pages=[_page("text", number=2)]), "inconsistent page text"),
        (_with(pages=[_page("")], character_count=0), "complete readable text"),
        (_with(character_count=1), "complete readable text"),
    ],
)
def test_extraction_metadata_and_page_text_fail_loud(
    artifact: dict[str, object], message: str
) -> None:
    with pytest.raises(DataError, match=message):
        literature_call._validated_extraction(artifact, source_sha256=DIGEST)


def test_extraction_identity_must_match_its_contents() -> None:
    artifact = {**_extraction_artifact(DIGEST), "extraction_id": "rx_" + "0" * 64}
    with pytest.raises(DataError, match="identity does not match its contents"):
        literature_call._validated_extraction(artifact, source_sha256=DIGEST)
    malformed = {**_extraction_artifact(DIGEST), "extraction_id": "rx_short"}
    with pytest.raises(DataError, match="metadata is incomplete"):
        literature_call._validated_extraction(malformed, source_sha256=DIGEST)


def test_extraction_identity_ignores_only_the_artifact_digest() -> None:
    artifact = {**_extraction_artifact(DIGEST), "artifact_sha256": "e" * 64}
    assert literature_call._validated_extraction(artifact, source_sha256=DIGEST) is artifact


def test_tiny_file_is_not_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "tiny.pdf"
    path.write_bytes(b"%PDF")
    with pytest.raises(DataError, match="is not a PDF"):
        literature_call._read_owner_pdf(path)


def test_selected_path_removed_during_read_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "owner-paper.pdf"
    source.write_bytes(PDF_BYTES)
    original_reader = literature_call._read_open_pdf

    def remove_then_read(fd: int, path: Path, before: os.stat_result) -> tuple[bytes, str]:
        path.unlink()
        return original_reader(fd, path, before)

    monkeypatch.setattr(literature_call, "_read_open_pdf", remove_then_read)
    with pytest.raises(DataError, match="path changed during import"):
        literature_call._read_owner_pdf(source)
