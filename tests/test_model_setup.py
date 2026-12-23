from __future__ import annotations

import hashlib
import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from tools import model_layout, model_tool

PRIMARY = "https://primary.example/doc"
MIRROR = "https://mirror.example/doc"
GOOD = b"pinned content"


def _run_setup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    responses: dict[str, bytes],
    **extra: Any,
) -> tuple[int, Path, list[str]]:
    artifact = {"url": PRIMARY, "sha256": hashlib.sha256(GOOD).hexdigest(), **extra}
    lock = tmp_path / "language.lock.json"
    lock.write_text(json.dumps({"grammar": {"doc": artifact}}), encoding="utf-8")
    cache = tmp_path / "cache"
    requested: list[str] = []

    def urlopen(url: str, timeout: int) -> io.BytesIO:
        requested.append(url)
        if url not in responses:
            raise urllib.error.URLError("Forbidden")
        return io.BytesIO(responses[url])

    monkeypatch.setattr(model_tool, "LANGUAGE_LOCK_PATH", lock)
    monkeypatch.setattr(model_tool, "FORMAL_CACHE_ROOT", cache)
    monkeypatch.setattr(model_tool.urllib.request, "urlopen", urlopen)
    return model_tool.setup_status(), cache / "doc.pdf", requested


@pytest.mark.parametrize("primary", ({}, {PRIMARY: b"challenge page"}))
def test_setup_falls_back_to_verified_mirror(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, primary: dict[str, bytes]
) -> None:
    status, destination, requested = _run_setup(
        monkeypatch, tmp_path, {**primary, MIRROR: GOOD}, mirrors=[MIRROR]
    )

    assert status == 0
    assert destination.read_bytes() == GOOD
    assert requested == [PRIMARY, MIRROR]


def test_setup_fails_when_required_artifact_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    status, destination, _ = _run_setup(monkeypatch, tmp_path, {}, mirrors=[MIRROR])

    assert status == 1
    assert not destination.exists()


def test_setup_warns_when_optional_artifact_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status, destination, _ = _run_setup(monkeypatch, tmp_path, {}, required=False)

    assert status == 0
    assert not destination.exists()
    assert "NOT verified: doc" in capsys.readouterr().err


def test_setup_rejects_checksum_mismatch_even_when_optional(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    status, destination, _ = _run_setup(
        monkeypatch, tmp_path, {PRIMARY: b"tampered"}, required=False
    )

    assert status == 1
    assert not destination.exists()


def test_specification_pdfs_are_required_and_mirrored_by_commit() -> None:
    lock = json.loads(model_layout.LANGUAGE_LOCK_PATH.read_text(encoding="utf-8"))

    for artifact in lock["grammar"].values():
        assert artifact.get("required", True)
        assert any("/cd99f7ca70b96abb38f09dfd25725e3cf259baa3/" in m for m in artifact["mirrors"])
