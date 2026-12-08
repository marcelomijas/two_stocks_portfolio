import io
import contextlib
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
            pd.Series(exp_ret, index=TICKERS),
            pd.Series(std_dev, index=TICKERS),
            cov,
            rf,
        )
    return w, out.getvalue()


class TangencyPortfolioTest(unittest.TestCase):
    def test_interior_solution(self):
        w, output = tangency([10, 20], [20, 30], 0, 2)
        self.assertAlmostEqual(w.iloc[0, 0], 0.5)
        self.assertEqual(output, "")

    def test_weight_is_clamped_to_long_only(self):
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


class PortfolioTableTest(unittest.TestCase):
    exp_ret = pd.Series([10, 20], index=TICKERS)
    std_dev = pd.Series([20, 30], index=TICKERS)

    def test_weights_span_zero_to_one(self):
        table = pa.portfolio_table(self.exp_ret, self.std_dev, 0)
        self.assertEqual(table["w_1"].iloc[0], 0)
        self.assertEqual(table["w_1"].iloc[-1], 1)
        self.assertTrue(np.allclose(table["w_1"] + table["w_2"], 1))


class AssetsStatsTest(unittest.TestCase):
    @staticmethod
    def prices(n=40, missing=None):
        index = pd.date_range("2026-01-05", periods=n, freq="W-MON")
        rng = np.random.default_rng(0)
        data = pd.DataFrame(
            100 * np.cumprod(1 + rng.normal(0.002, 0.03, (n, 2)), axis=0),
            index=index,
            columns=TICKERS,
        )
        if missing is not None:
            data.iloc[missing, 1] = np.nan
        return data

    def stats(self, prices):
        with redirect_stdout(io.StringIO()):
            return pa.assets_stats(prices)

    def test_all_statistics_use_the_same_sample(self):
        prices = self.prices(missing=10)
        exp_ret, std_dev, cov, _ = self.stats(prices)
        common = prices.pct_change(fill_method=None).dropna() * 100
        self.assertEqual(len(common), 37)
        self.assertAlmostEqual(exp_ret["AAA"], common["AAA"].mean() * 52)
        self.assertAlmostEqual(std_dev["BBB"], common["BBB"].std() * np.sqrt(52))
        self.assertAlmostEqual(cov, common.cov().iloc[0, 1] * 52)

    def test_too_few_observations_raises(self):
        with self.assertRaisesRegex(ValueError, "overlapping observations"):
            self.stats(self.prices(n=20))

    def test_asset_without_price_variation_raises(self):
        prices = self.prices()
        prices["BBB"] = 50.0
        with self.assertRaisesRegex(ValueError, "BBB has no price variation"):
            self.stats(prices)

    def test_other_than_two_assets_raises(self):
        prices = self.prices()
        for bad in (prices[["AAA"]], prices.assign(CCC=prices["AAA"])):
            with self.assertRaisesRegex(ValueError, "Exactly two assets"):
                self.stats(bad)


class DownloadAssetsTest(unittest.TestCase):
    def test_current_unfinished_week_is_dropped(self):
        today = pd.Timestamp.today().normalize()
        if today.weekday() >= 5:
            self.skipTest("the current week is complete on weekends")
        week_start = today - pd.Timedelta(days=today.weekday())
        for tz in (None, "Europe/Madrid"):
            with self.subTest(tz=tz):
                index = pd.DatetimeIndex(
                    [week_start - pd.Timedelta(weeks=1), week_start], tz=tz
                )
                close = pd.DataFrame(
                    {"AAA": [1.0, 2.0], "BBB": [3.0, 4.0]}, index=index
                )
                downloaded = pd.concat({"Close": close}, axis=1)
                with patch.object(pa.yf, "download", return_value=downloaded):
                    with redirect_stdout(io.StringIO()):
                        result = pa.download_assets(TICKERS)
                self.assertEqual(list(result.index), [index[0]])

    def test_columns_follow_the_requested_order(self):
        index = pd.date_range("2026-01-05", periods=3, freq="W-MON")
        close = pd.DataFrame({"AAA": [1.0, 2.0, 3.0], "BBB": [4.0, 5.0, 6.0]}, index=index)
        result = self.download(close, requested=["BBB", "AAA"])
        self.assertEqual(list(result.columns), ["BBB", "AAA"])
        self.assertEqual(result["BBB"].tolist(), [4.0, 5.0, 6.0])

    def test_column_not_matching_a_ticker_is_reported(self):
        index = pd.date_range("2026-01-05", periods=3, freq="W-MON")
        close = pd.DataFrame({"AAA": [1.0, 2.0, 3.0], "BBB": [4.0, 5.0, 6.0]}, index=index)
        with self.assertRaisesRegex(ValueError, "No price data found for: ZZZ"):
            self.download(close, requested=["AAA", "ZZZ"])

    def test_missing_ticker_data_raises(self):
        index = pd.date_range("2026-01-05", periods=2, freq="W-MON")
        downloaded = pd.concat({"Close": pd.DataFrame({"AAA": [1.0, 2.0]}, index=index)}, axis=1)
        with patch.object(pa.yf, "download", return_value=downloaded):
            with redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "2 different tickers"):
                    pa.download_assets(["AAA", "AAA"])

    def download(self, close, requested=None):
        downloaded = pd.concat({"Close": close}, axis=1)
        with patch.object(pa.yf, "download", return_value=downloaded):
            with redirect_stdout(io.StringIO()):
                return pa.download_assets(requested or list(close.columns))

    def test_all_nan_column_is_reported_by_name(self):
        index = pd.date_range("2026-01-05", periods=3, freq="W-MON")
        close = pd.DataFrame({"AAA": [1.0, 2.0, 3.0], "ZZZ": np.nan}, index=index)
        with self.assertRaisesRegex(ValueError, "No price data found for: ZZZ"):
            self.download(close)

    def test_empty_download_is_reported(self):
        close = pd.DataFrame(columns=["AAA", "ZZZ"], dtype=float)
        with self.assertRaisesRegex(ValueError, "No price data found for: AAA, ZZZ"):
            self.download(close)

    def test_download_without_close_data_is_reported(self):
        for empty in (pd.DataFrame(), None):
            with self.subTest(empty=empty):
                with patch.object(pa.yf, "download", return_value=empty):
                    with redirect_stdout(io.StringIO()):
                        with self.assertRaisesRegex(ValueError, "No price data found"):
                            pa.download_assets(TICKERS)


class DownloadRfTest(unittest.TestCase):
    @staticmethod
    def fake_ticker(info=None, history=None, info_error=None, history_error=None):
        class FakeTicker:
            @property
            def info(self):
                if info_error:
                    raise info_error
                return info

            def history(self, period):
                if history_error:
                    raise history_error
                return history

        return FakeTicker()

    def download_rf(self, fake):
        with patch.object(pa.yf, "Ticker", return_value=fake):
            with redirect_stdout(io.StringIO()) as output:
                return pa.download_rf("^X"), output.getvalue()

    def test_uses_previous_close_and_long_name(self):
        info = {"previousClose": 4.2, "regularMarketPrice": 4.3, "longName": "Long"}
        rf, output = self.download_rf(self.fake_ticker(info))
        self.assertEqual(rf, 4.2)
        self.assertIn("Long", output)

    def test_falls_back_to_regular_market_price_and_short_name(self):
        info = {"regularMarketPrice": 4.3, "shortName": "Short"}
        rf, output = self.download_rf(self.fake_ticker(info))
        self.assertEqual(rf, 4.3)
        self.assertIn("Short", output)

    def test_falls_back_to_last_close_of_history(self):
        history = pd.DataFrame({"Close": [4.0, 4.1, np.nan]})
        rf, _ = self.download_rf(self.fake_ticker({}, history))
        self.assertEqual(rf, 4.1)

    def test_history_is_used_when_info_fails(self):
        fake = self.fake_ticker(
            info_error=ConnectionError("rate limited"),
            history=pd.DataFrame({"Close": [4.0]}),
        )
        rf, _ = self.download_rf(fake)
        self.assertEqual(rf, 4.0)

    def test_failure_raises_clear_error(self):
        fake = self.fake_ticker(
            info_error=ConnectionError("offline"),
            history_error=ConnectionError("offline"),
        )
        with self.assertRaisesRegex(ValueError, r"risk-free rate \(\^X\): offline"):
            self.download_rf(fake)

    def test_no_rate_anywhere_raises_clear_error(self):
        fake = self.fake_ticker({}, pd.DataFrame({"Close": []}, dtype=float))
        with self.assertRaisesRegex(ValueError, "Could not download the risk-free rate"):
            self.download_rf(fake)


class MinimumVarianceTest(unittest.TestCase):
    def test_identical_assets_get_equal_weights(self):
        std_dev = pd.Series([30.0, 30.0], index=TICKERS)
        with redirect_stdout(io.StringIO()) as output:
            w = pa.minimum_variance_portfolio(std_dev, 900.0)
        self.assertEqual(w.iloc[:, 0].tolist(), [0.5, 0.5])
        self.assertIn("practically identical", output.getvalue())

    def test_regular_assets_keep_the_closed_form_solution(self):
        std_dev = pd.Series([20.0, 30.0], index=TICKERS)
        w = pa.minimum_variance_portfolio(std_dev, 0)
        self.assertAlmostEqual(w.iloc[0, 0], 900 / 1300)


class InputTickersTest(unittest.TestCase):
    @staticmethod
    def info(symbol, **extra):
        return type("FakeTicker", (), {"info": {"symbol": symbol, **extra}})()

    def run_input_tickers(self, answers, lookups):
        """Run input_tickers feeding `answers` and mapping typed symbols to fake lookups."""

        def fake_ticker(symbol):
            result = lookups[symbol]
            if isinstance(result, Exception):
                raise result
            return result

        out = io.StringIO()
        with patch("builtins.input", side_effect=answers), patch.object(
            pa.yf, "Ticker", side_effect=fake_ticker
        ), redirect_stdout(out):
            try:
                return pa.input_tickers(), out.getvalue()
            except ValueError as error:
                self.assertEqual(str(error), "Too many failed attempts")
                return None, out.getvalue()

    def test_valid_tickers(self):
        lookups = {
            "AAA": self.info("AAA", longName="Alpha"),
            "BBB": self.info("BBB", shortName="Beta"),
        }
        tickers, output = self.run_input_tickers(["AAA", "BBB"], lookups)
        self.assertEqual(tickers, ["AAA", "BBB"])
        self.assertIn("Beta", output)

    def test_currency_is_shown_next_to_the_name(self):
        lookups = {
            "AAA": self.info("AAA", longName="Alpha", currency="USD"),
            "BBB": self.info("BBB", longName="Beta"),
        }
        tickers, output = self.run_input_tickers(["AAA", "BBB"], lookups)
        self.assertIn("Alpha (USD)", output)
        self.assertIn("Beta", output)
        self.assertNotIn("Beta (", output)
        self.assertNotIn("Warning", output)

    def test_warning_when_the_assets_have_different_currencies(self):
        lookups = {
            "AAA": self.info("AAA", currency="USD"),
            "BBB": self.info("BBB", currency="EUR"),
        }
        tickers, output = self.run_input_tickers(["AAA", "BBB"], lookups)
        self.assertEqual(tickers, ["AAA", "BBB"])
        self.assertIn("different currencies (USD, EUR)", output)
        self.assertIn("BBB is quoted in EUR but the risk-free rate is in USD", output)
        self.assertNotIn("AAA is quoted", output)

    def test_warning_when_both_assets_differ_from_the_risk_free_currency(self):
        lookups = {
            "AAA": self.info("AAA", currency="EUR"),
            "BBB": self.info("BBB", currency="EUR"),
        }
        _, output = self.run_input_tickers(["AAA", "BBB"], lookups)
        self.assertNotIn("different currencies", output)
        self.assertIn("AAA is quoted in EUR", output)
        self.assertIn("BBB is quoted in EUR", output)

    def test_invalid_ticker_is_retried(self):
        lookups = {
            "ZZZ": type("FakeTicker", (), {"info": {"trailingPegRatio": None}})(),
            "AAA": self.info("AAA"),
            "BBB": self.info("BBB"),
        }
        tickers, output = self.run_input_tickers(["ZZZ", "  ", "AAA", "BBB"], lookups)
        self.assertEqual(tickers, ["AAA", "BBB"])
        self.assertEqual(output.count("Invalid ticker symbol"), 2)

    def test_accepted_quote_types_and_missing_type(self):
        for quote_type in (*pa.ALLOWED_QUOTE_TYPES, None):
            with self.subTest(quote_type=quote_type):
                lookups = {"AAA": self.info("AAA", quoteType=quote_type)}
                if quote_type is None:
                    lookups = {"AAA": self.info("AAA")}
                with patch.object(pa.yf, "Ticker", side_effect=lambda s: lookups[s]):
                    self.assertEqual(pa.lookup_ticker("AAA")[0], "AAA")

    def test_other_quote_types_are_rejected_with_a_specific_message(self):
        for quote_type in ("CURRENCY", "CRYPTOCURRENCY", "FUTURE", "INDEX"):
            with self.subTest(quote_type=quote_type):
                lookups = {"XXX": self.info("XXX", quoteType=quote_type)}
                with patch.object(pa.yf, "Ticker", side_effect=lambda s: lookups[s]):
                    with self.assertRaisesRegex(
                        ValueError, f"XXX is a {quote_type}, not one of: EQUITY"
                    ):
                        pa.lookup_ticker("XXX")

    def test_rejected_quote_type_uses_a_retry(self):
        lookups = {
            "XXX": self.info("XXX", quoteType="CURRENCY"),
            "AAA": self.info("AAA", quoteType="EQUITY"),
            "BBB": self.info("BBB", quoteType="ETF"),
        }
        tickers, output = self.run_input_tickers(["XXX", "AAA", "BBB"], lookups)
        self.assertEqual(tickers, ["AAA", "BBB"])
        self.assertIn("XXX is a CURRENCY", output)
        tickers, _ = self.run_input_tickers(["XXX"] * 3 + [""], lookups)
        self.assertIsNone(tickers)

    def test_network_error_is_reported_and_retried(self):
        lookups = {
            "AAA": ConnectionError("offline"),
            "BBB": self.info("BBB"),
            "CCC": self.info("CCC"),
        }
        tickers, output = self.run_input_tickers(["AAA", "BBB", "CCC"], lookups)
        self.assertIn("offline", output)
        self.assertEqual(tickers, ["BBB", "CCC"])

    def test_same_symbol_is_rejected_even_with_different_spelling(self):
        lookups = {
            "aaa": self.info("AAA"),
            "AAA": self.info("AAA"),
            "BBB": self.info("BBB"),
        }
        tickers, output = self.run_input_tickers(["aaa", "AAA", "BBB"], lookups)
        self.assertEqual(tickers, ["AAA", "BBB"])
        self.assertIn("AAA was already selected", output)

    def test_repeating_the_same_symbol_raises_after_two_retries(self):
        lookups = {"AAA": self.info("AAA")}
        tickers, output = self.run_input_tickers(["AAA"] * 4 + [""], lookups)
        self.assertIsNone(tickers)
        self.assertEqual(output.count("already selected"), 3)

    def test_raises_after_two_retries(self):
        lookups = {"ZZZ": ValueError("Invalid ticker symbol")}
        answers = ["ZZZ", "ZZZ", "ZZZ", ""]
        tickers, output = self.run_input_tickers(answers, lookups)
        self.assertIsNone(tickers)
        self.assertEqual(output.count("Invalid ticker symbol"), 3)


class SharpeRatioTest(unittest.TestCase):
    def test_zero_risk_follows_floating_point_rules(self):
        self.assertEqual(pa.sharpe_ratio(10.0, 0.0, 2.0), float("inf"))
        self.assertEqual(pa.sharpe_ratio(1.0, 0.0, 2.0), float("-inf"))
        self.assertTrue(np.isnan(pa.sharpe_ratio(2.0, 0.0, 2.0)))

    def test_zero_risk_portfolio_with_perfectly_negative_correlation(self):
        exp_ret = pd.Series([20.0, 3.0], index=TICKERS)
        std_dev = pd.Series([20.0, 30.0], index=TICKERS)
        weights = pa.minimum_variance_portfolio(std_dev, -600.0)
        portfolio = pa.build_portfolio(weights, exp_ret, std_dev, -600.0, 5.0)
        self.assertAlmostEqual(portfolio.exp_ret, 13.2)
        self.assertAlmostEqual(portfolio.std_dev, 0, places=6)

    def test_scalars_and_series(self):
        self.assertAlmostEqual(pa.sharpe_ratio(10.0, 20.0, 2.0), 0.4)
        series = pa.sharpe_ratio(
            pd.Series([10.0, 20.0], index=TICKERS),
            pd.Series([20.0, 30.0], index=TICKERS),
            2.0,
        )
        self.assertIsInstance(series, pd.Series)
        self.assertAlmostEqual(series["BBB"], 0.6)


class AnalyzeTest(unittest.TestCase):
    prices = pd.DataFrame(
        {"AAA": np.linspace(100, 160, 41), "BBB": 100 * 1.01 ** np.arange(41) },
        index=pd.date_range("2026-01-05", periods=41, freq="W-MON"),
    )

    def analyze(self, rf=2.0):
        with redirect_stdout(io.StringIO()):
            return pa.analyze(self.prices, rf)

    def test_results_are_consistent_with_the_building_blocks(self):
        analysis = self.analyze()
        with redirect_stdout(io.StringIO()):
            exp_ret, std_dev, cov, corr = pa.assets_stats(self.prices)
        self.assertAlmostEqual(analysis.cov, cov)
        self.assertAlmostEqual(analysis.corr, corr)
        for portfolio in (analysis.mvp, analysis.tp):
            self.assertAlmostEqual(portfolio.weights["weights"].sum(), 1)
            self.assertAlmostEqual(
                portfolio.sharpe, (portfolio.exp_ret - 2.0) / portfolio.std_dev
            )
        self.assertGreaterEqual(analysis.tp.sharpe, analysis.mvp.sharpe - 1e-9)
        self.assertGreaterEqual(analysis.tp.sharpe, analysis.sharpe.max() - 1e-9)

    def test_analyze_does_not_ask_for_input(self):
        with patch("builtins.input", side_effect=AssertionError("input blocked")):
            self.analyze()


class PrintPortfolioTest(unittest.TestCase):
    def test_output_format(self):
        weights = pa.weights_frame(pd.Index(TICKERS, name="Ticker"), 0.25)
        portfolio = pa.Portfolio(weights, 12.34567, 8.0, 1.25)
        out = io.StringIO()
        with redirect_stdout(out):
            pa.print_portfolio("Test portfolio", portfolio)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "")
        self.assertEqual(lines[1], "Test portfolio:")
        self.assertEqual(lines[-3:], [
            "Expected return     12.346",
            "Standard deviation  8.000",
            "Sharpe ratio        1.250",
        ])
        self.assertIn("0.25", lines[3])
        self.assertIn("0.75", lines[3])


class PortfolioStatsTest(unittest.TestCase):
    def test_equal_weights_return_python_floats(self):
        exp_ret = pd.Series([10.0, 20.0], index=TICKERS)
        std_dev = pd.Series([20.0, 30.0], index=TICKERS)
        weights = pd.DataFrame([0.5, 0.5], index=TICKERS, columns=["weights"])
        exp_ret_p, std_dev_p = pa.portfolio_stats(exp_ret, std_dev, 0, weights)
        self.assertIsInstance(exp_ret_p, float)
        self.assertIsInstance(std_dev_p, float)
        self.assertAlmostEqual(exp_ret_p, 15)
        self.assertAlmostEqual(std_dev_p, (0.25 * 400 + 0.25 * 900) ** 0.5)


class MainTest(unittest.TestCase):
    def run_main(self, **patches):
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for target, kwargs in patches.items():
                stack.enter_context(patch.object(pa, target, **kwargs))
            stack.enter_context(
                patch("builtins.input", side_effect=AssertionError("input blocked"))
            )
            stack.enter_context(redirect_stdout(out))
            return pa.main(), out.getvalue()

    def test_download_failure_returns_error_without_blocking(self):
        code, output = self.run_main(
            input_tickers={"return_value": TICKERS},
            download_assets={"side_effect": ValueError("No price data found")},
        )
        self.assertEqual(code, 1)
        self.assertIn("No price data found", output)

    def test_too_many_ticker_attempts_returns_error(self):
        code, output = self.run_main(
            input_tickers={"side_effect": ValueError("Too many failed attempts")}
        )
        self.assertEqual(code, 1)
        self.assertIn("Too many failed attempts", output)


if __name__ == "__main__":
    unittest.main()
