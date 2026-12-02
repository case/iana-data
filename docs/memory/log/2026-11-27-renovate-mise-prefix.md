---
title: Renovate mise tag prefix and dashboard migration
summary: Renovate's mise github backend kept jactionlint's `v` tag prefix, which mise drops, so the policy strips it; Renovate 44.234.1 also asked to migrate the boolean `dependencyDashboard`.
created: 2026-11-27
author: Eric Case
tags: [log, decision, dependencies, renovate, mise, ci]
---

# 2026-11-27 - Renovate mise tag prefix

PR #150 failed `check-lock.py` with `mise.lock locks jactionlint at 2.6.0, mise.toml pins v2.6.0`.
The Renovate run that opened it also failed, on `Config needs migrating`.

## Tag prefix: a Renovate gap, not a jactionlint quirk

- **jactionlint follows the GitHub convention.** Its tags and releases are `v2.6.0`.
- **mise drops the `v`.** Its github backend docs say a version is the tag without its leading `v`,
  unless `version_prefix` is set. `mise lock` wrote `version = "2.6.0"`.
- **Renovate keeps it.** In 44.234.1, `createGithubToolConfig` in
  `lib/modules/manager/mise/backends.ts` sets `extractVersion` only from `version_prefix`. Its aqua
  config strips `v`; its github config does not. A short name with a `github:` registry backend goes
  through the github config first, so Renovate wrote the raw tag. `main` was unchanged on
  2026-11-27.
- **Fix.** A `packageRules` entry in `renovate-global.json` sets `extractVersion` to
  `^v?(?<version>.+)$` for `jactionlint`, matching mise's default. It names the tool because a rule
  on every `github-releases` dep would also replace shellcheck's built-in `^v(?<version>\S+)`. It
  would replace an `extractVersion` derived from `version_prefix`, so `tests/ci/test_mise_renovate.py`
  fails if a tool it names sets one. Add a tool when another one resolves through the github backend;
  `check-branches.py` catches a miss. Drop the rule once Renovate strips the prefix itself.

## Dashboard migration

Renovate 44.234.1 moved `dependencyDashboard` to an object. The boolean form logs
`Config needs migrating`, and `check-report.py` fails on it. The policy now uses
`{"enabled": false}`. `renovate-config-validator --strict` at 44.234.1 reports no migration.
