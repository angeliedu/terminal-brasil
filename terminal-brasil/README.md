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
- **Minha carteira:** você informa suas compras e vendas, e a tela mostra a posição de cada ativo, o resultado e a evolução desde a primeira compra. Também mostra os dividendos por mês e por ano.
- **Notícias:** manchetes em uma tela separada, de cinco fontes, com filtros para os ativos da sua carteira e da sua lista.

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

Nas notícias, `Enter` abre a matéria no navegador, `c` mostra só as que citam os ativos da sua carteira, `f` só as da sua lista e `Esc` volta. O Valor publica muito mais que os outros, então a lista geral mostra só as 15 últimas dele em cada dia; os filtros procuram em todas.

## Minha carteira

![Tela da carteira, com posições de exemplo](imagens/carteira.png)

*As compras da imagem são de exemplo.*

A tela abre com a posição de cada ativo. A tecla `m` troca para a lista de compras e vendas, uma por linha.

| Tecla | O que faz na carteira |
|---|---|
| `a` | Registra uma compra |
| `v` | Registra uma venda do ativo escolhido |
| `m` | Alterna entre a posição e a lista de compras e vendas |
| `i` | Importa suas compras e vendas da B3 |
| `p` | Abre os dividendos |
| `e` | Edita a compra ou venda escolhida |
| `d` duas vezes | Apaga a compra ou venda escolhida |
| `Esc` | Volta |

- **Seus dados ficam no seu computador.** Eles são gravados no arquivo `carteira.json`, fora da pasta do projeto: em `%LOCALAPPDATA%\terminal-br` no Windows e em `~/.cache/terminal-br` no Mac e Linux. Se trocar de computador, copie esse arquivo.
- **O gráfico compara o valor da carteira com o total investido.** Uma compra sobe as duas linhas e uma venda desce as duas; a distância entre elas é o ganho ou a perda. Compras sem data entram no total, mas não no gráfico.
- **O total é em reais.** Em ativos em dólar, cada compra e venda usa o PTAX de venda do dia dela e o valor usa o último, então o resultado inclui a variação do câmbio. Ativos em outras moedas aparecem na lista, mas ficam fora do total, e a tela avisa.
- **O resultado da venda usa o preço médio** das compras até aquele dia. A venda não muda o preço médio do que sobrou. A tela recusa uma venda maior que a quantidade que você tinha na data.
- **No resultado não entram** dividendos, taxas nem impostos. O resultado serve para acompanhar a carteira, não para apurar imposto de renda. Ao apagar uma compra, ela sai também do histórico do gráfico.
- **Desdobramentos e grupamentos:** a tela avisa quando houve um depois da compra, e você ajusta a quantidade e o preço pago.

### Montar a carteira com o extrato da B3

1. Entre na [Área do Investidor](https://www.investidor.b3.com.br) e baixe em Excel o relatório de negociação. O de movimentação também serve.
2. Na carteira, tecle `i` e informe o caminho do arquivo.
3. Compare o saldo de cada ativo com a sua posição no site da B3 e tecle `g` para gravar.

- **Nada é gravado antes de você conferir**, e a carteira anterior fica copiada em um arquivo `carteira-antes-...json`.
- **O histórico da B3 começa em 01/11/2019** e pode não trazer IPO nem transferência entre corretoras. Se faltar a compra de algo que você vendeu, o ativo fica de fora e a tela avisa. Cadastre essa compra com `a` e importe de novo.
- **O que você já cadastrou não duplica.** Se um lançamento seu diferir do relatório, a tela mantém o seu, e a tecla `t` troca pelo da B3.
- **Desdobramentos, grupamentos e bonificações** são ajustados com os dados do Yahoo. A fração que sobra sai da carteira, e a bonificação entra sem custo, então o preço médio pode diferir do usado no imposto de renda.
- **O relatório de movimentação traz a data da liquidação**, dois dias úteis depois do negócio. Um ativo com aluguel de ações fica de fora, porque a B3 usa o mesmo nome para a venda e para o aluguel.
- **Não entram** opções, termo, renda fixa e Tesouro.

### Dividendos

![Tela de dividendos, com valores de exemplo](imagens/dividendos.png)

Na carteira, a tecla `p` abre os dividendos dos últimos 12 meses, mês a mês. A tecla `m` troca para a visão por ano. As setas escolhem o período, e o quadro ao lado mostra o que o compõe.

- **Com o extrato da B3, os valores são os que caíram na conta.** Entre na [Área do Investidor](https://www.investidor.b3.com.br), baixe em Excel o relatório de proventos recebidos, ou o de movimentação, e tecle `i` para importar. Ele traz a data do pagamento e o valor líquido. Importar de novo não duplica.
- **Sem o extrato, a tela mostra uma estimativa** pelas suas compras e vendas e pelo Yahoo. Ela usa a data ex, e não a do pagamento, e o valor bruto, sem separar JCP. Por isso o mês e o total podem diferir dos da B3.
- **As duas fontes nunca se misturam.** A tecla `f` alterna entre elas.
- **O extrato importado fica no seu computador**, no arquivo `proventos.json`, ao lado da carteira.

## De onde vêm os dados

| Dado | Fonte |
|---|---|
| Selic, IPCA, dólar PTAX e Focus | Banco Central do Brasil, com a biblioteca [python-bcb](https://github.com/wilsonfreitas/python-bcb) |
| Cotações | Yahoo Finance, com a biblioteca [yfinance](https://github.com/ranaroussi/yfinance) |
| Notícias | RSS de [InfoMoney](https://www.infomoney.com.br/), [Money Times](https://www.moneytimes.com.br/), [Valor Econômico](https://valor.globo.com/financas/) (Finanças), [Brazil Journal](https://braziljournal.com/) e [NeoFeed](https://neofeed.com.br/) |

A tela é feita com o [Textual](https://github.com/Textualize/textual).

**Nenhum número é inventado.** Se uma fonte não responde, a tela diz qual foi e mostra o último dado recebido, com a data dele. As cotações se atualizam a cada minuto e os dados do Banco Central, a cada 30 minutos.

## Limitações

- As cotações podem chegar com atraso. Nos testes, as da B3 vieram cerca de 15 minutos atrasadas. A tela mostra o horário de cada uma.
- O filtro de notícias procura o código ou o nome do ativo no título, então às vezes erra.
- Parte das matérias do Valor só abre para assinantes.

## Aviso

Projeto pessoal, para estudo e consulta. Não é recomendação de investimento e não tem vínculo com a Bloomberg, a B3, o Banco Central, o Yahoo ou os sites de notícias. O uso dos dados segue as regras de cada fonte.
