"""Lifetime value models: checked against published results, then on synthetic data with a known answer."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from clv.evaluate import top_share
from clv.models import BGNBD, GammaGamma

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def cdnow():
    return pd.read_csv(FIX / "cdnow_summary.csv")


def test_bgnbd_log_likelihood_matches_paper(cdnow):
    # Fader, Hardie & Lee (2005a): LL = -9582.4 at r=0.243, alpha=4.414, a=0.793, b=2.426
    ll = BGNBD.log_likelihood([0.243, 4.414, 0.793, 2.426], cdnow["frequency"], cdnow["recency"], cdnow["T"]).sum()
    assert ll == pytest.approx(-9582.4, abs=0.1)


def test_bgnbd_fit_recovers_published_parameters(cdnow):
    m = BGNBD().fit(cdnow["frequency"], cdnow["recency"], cdnow["T"])
    assert [m.r, m.alpha, m.a, m.b] == pytest.approx([0.243, 4.414, 0.793, 2.426], abs=0.002)
    # Worked example in the paper: x=2, t_x=30.43, T=38.86, next 39 weeks -> 1.226
    assert m.expected_purchases(39, 2, 30.43, 38.86) == pytest.approx(1.226, abs=0.001)


def test_gamma_gamma_fit_recovers_published_parameters():
    d = pd.read_csv(FIX / "cdnow_spend.csv")
    d = d[d["x"] > 0]
    g = GammaGamma().fit(d["x"], d["zbar"])
    # Fader, Hardie & Lee (2005b) / Hardie's note on the Gamma-Gamma model: p=6.25, q=3.74, gamma=15.44
    assert [g.p, g.q, g.v] == pytest.approx([6.25, 3.74, 15.44], abs=0.01)


def test_likelihood_stays_finite_when_b_is_huge():
    # The gammaln form of the likelihood broke down here and let the optimiser report a positive LL.
    ll = BGNBD.log_likelihood([0.7, 9.0, 1e-3, 1e16], np.array([0, 3, 10]), np.array([0, 5, 20]), np.array([30, 30, 30]))
    assert np.isfinite(ll).all()
    assert (ll < 0).all()


def test_bgnbd_recovers_a_simulated_population():
    """Simulate customers from known BG/NBD parameters and check the fit lands near them."""
    rng = np.random.default_rng(42)
    r, alpha, a, b = 0.8, 6.0, 0.6, 3.0
    n, T = 4000, 52.0
    lam = rng.gamma(r, 1 / alpha, n)
    p = rng.beta(a, b, n)
    x = np.zeros(n)
    t_x = np.zeros(n)
    for i in range(n):
        t = 0.0
        while True:
            t += rng.exponential(1 / lam[i])
            if t > T:
                break
            x[i] += 1
            t_x[i] = t
            if rng.random() < p[i]:  # drops out after this purchase
                break
    m = BGNBD().fit(x, t_x, np.full(n, T))
    assert m.r == pytest.approx(r, rel=0.15)
    assert m.alpha == pytest.approx(alpha, rel=0.2)
    assert m.a / (m.a + m.b) == pytest.approx(a / (a + b), rel=0.2)  # mean dropout probability


def test_prob_alive_rules():
    m = BGNBD(r=0.5, alpha=5, a=0.8, b=2.5)
    assert m.prob_alive(0, 0, 20) == 1.0  # no repeat purchase: cannot have dropped out yet
    # same frequency, longer silence since the last purchase -> less likely to be alive
    assert m.prob_alive(5, 18, 20) > m.prob_alive(5, 5, 20)


def test_gamma_gamma_shrinks_towards_population_mean():
    g = GammaGamma(p=6.0, q=4.0, v=15.0)
    pop = g.population_mean
    few, many = g.expected_value([1, 20], [100.0, 100.0])
    assert pop < few < many < 100  # more purchases -> trust the customer's own average more
    assert g.expected_value([0], [np.nan])[0] == pytest.approx(pop)


def test_top_share():
    pred = np.array([5, 4, 3, 2, 1, 0, 0, 0, 0, 0], float)
    actual = np.array([10, 0, 0, 0, 0, 0, 0, 0, 0, 10], float)
    assert top_share(pred, actual, 0.2) == pytest.approx(0.5)
