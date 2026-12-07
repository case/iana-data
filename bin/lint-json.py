#!/usr/bin/env python3
"""Validate JSON: every file parses, and data artifacts are canonical.

Syntax-checks every JSON file git tracks or would add; format-checks data/generated and
data/manual against the writer's canonical form. ``--fix`` rewrites offenders.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.utilities.content_changed import (
    canonicalize_json_file,
    is_json_canonical,
)

# Test fixtures that are intentionally invalid JSON.
EXCLUDED_FILES = {
    Path("tests/fixtures/metadata/corrupted-metadata.json"),
    # JSONC with comments, which dprint itself parses on every run.
    Path("dprint.json"),
}

# Dirs whose JSON we author/generate, so we format-enforce them. data/source
# holds verbatim upstream captures: parsed, but never reformatted.
FORMAT_DIRS = (Path("data/generated"), Path("data/manual"))


def find_json_files(root: Path) -> list[Path]:
    """JSON files git tracks or would add, so ignored paths and nested worktrees stay out.

    Raises subprocess.CalledProcessError when ``root`` is not inside a git repository.
    """
    listed = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "*.json",
        ],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    # dict.fromkeys dedupes: a conflicted path is listed once per merge stage.
    names = dict.fromkeys(Path(os.fsdecode(raw)) for raw in listed.split(b"\0") if raw)
    # is_file: --cached still lists a tracked file deleted from the worktree.
    return [
        root / rel
        for rel in names
        if rel not in EXCLUDED_FILES and (root / rel).is_file()
    ]


def in_format_scope(rel: Path) -> bool:
    return any(d == rel or d in rel.parents for d in FORMAT_DIRS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fix",
        action="store_true",
        help="rewrite non-canonical data JSON files in place",
    )
    args = parser.parse_args()

    root = Path.cwd()
    parse_errors: list[tuple[Path, str]] = []
    offenders: list[Path] = []
    fixed: list[Path] = []
    count = 0

    try:
        paths = find_json_files(root)
    except subprocess.CalledProcessError as e:
        print(
            f"git ls-files failed: {e.stderr.decode(errors='replace').strip()}",
            file=sys.stderr,
        )
        return 2

    for path in paths:
        count += 1
        rel = path.relative_to(root)
        in_scope = in_format_scope(rel)
        try:
            text = path.read_text(encoding="utf-8")
            if in_scope and not args.fix:
                # is_json_canonical parses, so it doubles as the syntax check.
                if not is_json_canonical(text):
                    offenders.append(rel)
            else:
                json.loads(text)
        except (json.JSONDecodeError, OSError) as e:
            parse_errors.append((rel, str(e)))
            continue
        if in_scope and args.fix and canonicalize_json_file(path):
            fixed.append(rel)

    exit_code = 0

    if parse_errors:
        for rel, err in parse_errors:
            print(f"{rel}: {err}", file=sys.stderr)
        print(
            f"\n{len(parse_errors)} of {count} JSON file(s) failed to parse.",
            file=sys.stderr,
        )
        exit_code = 1

    if args.fix:
        for rel in fixed:
            print(f"reformatted {rel}")
        print(f"{len(fixed)} file(s) reformatted.")
    elif offenders:
        for rel in offenders:
            print(f"{rel}: not canonical JSON", file=sys.stderr)
        print(
            f"\n{len(offenders)} data JSON file(s) are not canonical. "
            "Run `uv run python bin/lint-json.py --fix`.",
            file=sys.stderr,
        )
        exit_code = 1

    if exit_code == 0 and not args.fix:
        print(f"{count} JSON file(s) parse cleanly and data JSON is canonical.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
