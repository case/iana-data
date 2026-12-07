"""Parsed views of the shared build for the typed-graph integrity suites.

The places/cultures/agreements integrity modules all read the session-wide
`full_build` from tests/conftest.py instead of the committed data/generated
files (which only exist after a `./bin/build`).
"""

import json
from types import SimpleNamespace

import pytest


@pytest.fixture(scope="session")
def typed_graph(full_build):
    tlds = {e["tld"]: e for e in json.loads(full_build.tlds_json.read_text())["tlds"]}
    return SimpleNamespace(
        tlds=tlds,
        places=json.loads(full_build.places_json.read_text()),
        cultures=json.loads(full_build.cultures_json.read_text()),
        agreements=json.loads(full_build.agreements_json.read_text()),
    )
