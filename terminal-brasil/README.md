# Terminal Brasil

Um terminal de mercado do Brasil que roda na janela de comando, inspirado nos terminais profissionais. Mostra bolsa, juros, inflação, dólar, as projeções do Focus e as notícias do dia, com a fonte e a data de cada dado.

![Tela principal](imagens/tela.png)

## Por que existe

Sou contador e gosto de tecnologia. Queria ver o mercado brasileiro em uma tela só, e este projeto foi **produzido com o [Claude Code](https://claude.com/claude-code)**: eu disse o que queria e testei, e ele escreveu o código.

## O que tem na tela

- **Índices:** Ibovespa, petróleo Brent, ouro e bitcoin.
- **Ativos:** preço, variação do dia e um gráfico pequeno em cada linha. Dá para adicionar e remover ativos.
- **Ativo escolhido:** gráfico dos últimos 6 meses.
- **Brasil:** Selic, IPCA, dólar PTAX e o que o mercado espera para o ano que vem, segundo o Focus.
- **Minha carteira:** você informa suas compras e vendas, e a tela mostra a posição de cada ativo, o resultado e a evolução desde a primeira compra.
- **Notícias:** manchetes em uma tela separada, com filtro para os ativos da sua lista.

![Tela de notícias](imagens/noticias.png)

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
| `c` | Abre a sua carteira |
| `n` | Abre as notícias |
| `r` | Atualiza agora |
| `q` | Sai |

Nas notícias, `Enter` abre a matéria no navegador, `f` mostra só as que citam os seus ativos e `Esc` volta.

## Minha carteira

![Tela da carteira, com posições de exemplo](imagens/carteira.png)

*As compras da imagem são de exemplo.*

A tela abre com a posição de cada ativo. A tecla `m` troca para a lista de compras e vendas, uma por linha.

| Tecla | O que faz na carteira |
|---|---|
| `a` | Registra uma compra |
| `v` | Registra uma venda do ativo escolhido |
| `m` | Alterna entre a posição e a lista de compras e vendas |
| `e` | Edita a compra ou venda escolhida |
| `d` duas vezes | Apaga a compra ou venda escolhida |
| `Esc` | Volta |

- **Seus dados ficam no seu computador.** Eles são gravados no arquivo `carteira.json`, fora da pasta do projeto: em `%LOCALAPPDATA%\terminal-br` no Windows e em `~/.cache/terminal-br` no Mac e Linux. Se trocar de computador, copie esse arquivo.
- **O gráfico compara o valor da carteira com o total investido.** Uma compra sobe as duas linhas e uma venda desce as duas; a distância entre elas é o ganho ou a perda. Compras sem data entram no total, mas não no gráfico.
- **O total é em reais.** Em ativos em dólar, cada compra e venda usa o PTAX de venda do dia dela e o valor usa o último, então o resultado inclui a variação do câmbio. Ativos em outras moedas aparecem na lista, mas ficam fora do total, e a tela avisa.
- **O resultado da venda usa o preço médio** das compras até aquele dia. A venda não muda o preço médio do que sobrou. A tela recusa uma venda maior que a quantidade que você tinha na data.
- **Não entram** dividendos, taxas nem impostos. O resultado serve para acompanhar a carteira, não para apurar imposto de renda. Ao apagar uma compra, ela sai também do histórico do gráfico.
- **Desdobramentos e grupamentos:** a tela avisa quando houve um depois da compra, e você ajusta a quantidade e o preço pago.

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
