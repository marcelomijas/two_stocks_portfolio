# Two stocks portfolio analysis with Python

Simple two stocks minimum-variance portfolio and tangency (optimal) portfolio analysis with Python using Harry Max Markowitz modern
portfolio theory.

Created by [Marcelo Moreno](https://www.linkedin.com/in/marcelomorenop/) and [Yago Cano](https://www.linkedin.com/in/yagocano/), from Universidad Rey Juan Carlos.

## Usage

1. Make sure you have Windows, Python 3.14.7 and the packages located in `requirements.txt` installed (`pip install -r requirements.txt`). Other operating systems are not supported.
2. Download and execute `portfolio_analysis.py` with Python.
3. The program will ask you to introduce the ticker symbol of the first asset of the portfolio. Introduce it and press `Enter`. Repeat the procedure for the second asset. The two tickers must be different. If a ticker is invalid or repeated, the program asks again up to 2 more times before finishing.
4. The program will download data from the two assets introduced and the risk-free asset.
5. When the downloads are complete, the program will prompt you to press `Enter` to perform the calculations. Press it.
6. Per asset and portfolios statistics will be displayed.
7. The program will ask you to proceed with the investment opportunity set graphic representation in the return-risk space.
8. If graphic representation is selected, a matplotlib window will appear with the plot. You can zoom in, out, save the plot as an image... using the matplotlib interface. Close the matplotlib window when you are finished.
9. To finish the program you can press `Enter` or close the terminal window.

By default, the program uses a time period of 1 year with 1 week intervals, the adjusted 'Close' price,
and the risk-free asset is 10 year US bond yield (^TNX). Statistics are calculated as annual.

### Configuration

The following constants at the top of `portfolio_analysis.py` can be edited:

| Constant | Default | Description |
|---|---|---|
| `RF_TICKER` | `"^TNX"` | Risk-free asset. Yahoo quotes `^TNX` as an annual yield in percent (e.g. 4.2 means 4.2%), which is used directly as the risk-free rate. Another ticker must be quoted the same way. |
| `RF_CURRENCY` | `"USD"` | Currency of the risk-free rate. It must be changed together with `RF_TICKER`. The program warns if an asset is quoted in another currency. |
| `PERIOD` | `"1y"` | Time period of the downloaded data. |
| `INTERVAL` | `"1wk"` | Data interval. |
| `PERIOD_MULTIPLIER` | `52` | Number of intervals per year, used to annualize the statistics. It must be changed together with `INTERVAL` (e.g. 12 for `"1mo"`). |
| `MIN_OBSERVATIONS` | `30` | Minimum number of overlapping returns required to perform the calculations. |
| `MAX_RETRIES` | `2` | Number of times a ticker can be re-entered after an invalid or repeated one. |
| `ALLOWED_QUOTE_TYPES` | `("EQUITY", "ETF", "MUTUALFUND")` | Yahoo instrument types accepted as assets. Other types, such as currencies, futures, indices or cryptocurrencies, are rejected. Add a type (e.g. `"CRYPTOCURRENCY"`) to accept it. |

### Methodology

- Returns are weekly **arithmetic** (simple) returns in %. The expected return and the covariance are annualized by multiplying by 52, and the standard deviation by the square root of 52.
- Arithmetic returns are used because the return of a portfolio is the weighted sum of the returns of its assets, which the minimum-variance and tangency portfolio formulas rely on.
- The expected return is a historical average, not a forecast. It is higher than the compound (geometric) annual growth actually obtained, by approximately half the variance.
- Only the dates where both assets have a return are used, and the current unfinished week is excluded.
- Portfolio weights are limited to 0%-100% (long-only, no short selling).
- If no portfolio is expected to beat the risk-free asset (e.g. both risk premia are negative), the tangency portfolio formula is not valid. The program then shows a warning and uses the long-only portfolio with the highest Sharpe ratio.
- A portfolio with zero risk (e.g. two assets with a correlation of exactly -1) has a Sharpe ratio of `inf`. An asset whose price does not change in the sample is rejected.
- Returns are calculated in the quote currency of each asset, with no exchange rate adjustment. Mixing assets quoted in different currencies, or in a currency other than the one of the risk-free rate, distorts the covariance, the Sharpe ratios and the tangency portfolio. The program shows the currency of each asset and warns in those cases.

### Tests

Run the unit tests (no network required) with:

```
python -m unittest -v test_portfolio_analysis
```

The GitHub Actions workflow runs them on Windows with Python 3.14.7.

## Demo

```
 ______                    __           __
/_  __/    _____      ___ / /____  ____/ /__ ___
 / / | |/|/ / _ \    (_-</ __/ _ \/ __/  '_/(_-<
/_/  |__,__/\___/ __/___/\__/\___/\__/_/\_\/___/
   ___  ___  ____/ /_/ _/__  / (_)__
  / _ \/ _ \/ __/ __/ _/ _ \/ / / _ \
 / .__/\___/_/  \__/_/ \___/_/_/\___/
/_/

Ticker symbol of asset 1: SAN
         Banco Santander, S.A. (USD)
Ticker symbol of asset 2: TTE
         TotalEnergies SE (USD)
Downloading assets: ['SAN', 'TTE']
[*********************100%***********************]  2 of 2 completed
Risk-free asset: ^TNX
         CBOE Interest Rate 10 Year T Note
Download complete. Press Enter to perform the calculations
```

Pressing `Enter`:

```
--------------------------------------------------
rf = 5.02

Performance statistics:
Sample: 51 observations, 2025-12-15 to 2026-11-30
Ticker                 SAN     TTE
Expected return      8.822  36.719
Standard deviation  32.935  27.435
Sharpe ratio         0.115   1.155
Covariance  -102.802
Correlation -0.114
Annualized from weekly arithmetic returns (mean x 52, std x sqrt(52))

Minimum-variance portfolio:
Ticker     SAN    TTE
weights  0.419  0.581
Expected return     25.038
Standard deviation  19.861
Sharpe ratio        1.008

Tangency portfolio:
Ticker    SAN   TTE
weights  0.15  0.85
Expected return     32.545
Standard deviation  23.289
Sharpe ratio        1.182

Plot the investment opportunity set? [Y/n]
```

If the answer is `Y`:

![Plot example](/demo/Figure_1.png)

Lastly (having chosen `N` or closed the matplotlib window):

```
Program finished
```

## Resources

[1] Bodie, Z., Kane, A., & Marcus, A. J. (2014). Investments (Tenth edition). McGraw-Hill Education.

[2] Harris, C. R., Millman, K. J., Walt, S. J. et al. (2020). Array programming with NumPy. Nature, 585(7825), 357-362. https://doi.org/10.1038/s41586-020-2649-2

[3] Hunter, J. D. (2007). Matplotlib: A 2D graphics environment. Computing in Science & Engineering, 9(3), 90-95. https://doi.org/10.1109/MCSE.2007.55

[4] Markowitz, H. (1952a). Portfolio selection*. The Journal of Finance, 7(1), 77-91. https://doi.org/10.1111/j.1540-6261.1952.tb01525.x

[5] Markowitz, H. (1952b). The utility of wealth. Journal of Political Economy, 60(2), 151-158. https://www.jstor.org/stable/1825964

[6] Markowitz, H. M. (1959). Portfolio selection: Efficient diversification of investments. Yale University Press. https://www.jstor.org/stable/j.ctt1bh4c8h

[7] The pandas development team. (2020). Pandas-dev/pandas: Pandas (latest) [Software]. Zenodo. https://doi.org/10.5281/zenodo.3509134

[8] yfinance: Download market data from yahoo! Finance api. (n.d.). [Python; OS Independent]. Retrieved March 30 of 2024, from https://github.com/ranaroussi/yfinance
