"""Confere se as fontes do terminal ainda respondem e se os dados são recentes.

O GitHub roda este arquivo uma vez por dia (.github/workflows/fontes.yml).
Para rodar no seu computador: python conferir_fontes.py
Termina com erro se alguma fonte falhar nas três tentativas.
"""

import math
import os
import sys
import tempfile
import time

# Pasta vazia: o teste não usa dados antigos nem encosta nos arquivos da pessoa.
os.environ["TERMINAL_BR_CACHE"] = tempfile.mkdtemp(prefix="terminal-br-")

import fontes  # noqa: E402  (precisa vir depois da linha acima)

TENTATIVAS = 3
ESPERA = 120  # segundos entre as tentativas, para uma queda rápida não virar alarme


def recente(quando: str | None, dias: int) -> str | None:
    if not quando:
        return "veio sem data"
    idade = (fontes.hoje() - fontes.date.fromisoformat(quando[:10])).days
    if idade < 0:
        return f"data no futuro: {data_br(quando)}"
    return f"dado velho: o último é de {data_br(quando)}" if idade > dias else None


def data_br(quando: str) -> str:
    return "/".join(reversed(quando[:10].split("-")))


def numero(valor) -> bool:
    return isinstance(valor, (int, float)) and math.isfinite(valor)


def cotacao(codigo: str, moeda: str):
    """Os prazos cobrem feriados longos, como o Carnaval e a virada do ano."""
    d = fontes.cotacao(codigo)
    if d.erro:
        return d.erro, ""
    if not numero(d.valor) or d.valor <= 0:
        return f"preço inválido: {d.valor}", ""
    if len(d.pontos) < 60:
        return f"o gráfico de 6 meses veio só com {len(d.pontos)} dias", ""
    if d.extra.get("moeda") != moeda:
        return f"moeda inesperada: {d.extra.get('moeda')}", ""
    if not numero(d.variacao):
        return "veio sem a variação do dia", ""
    return recente(d.quando, 7), f"{d.valor:.2f} em {data_br(d.quando)}"


def serie(codigo: str, dias: int):
    d = fontes.serie_sgs(codigo)
    if d.erro:
        return d.erro, ""
    if not numero(d.valor):
        return f"valor inválido: {d.valor}", ""
    return recente(d.quando, dias), f"{d.valor:.2f} em {data_br(d.quando)}"


def ptax():
    d = fontes.dolar_ptax()
    if d.erro:
        return d.erro, ""
    if not numero(d.valor) or d.valor <= 0:
        return f"valor inválido: {d.valor}", ""
    return recente(d.quando, 7), f"{d.valor:.4f} em {data_br(d.quando)}"


def focus():
    d = fontes.focus()
    if d.erro:
        return d.erro, ""
    valores = d.extra["valores"]
    faltam = [i for i in fontes.FOCUS_INDICADORES if not numero(valores.get(i, {}).get("mediana"))]
    if faltam:
        return "sem projeção de " + ", ".join(faltam), ""
    mais_velho = min(v["data"] for v in valores.values())
    return recente(mais_velho, 14), f"{len(valores)} projeções para {d.extra['ano']}, de {data_br(mais_velho)}"


def jornal(nome: str):
    d = fontes.noticias(nome)
    if d.erro:
        return d.erro, ""
    return recente(d.quando, fontes.dias_noticias(nome)), f"{len(d.extra['itens'])} notícias, a última de {data_br(d.quando)}"


CONFERENCIAS = {
    "Yahoo: Petrobras": lambda: cotacao("PETR4.SA", "BRL"),
    "Yahoo: Ibovespa": lambda: cotacao("^BVSP", "BRL"),
    "Yahoo: petróleo Brent": lambda: cotacao("BZ=F", "USD"),
    "Yahoo: ouro": lambda: cotacao("GC=F", "USD"),
    "Yahoo: bitcoin": lambda: cotacao("BTC-USD", "USD"),
    # O IPCA leva a data do primeiro dia do mês e sai no mês seguinte.
    **{f"Banco Central: {nome}": lambda c=c, nome=nome: serie(c, 80 if "IPCA" in nome else 10)
       for c, nome in fontes.SERIES.items()},
    "Banco Central: dólar PTAX": ptax,
    "Banco Central: Focus": focus,
    **{f"Notícias: {nome}": lambda nome=nome: jornal(nome) for nome in fontes.JORNAIS},
}


def conferir(nome: str) -> tuple[str | None, str]:
    try:
        return CONFERENCIAS[nome]()
    except Exception as erro:  # um formato inesperado também é uma fonte quebrada
        return f"formato inesperado ({type(erro).__name__}: {erro})", ""


def main(espera: float = ESPERA) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    resultado, faltam = {}, list(CONFERENCIAS)
    for tentativa in range(1, TENTATIVAS + 1):
        for nome in faltam:
            resultado[nome] = conferir(nome)
        faltam = [nome for nome in faltam if resultado[nome][0]]
        if not faltam or tentativa == TENTATIVAS:
            break
        print(f"Tentativa {tentativa}: falhou em {', '.join(faltam)}. Tento de novo em {espera:.0f} s.", flush=True)
        time.sleep(espera)

    linhas = ["| Fonte | Situação | Detalhe |", "|---|---|---|"]
    for nome, (erro, detalhe) in resultado.items():
        print(f"{'FALHOU' if erro else 'ok    '}  {nome}: {erro or detalhe}")
        linhas.append(f"| {nome} | {'❌ falhou' if erro else '✅ ok'} | {(erro or detalhe).replace('|', '/')} |")
        if erro and os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title={nome.replace(':', ' -')}::{' '.join(erro.split())}")
    if resumo := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write("\n".join(linhas) + "\n")
    print(f"\n{len(resultado) - len(faltam)} de {len(resultado)} fontes responderam com dado recente.")
    return 1 if faltam else 0


if __name__ == "__main__":
    sys.exit(main())
