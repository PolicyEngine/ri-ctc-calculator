"""The calculators give the model numbers and refuse other text."""

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import policyengine_us
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
# First, because app.py at the root has the name of the backend's package.
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app as backend  # noqa: E402
from app.services import calculator  # noqa: E402
from ri_ctc_calc.calculations import ctc  # noqa: E402
from ri_ctc_calc.calculations.household import (  # noqa: E402
    build_household_situation,
)
from ri_ctc_calc.calculations.number_inputs import (  # noqa: E402
    NumberInputError,
)

PEOPLE = {"age_head": 35, "age_spouse": 33, "dependent_ages": [4, 9]}
REQUEST = {
    **PEOPLE,
    "income": 30_000,
    "year": 2027,
    "reform_params": {"ctc_amount": 1200, "enable_exemption_reform": True},
}
SWEEP = build_household_situation(**PEOPLE, year=2027, with_axes=True)
POINT = build_household_situation(**PEOPLE, year=2027)
POINT["tax_units"]["your tax unit"]["adjusted_gross_income"] = {"2027": 30_000}
OTHER_TEXT = ["abc", "12 apples", "1,200", "nan", ""]
# Each route and the household it gives each of its three simulations.
routes = pytest.mark.parametrize(
    ("route", "household"),
    [("household-impact", SWEEP), ("household-benefit-quick", POINT)],
)


@pytest.fixture
def given_to_the_model(monkeypatch):
    """The households the calculators build simulations from."""
    received = []

    class Simulation:
        default_tax_benefit_system_instance = (
            policyengine_us.Simulation.default_tax_benefit_system_instance
        )

        def __init__(self, situation, reform=None):
            received.append(situation)
            # The net income depends on the ages and the credit.
            ages = [
                age
                for person in situation["people"].values()
                for age in person["age"].values()
            ]
            self.net_income = float(sum(ages))
            if reform is not None:
                amounts = reform.parameter_values[
                    "gov.contrib.states.ri.ctc.amount"
                ]
                self.net_income += sum(amounts.values())

        def calculate(self, variable, period, map_to=None):
            if variable == "adjusted_gross_income":
                return np.array([0.0, 1_000_000.0])
            return np.full(2, self.net_income)

    for module in (calculator, ctc):
        monkeypatch.setattr(module, "Simulation", Simulation)
    return received


def post(route, **changes):
    """Post a request, whose numbers may be ones JSON has no name for."""
    client = TestClient(backend, raise_server_exceptions=False)
    return client.post(
        f"/api/{route}",
        content=json.dumps({**REQUEST, **changes}),
        headers={"Content-Type": "application/json"},
    )


def build_with_age(monkeypatch, age):
    """Have the backend's builder give the head this age."""

    def build(**inputs):
        return build_household_situation(**{**inputs, "age_head": age})

    monkeypatch.setattr(calculator, "build_household_situation", build)


@routes
def test_an_ordinary_household_is_unchanged(
    given_to_the_model, route, household
):
    response = post(route)
    assert response.status_code == 200
    assert given_to_the_model == [household] * 3


@routes
@pytest.mark.parametrize(
    "changes",
    [
        {"age_head": "35"},
        {"age_spouse": "33"},
        {"dependent_ages": ["4", 9]},
        {"income": "30000"},
        {"year": "2027"},
        {"reform_params": {**REQUEST["reform_params"], "ctc_amount": "1200"}},
    ],
)
def test_number_text_in_a_request_gives_the_same_answer(
    given_to_the_model, route, household, changes
):
    ordinary = post(route).json()
    given_to_the_model.clear()
    response = post(route, **changes)
    assert response.status_code == 200
    assert response.json() == ordinary
    assert given_to_the_model == [household] * 3


@routes
@pytest.mark.parametrize("text", OTHER_TEXT)
@pytest.mark.parametrize(
    "field", ["age_head", "age_spouse", "dependent_ages", "income", "year"]
)
def test_a_request_with_other_text_is_refused(
    given_to_the_model, route, household, field, text
):
    many = field == "dependent_ages"
    response = post(route, **{field: [4, text] if many else text})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", field, *([1] if many else [])]
    assert given_to_the_model == []


@routes
def test_dependent_ages_must_be_a_list(given_to_the_model, route, household):
    response = post(route, dependent_ages="12")
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "dependent_ages"]
    assert given_to_the_model == []


@pytest.mark.parametrize(
    "route",
    ["household-impact", "household-benefit-quick", "aggregate-impact"],
)
@pytest.mark.parametrize("value", [*OTHER_TEXT, "inf", np.nan, np.inf])
@pytest.mark.parametrize(
    "field",
    [
        "ctc_amount",
        "ctc_refundability_cap",
        "ctc_phaseout_thresholds",
        "exemption_phaseout_thresholds",
    ],
)
def test_a_reform_takes_finite_numbers(
    given_to_the_model, route, field, value
):
    by_status = field.endswith("thresholds")
    reform = {field: {"SINGLE": value} if by_status else value}
    response = post(route, reform_params=reform)
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == [
        *("body", "reform_params", field),
        *(["SINGLE"] if by_status else []),
    ]
    assert given_to_the_model == []


@routes
def test_number_text_reaches_the_model_as_a_number(
    given_to_the_model, route, household, monkeypatch
):
    ordinary = post(route).json()
    given_to_the_model.clear()
    build_with_age(monkeypatch, "35")
    response = post(route)
    assert response.status_code == 200
    assert response.json() == ordinary
    assert given_to_the_model == [household] * 3


@routes
@pytest.mark.parametrize("text", OTHER_TEXT)
def test_other_text_is_refused_before_the_model(
    given_to_the_model, route, household, monkeypatch, text
):
    build_with_age(monkeypatch, text)
    response = post(route)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Value at `people/you/age/2027` must be a number, "
        "but it is text."
    }
    assert given_to_the_model == []


@routes
def test_the_backends_own_errors_are_unchanged(
    given_to_the_model, route, household, monkeypatch
):
    def fail(**_):
        raise ValueError("a detail of the calculation")

    monkeypatch.setattr(calculator, "create_custom_reform", fail)
    response = post(route)
    assert response.status_code == 500
    assert response.json() == {"detail": "a detail of the calculation"}


def test_the_credit_calculation_gives_the_model_numbers(given_to_the_model):
    ordinary = ctc.calculate_ri_ctc(**PEOPLE, income=30_000)
    text = {**PEOPLE, "age_head": "35", "income": "30000"}
    assert ctc.calculate_ri_ctc(**text) == ordinary
    household = build_household_situation(**PEOPLE, year=2026)
    household["tax_units"]["your tax unit"]["adjusted_gross_income"] = {
        2026: 30_000
    }
    assert given_to_the_model == [household] * 2


@pytest.mark.parametrize("text", OTHER_TEXT)
def test_the_credit_calculation_refuses_other_text(given_to_the_model, text):
    with pytest.raises(NumberInputError, match="must be a number"):
        ctc.calculate_ri_ctc(**PEOPLE, income=text)
    assert given_to_the_model == []


@pytest.fixture
def page(given_to_the_model, monkeypatch):
    """The Streamlit page's module, with a stand-in for Streamlit."""
    monkeypatch.setitem(sys.modules, "streamlit", MagicMock())
    spec = importlib.util.spec_from_file_location("page", ROOT / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "Simulation", calculator.Simulation)
    return module


@pytest.mark.parametrize("age", [35, "35"])
def test_the_page_gives_the_model_numbers(given_to_the_model, page, age):
    chart, *_ = page.create_chart(age, 33, (4, 9), {"ctc_amount": 1200})
    assert chart is not None
    household = build_household_situation(**PEOPLE, year=2026, with_axes=True)
    assert given_to_the_model == [household] * 3
    page.st.error.assert_not_called()


@pytest.mark.parametrize("text", OTHER_TEXT)
def test_the_page_shows_why_other_text_was_refused(
    given_to_the_model, page, text
):
    chart, *_ = page.create_chart(text, 33, (4, 9), {"ctc_amount": 1200})
    assert chart is None
    assert given_to_the_model == []
    message = page.st.error.call_args_list[0].args[0]
    assert message == (
        "Error generating charts: Value at `people/you/age/2026` must be "
        "a number, but it is text."
    )
