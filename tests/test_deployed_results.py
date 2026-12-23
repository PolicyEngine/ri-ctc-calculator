"""Made-up households give the results the deployed server gave on 2026-12-23.

These need the versions in scripts/modal_serve_requirements.txt, which are the ones it runs.
"""

import json
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# First, because app.py at the root has the name of the backend's package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.main import app as backend  # noqa: E402

CASES = json.loads(Path(__file__).with_name("deployed_results.json").read_text())


def test_the_model_is_the_deployed_one():
    assert version("policyengine-us") == "1.729.5"


@pytest.mark.parametrize("case", CASES)
def test_results_match_the_deployed_server(case):
    answer = TestClient(backend).post(
        "/api/household-benefit-quick", json=case["request"]
    )
    assert answer.status_code == 200
    # Differences between large 32-bit amounts can be off by two cents.
    assert answer.json() == pytest.approx(case["response"], rel=1e-6, abs=0.05)
