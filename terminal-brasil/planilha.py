"""Lê os relatórios em Excel da Área do Investidor da B3, sem biblioteca extra."""

from __future__ import annotations

import re
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

import fontes

RELATORIOS = {
    "proventos recebidos": {"produto", "pagamento", "tipo de evento", "valor liquido"},
    "negociação": {"data do negocio", "tipo de movimentacao", "codigo de negociacao", "quantidade", "preco"},
    "proventos a receber": {"produto", "previsao de pagamento"},
    "movimentação": {"entrada/saida", "data", "movimentacao", "produto", "quantidade", "preco unitario"},
}


class ArquivoRecusado(Exception):
    pass


def _coluna(ref: str) -> int:
    n = 0
    for letra in re.match(r"[A-Z]*", ref)[0]:
        n = n * 26 + ord(letra) - 64
    return n - 1


def _abas(arquivo: Path) -> list[list[list]]:
    """As linhas de cada aba. Número vem como float; o resto, como texto."""
    def texto(no) -> str:
        return "".join(t.text or "" for t in no.findall(".//{*}t"))

    try:
        with zipfile.ZipFile(arquivo) as z:
            nomes = z.namelist()
            comuns = []
            if "xl/sharedStrings.xml" in nomes:
                comuns = [texto(i) for i in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).findall("{*}si")]
            abas = []
            for nome in sorted(n for n in nomes if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)):
                linhas = []
                for linha in ElementTree.fromstring(z.read(nome)).findall(".//{*}row"):
                    celulas: dict[int, object] = {}
                    for c in linha.findall("{*}c"):
                        onde = _coluna(c.get("r", "")) if c.get("r") else max(celulas, default=-1) + 1
                        tipo, v = c.get("t"), c.findtext("{*}v")
                        if tipo == "inlineStr":
                            celulas[onde] = texto(c)
                        elif v is None:
                            continue
                        elif tipo == "s":
                            celulas[onde] = comuns[int(v)]
                        elif tipo in ("str", "d"):
                            celulas[onde] = v
                        elif tipo not in ("b", "e"):
                            celulas[onde] = float(v)
                    linhas.append([celulas.get(i, "") for i in range(max(celulas, default=-1) + 1)])
                abas.append(linhas)
            return abas
    except FileNotFoundError:
        raise ArquivoRecusado("Não achei esse arquivo. Confira o caminho.") from None
    except (OSError, zipfile.BadZipFile, ElementTree.ParseError, KeyError, IndexError, ValueError):
        raise ArquivoRecusado("Não consegui ler o arquivo. Baixe o relatório em Excel (.xlsx), não em PDF.") from None


def simples(texto) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def dia(valor) -> str | None:
    if isinstance(valor, float):  # data gravada como número do Excel
        return (date(1899, 12, 30) + timedelta(days=int(valor))).isoformat() if 30000 < valor < 80000 else None
    for formato, tamanho in (("%d/%m/%Y", 10), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(str(valor).strip()[:tamanho], formato).date().isoformat()
        except ValueError:
            pass
    return None


def numero(valor) -> float | None:
    return valor if isinstance(valor, float) else fontes.ler_numero(str(valor))


def codigo_do_produto(produto) -> str | None:
    """"PETR4 - PETROBRAS" vira PETR4. Renda fixa e Tesouro não têm código de bolsa."""
    codigo = str(produto).split(" - ")[0].strip().upper()
    return codigo if re.fullmatch(r"[A-Z][A-Z0-9]{3}\d{1,2}", codigo) else None


def tabela(caminho: str, *aceitos: str) -> tuple[str, list[dict]]:
    """O nome do relatório e as linhas dele, cada uma com {título simplificado: valor}."""
    outro = None
    for linhas in _abas(Path(caminho.strip().strip("\"'")).expanduser()):
        for i, linha in enumerate(linhas):
            titulos = [simples(t) for t in linha]
            for nome in aceitos:
                if RELATORIOS[nome] <= set(titulos):
                    return nome, [dict(zip(titulos, seguinte + [""] * (len(titulos) - len(seguinte)))) for seguinte in linhas[i + 1:]]
            outro = outro or next((nome for nome, colunas in RELATORIOS.items() if colunas <= set(titulos)), None)
    certo = " ou ".join(aceitos)
    if outro:
        raise ArquivoRecusado(f"Este arquivo é o relatório de {outro}. Volte ao site da B3, baixe em Excel o de {certo} "
                              "e informe o caminho do arquivo novo.")
    raise ArquivoRecusado(f"Não reconheci as colunas deste arquivo. Volte ao site da B3 e baixe em Excel o relatório de {certo}.")


def sugestao(*partes_do_nome: str) -> str:
    """O relatório mais novo na pasta de downloads, pelo nome que a B3 dá."""
    achados = []
    for pasta in (Path.home() / "Downloads", Path.home() / "OneDrive" / "Downloads"):
        try:
            achados += [(a.stat().st_mtime, str(a)) for a in pasta.glob("*.xlsx") if any(p in simples(a.name) for p in partes_do_nome)]
        except OSError:
            continue
    return max(achados)[1] if achados else ""
