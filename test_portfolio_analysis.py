import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import numpy as np
import pandas as pd

import portfolio_analysis as pa

TICKERS = ["AAA", "BBB"]


def tangency(exp_ret, std_dev, cov, rf):
    out = io.StringIO()
    with redirect_stdout(out):
        w = pa.tangency_portfolio(
            pd.Series(exp_ret, index=TICKERS), pd.Series(std_dev, index=TICKERS), cov, rf
        )
    return w, out.getvalue()


class TangencyPortfolioTest(unittest.TestCase):
    def test_interior_solution(self):
        w, output = tangency([10, 20], [20, 30], 0, 2)
        self.assertAlmostEqual(w.iloc[0, 0], 0.5)
        self.assertEqual(output, "")

    def test_weight_clamped_without_short_selling(self):
        w, _ = tangency([10, 11], [20, 30], 500, 2)
        self.assertEqual(w.iloc[:, 0].tolist(), [1, 0])

    def test_negative_risk_premia_pick_max_sharpe_portfolio(self):
        exp_ret = pd.Series([1, 3], index=TICKERS)
        std_dev = pd.Series([20, 30], index=TICKERS)
        w, output = tangency(exp_ret, std_dev, 0, 5)
        self.assertIn("Warning", output)
        self.assertAlmostEqual(w.iloc[:, 0].sum(), 1)
        exp_ret_p, std_dev_p = pa.portfolio_stats(exp_ret, std_dev, 0, w)
        sharpe_p = (exp_ret_p - 5) / std_dev_p
        self.assertGreaterEqual(sharpe_p, ((exp_ret - 5) / std_dev).max() - 1e-9)

    def test_zero_denominator_does_not_divide_by_zero(self):
        w, output = tangency([5, 5], [20, 30], 0, 5)
        self.assertIn("Warning", output)
        self.assertTrue(w.iloc[:, 0].between(0, 1).all())

    def test_short_selling_undefined_case_warns_and_falls_back(self):
        with patch.object(pa, "SHORT_SELLING", True):
            w, output = tangency([1, 3], [20, 30], 0, 5)
        self.assertIn("undefined with short selling", output)
        self.assertTrue(w.iloc[:, 0].between(0, 1).all())


class PortfolioTableTest(unittest.TestCase):
    exp_ret = pd.Series([10, 20], index=TICKERS)
    std_dev = pd.Series([20, 30], index=TICKERS)

    def test_default_range_is_long_only(self):
        table = pa.portfolio_table(self.exp_ret, self.std_dev, 0)
        self.assertEqual(table["w_1"].iloc[0], 0)
        self.assertEqual(table["w_1"].iloc[-1], 1)

    def test_custom_range_includes_short_positions(self):
        table = pa.portfolio_table(self.exp_ret, self.std_dev, 0, w_min=-0.5, w_max=1.5)
        self.assertAlmostEqual(table["w_1"].iloc[0], -0.5)
        self.assertAlmostEqual(table["w_1"].iloc[-1], 1.5)
        self.assertTrue(np.allclose(table["w_1"] + table["w_2"], 1))


if __name__ == "__main__":
    unittest.main()
