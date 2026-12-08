"""Minimum-variance and tangency portfolio analysis for exactly two assets."""

import logging
import sys
from dataclasses import dataclass
from typing import TypeVar, cast

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf

# yfinance logs raw HTTP errors for unknown tickers; the program reports them itself
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Sharpe ratio inputs are either scalars (a portfolio) or Series (one value per asset)
Numeric = TypeVar("Numeric", float, pd.Series)

# exp_ret = expected return
# std_dev = standard deviation
# var = variance
# cov = covariance
# corr = correlation
# rf = risk-free asset
# rp = risk premium
# w = portfolio weights
# sharpe = Sharpe ratio
# mvp = minimum-variance portfolio
# tp = tangency portfolio (optimal portfolio)

BANNER = r"""
 ______                    __           __      
/_  __/    _____      ___ / /____  ____/ /__ ___
 / / | |/|/ / _ \    (_-</ __/ _ \/ __/  '_/(_-<
/_/  |__,__/\___/ __/___/\__/\___/\__/_/\_\/___/
   ___  ___  ____/ /_/ _/__  / (_)__            
  / _ \/ _ \/ __/ __/ _/ _ \/ / / _ \           
 / .__/\___/_/  \__/_/ \___/_/_/\___/           
/_/                                             
"""

RF_TICKER = "^TNX"
RF_CURRENCY = "USD"
PERIOD = "1y"
INTERVAL = "1wk"
PERIOD_MULTIPLIER = 52
MIN_OBSERVATIONS = 30
MAX_RETRIES = 2
ALLOWED_QUOTE_TYPES = ("EQUITY", "ETF", "MUTUALFUND")


def lookup_ticker(symbol: str) -> tuple[str, str, str | None]:
    """Return the symbol, name and currency of a ticker.

    Raises ValueError if the ticker is invalid. Only the instrument types in
    ALLOWED_QUOTE_TYPES are accepted. The currency is None if Yahoo gives none.
    """
    symbol = symbol.strip()
    if not symbol:
        raise ValueError("Invalid ticker symbol")
    info = yf.Ticker(symbol).info
    # For unknown tickers yfinance does not raise, it returns an almost empty dict
    if "symbol" not in info:
        raise ValueError("Invalid ticker symbol")
    # A missing type is accepted so that an incomplete response never blocks a ticker
    quote_type = info.get("quoteType")
    if quote_type is not None and quote_type not in ALLOWED_QUOTE_TYPES:
        raise ValueError(
            f"{info['symbol']} is a {quote_type}, "
            f"not one of: {', '.join(ALLOWED_QUOTE_TYPES)}"
        )
    return (
        info["symbol"],
        info.get("longName") or info.get("shortName") or info["symbol"],
        info.get("currency"),
    )


def warn_currencies(currencies: dict[str, str | None]) -> None:
    """Warn if the assets use different currencies or not the risk-free one."""
    known = {symbol: cur for symbol, cur in currencies.items() if cur}
    if len(set(known.values())) > 1:
        print(
            "Warning: the assets are quoted in different currencies "
            f"({', '.join(known.values())}); returns are not adjusted for "
            "exchange rates."
        )
    for symbol, currency in known.items():
        if currency != RF_CURRENCY:
            print(
                f"Warning: {symbol} is quoted in {currency} but the risk-free "
                f"rate is in {RF_CURRENCY}."
            )


def input_tickers() -> list[str]:
    """Prompt user to input ticker symbols for two assets."""
    tickers: list[str] = []
    currencies: dict[str, str | None] = {}
    for i in range(2):
        for _ in range(MAX_RETRIES + 1):
            try:
                symbol, asset_name, currency = lookup_ticker(
                    input(f"Ticker symbol of asset {i+1}: ")
                )
            except ValueError as error:
                print(error)
            except Exception as error:
                print(f"Could not retrieve the ticker from Yahoo Finance: {error}")
            else:
                if symbol in tickers:
                    print(f"{symbol} was already selected, enter a different ticker")
                    continue
                print("\t", f"{asset_name} ({currency})" if currency else asset_name)
                tickers.append(symbol)
                currencies[symbol] = currency
                break
        else:
            raise ValueError("Too many failed attempts")
    warn_currencies(currencies)
    return tickers


def download_rf(ticker: str = RF_TICKER) -> float:
    """Download risk-free asset data and return the annual risk-free return in %.

    Raises ValueError if the rate cannot be obtained.
    """
    print(f"Risk-free asset: {ticker}")
    asset = yf.Ticker(ticker)
    asset_name, rf, errors = ticker, None, []
    try:
        info = asset.info
        asset_name = info.get("longName") or info.get("shortName") or ticker
        rf = next(
            (
                info[key]
                for key in ("previousClose", "regularMarketPrice")
                if info.get(key) is not None
            ),
            None,
        )
    except Exception as error:
        errors.append(error)
    if rf is None:
        try:
            closes = asset.history(period="5d")["Close"].dropna()
            rf = closes.iloc[-1] if not closes.empty else None
        except Exception as error:
            errors.append(error)
    if rf is None:
        reason = f": {errors[-1]}" if errors else ""
        raise ValueError(f"Could not download the risk-free rate ({ticker}){reason}")
    print("\t", asset_name)
    # Yahoo quotes ^TNX as an annual yield in percent (e.g. 4.2 = 4.2%)
    return float(rf)


def download_assets(tickers: list[str]) -> pd.DataFrame:
    """Download historical close prices for the given tickers.

    The current, unfinished week is dropped because its return is partial.
    Raises ValueError if the data does not have one column per ticker or if some
    ticker has no prices at all.
    """
    print(f"Downloading assets: {tickers}")
    hist_prices = yf.download(
        tickers=tickers, period=PERIOD, interval=INTERVAL, auto_adjust=True
    )
    close = pd.DataFrame(columns=tickers)
    if hist_prices is not None and "Close" in hist_prices:
        close = pd.DataFrame(hist_prices["Close"])
    if close.shape[1] != len(tickers):
        raise ValueError(
            f"Expected data for {len(tickers)} different tickers, "
            f"got {list(close.columns)}"
        )
    # yfinance returns the columns sorted alphabetically, so restore the requested
    # order; a column that does not match a ticker becomes all-NaN
    close = close.reindex(columns=tickers)
    # yfinance does not raise for failed tickers, it returns empty or all-NaN columns
    no_data = [ticker for ticker in close.columns if close[ticker].isna().all()]
    if no_data:
        raise ValueError(
            f"No price data found for: {', '.join(no_data)} "
            "(check the tickers or your connection)"
        )
    today = pd.Timestamp.today().normalize()
    if today.weekday() < 5:
        week_start = today - pd.Timedelta(days=today.weekday())
        dates = pd.DatetimeIndex(close.index).tz_localize(None)
        close = close[dates < week_start]
    return close


def assets_stats(
    assets_hist_close: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, float, float]:
    """Calculate annualized statistics for the given assets.

    Returns are weekly arithmetic returns in %, annualized by multiplying the mean
    and the covariance by PERIOD_MULTIPLIER and the standard deviation by its
    square root. Arithmetic returns are required because the portfolio return is
    the weighted sum of the asset returns. The expected return is therefore a
    historical average, and it is higher than the compound (geometric) growth.

    Only the dates where both assets have a return are used, so every statistic
    is computed on the same sample. Raises ValueError unless there are exactly two
    assets and enough observations.
    """
    if assets_hist_close.shape[1] != 2:
        raise ValueError(
            f"Exactly two assets are needed, got {assets_hist_close.shape[1]}"
        )
    assets_returns = (
        assets_hist_close.pct_change(fill_method=None).dropna(how="any") * 100
    )
    n_obs = len(assets_returns)
    if n_obs < MIN_OBSERVATIONS:
        raise ValueError(
            f"Only {n_obs} overlapping observations found "
            f"(at least {MIN_OBSERVATIONS} are needed)"
        )
    print(
        f"Sample: {n_obs} observations, "
        f"{assets_returns.index[0]:%Y-%m-%d} to {assets_returns.index[-1]:%Y-%m-%d}"
    )
    exp_ret = assets_returns.mean() * PERIOD_MULTIPLIER
    std_dev = assets_returns.std() * np.sqrt(PERIOD_MULTIPLIER)
    for ticker, value in std_dev.items():
        if not value > 0:
            raise ValueError(f"{ticker} has no price variation in the sample")
    cov = float(assets_returns.cov().to_numpy()[0, 1]) * PERIOD_MULTIPLIER
    corr = float(assets_returns.corr().to_numpy()[0, 1])
    return exp_ret, std_dev, cov, corr


def pair(values: pd.Series) -> tuple[float, float]:
    """Return the values of a two-asset Series as floats."""
    return float(values.iloc[0]), float(values.iloc[1])


def clamp(w_1: float) -> float:
    """Restrict a weight to the long-only range 0-1."""
    return min(max(w_1, 0), 1)


def weights_frame(tickers: pd.Index, w_1: float) -> pd.DataFrame:
    """Return the weights of a two-asset portfolio as a DataFrame."""
    return pd.DataFrame([w_1, 1 - w_1], index=tickers, columns=["weights"])


def minimum_variance_portfolio(std_dev: pd.Series, cov: float) -> pd.DataFrame:
    """Calculate the minimum-variance portfolio weights."""
    std_dev_1, std_dev_2 = pair(std_dev)
    var_1, var_2 = std_dev_1**2, std_dev_2**2
    denominator = var_1 + var_2 - 2 * cov
    if abs(denominator) <= 1e-9 * (var_1 + var_2):
        print(
            "Warning: the assets are practically identical (perfectly correlated "
            "with the same risk), so every weight gives the same risk. "
            "Using equal weights."
        )
        w_1 = 0.5
    else:
        w_1 = clamp((var_2 - cov) / denominator)
    return weights_frame(std_dev.index, w_1)


def tangency_portfolio(
    exp_ret: pd.Series, std_dev: pd.Series, cov: float, rf: float
) -> pd.DataFrame:
    """Calculate the tangency portfolio weights.

    The closed-form solution only maximizes the Sharpe ratio when its denominator
    is positive. Otherwise (e.g. both risk premia are negative) the formula yields
    the minimum Sharpe ratio portfolio or is undefined, so the long-only portfolio
    with the highest Sharpe ratio is used instead and a warning is printed.
    """
    exp_ret_1, exp_ret_2 = pair(exp_ret)
    std_dev_1, std_dev_2 = pair(std_dev)
    var_1, var_2 = std_dev_1**2, std_dev_2**2
    rp_1, rp_2 = exp_ret_1 - rf, exp_ret_2 - rf
    numerator = rp_1 * var_2 - rp_2 * cov
    denominator = rp_1 * var_2 + rp_2 * var_1 - (rp_1 + rp_2) * cov
    if denominator > 0:
        w_1 = clamp(numerator / denominator)
    else:
        print(
            "Warning: no portfolio is expected to beat the risk-free asset. "
            "Showing the maximum (least negative) Sharpe ratio portfolio."
        )
        table = portfolio_table(exp_ret, std_dev, cov)
        sharpe = sharpe_ratio(table["exp_ret"], table["std_dev"].replace(0, np.nan), rf)
        w_1 = float(table["w_1"].to_numpy()[sharpe.argmax()])
    return weights_frame(exp_ret.index, w_1)


def portfolio_stats(
    exp_ret: pd.Series, std_dev: pd.Series, cov: float, w: pd.DataFrame
) -> tuple[float, float]:
    """Calculate the expected return and standard deviation of the portfolio."""
    exp_ret_1, exp_ret_2 = pair(exp_ret)
    std_dev_1, std_dev_2 = pair(std_dev)
    w_1, w_2 = (float(weight) for weight in w.to_numpy()[:2, 0])
    exp_ret_p = w_1 * exp_ret_1 + w_2 * exp_ret_2
    var_p = (w_1 * std_dev_1) ** 2 + (w_2 * std_dev_2) ** 2 + 2 * w_1 * w_2 * cov
    return exp_ret_p, float(np.sqrt(var_p))


def sharpe_ratio(exp_ret: Numeric, std_dev: Numeric, rf: float) -> Numeric:
    """Calculate and return the Sharpe ratio (a Series if given Series).

    A zero-risk portfolio gives inf (or -inf, or nan) instead of raising an error.
    """
    if isinstance(exp_ret, pd.Series) or isinstance(std_dev, pd.Series):
        return (exp_ret - rf) / std_dev
    with np.errstate(divide="ignore", invalid="ignore"):
        return cast(Numeric, float(np.float64(exp_ret - rf) / np.float64(std_dev)))


@dataclass
class Portfolio:
    """Weights and statistics of a two-asset portfolio."""

    weights: pd.DataFrame
    exp_ret: float
    std_dev: float
    sharpe: float


def build_portfolio(
    weights: pd.DataFrame,
    exp_ret: pd.Series,
    std_dev: pd.Series,
    cov: float,
    rf: float,
) -> Portfolio:
    """Calculate the statistics of the portfolio with the given weights."""
    exp_ret_p, std_dev_p = portfolio_stats(exp_ret, std_dev, cov, weights)
    return Portfolio(weights, exp_ret_p, std_dev_p, sharpe_ratio(exp_ret_p, std_dev_p, rf))


@dataclass
class Analysis:
    """Statistics of the assets and the two optimal portfolios."""

    rf: float
    exp_ret: pd.Series
    std_dev: pd.Series
    cov: float
    corr: float
    sharpe: pd.Series
    mvp: Portfolio
    tp: Portfolio


def portfolio_table(
    exp_ret: pd.Series,
    std_dev: pd.Series,
    cov: float,
    step: float = 0.001,
) -> pd.DataFrame:
    """Generate a table of portfolio statistics for w_1 from 0 to 1."""
    exp_ret_1, exp_ret_2 = pair(exp_ret)
    std_dev_1, std_dev_2 = pair(std_dev)
    table = pd.DataFrame({"w_1": np.linspace(0, 1, round(1 / step) + 1)})
    table["w_2"] = 1 - table["w_1"]
    table["exp_ret"] = table["w_1"] * exp_ret_1 + table["w_2"] * exp_ret_2
    table["var"] = (
        (table["w_1"] * std_dev_1) ** 2
        + (table["w_2"] * std_dev_2) ** 2
        + 2 * table["w_1"] * table["w_2"] * cov
    )
    table["std_dev"] = np.sqrt(table["var"])
    return table


def plot_opportunity_set(analysis: Analysis) -> None:
    """Plot the investment opportunity set with the assets and both portfolios."""
    exp_ret, std_dev = analysis.exp_ret, analysis.std_dev
    table = portfolio_table(exp_ret, std_dev, analysis.cov)

    plt.xlabel("Risk (standard deviation)")
    plt.ylabel("Return (expected return)")
    plt.scatter(table["std_dev"], table["exp_ret"], s=2, c="slategray")
    plt.scatter(
        analysis.mvp.std_dev,
        analysis.mvp.exp_ret,
        s=60,
        c="red",
        label="Minimum-variance portfolio",
    )
    plt.scatter(
        analysis.tp.std_dev,
        analysis.tp.exp_ret,
        s=40,
        c="green",
        label="Tangency portfolio",
    )
    for i, marker in enumerate(("1", "2")):
        plt.scatter(
            std_dev.iloc[i],
            exp_ret.iloc[i],
            s=100,
            c="black",
            marker=marker,
            label=exp_ret.index[i],
        )
    plt.legend()
    plt.grid()
    plt.show()
    plt.close()


def main() -> int:
    """Run the portfolio analysis and return the exit code (0 if successful)."""
    print(BANNER)
    try:
        run_analysis()
    except ValueError as error:
        print(error)
        return 1
    return 0


def analyze(hist_prices: pd.DataFrame, rf: float) -> Analysis:
    """Calculate the statistics of the assets and both optimal portfolios.

    Raises ValueError if the prices are not enough. It does not ask for input;
    the only output is the sample description and any warning.
    """
    exp_ret, std_dev, cov, corr = assets_stats(hist_prices)
    mvp = build_portfolio(
        minimum_variance_portfolio(std_dev, cov), exp_ret, std_dev, cov, rf
    )
    tp = build_portfolio(
        tangency_portfolio(exp_ret, std_dev, cov, rf), exp_ret, std_dev, cov, rf
    )
    return Analysis(
        rf, exp_ret, std_dev, cov, corr, sharpe_ratio(exp_ret, std_dev, rf), mvp, tp
    )


def print_portfolio(title: str, portfolio: Portfolio) -> None:
    """Print the weights and statistics of a portfolio."""
    print(f"\n{title}:")
    print(portfolio.weights.T.round(3))
    print(f"Expected return     {portfolio.exp_ret:.3f}")
    print(f"Standard deviation  {portfolio.std_dev:.3f}")
    print(f"Sharpe ratio        {portfolio.sharpe:.3f}")


def show_results(analysis: Analysis) -> None:
    """Print the results and, if the user wants, plot the opportunity set."""
    print(
        pd.concat(
            [analysis.exp_ret, analysis.std_dev, analysis.sharpe],
            axis=1,
            keys=["Expected return", "Standard deviation", "Sharpe ratio"],
        ).T.round(3)
    )
    print(f"Covariance  {analysis.cov:.3f}")
    print(f"Correlation {analysis.corr:.3f}")
    print(
        "Annualized from weekly arithmetic returns "
        f"(mean x {PERIOD_MULTIPLIER}, std x sqrt({PERIOD_MULTIPLIER}))"
    )
    print_portfolio("Minimum-variance portfolio", analysis.mvp)
    print_portfolio("Tangency portfolio", analysis.tp)

    plot_ios = input("\nPlot the investment opportunity set? [Y/n] ")
    if plot_ios not in ("n", "N"):
        plot_opportunity_set(analysis)


def run_analysis() -> None:
    """Ask for the assets, download the data and show the results.

    Raises ValueError if the analysis cannot be performed.
    """
    tickers = input_tickers()
    hist_prices = download_assets(tickers)
    rf = download_rf()
    input("Download complete. Press Enter to perform the calculations ")
    print("\n" + "-" * 50)
    print(f"rf = {rf:.2f}")
    print("\nPerformance statistics:")
    show_results(analyze(hist_prices, rf))


if __name__ == "__main__":
    exit_code = main()
    input("\nProgram finished ")
    sys.exit(exit_code)
