"""BG/NBD and Gamma-Gamma, fitted by maximum likelihood with scipy.

References
  Fader, Hardie & Lee (2005a), "Counting your customers" the easy way: an alternative to the
      Pareto/NBD model. Marketing Science 24(2). Likelihood eq. (6), conditional expectation eq. (10),
      probability alive (Appendix).
  Fader, Hardie & Lee (2005b), RFM and CLV: using iso-value curves for customer base analysis.
      Journal of Marketing Research 42(4). Gamma-Gamma spend model.

Inputs per customer (BG/NBD convention): x = repeat purchases, t_x = time of last purchase since the
first, T = time since the first purchase. Times are in weeks here: the optimiser is better behaved than
with days.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import betaln, gammaln, hyp2f1

LOG_BOUND = 12.0  # parameters kept within e^-12 .. e^12 (about 6e-6 .. 1.6e5)


def _fit(neg_ll, x0) -> np.ndarray:
    """Minimise over log-parameters (keeps them positive) from several starts; keep the best.

    Parameters are bounded so a flat likelihood cannot send one off to infinity: a value at the bound
    is reported as such (see at_bound), and means the data cannot pin that parameter down.
    """
    bounds = [(-LOG_BOUND, LOG_BOUND)] * len(x0)
    best = None
    for shift in (0.0, -1.0, 1.0):
        start = np.clip(np.asarray(x0) + shift, -LOG_BOUND, LOG_BOUND)
        res = minimize(neg_ll, start, method="Nelder-Mead", bounds=bounds,
                       options={"maxiter": 20_000, "xatol": 1e-8, "fatol": 1e-10})
        res = min(res, minimize(neg_ll, res.x, method="L-BFGS-B", bounds=bounds), key=lambda r: r.fun)
        if best is None or res.fun < best.fun:
            best = res
    return np.exp(best.x)


def at_bound(value: float) -> bool:
    return abs(np.log(value)) >= LOG_BOUND - 1e-3


@dataclass
class BGNBD:
    r: float = np.nan
    alpha: float = np.nan
    a: float = np.nan
    b: float = np.nan

    @staticmethod
    def log_likelihood(params, x, t_x, T) -> np.ndarray:
        r, alpha, a, b = params
        x, t_x, T = (np.asarray(v, float) for v in (x, t_x, T))
        a1 = gammaln(r + x) - gammaln(r) + r * np.log(alpha)
        # B(a, b + x) / B(a, b), written with betaln: the gammaln form loses all precision when b is
        # very large, and the optimiser then exploits the rounding error.
        a2 = betaln(a, b + x) - betaln(a, b)
        a3 = -(r + x) * np.log(alpha + T)
        repeat = x > 0
        a4 = np.full_like(x, -np.inf)
        a4[repeat] = (
            np.log(a) - np.log(b + x[repeat] - 1) - (r + x[repeat]) * np.log(alpha + t_x[repeat])
        )
        return a1 + a2 + np.logaddexp(a3, a4)

    def fit(self, x, t_x, T) -> BGNBD:
        def neg_ll(log_params):
            return -self.log_likelihood(np.exp(log_params), x, t_x, T).sum()

        self.r, self.alpha, self.a, self.b = _fit(neg_ll, np.log([0.5, np.mean(T), 0.8, 2.0]))
        return self

    def prob_alive(self, x, t_x, T) -> np.ndarray:
        x, t_x, T = (np.asarray(v, float) for v in (x, t_x, T))
        ratio = np.where(
            x > 0,
            self.a / (self.b + x - 1) * ((self.alpha + T) / (self.alpha + t_x)) ** (self.r + x),
            0.0,
        )
        return 1.0 / (1.0 + ratio)

    def expected_purchases(self, t: float, x, t_x, T) -> np.ndarray:
        """Expected purchases in the next t weeks for a customer with history (x, t_x, T)."""
        if np.isclose(self.a, 1.0):
            raise ValueError("the closed form is undefined at a = 1")
        x, t_x, T = (np.asarray(v, float) for v in (x, t_x, T))
        r, alpha, a, b = self.r, self.alpha, self.a, self.b
        z = t / (alpha + T + t)
        hyp = hyp2f1(r + x, b + x, a + b + x - 1, z)
        numerator = (a + b + x - 1) / (a - 1) * (1 - ((alpha + T) / (alpha + T + t)) ** (r + x) * hyp)
        return numerator * self.prob_alive(x, t_x, T)


@dataclass
class GammaGamma:
    p: float = np.nan
    q: float = np.nan
    v: float = np.nan

    @staticmethod
    def log_likelihood(params, x, m) -> np.ndarray:
        p, q, v = params
        x, m = np.asarray(x, float), np.asarray(m, float)
        return (
            gammaln(p * x + q) - gammaln(p * x) - gammaln(q)
            + q * np.log(v) + (p * x - 1) * np.log(m) + p * x * np.log(x)
            - (p * x + q) * np.log(x * m + v)
        )

    def fit(self, x, m) -> GammaGamma:
        """x: repeat purchases (> 0), m: mean value of those repeat purchases (> 0)."""
        def neg_ll(log_params):
            return -self.log_likelihood(np.exp(log_params), x, m).sum()

        self.p, self.q, self.v = _fit(neg_ll, np.log([2.0, 3.0, np.median(m)]))
        return self

    @property
    def population_mean(self) -> float:
        return self.p * self.v / (self.q - 1) if self.q > 1 else np.inf

    def expected_value(self, x, m) -> np.ndarray:
        """Expected value per purchase. Customers with no repeat purchases get the population mean."""
        x = np.asarray(x, float)
        m = np.nan_to_num(np.asarray(m, float))
        cond = (self.v + x * m) * self.p / (self.p * x + self.q - 1)
        return np.where(x > 0, cond, self.population_mean)
