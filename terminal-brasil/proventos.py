"""Dividendos, JCP e rendimentos: o extrato da B3 e a estimativa pelo Yahoo.

O extrato é o relatório "Proventos Recebidos" (ou o de "Movimentação") que o investidor
baixa em Excel na Área do Investidor. Ele traz a data do pagamento e o valor líquido. O Yahoo só
informa a data ex e o valor bruto por ação, por isso o resultado dele é estimativa.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import fontes
import planilha
from fontes import SP, Posicao
from planilha import ArquivoRecusado

NOMES = {"juros sobre capital proprio": "JCP", "dividendo": "Dividendo", "rendimento": "Rendimento",
         "reembolso": "Reembolso", "amortizacao": "Amortização", "restituicao de capital": "Restituição de capital"}


@dataclass(frozen=True)
class Provento:
    data: str  # pagamento, no extrato; data ex, na estimativa
    codigo: str
    tipo: str
    valor: float  # em reais
    quantidade: float | None = None
    instituicao: str = ""


@dataclass
class Extrato:
    proventos: list[Provento]
    periodos: list[list[str]]  # [primeiro, último pagamento] de cada arquivo importado
    quando: str | None = None  # última importação


def ler_extrato(caminho: str) -> tuple[list[Provento], int]:
    """Os proventos do arquivo e quantas linhas não deu para entender."""
    relatorio, linhas = planilha.tabela(caminho, "proventos recebidos", "movimentação")
    achados, ruins = [], 0
    for linha in linhas:
        produto = str(linha["produto"]).strip()
        if not produto:
            continue  # linha vazia ou o total do rodapé
        if relatorio == "movimentação":
            evento = str(linha["movimentacao"]).strip()
            if planilha.simples(evento).split(" - ")[0] not in NOMES or not planilha.codigo_do_produto(produto):
                continue  # compras, vendas, custódia e renda fixa
            data, liquido = linha["data"], linha.get("valor da operacao", "")
            if planilha.simples(linha["entrada/saida"]) not in ("credito", "entrada") or " - " in evento:
                ruins += 1  # estorno ou provento transferido: não dá para somar às cegas
                continue
        else:
            evento, data, liquido = str(linha["tipo de evento"]).strip(), linha["pagamento"], linha["valor liquido"]
        dia, valor = planilha.dia(data), planilha.numero(liquido)
        if dia is None or valor is None:
            ruins += 1
            continue
        achados.append(Provento(dia, produto.split(" - ")[0].strip(), NOMES.get(planilha.simples(evento), evento or "Outro"),
                                round(valor, 2), planilha.numero(linha.get("quantidade", "")),
                                str(linha.get("instituicao", "")).strip()))
    if not achados:
        raise ArquivoRecusado("O relatório não tem nenhum provento com data e valor. Confira o período escolhido no site da B3.")
    return achados, ruins


# ------------------------------------------------------------ extrato guardado


def arquivo_extrato() -> Path:
    """Ao lado da carteira, fora da pasta do programa e do GitHub."""
    return fontes.arquivo_carteira().with_name("proventos.json")


def carregar() -> tuple[Extrato, str | None]:
    arquivo = arquivo_extrato()
    try:
        bruto = json.loads(arquivo.read_text(encoding="utf-8"))
        return Extrato([Provento(**p) for p in bruto["proventos"]], bruto["periodos"], bruto["quando"]), None
    except FileNotFoundError:
        return Extrato([], []), None
    except (OSError, ValueError, TypeError, KeyError):
        return Extrato([], []), "Não consegui ler o extrato guardado. Importe o relatório da B3 de novo."


def importar(antes: Extrato, novos: list[Provento]) -> tuple[Extrato, int]:
    """Junta sem duplicar: o mesmo relatório pode ser importado de novo, ou com o período maior.

    Linhas iguais dentro de um arquivo são pagamentos distintos e ficam as duas.
    """
    # A corretora e a quantidade ficam fora da comparação: cada relatório as escreve de um jeito.
    def chave(p: Provento) -> tuple:
        return p.data, p.codigo, p.tipo, p.valor

    tenho, faltam = Counter(map(chave, antes.proventos)), []
    for p in novos:
        if tenho[chave(p)]:
            tenho[chave(p)] -= 1
        else:
            faltam.append(p)
    datas = [p.data for p in novos]
    periodo = [min(datas), max(datas)]
    return Extrato(sorted(antes.proventos + faltam, key=lambda p: (p.data, p.codigo, p.tipo, p.valor)),
                   antes.periodos + ([periodo] if periodo not in antes.periodos else []),
                   datetime.now(SP).isoformat(timespec="minutes")), len(faltam)


def guardar(extrato: Extrato) -> bool:
    try:
        arquivo = arquivo_extrato()
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(extrato), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(arquivo)
        return True
    except OSError:
        return False


# -------------------------------------------------------- estimativa pelo Yahoo


def estimar(posicoes: list[Posicao], por_acao: dict[str, list | None], dolar: list) -> tuple[list[Provento], list[tuple]]:
    """Valor bruto, na data ex, pela quantidade que a pessoa tinha na véspera.

    O Yahoo já ajusta os valores antigos pelos desdobramentos, a mesma base em que
    a carteira pede a quantidade.
    """
    achados, fora = [], []
    for codigo, movs in fontes.por_ativo(posicoes).items():
        ativo, pagos = movs[0].ativo, por_acao.get(codigo)
        if any(not p.data for p in movs):
            fora.append((ativo.curto, "sem data da compra"))
        elif ativo.unidade not in ("R$", "US$"):
            fora.append((ativo.curto, f"em {ativo.unidade or 'moeda desconhecida'}"))
        elif pagos is None:
            fora.append((ativo.curto, "sem dado do Yahoo"))
        else:
            for dia, valor in pagos:
                tinha = fontes.apurar([p for p in movs if p.data < dia]).quantidade
                taxa = 1.0 if ativo.unidade == "R$" else fontes.em(dolar, dia)
                if not tinha:
                    continue
                if taxa is None:
                    fora.append((ativo.curto, "sem dólar PTAX para converter"))
                    break
                achados.append(Provento(dia, ativo.curto, "bruto", tinha * valor * taxa, tinha))
    return sorted(achados, key=lambda p: (p.data, p.codigo)), list(dict.fromkeys(fora))


# ------------------------------------------------------------- por mês e por ano


@dataclass
class Periodo:
    chave: str  # "2026-12" ou "2026"
    itens: list[Provento]
    meses: int  # quantos meses do período a fonte cobre
    total_meses: int

    @property
    def valor(self) -> float:
        return sum(p.valor for p in self.itens)


def _meses(inicio: str, fim: str) -> list[str]:
    ano, mes, saida = int(inicio[:4]), int(inicio[5:7]), []
    while f"{ano:04}-{mes:02}" <= fim[:7]:
        saida.append(f"{ano:04}-{mes:02}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return saida


def agrupar(proventos: list[Provento], periodos: list[list[str]], anual: bool) -> list[Periodo]:
    """Os últimos 12 meses ou todos os anos, do mais antigo ao atual."""
    hoje = fontes.hoje()
    cobertos = {m for inicio, fim in periodos for m in _meses(inicio, fim)}
    if anual:
        primeiro = min([int(m[:4]) for m in cobertos], default=hoje.year)
        ultimo = max([hoje.year, *(int(p.data[:4]) for p in proventos)])
        chaves = [str(a) for a in range(primeiro, ultimo + 1)]
    else:
        chaves = _meses(f"{hoje.year - 1 + hoje.month // 12}-{hoje.month % 12 + 1:02}", hoje.isoformat())
    saida = []
    for chave in chaves:
        meses = [m for m in _meses(f"{chave}-01", f"{chave}-12") if m <= hoje.isoformat()[:7]] if anual else [chave]
        saida.append(Periodo(chave, [p for p in proventos if p.data.startswith(chave)],
                             len([m for m in meses if m in cobertos]), len(meses)))
    return saida
