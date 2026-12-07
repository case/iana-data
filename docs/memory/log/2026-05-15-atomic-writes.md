---
title: Atomic JSON writes
summary: write_json_if_changed now writes via NamedTemporaryFile + fsync + chmod 0o644 + os.replace, so mid-write failures can't leave torn or truncated files on disk
created: 2026-05-15
author: Eric Case
tags: [log, decision, io, safety]
---

# 2026-05-15 - Atomic JSON writes

`_atomic_write_json` in `src/utilities/content_changed.py`:

1. Write JSON to `NamedTemporaryFile` in the target's parent dir
2. `flush()` + `fsync(fileno)` so bytes hit disk
3. `chmod` to `0o644`
4. `os.replace(tmp, target)` (atomic on POSIX and Windows when source and target are on the same filesystem)
5. `finally`: unlink the temp file if it still exists (rename succeeded → already gone; rename failed → cleanup)

## Why each piece

- **Same-dir temp**: keeps the rename on one filesystem so `os.replace` is atomic.
- **fsync before rename**: `os.replace` gives visibility-atomicity, not durability. Without fsync, a outage between rename and the next sync can lose the bytes even though the rename "succeeded".
- **Explicit 0o644**: `NamedTemporaryFile` creates with `0o600` by design. These files are served by CDNs and read by other processes; `0o600` would silently break propagation. The `chmod` restores the umask-default that the old direct-open path produced.
- **Atomic vs. naive write**: the previous code opened the target directly with `"w"`. A crash mid-write left the consumer-facing file truncated. Now it's untouched until the rename.

## Guarantees verified by tests

- `test_atomic_write_uses_0o644_permissions`
- `test_atomic_write_preserves_original_when_update_fails` (file byte-identical after rename failure)
- `test_atomic_write_leaves_no_temp_file_on_success`
- `test_atomic_write_fsyncs_the_temp_file_before_replacing` and `test_atomic_write_preserves_original_when_fsync_fails`, plus the matching `atomic_write_bytes` pair in `tests/utilities/test_file_io.py`

## Tests stub out fsync (2026-11-21)

The session-scoped autouse fixture `skip_fsync` in `tests/conftest.py` makes `os.fsync` a no-op for the whole suite. A build writes ~1,600 per-TLD files, and syncing each one left pytest at 44% CPU: the suite took 85s with coverage, and 54s with the stub. Test output is throwaway, so durability adds nothing there. Session scope matters: a function-scoped fixture would start after the module- and session-scoped build fixtures, which do most of the writing. This is common practice: Bazaar's selftest and Git's `GIT_TEST_FSYNC` do the same. The four spy tests above re-patch `os.fsync` to guard the production call. Subprocess tests are unaffected, since the stub lives only in the pytest process.
