# Terminal Brasil

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white) ![Windows, Mac e Linux](https://img.shields.io/badge/Windows%20%7C%20Mac%20%7C%20Linux-555555) ![Feito com Claude Code](https://img.shields.io/badge/Feito%20com-Claude%20Code-D97757)

> **In English:** Brazilian market terminal: quotes, interest rates, inflation, FX, forecasts and news on one screen. Built by an accountant with Claude Code. Documentation in Portuguese.

Um terminal de mercado do Brasil que roda na janela de comando, inspirado nos terminais profissionais. Mostra bolsa, juros, inflação, dólar, as projeções do Focus e as notícias do dia, com a fonte e a data de cada dado.

![Tela principal](terminal-brasil/imagens/tela.png)

## Por que existe

Sou contador e gosto de tecnologia. Queria ver o mercado brasileiro em uma tela só, e este projeto foi **produzido com o [Claude Code](https://claude.com/claude-code)**: eu disse o que queria e testei, e ele escreveu o código.

## O que tem na tela

- **Índices:** Ibovespa, petróleo Brent, ouro e bitcoin.
- **Ativos:** preço, variação do dia e um gráfico pequeno em cada linha. Dá para adicionar e remover ativos.
- **Ativo escolhido:** gráfico dos últimos 6 meses.
- **Brasil:** Selic, IPCA, dólar PTAX e o que o mercado espera para o ano que vem, segundo o Focus.
- **Notícias:** manchetes em uma tela separada, com filtro para os ativos da sua lista.

![Tela de notícias](terminal-brasil/imagens/noticias.png)

## Como rodar

Você precisa do [Python](https://www.python.org/downloads/) 3.11 ou mais novo.

1. Baixe o projeto em **Code > Download ZIP** e extraia, ou use `git clone`.
2. Abra a pasta do projeto no terminal.
3. Rode o comando do seu sistema:

| Sistema | Comando |
|---|---|
| Windows | `.\terminal.bat` |
| Mac e Linux | `sh terminal.sh` |

Na primeira vez ele instala as bibliotecas em uma pasta `.venv`, dentro do projeto. Depois disso, abre direto.

## Teclas

| Tecla | O que faz |
|---|---|
| Setas | Troca de ativo |
| `a` | Adiciona um ativo, pelo código da B3 (`ABEV3`) ou do Yahoo (`AAPL`, `ETH-USD`) |
| `d` | Remove o ativo escolhido |
| `n` | Abre as notícias |
| `r` | Atualiza agora |
| `q` | Sai |

Nas notícias, `Enter` abre a matéria no navegador, `f` mostra só as que citam os seus ativos e `Esc` volta.

## De onde vêm os dados

| Dado | Fonte |
|---|---|
| Selic, IPCA, dólar PTAX e Focus | Banco Central do Brasil, com a biblioteca [python-bcb](https://github.com/wilsonfreitas/python-bcb) |
| Cotações | Yahoo Finance, com a biblioteca [yfinance](https://github.com/ranaroussi/yfinance) |
| Notícias | RSS da [InfoMoney](https://www.infomoney.com.br/) e do [Money Times](https://www.moneytimes.com.br/) |

A tela é feita com o [Textual](https://github.com/Textualize/textual).

**Nenhum número é inventado.** Se uma fonte não responde, a tela diz qual foi e mostra o último dado recebido, com a data dele. As cotações se atualizam a cada minuto e os dados do Banco Central, a cada 30 minutos.

## Limitações

- As cotações podem chegar com atraso. Nos testes, as da B3 vieram cerca de 15 minutos atrasadas. A tela mostra o horário de cada uma.
- O filtro de notícias procura o código ou o nome do ativo no título, então às vezes erra.

## Aviso

Projeto pessoal, para estudo e consulta. Não é recomendação de investimento e não tem vínculo com a Bloomberg, a B3, o Banco Central, o Yahoo ou os sites de notícias. O uso dos dados segue as regras de cada fonte.
