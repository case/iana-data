"""pyproject.toml selects coverage's sysmon core; coverage falls back to the slow tracer silently."""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent

# A fresh process: starting a second Coverage inside a pytest-cov run would disturb its tracer.
REPORT_CORE = """
import json
import coverage

cov = coverage.Coverage(data_file=None, config_file="pyproject.toml")
cov.start()
info = dict(cov.sys_info())
cov.stop()
print(json.dumps({"core": info["core"]}))
"""


def test_coverage_runs_on_the_sysmon_core():
    # Settings sysmon cannot honour, such as branch = true, downgrade to CTracer with only a warning.
    # COVERAGE_CORE and COVERAGE_RCFILE override pyproject.toml, so an inherited value could mask a regression.
    env = {k: v for k, v in os.environ.items() if not k.startswith("COVERAGE_")}
    result = subprocess.run(
        [sys.executable, "-I", "-c", REPORT_CORE],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    assert json.loads(result.stdout) == {"core": "SysMonitor"}, result.stderr
