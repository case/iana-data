---
title: Test suite speed
summary: bin/test runs as a pre-push hook, so suite time blocks every push. Tests stub out fsync and coverage runs on the sysmon core.
created: 2026-11-21
author: Eric Case
tags: [log, decision, testing, performance]
---

# 2026-11-21 - Test suite speed

`bin/test` is the pre-push gate and the CI entry point, so its runtime blocks every push. A profile on a
2-CPU Linux box showed pytest at 44% CPU: most wall time was disk waits, not test work.

## Decisions

- **Tests stub out `fsync`.** See [Atomic JSON writes](2026-05-15-atomic-writes.md#tests-stub-out-fsync-2026-11-21).
- **Coverage uses `core = "sysmon"`** (`[tool.coverage.run]` in `pyproject.toml`). PEP 669 monitoring
  replaced the C trace hook. With `fsync` stubbed out, the run took 27.1s without coverage, 41.7s on the
  default core and 28.2s on `sysmon`. `--cov`, `fail_under` and CI are unchanged.
  `tests/test_coverage_core.py` fails if coverage drops back to `CTracer`. Coverage 7.11 does that with
  only a warning when a setting needs it, such as `branch = true` on Python 3.13.

- **Read-only build consumers share one build.** `full_build` in `tests/conftest.py` is a session
  fixture over `build_into()`. `typed_graph`, `test_places.py::places` and
  `test_organizations_integrity.py::built` read it, which saved 1-1.6s across 3 paired runs. Sharing
  is safe because no consumer writes into the build directory, and each parses its own copy of the
  JSON. Two build
  fixtures stay separate on purpose. `test_idn_script_field.py` patches in a test copy of the IDN
  script mapping file. `test_tlds.py::shared_build` builds without seeding from the committed
  `tlds.json`, which its `publication` test needs.
- **Shrinking the file-write tests' input was declined.** Using 2-3 TLDs for the prune,
  write-failure and idempotence tests in `test_tlds.py` would save about 1.5s. Those tests would then
  stop exercising the full 1,603-TLD set.
- **Pushover test server polls at 0.01s.** `serve_forever`'s 0.5s default made each `shutdown()` in
  `tests/ci/test_ci_send_pushover.py` wait up to half a second: 4.41s for 8 tests, now 0.18s.
- **`ISOLATED_GIT_ENV` forwards `TMPDIR` when set.** `git commit -S` buffers the SSH signature in a
  temp file and fell back to `/tmp`. Where `/tmp` is read-only, 29 tests in `test_ci_data_patch.py`
  and `test_ci_open_drift_pr.py` failed. This is a portability fix, not a speed fix.
- **The production-data guard wraps the whole session.** `pytest_sessionstart` in `tests/conftest.py`
  hashes every file under `data/` before collection, and `pytest_sessionfinish` fails the run on any
  created, deleted or modified file. Hooks, not a session fixture, because pytest creates a fixture
  only after collection. The guard used to live in `test_no_production_file_mutations.py`, so its
  snapshot ran at test 1,127 of 1,278. It missed whole-file deletions, checked only two generated
  files, and never looked at `data/manual/`.

## Rejected

- **Rust pytest replacements** (rustest, rtest, pytest-rs, rpytest, cito): they speed up startup and
  collection, and this suite's time is in test bodies.
- **Dropping `--cov` from the hook**: `bin/test` is shared with CI, and `sysmon` made coverage nearly free.
- **A module-scoped `signing_key`**: `ssh-keygen` takes 3.4ms, so sharing the key across 64 tests saves
  about 0.2s. A fresh key per test is worth more.
- **Running the mise scripts in-process**: Python startup is 26.6ms, so the 78 subprocess tests in
  `test_mise_lock.py` and `test_mise_renovate.py` cost at most about 2s. Not worth a rewrite.
