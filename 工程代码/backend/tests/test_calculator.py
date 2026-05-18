import pytest

from app.services.calculator import PricingCalculator


@pytest.fixture()
def calculator():
    return PricingCalculator()


def test_ouguang_initial_qeh_l2(calculator):
    quote = calculator.calc_price(
        systems=["Q", "E", "H"],
        emp=24,
        risks={"Q": "L2", "E": "L2", "H": "L2"},
        audit_type="initial",
    )

    assert quote["employee_tier"] == "16-25"
    assert quote["mandays"]["Q"] == 1.5
    assert quote["mandays"]["E"] == 2.5
    assert quote["mandays"]["H"] == 2.5
    assert quote["mandays"]["subtotal"] == 6.5
    assert quote["mandays"]["final"] == 5.0
    assert quote["audit_fee"] == 3500
    assert quote["cert_fee"] == 4500
    assert quote["price_low"] == 8000
    assert quote["price_high"] == 8700


def test_rounding_boundaries(calculator):
    assert calculator.round_manday(1.28) == 1.0
    assert calculator.round_manday(1.68) == 1.5
    assert calculator.round_manday(2.52) == 2.5
    assert calculator.round_manday(2.82) == 3.0
    assert calculator.round_manday(1.3) == 1.5
    assert calculator.round_manday(1.8) == 2.0


def test_single_q_uses_056_factor(calculator):
    result = calculator.calc_single_system("Q", 24, "L1", "initial")

    assert result["base_manday"] == 3.0
    assert result["factor"] == 0.56
    assert result["manday_initial"] == 1.5


def test_eh_l1_uses_064_factor(calculator):
    result = calculator.calc_single_system("E", 24, "L1", "initial")

    assert result["base_manday"] == 5.5
    assert result["factor"] == 0.64
    assert result["manday_initial"] == 3.5


def test_supervision_and_recert_manday(calculator):
    quote_super = calculator.calc_price(
        systems=["Q", "E", "H"],
        emp=24,
        risks={"Q": "L2", "E": "L2", "H": "L2"},
        audit_type="super",
    )
    quote_re = calculator.calc_price(
        systems=["Q", "E", "H"],
        emp=24,
        risks={"Q": "L2", "E": "L2", "H": "L2"},
        audit_type="re",
    )

    assert quote_super["stage_manday"] == 1.5
    assert quote_super["audit_fee"] == 1050
    assert quote_super["price_low"] == 5550
    assert quote_re["stage_manday"] == 3.5
    assert quote_re["audit_fee"] == 2450
    assert quote_re["price_low"] == 6950


def test_employee_tier_boundaries(calculator):
    assert calculator.get_employee_tier(15) == "≤15"
    assert calculator.get_employee_tier(16) == "16-25"
    assert calculator.get_employee_tier(25) == "16-25"
    assert calculator.get_employee_tier(26) == "26-45"
    assert calculator.get_employee_tier(10700) == "8501-10700"

    with pytest.raises(ValueError, match="最多 10700 人"):
        calculator.get_employee_tier(10701)


def test_cert_fee_matrix_special_qeh_l2_super(calculator):
    quote_qe_l2_super = calculator.calc_price(
        systems=["Q", "E"],
        emp=24,
        risks={"Q": "L2", "E": "L2"},
        audit_type="super",
    )
    quote_qe_l1_super = calculator.calc_price(
        systems=["Q", "E"],
        emp=24,
        risks={"Q": "L2", "E": "L1"},
        audit_type="super",
    )
    quote_eh_super = calculator.calc_price(
        systems=["E", "H"],
        emp=24,
        risks={"E": "L2", "H": "L2"},
        audit_type="super",
    )

    assert quote_qe_l2_super["cert_fee"] == 1500
    assert quote_qe_l2_super["price_low"] == 2200
    assert quote_qe_l1_super["cert_fee"] == 3000
    assert quote_eh_super["cert_fee"] == 3000


def test_html_parity_sample_values(calculator):
    samples = [
        (["Q"], {"Q": "L1"}, "initial", 24, 2550, 3250, 1.5),
        (["E"], {"E": "L1"}, "initial", 24, 3950, 4650, 3.5),
        (["Q", "E"], {"Q": "L2", "E": "L2"}, "initial", 24, 5100, 5800, 3.0),
        (["Q", "E"], {"Q": "L2", "E": "L2"}, "super", 24, 2200, 2900, 1.0),
        (["Q", "E", "H"], {"Q": "L2", "E": "L2", "H": "L2"}, "super", 24, 5550, 6250, 1.5),
    ]

    for systems, risks, audit_type, emp, low, high, stage_manday in samples:
        quote = calculator.calc_price(systems, emp, risks, audit_type)
        assert quote["price_low"] == low
        assert quote["price_high"] == high
        assert quote["stage_manday"] == stage_manday
