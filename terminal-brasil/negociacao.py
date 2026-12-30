"""Monta a carteira com o relatório de negociação ou de movimentação da B3.

O de negociação tem uma linha por negócio, com a data dele. O de movimentação traz a
liquidação, dois dias úteis depois. Os dois têm a quantidade e o preço do dia. O histórico
da B3 começa em 01/11/2019: compras mais antigas, ações de IPO e transferências podem
não estar nele. Por isso nada é gravado sem a pessoa ver o resumo.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import fontes
import planilha
from fontes import Ativo, Dado, Posicao

TROCAS = {"EMBR3": "EMBJ3"}  # códigos que mudaram e o Yahoo só conhece pelo novo


@dataclass(frozen=True)
class Negocio:
    """Tudo que foi comprado ou vendido de um código no mesmo dia."""

    codigo: str
    data: str
    tipo: str
    quantidade: float
    preco: float  # médio do dia


@dataclass
class Lido:
    negocios: list[Negocio]
    ruins: int  # linhas sem data, quantidade ou preço legível
    outros: list[str]  # opções, termo, renda fixa e afins, que a carteira não cobre
    relatorio: str = "negociação"
    recusas: dict[str, str] = field(default_factory=dict)  # código -> por que não dá para confiar
    avisos: list[str] = field(default_factory=list)  # códigos com subscrição, que não traz a compra

    @property
    def periodo(self) -> tuple[str, str]:
        datas = [n.data for n in self.negocios]
        return min(datas), max(datas)


def ler(caminho: str) -> Lido:
    relatorio, linhas = planilha.tabela(caminho, "negociação", "movimentação")
    lido = Lido([], 0, [], relatorio)
    somas: dict[tuple, list[float]] = {}
    for linha in linhas:
        negocio = (_da_negociacao if relatorio == "negociação" else _da_movimentacao)(linha, lido)
        if negocio is None:
            continue
        codigo, tipo, dia, q, preco = negocio
        if tipo not in ("compra", "venda") or dia is None or not q or not preco or q < 0 or preco < 0:
            lido.ruins += 1
            continue
        soma = somas.setdefault((TROCAS.get(codigo, codigo), dia, tipo), [0.0, 0.0])
        soma[0] += q
        soma[1] += q * preco
    if not somas:
        raise planilha.ArquivoRecusado("O relatório não tem nenhuma compra ou venda de ações ou fundos. Confira o período escolhido no site da B3.")
    lido.negocios = [Negocio(*chave, q, total / q) for chave, (q, total) in sorted(somas.items())]
    lido.outros = list(dict.fromkeys(lido.outros))
    return lido


def _da_negociacao(linha: dict, lido: Lido) -> tuple | None:
    codigo = str(linha["codigo de negociacao"]).strip().upper()
    if not codigo:
        return None
    mercado = planilha.simples(linha.get("mercado", ""))
    if mercado and "vista" not in mercado and "fracionario" not in mercado:
        lido.outros.append(codigo)
        return None
    if re.fullmatch(r"[A-Z][A-Z0-9]{3}\d{1,2}F", codigo):  # PETR4F é a PETR4 no fracionário
        codigo = codigo[:-1]
    return (codigo, planilha.simples(linha["tipo de movimentacao"]), planilha.dia(linha["data do negocio"]),
            planilha.numero(linha["quantidade"]), planilha.numero(linha["preco"]))


def _da_movimentacao(linha: dict, lido: Lido) -> tuple | None:
    """Compra e venda aparecem como liquidação: crédito é compra, débito é venda.

    O aluguel de ações usa o mesmo rótulo, às vezes com preço de referência. Para não
    criar uma venda que não houve, o ativo que tem aluguel fica de fora.
    """
    evento, produto = planilha.simples(linha["movimentacao"]), str(linha["produto"]).strip()
    if not produto:
        return None
    codigo = planilha.codigo_do_produto(produto)
    if codigo is None:
        if evento in ("compra / venda", "compra", "venda", "transferencia - liquidacao", "aplicacao"):
            lido.outros.append(produto.split(" - ")[0].strip()[:24])
        return None
    codigo = TROCAS.get(codigo, codigo)
    if evento.startswith("emprestimo"):
        lido.recusas[codigo] = "tem aluguel de ações. Use o relatório de negociação."
    elif evento.startswith(("direitos de subscricao - exercido", "recibo de subscricao")):
        lido.avisos.append(codigo)
    if evento != "transferencia - liquidacao":
        return None
    preco = planilha.numero(linha["preco unitario"])
    if not preco:
        lido.recusas[codigo] = "tem liquidação sem preço, comum em aluguel. Use o relatório de negociação."
        return None
    tipo = {"credito": "compra", "entrada": "compra", "debito": "venda", "saida": "venda"}.get(planilha.simples(linha["entrada/saida"]), "")
    return codigo, tipo, planilha.dia(linha["data"]), planilha.numero(linha["quantidade"]), preco


def dias_uteis(dia: str, quantos: int) -> str:
    """Anda dias úteis, sem contar feriados. A bolsa liquida dois dias úteis depois do negócio."""
    d, passo = date.fromisoformat(dia), timedelta(days=1 if quantos > 0 else -1)
    while quantos:
        d += passo
        if d.weekday() < 5:
            quantos -= passo.days
    return d.isoformat()


def ajustar(negocios: list[Negocio], desdobramentos: list, liquidacao: bool = False) -> list[Negocio]:
    """Passa quantidade e preço de cada dia para a base de hoje, a que o Yahoo usa.

    A fração que sobra em cada desdobramento, bonificação ou grupamento sai da carteira,
    porque a bolsa a vende em leilão. Ela é descontada da última compra anterior.
    """
    eventos = sorted((dia, fator) for dia, fator in desdobramentos if fator > 0)

    def fator_desde(dia: str) -> float:
        return math.prod(f for d, f in eventos if d > dia)

    pregao = [dias_uteis(n.data, -2) if liquidacao else n.data for n in negocios]
    quantidades = [n.quantidade * fator_desde(d) for n, d in zip(negocios, pregao)]
    saldo, vistos = 0.0, set()
    for dia, fator in eventos:
        for i, n in enumerate(negocios):
            if i not in vistos and pregao[i] < dia:
                vistos.add(i)
                saldo += n.quantidade if n.tipo == "compra" else -n.quantidade
        if saldo <= 0:
            continue
        novo = saldo * fator
        inteiro = math.floor(novo + 1e-6)
        fracao = (novo - inteiro) * fator_desde(dia)
        compras = [i for i in vistos if negocios[i].tipo == "compra" and quantidades[i] > fracao]
        saldo = inteiro
        if fracao > 1e-6 and compras:
            quantidades[max(compras, key=lambda i: negocios[i].data)] -= fracao
        elif fracao > 1e-6:
            saldo = novo
    return [replace(n, quantidade=round(q, 8), preco=n.preco / fator_desde(d)) for n, q, d in zip(negocios, quantidades, pregao)]


@dataclass
class Proposta:
    """O que a importação faria com um ativo."""

    codigo: str
    ativo: Ativo | None = None
    dado: Dado | None = None
    recusa: str = ""  # por que fica de fora
    minhas: list[Posicao] = field(default_factory=list)  # o que já estava na carteira
    juntas: list[Posicao] = field(default_factory=list)  # resultado, se aceito
    novas: int = 0
    conflito: bool = False  # há lançamento à mão no período que não bate com a B3
    usar_b3: bool = True

    @property
    def final(self) -> list[Posicao]:
        return self.juntas if self.usar_b3 and not self.recusa else self.minhas


def propor(codigo: str, negocios: list[Negocio], lido: Lido, carteira: list[Posicao]) -> Proposta:
    """Consulta o Yahoo e compara com a carteira. Não grava nada."""
    if codigo in lido.recusas:
        return Proposta(codigo, recusa=lido.recusas[codigo])
    achado = fontes.procurar(codigo)
    if isinstance(achado, str):
        return Proposta(codigo, recusa=achado.removesuffix(" Nada foi adicionado."))
    ativo, dado = achado
    p = Proposta(codigo, ativo, dado, minhas=[m for m in carteira if m.ativo.codigo == ativo.codigo])
    longa = fontes.historico(ativo.codigo, negocios[0].data)
    if longa.erro:  # sem os desdobramentos a quantidade poderia sair errada
        p.recusa = f"O Yahoo não respondeu ({longa.erro}). Importe de novo depois."
        return p
    ajustados = ajustar(negocios, longa.extra.get("desdobramentos") or [], lido.relatorio == "movimentação")
    return comparar(p, ajustados, lido.periodo, lido.relatorio)


def comparar(p: Proposta, negocios: list[Negocio], periodo: tuple[str, str], relatorio: str = "negociação") -> Proposta:
    def no_periodo(m: Posicao) -> bool:
        dia = m.data
        if m.relatorio and m.relatorio != relatorio:  # passa a data para a base deste relatório
            dia = dias_uteis(dia, 2 if relatorio == "movimentação" else -2)
        return bool(dia) and periodo[0] <= dia <= periodo[1]

    a_mao: dict[tuple, list[Posicao]] = {}
    for m in p.minhas:
        if not m.relatorio:
            a_mao.setdefault((m.data, m.tipo), []).append(m)
    iguais, usadas, ficam = set(), set(), []
    folga = 6 if relatorio == "movimentação" else 0  # a data à mão é a do negócio; a do arquivo, a da liquidação
    for n in negocios:
        for atraso in range(folga + 1):
            chave = ((date.fromisoformat(n.data) - timedelta(days=atraso)).isoformat(), n.tipo)
            ja = a_mao.get(chave, []) if chave not in usadas else []
            q = sum(m.quantidade for m in ja)
            if ja and abs(q - n.quantidade) < 1e-6 and abs(sum(m.custo for m in ja) / q - n.preco) < 0.01:
                iguais.add((n.data, n.tipo))
                usadas.add(chave)
                ficam += ja
                break
    da_b3 = [n for n in negocios if (n.data, n.tipo) not in iguais]
    chaves = {(n.data, n.tipo) for n in da_b3}
    # Lançamento fora do período do arquivo é uma compra que ele não mostra: soma.
    de_fora = [m for m in p.minhas if m.data and not no_periodo(m) and (m.data, m.tipo) not in usadas]
    antigas_b3 = [m for m in p.minhas if m.relatorio == relatorio and no_periodo(m) and (m.data, m.tipo) not in chaves]
    p.conflito = any(not m.relatorio and m not in de_fora and (m.data, m.tipo) not in usadas for m in p.minhas)
    p.usar_b3 = not p.conflito
    p.juntas = de_fora + ficam + antigas_b3 + [Posicao(p.ativo, n.quantidade, n.preco, n.data, n.tipo, relatorio, fontes.hoje().isoformat()) for n in da_b3]
    p.juntas.sort(key=lambda m: (m.data or "", m.tipo == "venda"))
    mesmas = {(m.data, m.tipo, round(m.quantidade, 6), round(m.preco_medio, 6)) for m in p.minhas}
    p.novas = sum((n.data, n.tipo, round(n.quantidade, 6), round(n.preco, 6)) not in mesmas for n in da_b3)
    if falta := fontes.apurar(p.juntas).sem_saldo:
        venda, tinha = falta
        dia = "/".join(reversed(venda.data.split("-")))
        p.recusa = f"falta a compra. Vendeu {venda.quantidade:g} em {dia} e só havia {tinha:g}."
    return p


def aplicar(carteira: list[Posicao], propostas: list[Proposta]) -> list[Posicao]:
    trocar = {p.ativo.codigo: p.final for p in propostas if p.ativo and p.usar_b3 and not p.recusa}
    return [m for m in carteira if m.ativo.codigo not in trocar] + [m for movs in trocar.values() for m in movs]
