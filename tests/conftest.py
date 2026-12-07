"""Shared pytest fixtures and configuration."""

import hashlib
import os
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path
from unittest.mock import patch

import pytest

from src.build.tlds import OutputPaths, build_tlds_json
from src.config import TLDS_OUTPUT_FILE
from src.utilities.download import get_iptoasn_path
from src.utilities.retry import make_request_with_retry as original_make_request


def asn_artifact_is_usable() -> bool:
    """Whether a fresh ASN build is possible.

    ASN_ARTIFACT_OPTIONAL wins over mere existence: the nightly's health gate
    already rejected the file, so rereading it would be worse than preserving.
    """
    if os.environ.get("ASN_ARTIFACT_OPTIONAL"):
        return False
    return get_iptoasn_path().exists()


def build_into(tmp: Path, *, preserve_asn: bool | None = None):
    """Build the whole typed graph into ``tmp``, honouring the fallback decision.

    preserve_asn seeds the temp tlds.json from the committed one first, so the
    preserved lookup has a baseline. Why:
    docs/plans/current/2026-09-11-asn-drift-automation.md
    """
    if preserve_asn is None:
        preserve_asn = not asn_artifact_is_usable()
    paths = OutputPaths(
        tlds_json=tmp / "tlds.json",
        tlds_index=tmp / "tlds-index.json",
        tld_dir=tmp / "tld",
        organizations_json=tmp / "organizations.json",
        places_json=tmp / "places.json",
        cultures_json=tmp / "cultures.json",
        agreements_json=tmp / "agreements.json",
    )
    if preserve_asn:
        committed = Path(TLDS_OUTPUT_FILE)
        if not committed.exists():
            reason = f"{committed} is absent, so there is no ASN to preserve"
            # Skipping here would take the structural assertions with it, green.
            if os.environ.get("CI"):
                pytest.fail(f"{reason}\n\nCI builds this before testing.")
            pytest.skip(reason)
        shutil.copyfile(committed, paths.tlds_json)
    with patch("src.utilities.metadata.METADATA_FILE", str(tmp / "metadata.json")):
        result = build_tlds_json(paths, preserve_asn=preserve_asn)
    assert not result.get("error"), result.get("error")
    return paths


@pytest.fixture(scope="session")
def full_build(tmp_path_factory):
    """One read-only build_into() of the whole graph, shared by every module that only inspects it."""
    return build_into(tmp_path_factory.mktemp("full_build"))


REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_DATA = (REPO_ROOT / "data",)


def snapshot_files(roots: Iterable[Path]) -> dict[Path, str]:
    """SHA-256 of every file under ``roots``. A missing root contributes no entries."""
    digests = {}
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file():
                with path.open("rb") as f:
                    digests[path] = hashlib.file_digest(f, "sha256").hexdigest()
    return digests


def describe_changes(before: dict[Path, str], after: dict[Path, str]) -> list[str]:
    """One sorted line per created, deleted or modified file."""
    return sorted(
        [f"deleted: {p}" for p in before.keys() - after.keys()]
        + [f"created: {p}" for p in after.keys() - before.keys()]
        + [
            f"modified: {p}"
            for p in before.keys() & after.keys()
            if before[p] != after[p]
        ]
    )


PRODUCTION_BASELINE = pytest.StashKey[dict[Path, str]]()


def pytest_sessionstart(session: pytest.Session) -> None:
    """Hash production data before collection, so import-time writes are caught too."""
    session.stash[PRODUCTION_BASELINE] = snapshot_files(PRODUCTION_DATA)


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Fail the run if anything changed a file under data/."""
    before = session.stash.get(PRODUCTION_BASELINE, None)
    if before is None:
        return
    changes = describe_changes(before, snapshot_files(PRODUCTION_DATA))
    if not changes:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_sep("=", "tests changed production data", red=True)
        reporter.write_line("Redirect writes to tmp_path.")
        for line in changes:
            reporter.write_line(line)
    else:
        sys.stderr.write("Tests changed production data:\n" + "\n".join(changes) + "\n")
    if session.exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(scope="session", autouse=True)
def skip_fsync():
    """No-op os.fsync for the whole session. Why: docs/memory/log/2026-05-15-atomic-writes.md"""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(os, "fsync", lambda fd: None)
        yield


@pytest.fixture(autouse=True)
def fast_retries():
    """Disable retry wait times in all tests for speed."""

    def fast_request(
        client, url, headers=None, max_attempts=3, min_wait=1, max_wait=10
    ):
        # Always use min_wait=0 in tests to skip delays
        return original_make_request(
            client,
            url,
            headers=headers,
            max_attempts=max_attempts,
            min_wait=0,
            max_wait=0,
        )

    with patch("src.utilities.download.make_request_with_retry", fast_request):
        yield
