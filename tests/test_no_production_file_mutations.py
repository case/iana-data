"""The production-data guard in tests/conftest.py reports every kind of change."""

from pathlib import Path

import pytest

import tests.conftest
from src.config import GENERATED_DIR, MANUAL_DIR, SOURCE_DIR
from tests.conftest import describe_changes, snapshot_files

pytest_plugins = ["pytester"]


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    (root / "archive").mkdir(parents=True)
    (root / "iana-tlds.txt").write_bytes(b"COM\n")
    (root / "archive" / "old.txt").write_bytes(b"old\n")
    return root


def test_snapshot_covers_nested_files(tree):
    assert set(snapshot_files([tree])) == {
        tree / "iana-tlds.txt",
        tree / "archive" / "old.txt",
    }


def test_untouched_tree_reports_no_changes(tree):
    assert describe_changes(snapshot_files([tree]), snapshot_files([tree])) == []


def test_rewrite_with_identical_bytes_is_not_a_change(tree):
    before = snapshot_files([tree])
    (tree / "iana-tlds.txt").write_bytes(b"COM\n")
    assert describe_changes(before, snapshot_files([tree])) == []


def test_modified_file_is_reported(tree):
    before = snapshot_files([tree])
    (tree / "iana-tlds.txt").write_bytes(b"NET\n")
    assert describe_changes(before, snapshot_files([tree])) == [
        f"modified: {tree / 'iana-tlds.txt'}"
    ]


def test_created_file_is_reported(tree):
    before = snapshot_files([tree])
    (tree / "archive" / "new.txt").write_bytes(b"new\n")
    assert describe_changes(before, snapshot_files([tree])) == [
        f"created: {tree / 'archive' / 'new.txt'}"
    ]


def test_deleted_file_is_reported(tree):
    before = snapshot_files([tree])
    (tree / "archive" / "old.txt").unlink()
    assert describe_changes(before, snapshot_files([tree])) == [
        f"deleted: {tree / 'archive' / 'old.txt'}"
    ]


def test_deleted_root_reports_every_file(tree):
    before = snapshot_files([tree])
    (tree / "archive" / "old.txt").unlink()
    (tree / "archive").rmdir()
    (tree / "iana-tlds.txt").unlink()
    tree.rmdir()
    assert describe_changes(before, snapshot_files([tree])) == [
        f"deleted: {tree / 'archive' / 'old.txt'}",
        f"deleted: {tree / 'iana-tlds.txt'}",
    ]


def test_missing_root_snapshots_as_empty(tmp_path):
    assert snapshot_files([tmp_path / "absent"]) == {}


@pytest.mark.parametrize("directory", [SOURCE_DIR, MANUAL_DIR, GENERATED_DIR])
def test_every_configured_data_dir_is_guarded(directory):
    path = tests.conftest.REPO_ROOT / directory
    assert any(path.is_relative_to(root) for root in tests.conftest.PRODUCTION_DATA)


@pytest.fixture
def guarded_run(pytester, monkeypatch, tree):
    """Run an inner pytest session under the real guard hooks, pointed at ``tree``."""
    monkeypatch.setattr(tests.conftest, "PRODUCTION_DATA", (tree,))
    pytester.makeconftest(
        "from tests.conftest import pytest_sessionfinish, pytest_sessionstart"
    )

    def run(test_module: str) -> pytest.RunResult:
        pytester.makepyfile(test_module)
        return pytester.runpytest_inprocess("-p", "no:cacheprovider")

    return run


def test_guard_fails_a_write_made_during_collection(guarded_run, tree):
    target = tree / "import-time.txt"
    result = guarded_run(
        f"from pathlib import Path\n"
        f"Path({str(target)!r}).write_text('x')\n"
        f"def test_passes(): pass\n"
    )
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines([f"created: {target}"])


def test_guard_fails_a_write_made_during_a_test(guarded_run, tree):
    target = tree / "iana-tlds.txt"
    result = guarded_run(
        f"from pathlib import Path\n"
        f"def test_writes(): Path({str(target)!r}).write_bytes(b'NET')\n"
    )
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines([f"modified: {target}"])


def test_guard_fails_a_write_even_when_no_tests_are_collected(guarded_run, tree):
    target = tree / "archive" / "old.txt"
    result = guarded_run(f"from pathlib import Path\nPath({str(target)!r}).unlink()\n")
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines([f"deleted: {target}"])


def test_guard_passes_a_run_that_leaves_data_alone(guarded_run):
    result = guarded_run("def test_passes(): pass\n")
    assert result.ret == pytest.ExitCode.OK
    assert "tests changed production data" not in result.stdout.str()
