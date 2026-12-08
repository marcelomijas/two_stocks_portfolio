import logging

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf
from os import system, name

# yfinance logs raw HTTP errors for unknown tickers; the program reports them itself
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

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
# omp = tangency portfolio (optimal portfolio)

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
PERIOD = "1y"
INTERVAL = "1wk"
PERIOD_MULTIPLIER = 52
MIN_OBSERVATIONS = 30
MAX_RETRIES = 2
SHORT_SELLING = False


def lookup_ticker(symbol: str) -> tuple[str, str]:
    """Return the symbol and name of a ticker, raising ValueError if it is invalid."""
    info = yf.Ticker(symbol.strip()).info
    # For unknown tickers yfinance does not raise, it returns an almost empty dict
    if "symbol" not in info:
        raise ValueError("Invalid ticker symbol")
    return (
        info["symbol"],
        info.get("longName") or info.get("shortName") or info["symbol"],
    )


def input_tickers() -> list[str]:
    """Prompt user to input ticker symbols for two assets."""
    tickers = []
    for i in range(2):
        for attempt in range(MAX_RETRIES + 1):
            try:
                symbol, asset_name = lookup_ticker(
                    input(f"Ticker symbol of asset {i+1}: ")
                )
            except ValueError:
                print("Invalid ticker symbol")
            except Exception as error:
                print(f"Could not retrieve the ticker from Yahoo Finance: {error}")
            else:
                if symbol in tickers:
                    print(f"{symbol} was already selected, enter a different ticker")
                    continue
                print("\t", asset_name)
                tickers.append(symbol)
                break
        else:
            input("Too many failed attempts\nProgram finished ")
            exit()
    return tickers


def download_rf(ticker: str = RF_TICKER) -> float:
    """Download risk-free asset data and return the annual risk-free return in %."""
    print(f"Risk-free asset: {ticker}")
    ticker_info = yf.Ticker(ticker).info
    print("\t", ticker_info["longName"])
    # Yahoo quotes ^TNX as an annual yield in percent (e.g. 4.2 = 4.2%)
    return ticker_info["previousClose"]


def download_assets(tickers: list[str]) -> pd.DataFrame:
    """Download historical close prices for the given tickers.

    The current, unfinished week is dropped because its return is partial.
    Raises ValueError if the data does not have one column per ticker.
    """
    print(f"Downloading assets: {tickers}")
    hist_prices = yf.download(tickers=tickers, period=PERIOD, interval=INTERVAL)
    close = hist_prices["Close"]
    if close.shape[1] != len(tickers):
        raise ValueError(
            f"Expected data for {len(tickers)} different tickers, "
            f"got {list(close.columns)}"
        )
    today = pd.Timestamp.today().normalize()
    if today.weekday() < 5:
        week_start = today - pd.Timedelta(days=today.weekday())
        dates = close.index.tz_localize(None) if close.index.tz else close.index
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
    is computed on the same sample.
    """
    assets_retruns = (
        assets_hist_close.pct_change(fill_method=None).dropna(how="any") * 100
    )
    n_obs = len(assets_retruns)
    if n_obs < MIN_OBSERVATIONS:
        raise ValueError(
            f"Only {n_obs} overlapping observations found "
            f"(at least {MIN_OBSERVATIONS} are needed)"
        )
    print(
        f"Sample: {n_obs} observations, "
        f"{assets_retruns.index[0]:%Y-%m-%d} to {assets_retruns.index[-1]:%Y-%m-%d}"
    )
    exp_ret = assets_retruns.mean() * PERIOD_MULTIPLIER
    std_dev = assets_retruns.std() * np.sqrt(PERIOD_MULTIPLIER)
    cov = assets_retruns.cov().iloc[0, 1] * PERIOD_MULTIPLIER
    corr = assets_retruns.corr().iloc[0, 1]
    return exp_ret, std_dev, cov, corr


def minimum_variance_portfolio(std_dev: pd.Series, cov: float) -> pd.DataFrame:
    """Calculate the minimum-variance portfolio weights."""
    tickers = std_dev.index
    var_1, var_2 = std_dev.iloc[0] ** 2, std_dev.iloc[1] ** 2
    denominator = var_1 + var_2 - 2 * cov
    if abs(denominator) <= 1e-9 * (var_1 + var_2):
        print(
            "Warning: the assets are practically identical (perfectly correlated "
            "with the same risk), so every weight gives the same risk. "
            "Using equal weights."
        )
        w_1 = 0.5
    else:
        w_1 = (var_2 - cov) / denominator
    if not SHORT_SELLING:
        if w_1 > 1:
            w_1 = 1
        elif w_1 < 0:
            w_1 = 0
    w_2 = 1 - w_1
    return pd.DataFrame([w_1, w_2], index=tickers, columns=["weigths"])


def tangency_portfolio(
    exp_ret: pd.Series, std_dev: pd.Series, cov: float, rf: float
) -> pd.DataFrame:
    """Calculate the tangency portfolio weights.

    The closed-form solution only maximizes the Sharpe ratio when its denominator
    is positive. Otherwise (e.g. both risk premia are negative) the formula yields
    the minimum Sharpe ratio portfolio or is undefined, so the long-only portfolio
    with the highest Sharpe ratio is used instead and a warning is printed.
    """
    tickers = exp_ret.index
    exp_ret_1, exp_ret_2 = exp_ret.iloc[0], exp_ret.iloc[1]
    var_1, var_2 = std_dev.iloc[0] ** 2, std_dev.iloc[1] ** 2
    rp_1, rp_2 = exp_ret_1 - rf, exp_ret_2 - rf
    numerator = rp_1 * var_2 - rp_2 * cov
    denominator = rp_1 * var_2 + rp_2 * var_1 - (rp_1 + rp_2) * cov
    if denominator > 0:
        w_1 = numerator / denominator
        if not SHORT_SELLING:
            w_1 = min(max(w_1, 0), 1)
    else:
        if SHORT_SELLING:
            print(
                "Warning: the tangency portfolio is undefined with short selling "
                "(risk premia too low). Showing the long-only maximum Sharpe ratio "
                "portfolio."
            )
        else:
            print(
                "Warning: no portfolio is expected to beat the risk-free asset. "
                "Showing the maximum (least negative) Sharpe ratio portfolio."
            )
        table = portfolio_table(exp_ret, std_dev, cov)
        sharpe = (table["exp_ret"] - rf) / table["std_dev"].replace(0, np.nan)
        w_1 = table.loc[sharpe.idxmax(), "w_1"]
    w_2 = 1 - w_1
    return pd.DataFrame([w_1, w_2], index=tickers, columns=["weigths"])


def portfolio_stats(
    exp_ret: pd.Series, std_dev: pd.Series, cov: float, w: pd.DataFrame
) -> tuple[float, float]:
    """Calculate the expected return and standard deviation of the portfolio."""
    exp_ret_1, exp_ret_2 = exp_ret.iloc[0], exp_ret.iloc[1]
    std_dev_1, std_dev_2 = std_dev.iloc[0], std_dev.iloc[1]
    w_1, w_2 = w.iloc[0].values, w.iloc[1].values
    exp_ret_p = w_1 * exp_ret_1 + w_2 * exp_ret_2
    var_p = (w_1 * std_dev_1) ** 2 + (w_2 * std_dev_2) ** 2 + 2 * w_1 * w_2 * cov
    std_dev_p = np.sqrt(var_p)
    return exp_ret_p[0], std_dev_p[0]


def sharpe_ratio(exp_ret: pd.Series, std_dev: pd.Series, rf: float) -> float:
    """Calculate and return the Sharpe ratio."""
    return (exp_ret - rf) / std_dev


def portfolio_table(
    exp_ret: pd.Series,
    std_dev: pd.Series,
    cov: float,
    step: float = 0.001,
    w_min: float = 0,
    w_max: float = 1,
) -> pd.DataFrame:
    """Generate a table of portfolio statistics for w_1 from w_min to w_max."""
    exp_ret_1, exp_ret_2 = exp_ret.iloc[0], exp_ret.iloc[1]
    std_dev_1, std_dev_2 = std_dev.iloc[0], std_dev.iloc[1]
    n_points = round((w_max - w_min) / step) + 1
    table = pd.DataFrame({"w_1": np.linspace(w_min, w_max, n_points)})
    table["w_2"] = 1 - table["w_1"]
    table["exp_ret"] = table["w_1"] * exp_ret_1 + table["w_2"] * exp_ret_2
    table["var"] = (
        (table["w_1"] * std_dev_1) ** 2
        + (table["w_2"] * std_dev_2) ** 2
        + 2 * table["w_1"] * table["w_2"] * cov
    )
    table["std_dev"] = np.sqrt(table["var"])
    return table


def plot_opportunity_set(
    exp_ret: pd.Series,
    std_dev: pd.Series,
    cov: float,
    w_mvp: pd.DataFrame,
    w_omp: pd.DataFrame,
    mvp_stats: tuple[float, float],
    omp_stats: tuple[float, float],
    pad: float = 0.25,
) -> None:
    """Plot the investment opportunity set with the assets and both portfolios."""
    w_min, w_max = 0, 1
    if SHORT_SELLING:
        # Widen the weight range so both portfolios lie on the plotted curve
        weights = [0, 1, w_mvp.iloc[0, 0], w_omp.iloc[0, 0]]
        w_min, w_max = min(weights) - pad, max(weights) + pad
    table = portfolio_table(exp_ret, std_dev, cov, w_min=w_min, w_max=w_max)
    long_only = table["w_1"].between(0, 1)

    plt.xlabel("Risk (standard deviation)")
    plt.ylabel("Return (expected return)")
    plt.scatter(
        table.loc[long_only, "std_dev"],
        table.loc[long_only, "exp_ret"],
        s=2,
        c="slategray",
    )
    if SHORT_SELLING:
        plt.scatter(
            table.loc[~long_only, "std_dev"],
            table.loc[~long_only, "exp_ret"],
            s=2,
            c="lightgray",
            label="Short-selling region",
        )
    plt.scatter(
        mvp_stats[0], mvp_stats[1], s=60, c="red", label="Minimum-variance portfolio"
    )
    plt.scatter(omp_stats[0], omp_stats[1], s=40, c="green", label="Tangency portfolio")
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


def main():
    """Main function to execute the portfolio analysis."""
    print(BANNER)
    tickers = input_tickers()
    tickers.sort()
    try:
        hist_prices = download_assets(tickers)
    except ValueError as error:
        input(f"{error}\nProgram finished ")
        return
    rf = download_rf()
    input("Download complete. Press Enter to perform the calculations ")
    system("cls" if name == "nt" else "clear")
    print(f"rf = {rf:.2f}")

    print("\nPerformance statistics:")
    try:
        exp_ret, std_dev, cov, corr = assets_stats(hist_prices)
    except ValueError as error:
        input(f"{error}\nProgram finished ")
        return
    sharpe = sharpe_ratio(exp_ret, std_dev, rf)
    print(
        pd.concat(
            [exp_ret, std_dev, sharpe],
            axis=1,
            keys=["Expected return", "Standard deviation", "Sharpe ratio"],
        ).T.round(3)
    )
    print(f"Covariance  {cov:.3f}")
    print(f"Correlation {corr:.3f}")
    print(
        "Annualized from weekly arithmetic returns "
        f"(mean x {PERIOD_MULTIPLIER}, std x sqrt({PERIOD_MULTIPLIER}))"
    )

    print("\nMinimum-variance portfolio:")
    w_mvp = minimum_variance_portfolio(std_dev, cov)
    print(w_mvp.T.round(3))
    exp_ret_mvp, std_dev_mvp = portfolio_stats(exp_ret, std_dev, cov, w_mvp)
    sharpe_mvp = sharpe_ratio(exp_ret_mvp, std_dev_mvp, rf)
    print(f"Expected return     {exp_ret_mvp:.3f}")
    print(f"Standard deviation  {std_dev_mvp:.3f}")
    print(f"Sharpe ratio        {sharpe_mvp:.3f}")

    print("\nTangency portfolio:")
    w_omp = tangency_portfolio(exp_ret, std_dev, cov, rf)
    print(w_omp.T.round(3))
    exp_ret_omp, std_dev_omp = portfolio_stats(exp_ret, std_dev, cov, w_omp)
    sharpe_omp = sharpe_ratio(exp_ret_omp, std_dev_omp, rf)
    print(f"Expected return     {exp_ret_omp:.3f}")
    print(f"Standard deviation  {std_dev_omp:.3f}")
    print(f"Sharpe ratio        {sharpe_omp:.3f}")

    plot_ios = input("\nPlot the investment opportunity set? [Y/n] ")
    if plot_ios not in ("n", "N"):
        plot_opportunity_set(
            exp_ret,
            std_dev,
            cov,
            w_mvp,
            w_omp,
            (std_dev_mvp, exp_ret_mvp),
            (std_dev_omp, exp_ret_omp),
        )

    input("\nProgram finished ")


if __name__ == "__main__":
    main()
