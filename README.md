# Terminal Brasil

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white) ![Windows, Mac and Linux](https://img.shields.io/badge/Windows%20%7C%20Mac%20%7C%20Linux-555555) ![Built with Claude Code](https://img.shields.io/badge/Built%20with-Claude%20Code-D97757)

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
- **News (Notícias):** headlines on a separate screen, with a filter for the assets on your list. The headlines are in Portuguese.

![News screen](terminal-brasil/imagens/noticias.png)

## Glossary

| Term | Meaning |
|---|---|
| B3 | The Brazilian stock exchange |
| Ibovespa | The main index of the Brazilian stock market |
| Selic | Brazil's benchmark interest rate |
| IPCA | Brazil's official consumer inflation index |
| PTAX | The US dollar reference rate published by the Central Bank of Brazil |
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
| `r` | Refreshes now |
| `q` | Quits |

On the news screen, `Enter` opens the story in your browser, `f` shows only stories that mention your assets, and `Esc` goes back.

## Where the data comes from

| Data | Source |
|---|---|
| Selic, IPCA, PTAX dollar rate and Focus | Central Bank of Brazil, through the [python-bcb](https://github.com/wilsonfreitas/python-bcb) library |
| Quotes | Yahoo Finance, through the [yfinance](https://github.com/ranaroussi/yfinance) library |
| News | RSS feeds from [InfoMoney](https://www.infomoney.com.br/) and [Money Times](https://www.moneytimes.com.br/) |

The interface is built with [Textual](https://github.com/Textualize/textual).

**No number is made up.** If a source does not respond, the screen says which one and shows the last data received, with its date. Quotes refresh every minute and Central Bank data every 30 minutes.

## Limitations

- Quotes may be delayed. In testing, B3 quotes arrived about 15 minutes late. The screen shows the time of each one.
- The news filter looks for the asset's ticker or name in the headline, so it sometimes gets it wrong.

## Disclaimer

Personal project, for study and reference. It is not investment advice and is not affiliated with Bloomberg, B3, the Central Bank of Brazil, Yahoo or the news sites. Use of the data is subject to each source's terms.
