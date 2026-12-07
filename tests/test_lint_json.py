"""Tests for bin/lint-json.py scoping logic.

bin/ is not an importable package, so the script is loaded by path; main() is
guarded by __main__, so importing only adjusts sys.path and pulls helpers.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent / "bin" / "lint-json.py"
_spec = importlib.util.spec_from_file_location("lint_json", _SCRIPT)
assert _spec is not None and _spec.loader is not None
lint_json = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lint_json)


def test_in_format_scope_includes_manual_and_generated():
    assert lint_json.in_format_scope(Path("data/manual/places.json")) is True
    assert lint_json.in_format_scope(Path("data/generated/places.json")) is True


def test_in_format_scope_includes_nested_generated():
    assert lint_json.in_format_scope(Path("data/generated/tld/aaa.json")) is True


def test_in_format_scope_excludes_source():
    # Verbatim upstream captures must never be reformatted.
    assert lint_json.in_format_scope(Path("data/source/iana-rdap.json")) is False


def test_in_format_scope_excludes_unrelated_json():
    assert lint_json.in_format_scope(Path("package.json")) is False
    assert (
        lint_json.in_format_scope(Path("tests/fixtures/source/core/rdap.json")) is False
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A scratch repo, with every git config and excludes root pinned inside tmp_path."""
    for name, value in {
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(tmp_path / "home"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }.items():
        monkeypatch.setenv(name, value)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "tracked.json").write_text('{"a": 1}')
    git(root, "add", "tracked.json")
    git(root, "commit", "-q", "-m", "base")
    return root


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def found(root: Path) -> list[str]:
    return sorted(
        p.relative_to(root).as_posix() for p in lint_json.find_json_files(root)
    )


def test_lists_tracked_and_untracked_json_at_any_depth(repo):
    (repo / "deep" / "er").mkdir(parents=True)
    (repo / "deep" / "er" / "new.json").write_text("{}")
    (repo / "notes.txt").write_text("not json")
    assert found(repo) == ["deep/er/new.json", "tracked.json"]


def test_skips_gitignored_json(repo):
    (repo / ".gitignore").write_text("ignored/\n")
    (repo / "ignored").mkdir()
    (repo / "ignored" / "junk.json").write_text("{bad")
    assert found(repo) == ["tracked.json"]


def test_skips_json_inside_a_nested_worktree(repo):
    # The failure this guards: .claude/worktrees/<name> copies of the known-invalid files.
    git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        "side",
        str(repo / ".claude" / "worktrees" / "side"),
    )
    (repo / ".claude" / "worktrees" / "side" / "extra.json").write_text("{bad")
    assert found(repo) == ["tracked.json"]


def test_skips_the_known_invalid_files_only_at_their_root_paths(repo):
    (repo / "dprint.json").write_text("{ // jsonc\n}")
    (repo / "sub").mkdir()
    (repo / "sub" / "dprint.json").write_text("{}")
    assert found(repo) == ["sub/dprint.json", "tracked.json"]


def test_skips_a_tracked_file_deleted_from_the_worktree(repo):
    (repo / "tracked.json").unlink()
    assert found(repo) == []


def test_lists_a_conflicted_file_once(repo):
    git(repo, "checkout", "-q", "-b", "other")
    (repo / "tracked.json").write_text('{"a": 2}')
    git(repo, "commit", "-q", "-am", "other")
    git(repo, "checkout", "-q", "main")
    (repo / "tracked.json").write_text('{"a": 3}')
    git(repo, "commit", "-q", "-am", "main")
    merge = ["git", "-C", str(repo), "merge", "-q", "other"]
    assert subprocess.run(merge, check=False, capture_output=True).returncode != 0
    unmerged = ["git", "-C", str(repo), "ls-files", "--unmerged"]
    assert subprocess.run(unmerged, check=True, capture_output=True).stdout
    assert found(repo) == ["tracked.json"]


def test_handles_names_with_spaces_and_non_ascii(repo):
    (repo / "a b ü.json").write_text("{}")
    assert found(repo) == ["a b ü.json", "tracked.json"]


def test_main_fails_outside_a_git_repository(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["lint-json.py"])
    assert lint_json.main() == 2
    assert "git ls-files failed" in capsys.readouterr().err


def test_main_passes_with_an_invalid_file_in_a_nested_worktree(
    repo, monkeypatch, capsys
):
    git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        "side",
        str(repo / ".claude" / "worktrees" / "side"),
    )
    (repo / ".claude" / "worktrees" / "side" / "extra.json").write_text("{bad")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["lint-json.py"])
    assert lint_json.main() == 0
    assert "1 JSON file(s) parse cleanly" in capsys.readouterr().out


def test_main_still_fails_an_invalid_untracked_file(repo, monkeypatch, capsys):
    (repo / "broken.json").write_text("{bad")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["lint-json.py"])
    assert lint_json.main() == 1
    assert "broken.json" in capsys.readouterr().err
