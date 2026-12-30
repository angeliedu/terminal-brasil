# Terminal Brasil

[![Data sources](https://github.com/angeliedu/terminal-brasil/actions/workflows/fontes.yml/badge.svg)](https://github.com/angeliedu/terminal-brasil/actions/workflows/fontes.yml) ![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white) ![Windows, Mac and Linux](https://img.shields.io/badge/Windows%20%7C%20Mac%20%7C%20Linux-555555) ![Built with Claude Code](https://img.shields.io/badge/Built%20with-Claude%20Code-D97757)

**English** | [Português](README.pt-BR.md)

A Brazilian market terminal that runs in the command line, inspired by professional terminals. It shows stocks, interest rates, inflation, the US dollar, market forecasts and the day's news, with the source and date of every figure.

The app itself is in Portuguese. The [glossary](#glossary) below explains the terms you will see on screen.

![Main screen](terminal-brasil/imagens/tela.png)

## Why it exists

I am an accountant who likes technology. I wanted to see the Brazilian market on a single screen, and this project was **built with [Claude Code](https://claude.com/claude-code)**: I said what I wanted and tested it, and it wrote the code.

## What is on the screen

- **Indicators (Índices):** Ibovespa, Brent crude, gold and bitcoin.
- **Assets (Ativos):** price, daily change and a small chart on each row. You can add and remove assets.
- **Selected asset:** chart of the last 6 months.
- **Brazil (Brasil):** Selic, IPCA, the PTAX dollar rate and what the market expects for next year, according to the Focus survey.
- **News (Notícias):** headlines from five sources on a separate screen, with filters for the assets in your portfolio and on your list. The headlines are in Portuguese.
- **My portfolio (Minha carteira):** your purchases and sales, with the position in each asset, the result, a chart of its growth, and dividends by month and by year. You can build it from your B3 report.

![News screen](terminal-brasil/imagens/noticias.png)

## My portfolio

![Portfolio screen, with sample positions](terminal-brasil/imagens/carteira.png)

The figures in the image are samples. On the portfolio screen, `a` records a purchase, `v` records a sale, `m` switches between positions and the list of purchases and sales, `i` imports from B3, `p` opens the dividends, `e` edits, `d` twice deletes, and `Esc` goes back.

- **Your data stays on your computer**, in the `carteira.json` file, outside the project folder: in `%LOCALAPPDATA%\terminal-br` on Windows and `~/.cache/terminal-br` on Mac and Linux.
- **The chart compares the portfolio's value with the total invested.** Purchases without a date count in the total but not in the chart.
- **Totals are in Brazilian reais.** For assets in US dollars, each purchase and sale uses the PTAX selling rate of its own date.
- **The result of a sale uses the average cost** of the purchases up to that day.
- **Not included in the result:** dividends, fees and taxes. The result is for tracking the portfolio, not for calculating income tax.

### Building the portfolio from your B3 report

1. Sign in to B3's [investor area](https://www.investidor.b3.com.br) (Área do Investidor) and download the trades report (*negociação*) in Excel. The movements report (*movimentação*) works too.
2. On the portfolio screen, press `i` and enter the path to the file.
3. Compare the balance of each asset with your position on B3's site and press `g` to save.

- **Nothing is saved before you check it**, and the previous portfolio is kept in a `carteira-antes-...json` file.
- **B3's history starts on November 1, 2019** and may not include IPOs or transfers between brokers. If the purchase of something you sold is missing, the asset is left out and the screen says so. Add that purchase with `a` and import again.
- **What you already entered is not duplicated.** If one of your entries differs from the report, the screen keeps yours, and the `t` key switches to B3's.
- **Splits, reverse splits and bonus shares** are adjusted with Yahoo data. Leftover fractions leave the portfolio, and bonus shares come in at no cost, so the average cost may differ from the one used for income tax.
- **The movements report has the settlement date**, two business days after the trade. An asset with stock lending is left out, because B3 uses the same name for sales and lending.
- **Not included:** options, forward contracts, fixed income and Tesouro Direto (government bonds).

### Dividends

![Dividends screen, with sample figures](terminal-brasil/imagens/dividendos.png)

On the portfolio screen, `p` opens the dividends of the last 12 months, month by month. The `m` key switches to the yearly view. The arrows select a period, and the panel on the side shows what makes it up.

- **With the B3 report, the figures are what reached your account.** In B3's investor area, download the report of dividends received (*proventos recebidos*) or the movements report in Excel, and press `i` to import it. It has the payment date and the net amount. Importing again does not duplicate anything.
- **Without the report, the screen shows an estimate** based on your purchases and sales and on Yahoo. It uses the ex-dividend date, not the payment date, and the gross amount, without separating JCP. So the month and the total may differ from B3's.
- **The two sources are never mixed.** The `f` key switches between them.
- **The imported report stays on your computer**, in the `proventos.json` file, next to the portfolio.

## Glossary

| Term | Meaning |
|---|---|
| B3 | The Brazilian stock exchange |
| Ibovespa | The main index of the Brazilian stock market |
| Selic | Brazil's benchmark interest rate |
| IPCA | Brazil's official consumer inflation index |
| PTAX | The US dollar reference rate published by the Central Bank of Brazil |
| JCP | Interest on equity, a payment to shareholders similar to a dividend but with tax withheld |
| Focus | The Central Bank's weekly survey of market forecasts |

## How to run

You need [Python](https://www.python.org/downloads/) 3.11 or newer.

1. Download the project from **Code > Download ZIP** and extract it, or use `git clone`.
2. Open the project folder in your terminal.
3. Run the command for your system:

| System | Command |
|---|---|
| Windows | `.\terminal.bat` |
| Mac and Linux | `sh terminal.sh` |

The first run installs the libraries in a `.venv` folder inside the project. After that, it opens right away.

## Keys

| Key | What it does |
|---|---|
| Arrows | Move between assets |
| `a` | Adds an asset, by its B3 ticker (`ABEV3`) or Yahoo ticker (`AAPL`, `ETH-USD`) |
| `d` | Removes the selected asset |
| `n` | Opens the news |
| `c` | Opens your portfolio |
| `r` | Refreshes now |
| `q` | Quits |

On the news screen, `Enter` opens the story in your browser, `c` shows only stories that mention assets in your portfolio, `f` only those on your list, and `Esc` goes back. Valor publishes far more than the others, so the general list shows only its latest 15 stories of each day; the filters search all of them.

## Where the data comes from

| Data | Source |
|---|---|
| Selic, IPCA, PTAX dollar rate and Focus | Central Bank of Brazil, through the [python-bcb](https://github.com/wilsonfreitas/python-bcb) library |
| Quotes | Yahoo Finance, through the [yfinance](https://github.com/ranaroussi/yfinance) library |
| News | RSS feeds from [InfoMoney](https://www.infomoney.com.br/), [Money Times](https://www.moneytimes.com.br/), [Valor Econômico](https://valor.globo.com/financas/) (Finance section), [Brazil Journal](https://braziljournal.com/) and [NeoFeed](https://neofeed.com.br/) |

The interface is built with [Textual](https://github.com/Textualize/textual).

**No number is made up.** If a source does not respond, the screen says which one and shows the last data received, with its date. Quotes refresh every minute and Central Bank data every 30 minutes.

**A daily test checks the sources.** Once a day, GitHub checks whether Yahoo, the Central Bank and the news sites still deliver recent data. The badge at the top of this page shows the latest result, and the details are in the [Actions](https://github.com/angeliedu/terminal-brasil/actions/workflows/fontes.yml) tab.

## Limitations

- Quotes may be delayed. In testing, B3 quotes arrived about 15 minutes late. The screen shows the time of each one.
- The news filter looks for the asset's ticker or name in the headline, so it sometimes gets it wrong.
- Some Valor stories are for subscribers only.

## Disclaimer

Personal project, for study and reference. It is not investment advice and is not affiliated with Bloomberg, B3, the Central Bank of Brazil, Yahoo or the news sites. Use of the data is subject to each source's terms.
