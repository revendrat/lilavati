import pytest

from lilavati.agents.forensics import ForensicEngine


def _args(**over: float) -> dict[str, float]:
    # Identical years => every index equals 1; TATA = 0 (net income == CFO).
    base = {
        "revenue_t": 1000.0, "revenue_t_minus_1": 1000.0,
        "cogs_t": 600.0, "cogs_t_minus_1": 600.0,
        "receivables_t": 100.0, "receivables_t_minus_1": 100.0,
        "current_assets_t": 400.0, "current_assets_t_minus_1": 400.0,
        "ppe_t": 300.0, "ppe_t_minus_1": 300.0,
        "total_assets_t": 1000.0, "total_assets_t_minus_1": 1000.0,
        "depreciation_t": 30.0, "depreciation_t_minus_1": 30.0,
        "sga_t": 150.0, "sga_t_minus_1": 150.0,
        "long_term_debt_t": 200.0, "long_term_debt_t_minus_1": 200.0,
        "current_liabilities_t": 150.0, "current_liabilities_t_minus_1": 150.0,
        "net_income_t": 100.0, "cfo_t": 100.0,
    }
    base.update(over)
    return base


def test_all_indices_one_matches_published_coefficients() -> None:
    # Beneish (1999): -4.84 + .920 + .528 + .404 + .892 + .115 - .172 + 4.679*0 - .327 = -2.480
    res = ForensicEngine.calculate_beneish_m_score(**_args())
    assert res.m_score == pytest.approx(-2.480, abs=1e-9)
    assert res.is_likely_manipulator is False


def test_higher_leverage_lowers_score() -> None:
    base = ForensicEngine.calculate_beneish_m_score(**_args()).m_score
    levered = ForensicEngine.calculate_beneish_m_score(
        **_args(long_term_debt_t=400.0)
    ).m_score
    assert levered < base  # LVGI coefficient is negative (-0.327)


def test_accruals_coefficient_is_4_679() -> None:
    base = ForensicEngine.calculate_beneish_m_score(**_args()).m_score
    # net income 100 above CFO on assets of 1000 => TATA = 0.1 => +0.4679
    hi = ForensicEngine.calculate_beneish_m_score(**_args(cfo_t=0.0)).m_score
    assert hi - base == pytest.approx(4.679 * 0.1, abs=1e-9)


def test_score_exactly_at_threshold_is_not_flagged() -> None:
    # DSRI = 135.4 / 100 = 1.354 and TATA = (100 - 20) / 1000 = 0.08, other indices 1. With the
    # Beneish (1999) coefficients: -2.480 + 0.920 * 0.354 + 4.679 * 0.08 = -2.480 + 0.32568 + 0.37432
    # = -1.78 exactly. Beneish flags M > -1.78; the float sum is -1.7799999999999998, which the old
    # comparison flagged as a likely manipulator.
    res = ForensicEngine.calculate_beneish_m_score(**_args(receivables_t=135.4, cfo_t=20.0))
    assert res.dsri == pytest.approx(1.354, rel=1e-15) and res.tata == pytest.approx(0.08, rel=1e-15)
    assert res.m_score == pytest.approx(-1.78, abs=1e-12)
    assert res.is_likely_manipulator is False


def test_score_just_above_threshold_is_flagged() -> None:
    # TATA 0.081 adds 4.679 * 0.001 = 0.004679: M = -1.775321 > -1.78
    res = ForensicEngine.calculate_beneish_m_score(**_args(receivables_t=135.4, cfo_t=19.0))
    assert res.m_score == pytest.approx(-1.775321, abs=1e-12)
    assert res.is_likely_manipulator is True


@pytest.mark.parametrize("field", list(_args()))
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_input_raises_value_error_naming_the_input(field: str, bad: float) -> None:
    # A NaN input gave M = NaN, and NaN > -1.78 is false, so the firm was reported "LOW RISK".
    with pytest.raises(ValueError, match=field):
        ForensicEngine.calculate_beneish_m_score(**_args(**{field: bad}))


@pytest.mark.parametrize("field", ["revenue_t", "revenue_t_minus_1", "receivables_t_minus_1",
                                   "sga_t_minus_1", "total_assets_t", "total_assets_t_minus_1"])
@pytest.mark.parametrize("value", [0.0, -1.0])
def test_non_positive_denominator_raises_value_error_naming_the_input(field: str, value: float) -> None:
    # Zero used to surface as a bare ZeroDivisionError with no hint which input was bad.
    with pytest.raises(ValueError, match=field):
        ForensicEngine.calculate_beneish_m_score(**_args(**{field: value}))


@pytest.mark.parametrize("year", ["t", "t_minus_1"])
def test_zero_ppe_plus_depreciation_raises_value_error(year: str) -> None:
    # The depreciation rate D / (PP&E + D) is undefined when both are zero.
    with pytest.raises(ValueError, match=f"ppe_{year} \\+ depreciation_{year}"):
        ForensicEngine.calculate_beneish_m_score(**_args(**{f"ppe_{year}": 0.0, f"depreciation_{year}": 0.0}))


@pytest.mark.parametrize(
    ("over", "index", "reason"),
    [
        ({"cogs_t": 1000.0}, "gmi", "gross margin"),  # this year's gross margin is zero
        ({"current_assets_t_minus_1": 700.0}, "aqi", "asset quality"),  # 1 - (CA + PP&E)/TA = 0 last year
        ({"depreciation_t": 0.0}, "depi", "depreciation"),  # this year's depreciation rate is zero
        ({"long_term_debt_t_minus_1": 0.0, "current_liabilities_t_minus_1": 0.0}, "lvgi", "leverage"),
    ],
)
def test_neutral_fallbacks_are_reported(over: dict[str, float], index: str, reason: str) -> None:
    res = ForensicEngine.calculate_beneish_m_score(**_args(**over))
    assert getattr(res, index) == 1.0
    assert list(res.neutralised_indices) == [index]
    assert reason in res.neutralised_indices[index]
    assert index.upper() in res.risk_assessment and "1.0" in res.risk_assessment


def test_no_fallback_reports_none() -> None:
    res = ForensicEngine.calculate_beneish_m_score(**_args(receivables_t=135.4, cfo_t=20.0))
    assert res.neutralised_indices == {}
    assert "neutral" not in res.risk_assessment


def test_an_index_that_is_exactly_one_is_not_a_fallback() -> None:
    # Identical years give GMI = AQI = DEPI = LVGI = 1 by computation, not by fallback.
    res = ForensicEngine.calculate_beneish_m_score(**_args())
    assert (res.gmi, res.aqi, res.depi, res.lvgi) == (1.0, 1.0, 1.0, 1.0)
    assert res.neutralised_indices == {}
